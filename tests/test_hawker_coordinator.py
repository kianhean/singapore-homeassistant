"""Tests for the hawker centre closure coordinator and calendar."""

from datetime import UTC, date, datetime, timedelta
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.singapore.calendar import SingaporeHawkerClosureCalendar
from custom_components.singapore.hawker_coordinator import (
    CLOSURE_CLEANING,
    CLOSURE_OTHER_WORKS,
    NEAREST_CENTRES,
    SGT,
    HawkerCentre,
    HawkerClosure,
    HawkerClosureCoordinator,
    HawkerData,
    _parse_hawker,
)
from custom_components.singapore.sensor import SingaporeHawkerClosedSensor

_PATCH_SESSION = (
    "custom_components.singapore.hawker_coordinator.async_get_clientsession"
)


def _row(name, lat, lon, **dates):
    row = {
        "name": name,
        "latitude_hc": str(lat),
        "longitude_hc": str(lon),
        "address_myenv": f"{name} address",
        "status": "Existing",
    }
    for q in range(1, 5):
        row[f"q{q}_cleaningstartdate"] = "TBC"
        row[f"q{q}_cleaningenddate"] = "TBC"
        row[f"remarks_q{q}"] = "nil"
    row.update(
        other_works_startdate="NA", other_works_enddate="NA", remarks_other_works="nil"
    )
    row.update(dates)
    return row


# Shaped like the live CKAN result (2026-11-19).
_PAYLOAD = {
    "success": True,
    "result": {
        "records": [
            _row(
                "Adam Road Food Centre",
                1.324131966,
                103.8141632,
                q1_cleaningstartdate="30/3/2026",
                q1_cleaningenddate="31/3/2026",
                q4_cleaningstartdate="7/12/2026",
                q4_cleaningenddate="8/12/2026",
            ),
            _row(
                "Old Airport Road Food Centre",
                1.308,
                103.886,
                q4_cleaningstartdate="1/12/2026",
                q4_cleaningenddate="1/12/2026",
                other_works_startdate="1/1/2027",
                other_works_enddate="31/3/2027",
                remarks_other_works="Repairs and redecoration works",
            ),
            _row("No Location", "", ""),
            {"name": "nil"},
        ]
    },
}


def test_parse_closures():
    data = _parse_hawker(_PAYLOAD)

    assert [c.name for c in data.centres] == [
        "Adam Road Food Centre",
        "Old Airport Road Food Centre",
        "No Location",
    ]
    adam = data.centres[0]
    assert adam.address == "Adam Road Food Centre address"
    assert adam.closures == (
        HawkerClosure(CLOSURE_CLEANING, date(2026, 3, 30), date(2026, 3, 31)),
        HawkerClosure(CLOSURE_CLEANING, date(2026, 12, 7), date(2026, 12, 8)),
    )
    other = data.centres[1].closures[-1]
    assert other.kind == CLOSURE_OTHER_WORKS
    assert other.remarks == "Repairs and redecoration works"
    assert data.centres[2].latitude is None


def test_parse_single_day_and_swapped_dates():
    payload = {
        "result": {
            "records": [
                _row(
                    "X",
                    1.3,
                    103.8,
                    q1_cleaningstartdate="5/1/2026",
                    q1_cleaningenddate="TBC",
                    q2_cleaningstartdate="9/4/2026",
                    q2_cleaningenddate="7/4/2026",
                )
            ]
        }
    }
    (centre,) = _parse_hawker(payload).centres
    assert [(c.start, c.end) for c in centre.closures] == [
        (date(2026, 1, 5), date(2026, 1, 5)),
        (date(2026, 4, 7), date(2026, 4, 9)),
    ]


@pytest.mark.parametrize(
    "payload", [{}, [], {"result": {}}, {"result": {"records": []}}]
)
def test_parse_bad_payload_raises(payload):
    with pytest.raises(UpdateFailed):
        _parse_hawker(payload)


def test_nearest_skips_centres_without_location():
    data = _parse_hawker(_PAYLOAD)
    assert [c.name for c in data.nearest(1.31, 103.88, 5)] == [
        "Old Airport Road Food Centre",
        "Adam Road Food Centre",
    ]
    assert [c.name for c in data.nearest(1.31, 103.88, 1)] == [
        "Old Airport Road Food Centre"
    ]


def _response(status=200, payload=None):
    response = AsyncMock()
    response.headers = {}
    response.status = status
    response.json = AsyncMock(return_value=payload)
    response.__aenter__ = AsyncMock(return_value=response)
    response.__aexit__ = AsyncMock(return_value=False)
    return response


@pytest.mark.asyncio
async def test_coordinator_fetches_and_falls_back():
    session = MagicMock()
    session.get = MagicMock(return_value=_response(payload=_PAYLOAD))
    coordinator = HawkerClosureCoordinator(MagicMock())
    with patch(_PATCH_SESSION, return_value=session):
        await coordinator.async_refresh()
        assert coordinator.last_update_success is True
        assert len(coordinator.data.centres) == 3
        cached = coordinator.data

        session.get = MagicMock(return_value=_response(status=500))
        await coordinator.async_refresh()
        assert coordinator.data is cached
        assert coordinator.last_update_success is True

        session.get = MagicMock(return_value=_response(payload={"result": {}}))
        await coordinator.async_refresh()
        assert coordinator.last_update_success is False


def _calendar(data):
    coordinator = MagicMock()
    coordinator.data = data
    calendar = SingaporeHawkerClosureCalendar(coordinator, "entry1")
    calendar.hass = MagicMock()
    calendar.hass.config.latitude = 1.31
    calendar.hass.config.longitude = 103.88
    return calendar


def _dt(*args):
    return datetime(*args)


@pytest.mark.asyncio
async def test_calendar_events_for_nearby_centres():
    calendar = _calendar(_parse_hawker(_PAYLOAD))
    assert calendar.unique_id == "entry1_hawker_closures"

    events = await calendar.async_get_events(
        calendar.hass, _dt(2026, 12, 1), _dt(2026, 12, 31)
    )
    assert [(e.summary, e.start, e.end) for e in events] == [
        (
            "Old Airport Road Food Centre closed (cleaning)",
            date(2026, 12, 1),
            date(2026, 12, 2),
        ),
        (
            "Adam Road Food Centre closed (cleaning)",
            date(2026, 12, 7),
            date(2026, 12, 9),
        ),
    ]
    assert events[1].location == "Adam Road Food Centre address"

    works = await calendar.async_get_events(
        calendar.hass, _dt(2027, 2, 1), _dt(2027, 2, 2)
    )
    assert works[0].summary == "Old Airport Road Food Centre closed (other works)"
    assert "Repairs" in works[0].description

    centres = calendar.extra_state_attributes["centres"]
    assert [c["name"] for c in centres][0] == "Old Airport Road Food Centre"


def test_calendar_current_event_and_limit():
    far = [
        HawkerCentre(
            f"C{i}",
            None,
            1.31 + i * 0.01,
            103.88,
            (
                HawkerClosure(
                    CLOSURE_CLEANING, date(2099, 1, i + 1), date(2099, 1, i + 1)
                ),
            ),
        )
        for i in range(NEAREST_CENTRES + 2)
    ]
    calendar = _calendar(HawkerData(centres=far))
    assert calendar.event.summary == "C0 closed (cleaning)"
    assert len(calendar.extra_state_attributes["centres"]) == NEAREST_CENTRES
    assert _calendar(None).event is None


def test_closure_on_and_closed_on():
    data = _parse_hawker(_PAYLOAD)
    adam, airport, _ = data.centres
    assert adam.closure_on(date(2026, 12, 7)).end == date(2026, 12, 8)
    assert adam.closure_on(date(2026, 12, 8)).start == date(2026, 12, 7)  # last day
    assert adam.closure_on(date(2026, 12, 9)) is None
    assert airport.closure_on(date(2027, 2, 1)).kind == CLOSURE_OTHER_WORKS

    # Nearest first; the centre without a location is skipped.
    closed = data.closed_on(date(2026, 12, 1), 1.31, 103.88)
    assert [(c.name, cl.kind) for _, c, cl in closed] == [
        ("Old Airport Road Food Centre", CLOSURE_CLEANING)
    ]
    assert 0 < closed[0][0] < 1
    assert data.closed_on(date(2026, 12, 2), 1.31, 103.88) == []
    both = data.closed_on(date(2026, 12, 8), 1.31, 103.88)
    assert [c.name for _, c, _ in both] == ["Adam Road Food Centre"]


def _closed_sensor(data, key="hawker_closed_today", days_ahead=0, today=None):
    coordinator = MagicMock()
    coordinator.data = data
    sensor = SingaporeHawkerClosedSensor(coordinator, "entry1", key, days_ahead)
    sensor.hass = MagicMock()
    sensor.hass.config.latitude = 1.31
    sensor.hass.config.longitude = 103.88
    return sensor


def _at(day: date):
    """Patch "now" to midday SGT on ``day``."""
    when = datetime(day.year, day.month, day.day, 12, tzinfo=SGT)
    return patch("custom_components.singapore.sensor.dt_util.utcnow", return_value=when)


def test_closed_sensor_today_and_tomorrow():
    data = _parse_hawker(_PAYLOAD)
    today = _closed_sensor(data)
    tomorrow = _closed_sensor(data, "hawker_closed_tomorrow", 1)
    assert today.unique_id == "entry1_hawker_closed_today"
    assert tomorrow.unique_id == "entry1_hawker_closed_tomorrow"
    assert today.native_unit_of_measurement == "km"
    assert today.device_info["identifiers"] == {("singapore", "entry1_hawker")}

    with _at(date(2026, 12, 1)):
        assert 0 < today.native_value < 1
        attrs = today.extra_state_attributes
        assert attrs["name"] == "Old Airport Road Food Centre"
        assert attrs["date"] == "2026-12-01"
        assert attrs["until"] == "2026-12-01"
        assert attrs["kind"] == CLOSURE_CLEANING
        assert attrs["closed_count"] == 1
        assert attrs["closed"][0]["name"] == "Old Airport Road Food Centre"
        # Adam Road closes from the 7th: nothing tomorrow.
        assert tomorrow.native_value is None
        assert tomorrow.extra_state_attributes == {
            "date": "2026-12-02",
            "closed_count": 0,
            "closed": [],
        }

    with _at(date(2026, 12, 6)):
        assert today.native_value is None
        assert tomorrow.native_value > 1
        assert tomorrow.extra_state_attributes["until"] == "2026-12-08"


def test_closed_sensor_uses_singapore_date_and_lists_nearest_first():
    # 23:30 UTC on 30 Nov is already 1 Dec in Singapore.
    when = datetime(2026, 11, 30, 23, 30, tzinfo=UTC)
    near = HawkerCentre(
        "Near Market",
        None,
        1.311,
        103.88,
        (HawkerClosure(CLOSURE_CLEANING, date(2026, 12, 1), date(2026, 12, 2), "x"),),
    )
    far = HawkerCentre(
        "Far Market",
        None,
        1.40,
        103.88,
        (HawkerClosure(CLOSURE_OTHER_WORKS, date(2026, 12, 1), date(2026, 12, 9)),),
    )
    sensor = _closed_sensor(HawkerData(centres=[far, near]))
    with patch("custom_components.singapore.sensor.dt_util.utcnow", return_value=when):
        assert sensor.extra_state_attributes["name"] == "Near Market"
        assert sensor.extra_state_attributes["remarks"] == "x"
        assert [c["name"] for c in sensor.extra_state_attributes["closed"]] == [
            "Near Market",
            "Far Market",
        ]
        assert sensor.extra_state_attributes["closed"][1]["until"] == "2026-12-09"
        assert sensor.extra_state_attributes["closed"][1]["kind"] == CLOSURE_OTHER_WORKS


def test_closed_sensor_without_data():
    sensor = _closed_sensor(None)
    assert sensor.native_value is None
    assert sensor.extra_state_attributes == {}


def test_closed_sensor_rolls_over_at_singapore_midnight():
    sensor = _closed_sensor(_parse_hawker(_PAYLOAD))
    when = datetime(2026, 12, 1, 12, tzinfo=SGT)
    with (
        _at(date(2026, 12, 1)),
        patch(
            "custom_components.singapore.sensor.async_track_point_in_utc_time"
        ) as track,
    ):
        sensor._schedule_midnight()
    assert track.call_args.args[2] == datetime(2026, 12, 2, tzinfo=SGT)
    assert track.call_args.args[2] - when == timedelta(hours=12)
