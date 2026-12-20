"""Weather platform for Singapore area forecasts."""

from __future__ import annotations

import logging
import re
from dataclasses import replace
from datetime import datetime, time, timedelta, timezone

from homeassistant.components.weather import (
    Forecast,
    SingleCoordinatorWeatherEntity,
    WeatherEntityFeature,
)
from homeassistant.const import UnitOfSpeed, UnitOfTemperature
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback
from homeassistant.helpers.sun import is_up
from homeassistant.util import dt as dt_util

from . import SingaporeConfigEntry
from .entity import DEVICE_WEATHER, SingaporeEntity
from .weather_coordinator import SingaporeWeatherCoordinator, _wind_direction_to_degrees

_LOGGER = logging.getLogger(__name__)

PARALLEL_UPDATES = 0

SGT = timezone(timedelta(hours=8))

_CONDITION_MAP = {
    "fair": "sunny",
    "fair (day)": "sunny",
    "fair (night)": "clear-night",
    "partly cloudy": "partlycloudy",
    "partly cloudy (day)": "partlycloudy",
    "partly cloudy (night)": "partlycloudy",
    "cloudy": "cloudy",
    "hazy": "fog",
    "slightly hazy": "fog",
    "mist": "fog",
    "light rain": "rainy",
    "moderate rain": "rainy",
    "heavy rain": "pouring",
    "passing showers": "rainy",
    "showers": "rainy",
    "thundery showers": "lightning-rainy",
    "heavy thundery showers": "lightning-rainy",
    "heavy thundery showers with gusty winds": "lightning-rainy",
    "heavy showers": "pouring",
    "light showers": "rainy",
    "fog": "fog",
    "fair and warm": "sunny",
    "windy": "windy",
}

# NEA appends "(Day)" or "(Night)" to some texts; the map holds the bare text.
_DAY_NIGHT_SUFFIX = re.compile(r"\s*\((day|night)\)$")

# NEA texts already logged as unmapped, so each is logged once.
_UNMAPPED_LOGGED: set[str] = set()


async def async_setup_entry(
    hass: HomeAssistant,
    entry: SingaporeConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    """Set up weather entities for each forecast area."""
    coordinator = entry.runtime_data.weather

    if coordinator is None or coordinator.data is None:
        # Weather turned off in the options, or no forecast areas loaded.
        async_add_entities([])
        return

    entities = [
        SingaporeAreaWeatherEntity(coordinator, entry.entry_id, area)
        for area in sorted(coordinator.data.areas)
    ]
    async_add_entities(entities)


class SingaporeAreaWeatherEntity(
    SingaporeEntity[SingaporeWeatherCoordinator],
    SingleCoordinatorWeatherEntity[SingaporeWeatherCoordinator],
):
    """One weather entity per Singapore forecast area.

    SingleCoordinatorWeatherEntity notifies forecast subscribers (e.g. the
    frontend weather card) after every coordinator refresh, so no manual
    async_update_listeners call is needed.
    """

    _device = DEVICE_WEATHER
    _attr_attribution = "Data provided by NEA via data.gov.sg"
    _attr_supported_features = (
        WeatherEntityFeature.FORECAST_DAILY | WeatherEntityFeature.FORECAST_HOURLY
    )
    _attr_native_temperature_unit = UnitOfTemperature.CELSIUS
    _attr_native_wind_speed_unit = UnitOfSpeed.KILOMETERS_PER_HOUR

    def __init__(
        self, coordinator: SingaporeWeatherCoordinator, entry_id: str, area: str
    ) -> None:
        slug = area.lower().replace(" ", "_")
        super().__init__(coordinator, entry_id, f"weather_{slug}")
        self._area = area
        # Area names are dynamic Singapore place names, not translatable
        # strings, so this uses a raw name rather than a translation_key.
        self._attr_name = area

    @property
    def native_temperature(self) -> float | None:
        if self.coordinator.data is None:
            return None
        t = self.coordinator.data.readings.temperature
        if t is not None:
            return t
        fc = self._daily_entries()
        if fc:
            return fc[0].temp_high
        return None

    def _daily_entries(self) -> list:
        """The 4-day outlook, with today filled in from the 24-hour forecast.

        NEA's outlook starts tomorrow once it's evening, so a card looking up
        today's high/low finds nothing; the 24-hour forecast's general block
        (island-wide high, low, condition) stands in for today.
        """
        data = self.coordinator.data
        fc = list(data.four_day_forecast or [])
        general = data.general_forecast
        if general is None:
            return fc
        today = datetime.now(SGT).date()
        if any(e.date.astimezone(SGT).date() == today for e in fc):
            return fc
        return [replace(general, date=datetime.combine(today, time(), SGT)), *fc]

    @property
    def condition(self) -> str | None:
        area = (
            self.coordinator.data.areas.get(self._area)
            if self.coordinator.data
            else None
        )
        if area is None:
            return None
        return _map_condition(area.condition_text, self.hass)

    @property
    def extra_state_attributes(self) -> dict:
        area = (
            self.coordinator.data.areas.get(self._area)
            if self.coordinator.data
            else None
        )
        if area is None:
            return {}
        readings = self.coordinator.data.readings
        return {
            "forecast_area": self._area,
            "forecast_region": area.region,
            "source": "data.gov.sg / NEA",
            "raw_condition": area.condition_text,
            "valid_start": area.valid_start.isoformat(),
            "valid_end": area.valid_end.isoformat(),
            "temperature": readings.temperature,
            "humidity": readings.humidity,
            "wind_speed": readings.wind_speed,
            "wind_bearing": readings.wind_bearing,
            "precipitation": readings.precipitation,
        }

    @callback
    def _async_forecast_daily(self) -> list[Forecast] | None:
        """Return the 4-day outlook as daily forecasts in native units."""
        if self.coordinator.data is None:
            return None
        fc = self._daily_entries()
        if not fc:
            return None

        result: list[Forecast] = []
        for entry in fc:
            payload: dict = {
                "datetime": entry.date.isoformat(),
                "condition": _map_condition(entry.condition_text),
            }
            if entry.temp_high is not None:
                payload["native_temperature"] = entry.temp_high
            if entry.temp_low is not None:
                payload["native_templow"] = entry.temp_low
            if entry.wind_speed_high is not None and entry.wind_speed_low is not None:
                payload["native_wind_speed"] = round(
                    (entry.wind_speed_low + entry.wind_speed_high) / 2, 1
                )
            elif entry.wind_speed_high is not None:
                payload["native_wind_speed"] = entry.wind_speed_high
            bearing = _wind_direction_to_degrees(entry.wind_direction)
            if bearing is not None:
                payload["wind_bearing"] = bearing
            if entry.humidity_high is not None and entry.humidity_low is not None:
                payload["humidity"] = round(
                    (entry.humidity_low + entry.humidity_high) / 2, 1
                )
            elif entry.humidity_high is not None:
                payload["humidity"] = entry.humidity_high
            result.append(Forecast(**payload))
        return result

    @callback
    def _async_forecast_hourly(self) -> list[Forecast] | None:
        """Return the 24-hour forecast for this area's region.

        NEA forecasts the next 24 hours in a few periods (e.g. 6 pm-6 am,
        6 am-midday, midday-6 pm) per region, with no temperature, so each
        period becomes one entry at its start time carrying only a condition.
        Periods that have already ended are skipped.
        """
        data = self.coordinator.data
        if data is None or not data.regional_forecast:
            return None
        area = data.areas.get(self._area)
        if area is None or area.region is None:
            return None
        now = dt_util.utcnow()
        result: list[Forecast] = []
        for period in data.regional_forecast:
            text = period.regions.get(area.region)
            if text is None or period.end <= now:
                continue
            result.append(
                Forecast(
                    datetime=period.start.isoformat(),
                    condition=_map_condition(text, self.hass, period.start),
                )
            )
        return result or None


def _map_condition(
    text: str, hass: HomeAssistant | None = None, when: datetime | None = None
) -> str:
    """Map an NEA forecast text to a Home Assistant weather condition.

    A text that is not in the map falls back on its keywords, so new NEA
    wording for rain or thunder is not reported as cloudy. With ``hass`` given,
    clear weather is ``clear-night`` while the sun is down at ``when`` (now by
    default); the daily forecast passes none, as a day has both.
    """
    raw = text.strip().lower()
    key = _DAY_NIGHT_SUFFIX.sub("", raw)
    condition = _CONDITION_MAP.get(raw) or _CONDITION_MAP.get(key)
    if condition is None:
        condition = _condition_from_keywords(key)
        if condition is None:
            condition = "cloudy"
            if key not in _UNMAPPED_LOGGED:
                _UNMAPPED_LOGGED.add(key)
                _LOGGER.info("Unmapped NEA forecast text: %r", text)
    if condition == "sunny" and (
        raw.endswith("(night)") or (hass is not None and _sun_is_down(hass, when))
    ):
        condition = "clear-night"
    return condition


def _condition_from_keywords(text: str) -> str | None:
    if "thunder" in text:
        return "lightning-rainy"
    if "heavy" in text and ("rain" in text or "shower" in text):
        return "pouring"
    if any(word in text for word in ("rain", "shower", "drizzle")):
        return "rainy"
    if any(word in text for word in ("haz", "mist", "fog")):
        return "fog"
    if "wind" in text:
        return "windy"
    if "partly cloudy" in text:
        return "partlycloudy"
    if "fair" in text:
        return "sunny"
    return None


def _sun_is_down(hass: HomeAssistant, when: datetime | None) -> bool:
    try:
        return not is_up(hass, when)
    except Exception:  # noqa: BLE001 - no sun data: treat as day
        return False
