"""ERP (Electronic Road Pricing) gantry rates, from a table shipped with the integration.

LTA no longer serves ERP rates through an API: DataMall's guide points to a static
dataset (``ERP Rates.zip``, a PDF), revised a few times a year. ``erp_rates.json`` is
that table, built from the PDF and the data.gov.sg gantry layer by
``scripts/build_erp_rates.py``. Nothing is fetched at runtime: this coordinator loads
the file, picks the zones to track (the options, else the nearest ones that charge) and
refuses to serve a table that is far past its date, since a wrong charge is worse than
an unavailable sensor. The sensors work out the charge from the clock.

The table is the base rate for cars, taxis and light goods vehicles. Zones charge
Monday to Friday (the Orchard Cordon and the rest of the CBD also on Saturdays when LTA
charges them); Sundays and public holidays are free.
"""

from __future__ import annotations

import json
import logging
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator
from homeassistant.util import dt as dt_util

from .const import SOURCE_ERP, erp_zone_terms
from .dengue_coordinator import _haversine_km
from .errors import ERROR_PAYLOAD, source_error

_LOGGER = logging.getLogger(__name__)

RATES_FILE = Path(__file__).with_name("erp_rates.json")
# The table is only re-read (and its age re-checked) once a day.
UPDATE_INTERVAL = timedelta(hours=24)
# LTA revises the rates about every quarter. Past this age the table is probably
# wrong, so the sensors go unavailable (and the usual repair appears) rather than
# quote a charge that no longer applies.
MAX_RATES_AGE = timedelta(days=150)
# Zones tracked when none are chosen in the options.
NEAREST_ERP_ZONES = 3
# How far ahead to look for the next change (covers a Sunday plus holidays).
_LOOKAHEAD_DAYS = 8
SGT = timezone(timedelta(hours=8))

DAY_WEEKDAY = "weekday"
DAY_SATURDAY = "saturday"
DAY_SUNDAY = "sunday"
DAY_PUBLIC_HOLIDAY = "public_holiday"


@dataclass(frozen=True, slots=True)
class ErpBand:
    """A charge (SGD) from ``start`` up to, not including, ``end``."""

    start: time
    end: time
    charge: float


@dataclass(frozen=True, slots=True)
class ErpZone:
    """One column of LTA's rate table: gantries that share a schedule."""

    id: str
    name: str
    kind: str  # cordon | arterial | expressway
    gantries: tuple[int, ...]
    locations: tuple[str, ...]
    latitude: float | None
    longitude: float | None
    weekday: tuple[ErpBand, ...]
    saturday: tuple[ErpBand, ...]

    @property
    def charges(self) -> bool:
        """Whether the table has any charge for this zone."""
        return bool(self.weekday or self.saturday)

    def day_type(self, day: date, holidays: frozenset[date]) -> str:
        if day in holidays:
            return DAY_PUBLIC_HOLIDAY
        return {5: DAY_SATURDAY, 6: DAY_SUNDAY}.get(day.weekday(), DAY_WEEKDAY)

    def bands(self, day: date, holidays: frozenset[date]) -> tuple[ErpBand, ...]:
        """The charging bands of one calendar day."""
        kind = self.day_type(day, holidays)
        if kind == DAY_WEEKDAY:
            return self.weekday
        if kind == DAY_SATURDAY:
            return self.saturday
        return ()

    def charge_at(self, when: datetime, holidays: frozenset[date]) -> float:
        """The charge at an instant (0 outside every band)."""
        local = when.astimezone(SGT)
        moment = local.time()
        for band in self.bands(local.date(), holidays):
            if band.start <= moment < band.end:
                return band.charge
        return 0.0

    def next_change(
        self, when: datetime, holidays: frozenset[date]
    ) -> tuple[datetime, float] | None:
        """The next instant the charge differs from the current one, and the new charge."""
        current = self.charge_at(when, holidays)
        local = when.astimezone(SGT)
        for offset in range(_LOOKAHEAD_DAYS):
            day = local.date() + timedelta(days=offset)
            # Charge from each boundary of the day; an end is overridden by a
            # band that starts at the same moment.
            changes: dict[time, float] = {}
            for band in self.bands(day, holidays):
                changes[band.end] = 0.0
            for band in self.bands(day, holidays):
                changes[band.start] = band.charge
            for moment in sorted(changes):
                at = datetime.combine(day, moment, SGT)
                if at > local and changes[moment] != current:
                    return at, changes[moment]
        return None


@dataclass
class ErpData:
    """The bundled table and the zones this entry tracks."""

    effective_from: date
    # Left out of diagnostics: the zones nearest home would hint where home is.
    tracked: list[ErpZone] = field(
        default_factory=list, metadata={"diagnostics": False}
    )
    zone_count: int = 0


def _band(raw: list[Any]) -> ErpBand:
    start, end, charge = raw
    return ErpBand(time.fromisoformat(start), time.fromisoformat(end), float(charge))


def parse_rates(payload: Any) -> tuple[date, list[ErpZone]]:
    """The effective date and zones of an ``erp_rates.json`` payload."""
    if (
        not isinstance(payload, dict)
        or not isinstance(payload.get("zones"), list)
        or not payload["zones"]
    ):
        raise source_error(ERROR_PAYLOAD, SOURCE_ERP, detail="no zones in the table")
    try:
        effective = date.fromisoformat(payload["effective_from"])
        zones = [
            ErpZone(
                id=str(raw["id"]),
                name=str(raw["name"]),
                kind=str(raw["kind"]),
                gantries=tuple(int(n) for n in raw["gantries"]),
                locations=tuple(raw.get("locations") or ()),
                latitude=raw.get("latitude"),
                longitude=raw.get("longitude"),
                weekday=tuple(_band(b) for b in raw["weekday"]),
                saturday=tuple(_band(b) for b in raw["saturday"]),
            )
            for raw in payload["zones"]
        ]
    except (KeyError, TypeError, ValueError) as err:
        raise source_error(ERROR_PAYLOAD, SOURCE_ERP, detail=repr(err)) from err
    return effective, zones


def _matches(zone: ErpZone, term: str) -> bool:
    """Whether a typed term names the zone: a gantry number or part of a name."""
    if term.isdigit():
        return int(term) in zone.gantries
    wanted = term.casefold()
    return wanted in zone.name.casefold() or any(
        wanted in location.casefold() for location in zone.locations
    )


def choose_zones(
    zones: list[ErpZone],
    terms: list[str],
    home: tuple[float, float] | None,
) -> list[ErpZone]:
    """The tracked zones: those matching the typed terms, else the nearest charging."""
    if terms:
        chosen: list[ErpZone] = []
        for term in terms:
            for zone in zones:
                if _matches(zone, term) and zone not in chosen:
                    chosen.append(zone)
        return chosen
    if home is None:
        return []
    located = [
        (_haversine_km(home[0], home[1], zone.latitude, zone.longitude), zone)
        for zone in zones
        if zone.charges and zone.latitude is not None and zone.longitude is not None
    ]
    located.sort(key=lambda pair: pair[0])
    return [zone for _, zone in located[:NEAREST_ERP_ZONES]]


def distance_km(zone: ErpZone, home: tuple[float, float]) -> float | None:
    """Straight-line distance from home to the zone's gantries, when known."""
    if zone.latitude is None or zone.longitude is None:
        return None
    return _haversine_km(home[0], home[1], zone.latitude, zone.longitude)


def _load_rates() -> Any:
    """Read the bundled table (blocking: run in the executor)."""
    return json.loads(RATES_FILE.read_text(encoding="utf-8"))


class ErpCoordinator(DataUpdateCoordinator[ErpData]):
    """Loads the bundled ERP rate table and works out which zones to track."""

    def __init__(
        self, hass: HomeAssistant, config_entry: ConfigEntry | None = None
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name="ERP gantry rates",
            update_interval=UPDATE_INTERVAL,
        )
        # Today's date, replaceable in tests.
        self._today: Callable[[], date] = lambda: dt_util.now().astimezone(SGT).date()

    async def _async_update_data(self) -> ErpData:
        try:
            payload = await self.hass.async_add_executor_job(_load_rates)
        except (OSError, ValueError) as err:
            raise source_error(ERROR_PAYLOAD, SOURCE_ERP, detail=repr(err)) from err
        effective, zones = parse_rates(payload)
        age = self._today() - effective
        if age > MAX_RATES_AGE:
            raise source_error(
                ERROR_PAYLOAD,
                SOURCE_ERP,
                detail=(
                    f"the rates shipped with this version date from {effective} "
                    f"({age.days} days ago); update the integration for LTA's current "
                    "table"
                ),
            )
        home = (self.hass.config.latitude, self.hass.config.longitude)
        tracked = choose_zones(zones, erp_zone_terms(self.config_entry), home)
        return ErpData(effective, tracked, len(zones))
