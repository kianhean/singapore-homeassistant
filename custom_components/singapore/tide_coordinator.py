"""Data coordinator for MSS/NEA tide timings (weather.gov.sg).

NEA's tide-timings page went away in its December 2026 redesign; it now links to
the Meteorological Service Singapore's "Astronomical Data and Tides" page
(``TIDES_PAGE_URL``). That page loads any month's table by POSTing
``smt_year=2026&smt_month=December`` to ``TIDES_URL``, which answers an HTML
``<thead>...</thead><tbody>...</tbody>`` fragment. The first row of each day has
nine cells (day, sunrise, sunset, moonrise, moonset, moon fraction, then the
day's first tide: time ``5.00 am``, height ``2.7 m``, ``H``/``L``); the day's
other tides follow as three-cell rows. Heights are metres above Chart Datum
(MPA data). The coordinator reads this month and next (soft) once a day.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import aiohttp
from bs4 import BeautifulSoup
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import SOURCE_TIDES
from .errors import ERROR_FETCH, ERROR_HTTP, ERROR_PAYLOAD, source_error

_LOGGER = logging.getLogger(__name__)

TIDES_PAGE_URL = "https://www.weather.gov.sg/weather-astronomical-and-tidal-information-monthly-data/"
TIDES_URL = (
    "https://www.weather.gov.sg/wp-content/themes/wiptheme/page-functions/"
    "functions-sun-moon-tide-ajax.php"
)
UPDATE_INTERVAL = timedelta(hours=24)

_SGT = timezone(timedelta(hours=8))
_MONTH_NAMES = (
    "January",
    "February",
    "March",
    "April",
    "May",
    "June",
    "July",
    "August",
    "September",
    "October",
    "November",
    "December",
)
_TIME_RE = re.compile(r"^(\d{1,2})[.:](\d{2})\s*([ap])\.?m\.?$", re.IGNORECASE)
_HEIGHT_RE = re.compile(r"^(-?\d+(?:\.\d+)?)\s*m?$", re.IGNORECASE)

TIDE_STATE_HIGH = "high"
TIDE_STATE_LOW = "low"
TIDE_STATE_OPTIONS = [TIDE_STATE_HIGH, TIDE_STATE_LOW]


@dataclass(frozen=True, slots=True)
class TideEntry:
    """A single high or low tide event."""

    time: datetime
    height: float
    state: str  # "high" or "low"

    def as_dict(self) -> dict:
        return {
            "time": self.time.isoformat(),
            "height_m": self.height,
            "tide": self.state,
        }


@dataclass
class TideData:
    """Chronological tide predictions from NEA."""

    tides: list[TideEntry] = field(default_factory=list)

    def next_tide(self, now: datetime) -> TideEntry | None:
        """The first tide at or after ``now`` (or the last one if all are past)."""
        for tide in self.tides:
            if tide.time >= now:
                return tide
        return self.tides[-1] if self.tides else None

    def next_of_state(self, now: datetime, state: str) -> TideEntry | None:
        """The next high or low tide at or after ``now``."""
        for tide in self.tides:
            if tide.state == state and tide.time >= now:
                return tide
        return None


def _parse_time(value: str) -> tuple[int, int] | None:
    """``5.00 am`` / ``12.10 pm`` -> (hour, minute) on the 24-hour clock."""
    match = _TIME_RE.match(value.strip())
    if match is None:
        return None
    hour, minute = int(match.group(1)), int(match.group(2))
    if not 1 <= hour <= 12 or minute > 59:
        return None
    hour %= 12
    if match.group(3).lower() == "p":
        hour += 12
    return hour, minute


def _parse_month(html: str, year: int, month: int) -> list[TideEntry]:
    """Tides from one month's sun/moon/tide table fragment."""
    soup = BeautifulSoup(html, "html.parser")
    tides: list[TideEntry] = []
    day: int | None = None
    for row in soup.find_all("tr"):
        cells = [c.get_text(" ", strip=True) for c in row.find_all("td")]
        if len(cells) == 9:
            try:
                day = int(cells[0])
            except ValueError:
                day = None
                continue
            cells = cells[6:]
        elif len(cells) != 3 or day is None:
            continue
        time_str, height_str, hl_str = cells
        clock = _parse_time(time_str)
        height = _HEIGHT_RE.match(height_str.strip())
        state = {"H": TIDE_STATE_HIGH, "L": TIDE_STATE_LOW}.get(hl_str.strip().upper())
        if clock is None or height is None or state is None:
            continue
        try:
            when = datetime(year, month, day, *clock, tzinfo=_SGT)
        except ValueError:
            continue
        tides.append(TideEntry(when, round(float(height.group(1)), 2), state))
    return tides


def _parse_tides(months: list[tuple[int, int, str]]) -> TideData:
    """Parse (year, month, fragment) tables into one chronological list."""
    tides = [t for year, month, html in months for t in _parse_month(html, year, month)]
    if not tides:
        raise source_error(
            ERROR_PAYLOAD, SOURCE_TIDES, detail="no tide rows found in page"
        )
    tides.sort(key=lambda t: t.time)
    return TideData(tides=tides)


def _months(now: datetime) -> list[tuple[int, int]]:
    """This month and next, as (year, month)."""
    if now.month == 12:
        return [(now.year, 12), (now.year + 1, 1)]
    return [(now.year, now.month), (now.year, now.month + 1)]


class TideCoordinator(DataUpdateCoordinator[TideData]):
    """Fetches MSS/NEA tide timings from weather.gov.sg."""

    def __init__(
        self, hass: HomeAssistant, config_entry: ConfigEntry | None = None
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name="Singapore NEA Tide Timings",
            update_interval=UPDATE_INTERVAL,
            always_update=False,
        )

    async def _fetch_month(self, year: int, month: int) -> str:
        session = async_get_clientsession(self.hass)
        async with session.post(
            TIDES_URL,
            data={"smt_year": str(year), "smt_month": _MONTH_NAMES[month - 1]},
            timeout=aiohttp.ClientTimeout(total=30),
        ) as response:
            if response.status != 200:
                raise source_error(ERROR_HTTP, SOURCE_TIDES, status=response.status)
            return await response.text()

    async def _async_update_data(self) -> TideData:
        (year, month), (next_year, next_month) = _months(datetime.now(_SGT))
        try:
            html = await self._fetch_month(year, month)
        except (aiohttp.ClientError, TimeoutError) as err:
            if self.data is not None:
                _LOGGER.warning(
                    "Error fetching tide timings (%s); using last known values", err
                )
                return self.data
            raise source_error(ERROR_FETCH, SOURCE_TIDES, error=err) from err
        except UpdateFailed as err:
            if self.data is not None:
                _LOGGER.warning(
                    "Error fetching tide timings (%s); using last known values", err
                )
                return self.data
            raise
        months = [(year, month, html)]
        # Next month only extends the list past month end: a failure is logged.
        try:
            months.append(
                (next_year, next_month, await self._fetch_month(next_year, next_month))
            )
        except (aiohttp.ClientError, TimeoutError, UpdateFailed) as err:
            _LOGGER.debug("Next month's tide timings unavailable: %s", err)

        return await self.hass.async_add_executor_job(_parse_tides, months)
