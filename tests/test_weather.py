"""Tests for Singapore weather entity behavior."""

import logging
from datetime import UTC, datetime, timedelta
from unittest.mock import MagicMock

import pytest

from custom_components.singapore.weather import (
    SingaporeAreaWeatherEntity,
    _map_condition,
)
from custom_components.singapore.weather_coordinator import (
    FourDayForecastEntry,
    RegionalForecastPeriod,
    WeatherAreaData,
    WeatherData,
    WeatherReadings,
)


def _coordinator(data):
    coordinator = MagicMock()
    coordinator.data = data
    return coordinator


def test_weather_condition_mapping_and_attrs():
    data = WeatherData(
        areas={
            "Bedok": WeatherAreaData(
                area="Bedok",
                condition_text="Thundery Showers",
                valid_start=datetime.fromisoformat("2026-04-05T08:00:00+08:00"),
                valid_end=datetime.fromisoformat("2026-04-05T10:00:00+08:00"),
            )
        },
        updated_at=None,
        readings=WeatherReadings(
            temperature=31.2,
            humidity=74.0,
            wind_speed=12.4,
            wind_bearing=180.0,
            precipitation=0.6,
        ),
    )
    ent = SingaporeAreaWeatherEntity(_coordinator(data), "entry1", "Bedok")

    assert ent.unique_id == "entry1_weather_bedok"
    assert ent.condition == "lightning-rainy"
    assert ent.device_info["identifiers"] == {("singapore", "entry1_weather")}

    attrs = ent.extra_state_attributes
    assert attrs["forecast_area"] == "Bedok"
    assert attrs["source"] == "data.gov.sg / NEA"
    assert attrs["temperature"] == 31.2
    assert attrs["humidity"] == 74.0


# ---------------------------------------------------------------------------
# native_temperature tests
# ---------------------------------------------------------------------------


def test_weather_entity_native_temperature_from_readings():
    from datetime import timedelta, timezone

    sgt = timezone(timedelta(hours=8))
    data = WeatherData(
        areas={
            "Bedok": WeatherAreaData(
                area="Bedok",
                condition_text="Cloudy",
                valid_start=datetime.fromisoformat("2026-04-05T08:00:00+08:00"),
                valid_end=datetime.fromisoformat("2026-04-05T10:00:00+08:00"),
            )
        },
        updated_at=None,
        readings=WeatherReadings(temperature=29.5),
        four_day_forecast=[
            FourDayForecastEntry(
                date=datetime(2026, 4, 5, 0, 0, 0, tzinfo=sgt),
                condition_text="Partly Cloudy",
                temp_high=33.0,
                temp_low=24.0,
            )
        ],
    )
    ent = SingaporeAreaWeatherEntity(_coordinator(data), "entry1", "Bedok")
    assert ent.native_temperature == 29.5  # readings takes priority


def test_weather_entity_native_temperature_fallback_to_forecast():
    from datetime import timedelta, timezone

    sgt = timezone(timedelta(hours=8))
    data = WeatherData(
        areas={
            "Bedok": WeatherAreaData(
                area="Bedok",
                condition_text="Cloudy",
                valid_start=datetime.fromisoformat("2026-04-05T08:00:00+08:00"),
                valid_end=datetime.fromisoformat("2026-04-05T10:00:00+08:00"),
            )
        },
        updated_at=None,
        readings=WeatherReadings(temperature=None),
        four_day_forecast=[
            FourDayForecastEntry(
                date=datetime(2026, 4, 5, 0, 0, 0, tzinfo=sgt),
                condition_text="Partly Cloudy",
                temp_high=33.0,
                temp_low=24.0,
            )
        ],
    )
    ent = SingaporeAreaWeatherEntity(_coordinator(data), "entry1", "Bedok")
    assert ent.native_temperature == 33.0


# ---------------------------------------------------------------------------
# async_forecast_daily tests
# ---------------------------------------------------------------------------


async def test_weather_daily_forecast():
    from datetime import timedelta, timezone

    sgt = timezone(timedelta(hours=8))
    data = WeatherData(
        areas={
            "Bedok": WeatherAreaData(
                area="Bedok",
                condition_text="Cloudy",
                valid_start=datetime.fromisoformat("2026-04-05T08:00:00+08:00"),
                valid_end=datetime.fromisoformat("2026-04-05T10:00:00+08:00"),
            )
        },
        updated_at=None,
        readings=WeatherReadings(),
        four_day_forecast=[
            FourDayForecastEntry(
                date=datetime(2026, 4, 5, 0, 0, 0, tzinfo=sgt),
                condition_text="Partly Cloudy",
                temp_high=33.0,
                temp_low=24.0,
                humidity_high=90.0,
                humidity_low=60.0,
                wind_speed_low=10.0,
                wind_speed_high=20.0,
                wind_direction="S",
            ),
            FourDayForecastEntry(
                date=datetime(2026, 4, 6, 0, 0, 0, tzinfo=sgt),
                condition_text="Thundery Showers",
                temp_high=31.0,
                temp_low=25.0,
                humidity_high=95.0,
                humidity_low=70.0,
                wind_speed_low=15.0,
                wind_speed_high=25.0,
                wind_direction="NE",
            ),
        ],
    )
    ent = SingaporeAreaWeatherEntity(_coordinator(data), "entry1", "Bedok")
    daily = await ent.async_forecast_daily()

    assert len(daily) == 2
    d0 = daily[0]
    assert d0["condition"] == "partlycloudy"
    assert d0["native_temperature"] == 33.0
    assert d0["native_templow"] == 24.0
    assert d0["humidity"] == 75.0  # midpoint of 60..90
    assert d0["native_wind_speed"] == 15.0  # midpoint of 10..20
    assert d0["wind_bearing"] == 180.0  # S
    assert d0["datetime"] == "2026-04-05T00:00:00+08:00"

    d1 = daily[1]
    assert d1["condition"] == "lightning-rainy"
    assert d1["wind_bearing"] == 45.0  # NE


async def test_weather_daily_forecast_none_when_no_data():
    data = WeatherData(
        areas={
            "Bedok": WeatherAreaData(
                area="Bedok",
                condition_text="Cloudy",
                valid_start=datetime.fromisoformat("2026-04-05T08:00:00+08:00"),
                valid_end=datetime.fromisoformat("2026-04-05T10:00:00+08:00"),
            )
        },
        updated_at=None,
        readings=WeatherReadings(),
        four_day_forecast=None,
    )
    ent = SingaporeAreaWeatherEntity(_coordinator(data), "entry1", "Bedok")
    assert await ent.async_forecast_daily() is None


# ---------------------------------------------------------------------------
# _handle_coordinator_update regression test
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_weather_entity_coordinator_update_notifies_forecast_listeners():
    """Coordinator refreshes must push new forecasts to subscribers.

    Without this the frontend weather card spinner never resolves. The base
    SingleCoordinatorWeatherEntity schedules async_update_listeners on the
    coordinator's config entry, so the coordinator must be given one.
    """
    data = WeatherData(
        areas={
            "Bedok": WeatherAreaData(
                area="Bedok",
                condition_text="Cloudy",
                valid_start=datetime.fromisoformat("2026-04-05T08:00:00+08:00"),
                valid_end=datetime.fromisoformat("2026-04-05T10:00:00+08:00"),
            )
        },
        updated_at=None,
        readings=WeatherReadings(),
    )
    coordinator = _coordinator(data)
    ent = SingaporeAreaWeatherEntity(coordinator, "entry1", "Bedok")
    ent.hass = MagicMock()

    captured = {}

    def _capture(hass, coro, name=None):
        captured["coro"] = coro
        return MagicMock()

    coordinator.config_entry.async_create_task = MagicMock(side_effect=_capture)

    ent._handle_coordinator_update()

    assert "coro" in captured
    await captured["coro"]


def test_weather_entity_supports_daily_and_hourly_forecasts():
    from custom_components.singapore.weather import WeatherEntityFeature

    data = WeatherData(
        areas={
            "Bedok": WeatherAreaData(
                area="Bedok",
                condition_text="Cloudy",
                valid_start=datetime.fromisoformat("2026-04-05T08:00:00+08:00"),
                valid_end=datetime.fromisoformat("2026-04-05T10:00:00+08:00"),
            )
        },
        updated_at=None,
        readings=WeatherReadings(),
    )
    ent = SingaporeAreaWeatherEntity(_coordinator(data), "entry1", "Bedok")
    assert ent._attr_supported_features & WeatherEntityFeature.FORECAST_DAILY
    assert ent._attr_supported_features & WeatherEntityFeature.FORECAST_HOURLY


# ---------------------------------------------------------------------------
# Hourly forecast (24-hour regional forecast) tests
# ---------------------------------------------------------------------------


def _hourly_data(region="east", periods=None):
    now = datetime.now(UTC)
    if periods is None:
        periods = [
            # Already over: must be skipped.
            RegionalForecastPeriod(
                start=now - timedelta(hours=12),
                end=now - timedelta(hours=6),
                regions={"east": "Fair (Day)"},
            ),
            # In progress: kept.
            RegionalForecastPeriod(
                start=now - timedelta(hours=1),
                end=now + timedelta(hours=5),
                regions={"east": "Thundery Showers", "west": "Cloudy"},
            ),
            RegionalForecastPeriod(
                start=now + timedelta(hours=5),
                end=now + timedelta(hours=11),
                regions={"east": "Partly Cloudy (Night)", "west": "Cloudy"},
            ),
        ]
    return WeatherData(
        areas={
            "Bedok": WeatherAreaData(
                area="Bedok",
                condition_text="Cloudy",
                valid_start=now,
                valid_end=now + timedelta(hours=2),
                region=region,
            )
        },
        updated_at=None,
        readings=WeatherReadings(),
        regional_forecast=periods,
    )


def test_hourly_forecast_uses_area_region_and_skips_past_periods():
    data = _hourly_data()
    ent = SingaporeAreaWeatherEntity(_coordinator(data), "entry1", "Bedok")

    fc = ent._async_forecast_hourly()

    assert [f["condition"] for f in fc] == ["lightning-rainy", "partlycloudy"]
    assert fc[0]["datetime"] == data.regional_forecast[1].start.isoformat()
    assert "native_temperature" not in fc[0]
    assert ent.extra_state_attributes["forecast_region"] == "east"


def test_hourly_forecast_none_without_region():
    ent = SingaporeAreaWeatherEntity(
        _coordinator(_hourly_data(region=None)), "entry1", "Bedok"
    )
    assert ent._async_forecast_hourly() is None


def test_hourly_forecast_none_without_regional_data():
    ent = SingaporeAreaWeatherEntity(
        _coordinator(_hourly_data(periods=[])), "entry1", "Bedok"
    )
    assert ent._async_forecast_hourly() is None


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("Heavy Thundery Showers", "lightning-rainy"),
        ("Heavy Thundery Showers with Gusty Winds", "lightning-rainy"),
        ("Heavy Showers", "pouring"),
        ("Light Showers", "rainy"),
        ("Fog", "fog"),
        ("Fair and Warm", "sunny"),
        ("Fair and Warm (Night)", "clear-night"),
        ("Partly Cloudy (Night)", "partlycloudy"),
        # Wording not in the map falls back on its keywords.
        ("Moderate Thundery Showers", "lightning-rainy"),
        ("Heavy Rain with Gusty Winds", "pouring"),
        ("Light Drizzle", "rainy"),
        ("Hazy (Day)", "fog"),
        ("Strong Winds", "windy"),
        ("Overcast", "cloudy"),
    ],
)
def test_map_condition_covers_nea_wording(text, expected):
    assert _map_condition(text) == expected


def test_map_condition_logs_an_unknown_text_once(caplog):
    caplog.set_level(logging.INFO, logger="custom_components.singapore.weather")

    _map_condition("Sandstorm Advisory")
    _map_condition("sandstorm advisory")

    assert [r.getMessage() for r in caplog.records].count(
        "Unmapped NEA forecast text: 'Sandstorm Advisory'"
    ) == 1


def test_map_condition_clear_night_when_sun_is_down(monkeypatch):
    from custom_components.singapore import weather as w

    monkeypatch.setattr(w, "is_up", lambda hass, when=None: False)
    assert w._map_condition("Fair", object()) == "clear-night"
    assert w._map_condition("Fair and Warm", object()) == "clear-night"
    assert w._map_condition("Fair", None) == "sunny"
    assert w._map_condition("Light Showers", object()) == "rainy"


def _general_payload():
    return {
        "data": {
            "records": [
                {
                    "periods": [],
                    "general": {
                        "validPeriod": {
                            "start": "2026-12-20T18:00:00+08:00",
                            "end": "2026-12-21T18:00:00+08:00",
                        },
                        "temperature": {"high": 34, "low": 24},
                        "relativeHumidity": {"high": 90, "low": 55},
                        "wind": {"direction": "NNE", "speed": {"low": 15, "high": 25}},
                        "forecast": {"code": "PS", "text": "Passing Showers"},
                    },
                }
            ]
        }
    }


def test_parse_general_forecast():
    from custom_components.singapore.weather_coordinator import _parse_general

    entry = _parse_general(_general_payload())
    assert entry.date.isoformat() == "2026-12-20T00:00:00+08:00"
    assert (entry.temp_high, entry.temp_low) == (34.0, 24.0)
    assert entry.condition_text == "Passing Showers"
    assert _parse_general({"data": {"records": [{"periods": []}]}}) is None


def test_daily_forecast_prepends_today_from_general_forecast():
    from datetime import timedelta, timezone
    from unittest.mock import patch

    from custom_components.singapore import weather as weather_mod
    from custom_components.singapore.weather_coordinator import _parse_general

    sgt = timezone(timedelta(hours=8))
    data = _hourly_data()
    data.general_forecast = _parse_general(_general_payload())
    data.four_day_forecast = [
        FourDayForecastEntry(
            date=datetime(2026, 12, 21, tzinfo=sgt),
            condition_text="Thundery Showers",
            temp_high=33.0,
            temp_low=25.0,
        )
    ]
    ent = SingaporeAreaWeatherEntity(_coordinator(data), "entry1", "Bedok")

    class _Now(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime(2026, 12, 20, 21, 0, tzinfo=tz)

    with patch.object(weather_mod, "datetime", _Now):
        fc = ent._async_forecast_daily()
        assert [f["datetime"][:10] for f in fc] == ["2026-12-20", "2026-12-21"]
        assert fc[0]["native_temperature"] == 34.0
        assert fc[0]["native_templow"] == 24.0

        # Outlook already has today: nothing is prepended.
        data.four_day_forecast.insert(
            0,
            FourDayForecastEntry(
                date=datetime(2026, 12, 20, tzinfo=sgt), condition_text="Cloudy"
            ),
        )
        assert len(ent._async_forecast_daily()) == 2
