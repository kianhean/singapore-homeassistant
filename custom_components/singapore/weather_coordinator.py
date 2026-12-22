"""Data coordinator for Singapore NEA area forecasts and realtime readings."""

from __future__ import annotations

import asyncio
import logging
import math
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta, timezone

import aiohttp
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .const import SOURCE_WEATHER, data_gov_headers, scaled_interval
from .datagov import MAX_RETRIES, HostLimiter, limiter_for, retry_seconds
from .dengue_coordinator import _haversine_km
from .errors import ERROR_FETCH, ERROR_HTTP, ERROR_PAYLOAD, source_error
from .psi_coordinator import DEFAULT_REGION_LOCATIONS

_LOGGER = logging.getLogger(__name__)

WEATHER_URL = "https://api-open.data.gov.sg/v2/real-time/api/two-hr-forecast"
FOUR_DAY_URL = "https://api-open.data.gov.sg/v2/real-time/api/four-day-outlook"
TWENTY_FOUR_HR_URL = (
    "https://api-open.data.gov.sg/v2/real-time/api/twenty-four-hr-forecast"
)
UPDATE_INTERVAL = timedelta(minutes=10)

_SGT = timezone(timedelta(hours=8))

# v2 has far more stations than the legacy v1 endpoints (90 vs 9 rainfall gauges
# on 2026-12-16), so the "nearest station" is much closer to home.
_READINGS_BASE = "https://api-open.data.gov.sg/v2/real-time/api"
_READINGS_ENDPOINTS = {
    "temperature": f"{_READINGS_BASE}/air-temperature",
    "humidity": f"{_READINGS_BASE}/relative-humidity",
    "wind_speed": f"{_READINGS_BASE}/wind-speed",
    "wind_bearing": f"{_READINGS_BASE}/wind-direction",
    "precipitation": f"{_READINGS_BASE}/rainfall",
}

# Radius for the "max rainfall nearby" sensor: one gauge often misses a localised
# shower, so this looks at every gauge around home.
RAIN_RADIUS_KM = 3.0

_READINGS_CONCURRENCY = 2  # cap parallel requests to avoid 429s


_WIND_DIRECTION_DEGREES: dict[str, float] = {
    "N": 0.0,
    "NNE": 22.5,
    "NE": 45.0,
    "ENE": 67.5,
    "E": 90.0,
    "ESE": 112.5,
    "SE": 135.0,
    "SSE": 157.5,
    "S": 180.0,
    "SSW": 202.5,
    "SW": 225.0,
    "WSW": 247.5,
    "W": 270.0,
    "WNW": 292.5,
    "NW": 315.0,
    "NNW": 337.5,
    "CALM": 0.0,
    "VARIABLE": 0.0,
}


def _wind_direction_to_degrees(text: str | None) -> float | None:
    if not text:
        return None
    return _WIND_DIRECTION_DEGREES.get(text.strip().upper())


@dataclass(frozen=True)
class StationReading:
    """Nearest-station reading metadata for one weather metric."""

    station_id: str
    name: str
    value: float
    distance_km: float
    average: float


@dataclass(frozen=True)
class RainNearby:
    """Heaviest rainfall reading among the gauges within ``radius_km`` of home."""

    station_id: str
    name: str
    value: float
    distance_km: float
    radius_km: float
    stations: int  # gauges that reported inside the radius


@dataclass
class WeatherReadings:
    """Realtime readings (collection 1459), nearest station to home when available."""

    temperature: float | None = None
    humidity: float | None = None
    wind_speed: float | None = None
    wind_bearing: float | None = None
    precipitation: float | None = None
    stations: dict[str, StationReading] = field(default_factory=dict)
    rain_nearby: RainNearby | None = None


@dataclass
class FourDayForecastEntry:
    """One daily forecast from the 4-day outlook API."""

    date: datetime  # midnight SGT, timezone-aware
    condition_text: str
    temp_high: float | None = None
    temp_low: float | None = None
    humidity_high: float | None = None
    humidity_low: float | None = None
    wind_speed_low: float | None = None
    wind_speed_high: float | None = None
    wind_direction: str | None = None


@dataclass
class RegionalForecastPeriod:
    """One period of the 24-hour forecast, with a condition per region."""

    start: datetime
    end: datetime
    regions: dict[str, str]  # lowercase region name -> NEA condition text


@dataclass
class WeatherAreaData:
    """Per-area weather forecast data."""

    area: str
    condition_text: str
    valid_start: datetime
    valid_end: datetime
    # 24-hour forecast region (north/south/east/west/central) nearest the area's
    # NEA label location; None when the payload has no area metadata.
    region: str | None = None


@dataclass
class WeatherData:
    """Parsed weather payload for all areas."""

    areas: dict[str, WeatherAreaData]
    updated_at: datetime | None
    readings: WeatherReadings
    four_day_forecast: list[FourDayForecastEntry] | None = field(default=None)
    regional_forecast: list[RegionalForecastPeriod] | None = field(default=None)
    # 24-hour forecast's island-wide high/low/condition (fills "today" in the evening)
    general_forecast: FourDayForecastEntry | None = field(default=None)


class SingaporeWeatherCoordinator(DataUpdateCoordinator[WeatherData]):
    """Fetches and caches Singapore 2-hour area weather forecasts."""

    def __init__(
        self, hass: HomeAssistant, config_entry: ConfigEntry | None = None
    ) -> None:
        super().__init__(
            hass,
            _LOGGER,
            config_entry=config_entry,
            name="Singapore NEA Weather",
            update_interval=scaled_interval(config_entry, UPDATE_INTERVAL),
            # Parsed data is a dataclass, so unchanged polls skip state writes.
            always_update=False,
        )
        self._readings_sem = asyncio.Semaphore(_READINGS_CONCURRENCY)

    async def _async_update_data(self) -> WeatherData:
        session = async_get_clientsession(self.hass)
        headers = data_gov_headers(self.config_entry)
        two_hr_resp: aiohttp.ClientResponse | None = None
        four_day_resp: aiohttp.ClientResponse | None = None
        day_resp: aiohttp.ClientResponse | None = None
        try:
            # One shared limiter paces these with every other coordinator's
            # api-open.data.gov.sg requests (see datagov.py).
            forecasts = limiter_for(self.hass, WEATHER_URL, headers)
            two_hr_resp, four_day_resp, day_resp = await asyncio.gather(
                *(
                    _fetch_with_retry(
                        session, url, 30, headers=headers, limiter=forecasts
                    )
                    for url in (WEATHER_URL, FOUR_DAY_URL, TWENTY_FOUR_HR_URL)
                )
            )
            if two_hr_resp.status != 200:
                raise source_error(
                    ERROR_HTTP, SOURCE_WEATHER, status=two_hr_resp.status
                )
            parsed = _parse_weather(await two_hr_resp.json())
            if not parsed.areas:
                raise source_error(
                    ERROR_PAYLOAD, SOURCE_WEATHER, detail="No area forecasts found"
                )
            if four_day_resp.status == 200:
                parsed.four_day_forecast = _parse_four_day(await four_day_resp.json())
            else:
                _LOGGER.warning(
                    "four-day-outlook returned HTTP %s; skipping daily forecast",
                    four_day_resp.status,
                )
            if day_resp.status == 200:
                day_payload = await day_resp.json()
                parsed.regional_forecast = _parse_twenty_four_hour(day_payload)
                parsed.general_forecast = _parse_general(day_payload)
            else:
                _LOGGER.warning(
                    "twenty-four-hr-forecast returned HTTP %s; skipping hourly forecast",
                    day_resp.status,
                )
            parsed.readings = await _fetch_aggregated_readings(
                session,
                self._readings_sem,
                headers,
                limiter_for(
                    self.hass, next(iter(_READINGS_ENDPOINTS.values())), headers
                ),
                home=_home_coords(self.hass),
            )
            return parsed
        except (aiohttp.ClientError, TimeoutError) as err:
            if self.data is not None:
                _LOGGER.warning(
                    "Error fetching weather data (%s); using last known values", err
                )
                return self.data
            raise source_error(ERROR_FETCH, SOURCE_WEATHER, error=err) from err
        except UpdateFailed as err:
            if self.data is not None:
                _LOGGER.warning(
                    "Error fetching weather data (%s); using last known values", err
                )
                return self.data
            raise
        finally:
            if two_hr_resp is not None:
                two_hr_resp.release()
            if four_day_resp is not None:
                four_day_resp.release()
            if day_resp is not None:
                day_resp.release()


async def _fetch_with_retry(
    session: aiohttp.ClientSession,
    url: str,
    timeout: int = 20,
    headers: dict[str, str] | None = None,
    limiter: HostLimiter | None = None,
) -> aiohttp.ClientResponse:
    """GET url through ``limiter``, retrying HTTP 429 up to MAX_RETRIES times.

    A 429 pauses the limiter's whole host for the time the response asks for
    (see datagov.retry_seconds), so other coordinators wait too.
    Callers must consume or release the returned response.
    """
    if limiter is None:
        limiter = HostLimiter(burst=None, interval=0.0)
    client_timeout = aiohttp.ClientTimeout(total=timeout)
    for attempt in range(MAX_RETRIES + 1):
        await limiter.async_wait_turn()
        response = await session.get(url, headers=headers, timeout=client_timeout)
        if response.status != 429 or attempt == MAX_RETRIES:
            return response  # may still be 429 once the retries are used up
        wait = await retry_seconds(response)
        response.release()
        limiter.pause(wait)
        _LOGGER.debug(
            "429 on %s; pausing %.1fs before retry %d/%d",
            url,
            wait,
            attempt + 1,
            MAX_RETRIES,
        )
    raise AssertionError("unreachable")  # pragma: no cover


def _home_coords(hass: HomeAssistant) -> tuple[float, float] | None:
    """Return (lat, lon) from hass.config when both are real numbers."""
    config = getattr(hass, "config", None)
    lat = getattr(config, "latitude", None)
    lon = getattr(config, "longitude", None)
    if (
        isinstance(lat, (int, float))
        and isinstance(lon, (int, float))
        and not isinstance(lat, bool)
        and not isinstance(lon, bool)
    ):
        return (float(lat), float(lon))
    return None


async def _fetch_aggregated_readings(
    session: aiohttp.ClientSession,
    sem: asyncio.Semaphore,
    headers: dict[str, str] | None = None,
    limiter: HostLimiter | None = None,
    home: tuple[float, float] | None = None,
) -> WeatherReadings:
    keys = list(_READINGS_ENDPOINTS.keys())
    if home is None:
        results = await asyncio.gather(
            *(
                _fetch_reading_average(
                    session, sem, _READINGS_ENDPOINTS[k], k, headers, limiter
                )
                for k in keys
            ),
            return_exceptions=True,
        )
        values: dict[str, float | None] = {}
        for key, result in zip(keys, results):
            if isinstance(result, BaseException):
                _LOGGER.debug("Reading %s raised %s; treating as None", key, result)
                values[key] = None
            else:
                values[key] = result
        return WeatherReadings(**values)

    results = await asyncio.gather(
        *(
            _fetch_reading(
                session, sem, _READINGS_ENDPOINTS[k], k, headers, limiter, home
            )
            for k in keys
        ),
        return_exceptions=True,
    )
    values = {}
    stations: dict[str, StationReading] = {}
    rain_nearby: RainNearby | None = None
    for key, result in zip(keys, results):
        if isinstance(result, BaseException):
            _LOGGER.debug("Reading %s raised %s; treating as None", key, result)
            values[key] = None
        else:
            val, station, nearby = result
            values[key] = val
            if station is not None:
                stations[key] = station
            if nearby is not None:
                rain_nearby = nearby
    return WeatherReadings(**values, stations=stations, rain_nearby=rain_nearby)


async def _fetch_reading(
    session: aiohttp.ClientSession,
    sem: asyncio.Semaphore,
    url: str,
    metric_key: str,
    headers: dict[str, str] | None = None,
    limiter: HostLimiter | None = None,
    home: tuple[float, float] | None = None,
) -> tuple[float | None, StationReading | None, RainNearby | None]:
    """Return (value, nearest_station, rain_nearby) for a metric endpoint.

    When ``home`` and station locations are present, picks the reading from
    the station closest to ``home`` and records it (along with the island-wide
    average) in ``StationReading``. Falls back to the station average when
    station metadata or home coordinates are unavailable. ``rain_nearby`` is
    only worked out for rainfall.
    """
    async with sem:
        response = None
        try:
            response = await _fetch_with_retry(
                session, url, headers=headers, limiter=limiter
            )
            if response.status != 200:
                _LOGGER.debug("Skipping %s due to HTTP %s", metric_key, response.status)
                response.release()
                return None, None, None
            payload = await response.json()
        except Exception as err:  # noqa: BLE001
            _LOGGER.debug("Skipping %s due to fetch error: %s", metric_key, err)
            if response is not None:
                response.release()
            return None, None, None

    value, station = _parse_reading_payload(payload, home)
    nearby = None
    if metric_key == "precipitation" and home is not None:
        nearby = _parse_rain_nearby(payload, home)
    return value, station, nearby


async def _fetch_reading_average(
    session: aiohttp.ClientSession,
    sem: asyncio.Semaphore,
    url: str,
    metric_key: str,
    headers: dict[str, str] | None = None,
    limiter: HostLimiter | None = None,
) -> float | None:
    """Return station-average reading for a metric endpoint."""
    value, _, _ = await _fetch_reading(
        session, sem, url, metric_key, headers, limiter, home=None
    )
    return value


def _extract_station_locations(payload: dict) -> dict[str, tuple[str, float, float]]:
    """Extract station_id -> (name, latitude, longitude) from metadata."""
    raw_stations = (
        payload.get("metadata", {}).get("stations")
        or payload.get("data", {}).get("stations")
        or []
    )
    stations: dict[str, tuple[str, float, float]] = {}
    if not isinstance(raw_stations, list):
        return stations
    for row in raw_stations:
        if not isinstance(row, dict):
            continue
        station_id = str(row.get("id") or row.get("device_id") or "").strip()
        name = str(row.get("name") or station_id).strip()
        loc = row.get("location") or {}
        if not isinstance(loc, dict):
            continue
        lat = _to_float(loc.get("latitude"))
        lon = _to_float(loc.get("longitude"))
        if station_id and lat is not None and lon is not None:
            stations[station_id] = (name, lat, lon)
    return stations


def _parse_reading_payload(
    payload: dict, home: tuple[float, float] | None = None
) -> tuple[float | None, StationReading | None]:
    """Parse a collection 1459 reading payload into (value, nearest_station)."""
    rows = _extract_readings_rows(payload)
    numeric_values: list[float] = []
    station_values: list[tuple[str, float]] = []
    for row in rows:
        if not isinstance(row, dict):
            continue
        val = _to_float(row.get("value"))
        if val is None:
            continue
        numeric_values.append(val)
        sid = str(row.get("station_id") or row.get("stationId") or "").strip()
        if sid:
            station_values.append((sid, val))

    if not numeric_values:
        return None, None
    average = round(sum(numeric_values) / len(numeric_values), 2)

    if home is not None and station_values:
        locations = _extract_station_locations(payload)
        best: StationReading | None = None
        for sid, val in station_values:
            info = locations.get(sid)
            if info is None:
                continue
            name, lat, lon = info
            dist = _haversine_km(home[0], home[1], lat, lon)
            if best is None or dist < best.distance_km:
                best = StationReading(
                    station_id=sid,
                    name=name,
                    value=round(val, 2),
                    distance_km=dist,
                    average=average,
                )
        if best is not None:
            return best.value, best

    return average, None


def _parse_rain_nearby(
    payload: dict, home: tuple[float, float], radius_km: float = RAIN_RADIUS_KM
) -> RainNearby | None:
    """Heaviest reading among the gauges within ``radius_km`` of ``home``.

    Ties keep the nearer gauge. None when no gauge inside the radius reported.
    """
    locations = _extract_station_locations(payload)
    best: RainNearby | None = None
    count = 0
    for row in _extract_readings_rows(payload):
        if not isinstance(row, dict):
            continue
        val = _to_float(row.get("value"))
        sid = str(row.get("station_id") or row.get("stationId") or "").strip()
        info = locations.get(sid)
        if val is None or info is None:
            continue
        name, lat, lon = info
        dist = _haversine_km(home[0], home[1], lat, lon)
        if dist > radius_km:
            continue
        count += 1
        if (
            best is None
            or val > best.value
            or (val == best.value and dist < best.distance_km)
        ):
            best = RainNearby(sid, name, round(val, 2), dist, radius_km, 0)
    if best is None:
        return None
    return RainNearby(
        best.station_id, best.name, best.value, best.distance_km, radius_km, count
    )


def _extract_readings_rows(payload: dict) -> list[dict]:
    items = payload.get("items") or payload.get("data", {}).get("items") or []
    if items and isinstance(items[0], dict):
        rows = items[0].get("readings")
        if isinstance(rows, list):
            return rows

    rows = payload.get("data", {}).get("readings")
    if isinstance(rows, list):
        # v2: [{"timestamp": ..., "data": [{"stationId", "value"}, ...]}]
        timed = [
            r for r in rows if isinstance(r, dict) and isinstance(r.get("data"), list)
        ]
        if timed:
            return max(timed, key=lambda r: str(r.get("timestamp") or ""))["data"]
        return rows

    return []


def _to_float(value) -> float | None:
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def _to_int(value) -> int | None:
    try:
        return int(value)
    except (TypeError, ValueError):
        return None


def _parse_date_sgt(value: str | None) -> datetime | None:
    """Parse a bare YYYY-MM-DD string to timezone-aware midnight SGT."""
    if not value:
        return None
    try:
        d = date.fromisoformat(value)
        return datetime(d.year, d.month, d.day, tzinfo=_SGT)
    except (ValueError, TypeError):
        return None


def _parse_iso_datetime(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=UTC)
    return dt


def _daily_entry(rec: dict, dt: datetime) -> FourDayForecastEntry | None:
    """Build a daily entry from a forecast record (4-day row or 24-hour general)."""
    forecast = rec.get("forecast")
    if isinstance(forecast, dict):
        condition_text = str(
            forecast.get("text") or forecast.get("summary") or ""
        ).strip()
    else:
        condition_text = str(forecast or "").strip()
    if not condition_text:
        return None

    temp = rec.get("temperature") or {}
    rh = rec.get("relative_humidity") or rec.get("relativeHumidity") or {}
    wind = rec.get("wind") or {}
    wind_speed = wind.get("speed") or {}
    wind_dir = (wind.get("direction") or "").strip() or None
    return FourDayForecastEntry(
        date=dt,
        condition_text=condition_text,
        temp_high=_to_float(temp.get("high")),
        temp_low=_to_float(temp.get("low")),
        humidity_high=_to_float(rh.get("high")),
        humidity_low=_to_float(rh.get("low")),
        wind_speed_low=_to_float(wind_speed.get("low")),
        wind_speed_high=_to_float(wind_speed.get("high")),
        wind_direction=wind_dir,
    )


def _parse_general(payload: dict) -> FourDayForecastEntry | None:
    """Parse the 24-hour forecast's ``general`` block as one daily entry.

    Dated by the start of its valid period (SGT midnight); the weather entity
    uses it as "today" when the 4-day outlook has already moved on to tomorrow.
    """
    records = payload.get("data", {}).get("records") or payload.get("items") or []
    if not records or not isinstance(records[0], dict):
        return None
    general = records[0].get("general")
    if not isinstance(general, dict):
        return None
    period = general.get("validPeriod") or general.get("valid_period") or {}
    start = _parse_iso_datetime(period.get("start"))
    if start is None:
        return None
    day = start.astimezone(_SGT).replace(hour=0, minute=0, second=0, microsecond=0)
    return _daily_entry(general, day)


def _parse_four_day(payload: dict) -> list[FourDayForecastEntry]:
    """Parse four-day-outlook API payload.

    Supports:
    - Shape A: {"items": [{"forecasts": [...]}]}
    - Shape B: {"data": {"records": [...]}}
    """
    entries: list[FourDayForecastEntry] = []

    def _append_entry(rec: dict, default_date: str | None = None) -> None:
        dt = _parse_date_sgt(rec.get("date"))
        if dt is None:
            ts_dt = _parse_iso_datetime(rec.get("timestamp"))
            if ts_dt is not None:
                dt = ts_dt.astimezone(_SGT).replace(
                    hour=0, minute=0, second=0, microsecond=0
                )
        if dt is None:
            dt = _parse_date_sgt(default_date)
        if dt is None:
            return

        entry = _daily_entry(rec, dt)
        if entry is not None:
            entries.append(entry)

    # Shape A: {"items":[{"forecasts":[{daily}, ...]}]}
    items = payload.get("items") or []
    if items and isinstance(items[0], dict):
        for rec in items[0].get("forecasts") or []:
            if isinstance(rec, dict):
                _append_entry(rec)
        return entries

    # Shape B can be either:
    # - {"data":{"records":[{daily}, ...]}}
    # - {"data":{"records":[{"date":"...", "forecasts":[{daily}, ...]}]}}
    for rec in payload.get("data", {}).get("records") or []:
        if not isinstance(rec, dict):
            continue
        nested = rec.get("forecasts")
        if isinstance(nested, list):
            for day_row in nested:
                if isinstance(day_row, dict):
                    _append_entry(day_row, default_date=rec.get("date"))
        else:
            _append_entry(rec)

    return entries


def _nearest_region(latitude: float, longitude: float) -> str:
    """Return the 24-hour forecast region whose centre is nearest a point."""
    scale = math.cos(math.radians(latitude))
    return min(
        DEFAULT_REGION_LOCATIONS,
        key=lambda r: (
            (DEFAULT_REGION_LOCATIONS[r][0] - latitude) ** 2
            + ((DEFAULT_REGION_LOCATIONS[r][1] - longitude) * scale) ** 2
        ),
    )


def _area_regions(payload: dict) -> dict[str, str]:
    """Map each 2-hour forecast area to its 24-hour forecast region."""
    metadata = (
        payload.get("area_metadata")
        or payload.get("data", {}).get("area_metadata")
        or []
    )
    regions: dict[str, str] = {}
    for row in metadata:
        if not isinstance(row, dict):
            continue
        name = str(row.get("name") or "").strip()
        loc = row.get("label_location") or row.get("labelLocation") or {}
        lat, lon = _to_float(loc.get("latitude")), _to_float(loc.get("longitude"))
        if name and lat is not None and lon is not None:
            regions[name] = _nearest_region(lat, lon)
    return regions


def _parse_twenty_four_hour(payload: dict) -> list[RegionalForecastPeriod]:
    """Parse the twenty-four-hr-forecast payload into regional periods.

    Supports:
    - v2: data.records[0].periods[{timePeriod{start,end}, regions{r: {text}}}]
    - v1: items[0].periods[{time{start,end}, regions{r: "text"}}]
    """
    records = payload.get("data", {}).get("records") or payload.get("items") or []
    if not records or not isinstance(records[0], dict):
        return []
    periods: list[RegionalForecastPeriod] = []
    for row in records[0].get("periods") or []:
        if not isinstance(row, dict):
            continue
        time = row.get("timePeriod") or row.get("time_period") or row.get("time") or {}
        start = _parse_iso_datetime(time.get("start"))
        end = _parse_iso_datetime(time.get("end"))
        if start is None or end is None:
            continue
        regions: dict[str, str] = {}
        for region, value in (row.get("regions") or {}).items():
            text = value.get("text") if isinstance(value, dict) else value
            text = str(text or "").strip()
            if text:
                regions[str(region).strip().lower()] = text
        if regions:
            periods.append(
                RegionalForecastPeriod(start=start, end=end, regions=regions)
            )
    return periods


def _parse_weather(payload: dict) -> WeatherData:
    """Parse weather API payload.

    Supports both common shapes:
    - Legacy v1: items[0].forecasts[{area, forecast}] + valid_period
    - Newer shape: data.records[0].periods[0].regions map
    """
    updated_at = _parse_iso_datetime(payload.get("api_info", {}).get("status"))

    areas: dict[str, WeatherAreaData] = {}
    area_regions = _area_regions(payload)

    # Shape A: items[] list with forecasts[] objects containing area/forecast.
    items = payload.get("items") or payload.get("data", {}).get("items") or []
    if items:
        item0 = items[0]
        valid_period = item0.get("valid_period") or item0.get("validPeriod") or {}
        start = _parse_iso_datetime(valid_period.get("start"))
        end = _parse_iso_datetime(valid_period.get("end"))

        if start is None:
            start = _parse_iso_datetime(item0.get("timestamp"))
        if start is None:
            start = datetime.now(UTC)
        if end is None:
            end = start + timedelta(hours=2)

        for row in item0.get("forecasts", []):
            area = (row.get("area") or "").strip()
            cond = (row.get("forecast") or "").strip()
            if area and cond:
                areas[area] = WeatherAreaData(
                    area=area,
                    condition_text=cond,
                    valid_start=start,
                    valid_end=end,
                    region=area_regions.get(area),
                )

        if areas:
            return WeatherData(
                areas=areas,
                updated_at=updated_at,
                readings=WeatherReadings(),
            )

    # Shape B: data.records[0].periods[0].regions mapping.
    records = payload.get("data", {}).get("records", [])
    if records:
        record0 = records[0]
        periods = record0.get("periods", [])
        if periods:
            period0 = periods[0]
            time_period = period0.get("timePeriod") or period0.get("time_period") or {}
            start = _parse_iso_datetime(time_period.get("start")) or datetime.now(UTC)
            end = _parse_iso_datetime(time_period.get("end")) or (
                start + timedelta(hours=2)
            )
            regions = period0.get("regions", {})
            for area, cond in regions.items():
                area_name = str(area).strip().title()
                condition = str(cond).strip()
                if area_name and condition:
                    areas[area_name] = WeatherAreaData(
                        area=area_name,
                        condition_text=condition,
                        valid_start=start,
                        valid_end=end,
                    )

    return WeatherData(areas=areas, updated_at=updated_at, readings=WeatherReadings())
