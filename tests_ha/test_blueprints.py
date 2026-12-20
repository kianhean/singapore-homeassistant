"""Run the shipped automation blueprints in a real Home Assistant.

Each blueprint is copied into a temporary config dir, instantiated with
`use_blueprint`, and driven by setting sensor states the way the integration
would. This checks that the blueprint validates on the HA version under test
and that its templates produce the expected notifications and actions.
"""

from __future__ import annotations

import shutil
from datetime import timedelta
from pathlib import Path

import pytest
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util
from pytest_homeassistant_custom_component.common import (
    async_fire_time_changed,
    async_mock_service,
)

BLUEPRINTS = Path(__file__).parents[1] / "blueprints" / "automation" / "singapore"
ALL_DAY = {
    "start_time": "00:00:00",
    "end_time": "23:59:59",
    "weekdays": ["mon", "tue", "wed", "thu", "fri", "sat", "sun"],
}


@pytest.fixture
async def notify_calls(hass: HomeAssistant, tmp_path: Path) -> list[ServiceCall]:
    """Point HA at a config dir holding the blueprints; mock notify.notify."""
    hass.config.config_dir = str(tmp_path)
    shutil.copytree(BLUEPRINTS, tmp_path / "blueprints" / "automation" / "singapore")
    hass.config.latitude, hass.config.longitude = 1.3236, 103.9273  # Bedok
    return async_mock_service(hass, "notify", "notify")


async def _automation(hass: HomeAssistant, blueprint: str, inputs: dict) -> None:
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": {
                "alias": "test",
                "use_blueprint": {
                    "path": f"singapore/{blueprint}",
                    "input": inputs,
                },
            }
        },
    )
    await hass.async_block_till_done()
    # An invalid blueprint leaves the automation unavailable instead of "on".
    assert hass.states.get("automation.test").state == "on"


async def _set(hass: HomeAssistant, entity_id: str, state, **attrs) -> None:
    hass.states.async_set(entity_id, state, attrs)
    await hass.async_block_till_done()


def test_every_blueprint_is_tested() -> None:
    tested = {
        "lightning_nearby.yaml",
        "mrt_line_disruption.yaml",
        "flood_alert.yaml",
        "haze_purifier.yaml",
        "coe_results.yaml",
        "rain_forecast.yaml",
        "uv_high.yaml",
        "dengue_nearby.yaml",
        "holiday_tomorrow.yaml",
        "sp_bill.yaml",
        "hawker_closed_nearby.yaml",
    }
    assert {p.name for p in BLUEPRINTS.glob("*.yaml")} == tested


async def test_lightning_nearby(hass: HomeAssistant, notify_calls) -> None:
    sensor = "sensor.nea_nearest_lightning"
    await _set(hass, sensor, "12.4", type="cloud_to_cloud")
    await _automation(hass, "lightning_nearby.yaml", {"distance": 5})

    await _set(hass, sensor, "8.0", type="cloud_to_cloud")
    assert notify_calls == []

    await _set(hass, sensor, "3.214", type="cloud_to_ground")
    assert len(notify_calls) == 1
    assert notify_calls[0].data == {
        "title": "Lightning nearby",
        "message": "Lightning 3.2 km away (cloud to ground)",
    }


async def test_mrt_line_disruption(hass: HomeAssistant, notify_calls) -> None:
    line = "sensor.mrt_lrt_circle_line_status"
    other = "sensor.mrt_lrt_north_south_line_status"
    details = "07:28-CCL-No train service between Paya Lebar and Dhoby Ghaut."
    await _set(hass, "sensor.mrt_lrt_status", "normal", details="")
    await _set(hass, line, "normal", friendly_name="MRT/LRT Circle Line Status")
    await _set(hass, other, "normal")
    await _automation(hass, "mrt_line_disruption.yaml", ALL_DAY)

    # Planned works are ignored by default; unwatched lines are ignored.
    await _set(hass, line, "planned", friendly_name="MRT/LRT Circle Line Status")
    await _set(hass, other, "disruption")
    assert notify_calls == []

    await _set(hass, "sensor.mrt_lrt_status", "disruption", details=details)
    await _set(hass, line, "disruption", friendly_name="MRT/LRT Circle Line Status")
    assert len(notify_calls) == 1
    assert notify_calls[0].data["title"].startswith("Circle Line: ")
    assert notify_calls[0].data["message"] == details

    await _set(hass, line, "normal", friendly_name="MRT/LRT Circle Line Status")
    assert len(notify_calls) == 2
    assert notify_calls[1].data["title"] == "Circle Line: back to normal"


async def test_mrt_line_outside_travel_window(hass: HomeAssistant, notify_calls):
    line = "sensor.mrt_lrt_circle_line_status"
    await _set(hass, line, "normal")
    await _automation(hass, "mrt_line_disruption.yaml", {"weekdays": []})

    await _set(hass, line, "disruption")
    assert notify_calls == []


def _alert(identifier: str, description: str, lat: float, lon: float) -> dict:
    return {
        "identifier": identifier,
        "description": description,
        "area": description,
        "latitude": lat,
        "longitude": lon,
    }


async def test_flood_alert_anywhere(hass: HomeAssistant, notify_calls) -> None:
    sensor = "sensor.pub_flood_alerts"
    far = _alert("a1", "Flash flood at Jalan Seaview", 1.300, 103.885)
    near = _alert("a2", "Flash flood at Bedok North Ave 3", 1.330, 103.930)
    await _set(hass, sensor, "0", alerts=[])
    await _automation(hass, "flood_alert.yaml", {"radius": 0})

    await _set(hass, sensor, "2", alerts=[near, far])
    assert [c.data["message"] for c in notify_calls] == [
        "Flash flood at Bedok North Ave 3; Flash flood at Jalan Seaview"
    ]

    # The same alerts again, or one being cancelled, are not new.
    await _set(hass, sensor, "1", alerts=[near])
    assert len(notify_calls) == 1


async def test_flood_alert_only_near_home(hass: HomeAssistant, notify_calls) -> None:
    sensor = "sensor.pub_flood_alerts"
    far = _alert("a1", "Flash flood at Jalan Seaview", 1.300, 103.885)  # ~5 km
    near = _alert("a2", "Flash flood at Bedok North Ave 3", 1.330, 103.930)  # ~1 km
    await _set(hass, sensor, "0", alerts=[])
    await _automation(hass, "flood_alert.yaml", {"radius": 2})

    await _set(hass, sensor, "1", alerts=[far])
    assert notify_calls == []

    await _set(hass, sensor, "2", alerts=[near, far])
    assert [c.data["message"] for c in notify_calls] == [
        "Flash flood at Bedok North Ave 3"
    ]


async def test_flood_alert_ignores_startup(hass: HomeAssistant, notify_calls) -> None:
    sensor = "sensor.pub_flood_alerts"
    await _set(hass, sensor, "unavailable")
    await _automation(hass, "flood_alert.yaml", {})

    await _set(hass, sensor, "1", alerts=[_alert("a1", "Old alert", 1.32, 103.92)])
    assert notify_calls == []


async def test_haze_purifier(hass: HomeAssistant, notify_calls) -> None:
    turn_on = async_mock_service(hass, "homeassistant", "turn_on")
    turn_off = async_mock_service(hass, "homeassistant", "turn_off")
    sensor = "sensor.air_quality_psi"
    await _set(hass, sensor, "42", band="good")
    await _automation(
        hass, "haze_purifier.yaml", {"devices": {"entity_id": "fan.purifier"}}
    )

    await _set(hass, sensor, "112", band="unhealthy")
    assert [c.data["entity_id"] for c in turn_on] == [["fan.purifier"]]
    assert notify_calls[0].data["message"] == "PSI is 112 (unhealthy). Purifiers on."

    await _set(hass, sensor, "45", band="good")
    assert [c.data["entity_id"] for c in turn_off] == [["fan.purifier"]]
    assert notify_calls[1].data["title"] == "Haze mode off"


async def test_coe_results(hass: HomeAssistant, notify_calls) -> None:
    sensors = [f"sensor.coe_category_{c}" for c in "abcde"]
    old = (95501, 113890, 66000, 8889, 114002)
    new = (96000, 114500, 66101, 9001, 115000)
    for c, entity_id, premium in zip("ABCDE", sensors, old):
        await _set(hass, entity_id, premium, category=f"Category {c}")
    await _automation(hass, "coe_results.yaml", {})

    # One coordinator refresh updates every category at once.
    for c, entity_id, premium in zip("ABCDE", sensors, new):
        hass.states.async_set(
            entity_id,
            premium,
            {"category": f"Category {c}", "month": "2026-11", "bidding_no": 2},
        )
    # The blueprint waits 5 s so all five categories land in one message.
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=6))
    await hass.async_block_till_done()

    assert len(notify_calls) == 1
    assert notify_calls[0].data["message"] == (
        "2026-11, bidding 2\n"
        "Category A: 96,000 SGD\n"
        "Category B: 114,500 SGD\n"
        "Category C: 66,101 SGD\n"
        "Category D: 9,001 SGD\n"
        "Category E: 115,000 SGD"
    )


async def test_rain_forecast(hass: HomeAssistant, notify_calls) -> None:
    entity = "weather.weather_bedok"
    await _set(hass, entity, "unavailable", friendly_name="Weather Bedok")
    await _automation(hass, "rain_forecast.yaml", {"weather_entity": entity})

    # Coming back from unavailable straight into rain is not a forecast change.
    await _set(hass, entity, "rainy", friendly_name="Weather Bedok")
    assert notify_calls == []

    await _set(hass, entity, "partlycloudy", friendly_name="Weather Bedok")
    await _set(hass, entity, "lightning-rainy", friendly_name="Weather Bedok")
    assert [c.data["message"] for c in notify_calls] == [
        "Weather Bedok: thundery showers in the next 2 hours"
    ]

    # Heavier rain while already wet is not news.
    await _set(hass, entity, "pouring", friendly_name="Weather Bedok")
    assert len(notify_calls) == 1


async def test_uv_high(hass: HomeAssistant, notify_calls) -> None:
    sensor = "sensor.nea_uv_index"
    await _set(hass, sensor, "5")
    await _automation(hass, "uv_high.yaml", {"threshold": 8})

    await _set(hass, sensor, "7")
    assert notify_calls == []
    await _set(hass, sensor, "8")  # reaching the threshold counts
    assert [c.data["message"] for c in notify_calls] == [
        "UV index is 8. Use sunscreen, a hat and shade."
    ]
    # Staying above it does not repeat; dropping and rising again does.
    await _set(hass, sensor, "10")
    assert len(notify_calls) == 1
    await _set(hass, sensor, "6")
    await _set(hass, sensor, "9")
    assert len(notify_calls) == 2


async def test_dengue_nearby(hass: HomeAssistant, notify_calls) -> None:
    sensor = "sensor.nea_nearest_dengue_cluster"
    await _set(hass, sensor, "3.2", locality="Bedok North Ave 1")
    await _automation(hass, "dengue_nearby.yaml", {"distance": 1})
    assert notify_calls == []

    await _set(hass, sensor, "0.43", locality="Bedok North Ave 3")
    assert notify_calls[0].data["message"] == (
        "There is an active dengue cluster 0.4 km away (Bedok North Ave 3). "
        "Check for stagnant water and use repellent."
    )

    await _set(hass, sensor, "5")
    await _set(hass, sensor, "0.0", locality="Bedok North Ave 3")
    assert (
        notify_calls[1]
        .data["message"]
        .startswith("Your home is inside an active dengue cluster (Bedok North Ave 3).")
    )


async def test_holiday_tomorrow(hass: HomeAssistant, notify_calls) -> None:
    from homeassistant.components.calendar import CalendarEntity, CalendarEvent

    tomorrow = (dt_util.now() + timedelta(days=1)).date()

    class _Holidays(CalendarEntity):
        _attr_name = "Public Holidays"

        def __init__(self, days):
            self._events = [
                CalendarEvent(start=day, end=day + timedelta(days=1), summary=summary)
                for day, summary in days
            ]

        @property
        def event(self):
            return self._events[0] if self._events else None

        async def async_get_events(self, hass, start_date, end_date):
            return [
                e
                for e in self._events
                if e.start_datetime_local < end_date
                and e.end_datetime_local > start_date
            ]

    await async_setup_component(hass, "calendar", {})
    calendar = _Holidays([(tomorrow, "Deepavali")])
    component = hass.data["entity_components"]["calendar"]
    await component.async_add_entities([calendar])
    await hass.async_block_till_done()

    alarm = async_mock_service(hass, "input_boolean", "turn_off")
    await _automation(
        hass,
        "holiday_tomorrow.yaml",
        {
            "calendar": calendar.entity_id,
            "check_time": "20:00:00",
            "holiday_actions": [
                {
                    "action": "input_boolean.turn_off",
                    "target": {"entity_id": "input_boolean.weekday_alarm"},
                }
            ],
        },
    )
    await hass.services.async_call(
        "automation", "trigger", {"entity_id": "automation.test"}, blocking=True
    )
    await hass.async_block_till_done()
    assert [c.data["message"] for c in notify_calls] == ["Tomorrow is Deepavali."]
    assert len(alarm) == 1

    # No holiday tomorrow: nothing happens.
    calendar._events = []
    await hass.services.async_call(
        "automation", "trigger", {"entity_id": "automation.test"}, blocking=True
    )
    await hass.async_block_till_done()
    assert len(notify_calls) == 1

    # Cancel the daily time trigger and the calendar's state timer so no
    # timer outlives the test.
    await hass.services.async_call(
        "automation", "turn_off", {"entity_id": "automation.test"}, blocking=True
    )
    await calendar.async_remove()


async def test_sp_bill(hass: HomeAssistant, notify_calls, freezer) -> None:
    bill = "sensor.1_example_road_singapore_last_bill"
    due = "sensor.1_example_road_singapore_amount_due"
    await hass.config.async_set_time_zone("Asia/Singapore")
    freezer.move_to("2026-08-14T08:00:00+08:00")
    # SP gives due dates as midnight Singapore time in UTC.
    await _set(
        hass, bill, "88.4", bill_date="2026-07-20", due_date="2026-07-16T16:00:00Z"
    )
    await _set(hass, due, "0", giro_enabled=False)
    await _automation(
        hass,
        "sp_bill.yaml",
        {
            "last_bill_sensor": bill,
            "amount_due_sensor": due,
            "remind_days": 3,
            "remind_time": "09:00:00",
        },
    )

    await _set(
        hass, bill, "102.35", bill_date="2026-08-03", due_date="2026-08-16T16:00:00Z"
    )
    await _set(hass, due, "102.35", giro_enabled=False)
    assert [c.data for c in notify_calls] == [
        {"title": "New SP bill", "message": "102.35 SGD, due 17 Aug."}
    ]

    # 09:00 on 14 Aug: three days before 17 Aug → reminder.
    freezer.move_to("2026-08-14T09:00:00+08:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert notify_calls[1].data == {
        "title": "SP bill due soon",
        "message": "102.35 SGD outstanding, due in 3 days (17 Aug).",
    }

    # Paid, or paying by GIRO: no reminder.
    await _set(hass, due, "102.35", giro_enabled=True)
    freezer.move_to("2026-08-15T09:00:00+08:00")
    async_fire_time_changed(hass)
    await hass.async_block_till_done()
    assert len(notify_calls) == 2

    await hass.services.async_call(
        "automation", "turn_off", {"entity_id": "automation.test"}, blocking=True
    )


async def _trigger(hass: HomeAssistant) -> None:
    await hass.services.async_call(
        "automation", "trigger", {"entity_id": "automation.test"}, blocking=True
    )
    await hass.async_block_till_done()


async def test_hawker_closed_nearby(hass: HomeAssistant, notify_calls) -> None:
    sensor = "sensor.hawker_centres_nearest_closed_tomorrow"
    tomorrow = (dt_util.now() + timedelta(days=1)).date()
    day = tomorrow.isoformat()
    until = (tomorrow + timedelta(days=1)).isoformat()
    closed = [
        {
            "name": "Tiong Bahru Market",
            "distance_km": 1.84,
            "kind": "cleaning",
            "until": until,
        },
        {
            "name": "Bedok Interchange Hawker Centre",
            "distance_km": 2.6,
            "kind": "cleaning",
            "until": day,
        },
        {
            "name": "Old Airport Road Food Centre",
            "distance_km": 0.9,
            "kind": "other_works",
            "until": day,
        },
    ]
    await _set(hass, sensor, "unknown")
    await _automation(hass, "hawker_closed_nearby.yaml", {"distance": 2})

    # Nothing closed tomorrow: silent.
    await _trigger(hass)
    assert notify_calls == []

    # Only the cleaning closure within 2 km counts; repairs are off by default.
    await _set(hass, sensor, "0.9", date=day, closed=closed)
    await _trigger(hass)
    assert [c.data for c in notify_calls] == [
        {
            "title": "Market closed nearby",
            "message": (
                f"Closed tomorrow: Tiong Bahru Market (1.8 km, cleaning, until "
                f"{(tomorrow + timedelta(days=1)).strftime('%d %b')})."
            ),
        }
    ]

    # Outside the radius: silent.
    await _set(hass, sensor, "2.6", date=day, closed=closed[1:2])
    await _trigger(hass)
    assert len(notify_calls) == 1
    await hass.services.async_call(
        "automation", "turn_off", {"entity_id": "automation.test"}, blocking=True
    )


_OLD_AIRPORT_WORKS = {
    "name": "Old Airport Road Food Centre",
    "distance_km": 0.9,
    "kind": "other_works",
}


async def _works_closed_today(hass: HomeAssistant, inputs: dict) -> str:
    sensor = "sensor.hawker_centres_nearest_closed_today"
    day = dt_util.now().date().isoformat()
    await _set(
        hass, sensor, "0.9", date=day, closed=[{**_OLD_AIRPORT_WORKS, "until": day}]
    )
    await _automation(
        hass,
        "hawker_closed_nearby.yaml",
        {"closed_sensor": sensor, "distance": 2, **inputs},
    )
    await _trigger(hass)
    return sensor


async def _stop_automation(hass: HomeAssistant) -> None:
    # Cancel the daily time trigger so no timer outlives the test.
    await hass.services.async_call(
        "automation", "turn_off", {"entity_id": "automation.test"}, blocking=True
    )


async def test_hawker_closed_nearby_ignores_works(
    hass: HomeAssistant, notify_calls
) -> None:
    await _works_closed_today(hass, {})
    assert notify_calls == []
    await _stop_automation(hass)


async def test_hawker_closed_nearby_other_works(
    hass: HomeAssistant, notify_calls
) -> None:
    await _works_closed_today(hass, {"include_other_works": True})
    assert [c.data["message"] for c in notify_calls] == [
        "Closed today: Old Airport Road Food Centre (0.9 km, works)."
    ]
    await _stop_automation(hass)
