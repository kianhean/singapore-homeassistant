"""Data coordinator for MSS/NEA weather warnings and regional advisories.

NEA's ``/api/Warning/GetAllWarning`` went away in its December 2026 redesign;
its warnings now live on the Meteorological Service Singapore's site. Every
weather.gov.sg page draws its warning bar from ``WARNINGS_URL`` (a POST
without a body), which answers JSON::

    [{"warnings": [{"id": "...", "module": "H", "content": "Heavy rain ...",
                    "show": true}, ...],
      "advs": [{"id": "...", "module": "R", "content": "...", "show": true}]}]

and ``[]`` when there is nothing. ``module`` names the category (``MODULES``);
``show`` is false for an item the page hides. Only those fields are confirmed
(from the page's script); an issue/expiry time is read when present.

The latest regional earthquake comes from ``SEISMIC_URL``: its ``initMap()``
script embeds ``var seisms = [{"detection_datetime": "2026-12-07 01:33:00",
"magnitude": "5.1", "region": "Savu Sea", "depth": "10.0", "lat": ..., "long":
..., "azimuth": "205 km SSE of Ende", "distance": "2429 km ESE of Singapore",
"assessment": "No reports of tremors. Nil tsunami advisory."}]`` for
``"most_recent"``. It is read at most every ``SEISMIC_INTERVAL``, and a failure
there only keeps the previous earthquake.
"""

from __future__ import annotations

import html
import json
import logging
import re
import time
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import SOURCE_WARNINGS, scaled_interval
from .errors import ERROR_FETCH, ERROR_HTTP, ERROR_PAYLOAD, source_error

_LOGGER = logging.getLogger(__name__)

WARNINGS_URL = (
    "https://www.weather.gov.sg/wp-content/themes/wiptheme/page-functions/"
    "functions-ajax-warningbar.php"
)
SEISMIC_URL = "https://www.weather.gov.sg/warning-regional-seismic-information/"
UPDATE_INTERVAL = timedelta(minutes=5)
SEISMIC_INTERVAL = timedelta(minutes=30)

# Warning bar module -> (category, page). The first five are always listed.
MODULES: dict[str, tuple[str, str]] = {
    "H": ("Heavy Rain", "https://www.weather.gov.sg/warning-heavy-rain/"),
    "R": ("Earthquake", SEISMIC_URL),
    "V": ("Volcanic", "https://www.weather.gov.sg/warning-volcanic-eruption/"),
    "Z": ("Haze", "https://www.weather.gov.sg/warning-haze-satellite-image/"),
    "T": (
        "Tropical Cyclone",
        "https://www.weather.gov.sg/warning-tropical-cyclone-information/",
    ),
    "D": ("Heat Stress", "https://www.weather.gov.sg/heat-stress-information/"),
    "O": ("Other", "https://www.weather.gov.sg/other-warnings/"),
    "S": ("Notice", ""),
}
_ALWAYS_LISTED = ("H", "R", "V", "Z", "T")
_ISSUED_KEYS = ("issued_datetime", "issue_datetime", "start_datetime", "issued")
_EXPIRES_KEYS = ("expiry_datetime", "expire_datetime", "end_datetime", "expires")
_SEISMS_RE = re.compile(
    r'"most_recent"\s*==\s*str\s*\)\s*\{\s*var\s+seisms\s*=\s*(\[.*?\]);', re.S
)

_SGT = timezone(timedelta(hours=8))
_HTML_TAG_RE = re.compile(r"<[^>]+>")
_MAGNITUDE_RE = re.compile(
    r"\bmagnitude\s+(\d+(?:\.\d+)?)|\b(\d+(?:\.\d+)?)\s+magnitude\b", re.IGNORECASE
)
_INACTIVE_VALUES = {"", "nil", "none", "n/a", "na", "-"}


@dataclass(frozen=True, slots=True)
class WeatherAdvisory:
    """One warning category (``MODULES``) from the weather.gov.sg warning bar."""

    category: str
    text: str | None
    active: bool
    issued: datetime | None = None
    expires: datetime | None = None
    link: str | None = None

    def as_dict(self) -> dict:
        return {
            "category": self.category,
            "active": self.active,
            "text": self.text,
            "issued": self.issued.isoformat() if self.issued else None,
            "expires": self.expires.isoformat() if self.expires else None,
            "link": self.link,
        }


@dataclass(frozen=True, slots=True)
class Earthquake:
    """The latest regional earthquake MSS reported."""

    magnitude: float
    detected: datetime | None
    region: str | None
    location: str | None  # "205 km SSE of Ende, 2429 km ESE of Singapore"
    depth_km: float | None
    latitude: float | None
    longitude: float | None
    assessment: str | None


@dataclass
class WeatherWarningsData:
    """Parsed MSS/NEA weather warnings and regional advisories."""

    advisories: dict[str, WeatherAdvisory] = field(default_factory=dict)
    latest_earthquake: Earthquake | None = None

    @property
    def active_advisories(self) -> list[WeatherAdvisory]:
        return [a for a in self.advisories.values() if a.active]

    @property
    def heavy_rain(self) -> WeatherAdvisory | None:
        return self.advisories.get("Heavy Rain")

    @property
    def earthquake(self) -> WeatherAdvisory | None:
        return self.advisories.get("Earthquake")

    @property
    def earthquake_magnitude(self) -> float | None:
        """The latest earthquake's magnitude, else the one in an active advisory."""
        if self.latest_earthquake is not None:
            return self.latest_earthquake.magnitude
        eq = self.earthquake
        if eq is None or not eq.text:
            return None
        match = _MAGNITUDE_RE.search(eq.text)
        if not match:
            return None
        return float(match.group(1) or match.group(2))


def _parse_datetime(value: object) -> datetime | None:
    if not isinstance(value, str) or not value or value.startswith("0001-"):
        return None
    try:
        parsed = datetime.fromisoformat(value)
    except ValueError:
        return None
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=_SGT)


def _clean_text(raw: object) -> str | None:
    if not isinstance(raw, str):
        return None
    cleaned = html.unescape(_HTML_TAG_RE.sub(" ", raw))
    cleaned = re.sub(r"[ \t]+", " ", cleaned).strip()
    if cleaned.lower() in _INACTIVE_VALUES:
        return None
    return cleaned


def _first_datetime(item: dict, keys: tuple[str, ...]) -> datetime | None:
    for key in keys:
        if (parsed := _parse_datetime(item.get(key))) is not None:
            return parsed
    return None


def _parse_warnings(payload: object) -> WeatherWarningsData:
    """Parse the weather.gov.sg warning bar JSON (see the module docstring)."""
    if not isinstance(payload, list):
        raise source_error(ERROR_PAYLOAD, SOURCE_WARNINGS, detail="expected JSON list")

    found: dict[str, list[tuple[dict, str]]] = {}
    for group in payload:
        if not isinstance(group, dict):
            raise source_error(
                ERROR_PAYLOAD, SOURCE_WARNINGS, detail="expected warning groups"
            )
        for kind in ("warnings", "advs"):
            items = group.get(kind)
            for item in items if isinstance(items, list) else ():
                if not isinstance(item, dict) or item.get("show") is False:
                    continue
                module = str(item.get("module") or "").strip().upper()
                text = _clean_text(item.get("content"))
                if module and text:
                    found.setdefault(module, []).append((item, text))

    advisories: dict[str, WeatherAdvisory] = {}
    for module in (*_ALWAYS_LISTED, *(m for m in found if m not in _ALWAYS_LISTED)):
        category, link = MODULES.get(module, (module, ""))
        items = found.get(module, [])
        advisories[category] = WeatherAdvisory(
            category=category,
            text=" | ".join(text for _item, text in items) or None,
            active=bool(items),
            issued=next(
                (d for i, _ in items if (d := _first_datetime(i, _ISSUED_KEYS))), None
            ),
            expires=next(
                (d for i, _ in items if (d := _first_datetime(i, _EXPIRES_KEYS))), None
            ),
            link=link or None,
        )
    return WeatherWarningsData(advisories=advisories)


def _float(value: object) -> float | None:
    try:
        return float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return None


def _parse_seismic(html: str) -> Earthquake | None:
    """The most recent earthquake embedded in the seismic page, if any."""
    match = _SEISMS_RE.search(html)
    if match is None:
        raise source_error(
            ERROR_PAYLOAD, SOURCE_WARNINGS, detail="no earthquake list in page"
        )
    try:
        seisms = json.loads(match.group(1))
    except ValueError as err:
        raise source_error(
            ERROR_PAYLOAD, SOURCE_WARNINGS, detail="earthquake list is not JSON"
        ) from err
    for seism in seisms if isinstance(seisms, list) else ():
        if not isinstance(seism, dict):
            continue
        magnitude = _float(seism.get("magnitude"))
        if magnitude is None:
            continue
        places = [_clean_text(seism.get(k)) for k in ("azimuth", "distance")]
        return Earthquake(
            magnitude=magnitude,
            detected=_parse_datetime(seism.get("detection_datetime")),
            region=_clean_text(seism.get("region")),
            location=", ".join(p for p in places if p) or None,
            depth_km=_float(seism.get("depth")),
            latitude=_float(seism.get("lat")),
            longitude=_float(seism.get("long")),
            assessment=_clean_text(seism.get("assessment")),
        )
    return None


class WeatherWarningsCoordinator(DataUpdateCoordinator[WeatherWarningsData]):
    """Polls MSS/NEA weather warnings and regional advisories from weather.gov.sg."""

    def __init__(
        self, hass: HomeAssistant, config_entry: ConfigEntry | None = None
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name="Singapore NEA Weather Warnings",
            update_interval=scaled_interval(config_entry, UPDATE_INTERVAL),
            always_update=False,
        )
        self._earthquake: Earthquake | None = None
        self._seismic_at: float | None = None

    async def _async_update_data(self) -> WeatherWarningsData:
        session = async_get_clientsession(self.hass)
        try:
            async with session.post(
                WARNINGS_URL,
                timeout=aiohttp.ClientTimeout(total=30),
            ) as response:
                if response.status != 200:
                    raise source_error(
                        ERROR_HTTP, SOURCE_WARNINGS, status=response.status
                    )
                body = await response.text()
        except (aiohttp.ClientError, TimeoutError) as err:
            if self.data is not None:
                _LOGGER.warning(
                    "Error fetching weather warnings (%s); using last known values",
                    err,
                )
                return self.data
            raise source_error(ERROR_FETCH, SOURCE_WARNINGS, error=err) from err
        except UpdateFailed as err:
            if self.data is not None:
                _LOGGER.warning(
                    "Error fetching weather warnings (%s); using last known values",
                    err,
                )
                return self.data
            raise
        try:
            payload = json.loads(body)
        except ValueError as err:
            raise source_error(
                ERROR_PAYLOAD, SOURCE_WARNINGS, detail="not JSON"
            ) from err
        data = _parse_warnings(payload)
        data.latest_earthquake = await self._latest_earthquake()
        return data

    async def _latest_earthquake(self) -> Earthquake | None:
        """The seismic page's latest earthquake; soft, at most every 30 min."""
        now = time.monotonic()
        if (
            self._seismic_at is not None
            and now - self._seismic_at < SEISMIC_INTERVAL.total_seconds()
        ):
            return self._earthquake
        session = async_get_clientsession(self.hass)
        try:
            async with session.get(
                SEISMIC_URL, timeout=aiohttp.ClientTimeout(total=30)
            ) as response:
                if response.status != 200:
                    raise source_error(
                        ERROR_HTTP, SOURCE_WARNINGS, status=response.status
                    )
                html = await response.text()
            self._earthquake = await self.hass.async_add_executor_job(
                _parse_seismic, html
            )
            self._seismic_at = now
        except (aiohttp.ClientError, TimeoutError, UpdateFailed) as err:
            _LOGGER.warning("Error fetching the latest earthquake: %s", err)
        return self._earthquake
