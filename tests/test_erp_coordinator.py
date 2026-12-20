"""ERP gantry rates: the bundled table, charge and next-change logic, zone choice, sensors."""

from __future__ import annotations

import json
from datetime import UTC, date, datetime, time, timedelta
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from homeassistant.config_entries import ConfigEntry
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.singapore.config_flow import options_from_input
from custom_components.singapore.const import CONF_ERP_ZONES, erp_zone_terms
from custom_components.singapore.erp_coordinator import (
    MAX_RATES_AGE,
    NEAREST_ERP_ZONES,
    RATES_FILE,
    SGT,
    ErpBand,
    ErpCoordinator,
    ErpData,
    ErpZone,
    choose_zones,
    parse_rates,
)
from custom_components.singapore.sensor import (
    SingaporeErpSensor,
    async_setup_erp_sensors,
)

_SENSOR_NOW = "custom_components.singapore.sensor.dt_util.utcnow"
NO_HOLIDAYS: frozenset[date] = frozenset()


def _sgt(*args) -> datetime:
    return datetime(*args, tzinfo=SGT)


def _band(start: str, end: str, charge: float) -> ErpBand:
    return ErpBand(time.fromisoformat(start), time.fromisoformat(end), charge)


def _zone(**overrides) -> ErpZone:
    fields = {
        "id": "g13",
        "name": "Orchard",
        "kind": "cordon",
        "gantries": (4, 13),
        "locations": ("Orchard Road", "Oxley Road"),
        "latitude": 1.3015,
        "longitude": 103.8386,
        # 07:00-07:30 steps up each band; 17:00-18:00 is a separate band.
        "weekday": (
            _band("07:00", "07:30", 0.5),
            _band("07:30", "08:00", 1.0),
            _band("17:00", "18:00", 2.0),
        ),
        "saturday": (_band("12:00", "13:00", 1.0),),
    }
    fields.update(overrides)
    return ErpZone(**fields)


def _entry(options=None) -> ConfigEntry:
    entry = ConfigEntry("e1")
    entry.options = options or {}
    return entry


# -- the bundled table --------------------------------------------------------


def test_bundled_table_parses_and_is_well_formed():
    effective, zones = parse_rates(json.loads(RATES_FILE.read_text(encoding="utf-8")))
    assert effective >= date(2026, 11, 23)
    assert len(zones) > 20
    assert len({zone.id for zone in zones}) == len(zones)
    for zone in zones:
        assert zone.gantries
        for bands in (zone.weekday, zone.saturday):
            for band in bands:
                assert time(7) <= band.start < band.end <= time(20)
                assert band.charge > 0
            # Ordered, with no overlap.
            for first, second in zip(bands, bands[1:], strict=False):
                assert first.end <= second.start
    # Every gantry number sits in one zone, and a position needs both coordinates.
    numbers = [n for zone in zones for n in zone.gantries]
    assert len(numbers) == len(set(numbers))
    assert all((zone.latitude is None) == (zone.longitude is None) for zone in zones)
    # Something charges, and the Orchard column is found by name or gantry number.
    assert any(zone.charges for zone in zones)
    assert [z.name for z in choose_zones(zones, ["13"], None)] == ["Orchard"]


@pytest.mark.parametrize(
    "payload",
    [None, [], {"zones": []}, {"effective_from": "2026-11-23", "zones": [{}]}],
)
def test_parse_rates_rejects_bad_payloads(payload):
    with pytest.raises(UpdateFailed):
        parse_rates(payload)


# -- charge and next change ---------------------------------------------------


def test_charge_at_band_edges_and_day_types():
    zone = _zone()
    monday = date(2026, 12, 21)
    assert zone.charge_at(_sgt(2026, 12, 21, 6, 59), NO_HOLIDAYS) == 0
    assert zone.charge_at(_sgt(2026, 12, 21, 7, 0), NO_HOLIDAYS) == 0.5
    # A band ends exclusively; the next one starts at the same minute.
    assert zone.charge_at(_sgt(2026, 12, 21, 7, 29), NO_HOLIDAYS) == 0.5
    assert zone.charge_at(_sgt(2026, 12, 21, 7, 30), NO_HOLIDAYS) == 1.0
    assert zone.charge_at(_sgt(2026, 12, 21, 8, 0), NO_HOLIDAYS) == 0
    assert zone.charge_at(_sgt(2026, 12, 21, 17, 30), NO_HOLIDAYS) == 2.0
    # Saturday has its own bands; Sunday is free.
    assert zone.charge_at(_sgt(2026, 12, 26, 12, 30), NO_HOLIDAYS) == 1.0
    assert zone.charge_at(_sgt(2026, 12, 26, 17, 30), NO_HOLIDAYS) == 0
    assert zone.charge_at(_sgt(2026, 12, 27, 17, 30), NO_HOLIDAYS) == 0
    # A public holiday is free on a weekday and a Saturday.
    assert zone.charge_at(_sgt(2026, 12, 21, 17, 30), frozenset({monday})) == 0
    assert (
        zone.charge_at(_sgt(2026, 12, 26, 12, 30), frozenset({date(2026, 12, 26)})) == 0
    )
    # The clock is read in Singapore time whatever zone it comes in.
    assert zone.charge_at(datetime(2026, 12, 21, 9, 30, tzinfo=UTC), NO_HOLIDAYS) == 2.0


def test_day_type_names():
    zone = _zone()
    assert zone.day_type(date(2026, 12, 21), NO_HOLIDAYS) == "weekday"
    assert zone.day_type(date(2026, 12, 26), NO_HOLIDAYS) == "saturday"
    assert zone.day_type(date(2026, 12, 27), NO_HOLIDAYS) == "sunday"
    assert zone.day_type(date(2026, 12, 25), frozenset({date(2026, 12, 25)})) == (
        "public_holiday"
    )


def test_next_change_within_and_across_days():
    zone = _zone()
    # Inside the first band: it steps up at 07:30 (adjacent bands, so not to zero).
    assert zone.next_change(_sgt(2026, 12, 21, 7, 10), NO_HOLIDAYS) == (
        _sgt(2026, 12, 21, 7, 30),
        1.0,
    )
    # Inside the second: it ends at 08:00.
    assert zone.next_change(_sgt(2026, 12, 21, 7, 40), NO_HOLIDAYS) == (
        _sgt(2026, 12, 21, 8, 0),
        0.0,
    )
    # Free in the morning: the next charge is the 17:00 band.
    assert zone.next_change(_sgt(2026, 12, 21, 9, 0), NO_HOLIDAYS) == (
        _sgt(2026, 12, 21, 17, 0),
        2.0,
    )
    # After Friday's last band the weekend has Saturday's noon band.
    assert zone.next_change(_sgt(2026, 12, 25, 18, 0), NO_HOLIDAYS) == (
        _sgt(2026, 12, 26, 12, 0),
        1.0,
    )
    # After Saturday's band, Sunday is free: the next change is Monday 07:00.
    assert zone.next_change(_sgt(2026, 12, 26, 13, 0), NO_HOLIDAYS) == (
        _sgt(2026, 12, 28, 7, 0),
        0.5,
    )
    # ...and a public holiday that Monday pushes it to Tuesday.
    assert zone.next_change(
        _sgt(2026, 12, 26, 13, 0), frozenset({date(2026, 12, 28)})
    ) == (_sgt(2026, 12, 29, 7, 0), 0.5)


def test_free_zone_never_changes():
    zone = _zone(weekday=(), saturday=())
    assert not zone.charges
    assert zone.charge_at(_sgt(2026, 12, 21, 8, 0), NO_HOLIDAYS) == 0
    assert zone.next_change(_sgt(2026, 12, 21, 8, 0), NO_HOLIDAYS) is None


# -- choosing zones -----------------------------------------------------------


def _zones() -> list[ErpZone]:
    return [
        _zone(),
        _zone(
            id="g36",
            name="AYE between Portsdown Road and Alexandra Road",
            kind="expressway",
            gantries=(36,),
            locations=(),
            latitude=1.2867,
            longitude=103.8,
        ),
        _zone(
            id="g3",
            name="Shenton Way-Chinatown",
            gantries=(3, 5),
            locations=(),
            weekday=(),
            saturday=(),
        ),
        _zone(
            id="g99",
            name="Far away",
            gantries=(99,),
            locations=(),
            latitude=1.45,
            longitude=103.7,
        ),
        _zone(
            id="g98",
            name="No position",
            gantries=(98,),
            locations=(),
            latitude=None,
            longitude=None,
        ),
    ]


def test_choose_zones_by_terms():
    zones = _zones()
    names = lambda terms: [z.id for z in choose_zones(zones, terms, None)]  # noqa: E731
    assert names(["13"]) == ["g13"]  # a gantry number
    assert names(["aye"]) == ["g36"]  # part of a name, any case
    assert names(["oxley"]) == ["g13"]  # part of a gantry's road
    assert names(["36", "orchard", "aye"]) == ["g36", "g13"]  # in order, no repeats
    assert names(["nowhere", "5"]) == ["g3"]  # unknown terms are skipped
    # A term wins over home: no distance filter, no charging filter.
    assert names(["shenton"]) == ["g3"]


def test_choose_zones_defaults_to_the_nearest_charging_ones():
    zones = _zones()
    home = (1.3, 103.84)
    chosen = choose_zones(zones, [], home)
    # g3 never charges, g98 has no position: both are skipped.
    assert [z.id for z in chosen] == ["g13", "g36", "g99"]
    assert len(chosen) <= NEAREST_ERP_ZONES
    assert choose_zones(zones, [], None) == []


def test_option_terms_and_storing():
    assert erp_zone_terms(_entry({CONF_ERP_ZONES: " Orchard;13, orchard ,, AYE "})) == [
        "Orchard",
        "13",
        "AYE",
    ]
    assert erp_zone_terms(_entry()) == []
    stored = options_from_input({"sources": [], CONF_ERP_ZONES: "Orchard; 13"})
    assert stored[CONF_ERP_ZONES] == "Orchard, 13"
    assert CONF_ERP_ZONES not in options_from_input({"sources": []})


# -- coordinator --------------------------------------------------------------


def _hass() -> MagicMock:
    hass = MagicMock()
    hass.config.latitude = 1.3
    hass.config.longitude = 103.84

    async def run(func, *args):
        return func(*args)

    hass.async_add_executor_job = run
    return hass


def _coordinator(options=None, today=date(2026, 12, 21)) -> ErpCoordinator:
    coordinator = ErpCoordinator(_hass(), _entry(options))
    coordinator._today = lambda: today
    return coordinator


async def test_coordinator_tracks_the_nearest_charging_zones():
    data = await _coordinator()._async_update_data()
    assert data.zone_count > 20
    assert 0 < len(data.tracked) <= NEAREST_ERP_ZONES
    assert all(zone.charges for zone in data.tracked)
    assert data.effective_from == date(2026, 11, 23)


async def test_coordinator_tracks_chosen_zones():
    data = await _coordinator({CONF_ERP_ZONES: "Orchard, AYE"})._async_update_data()
    assert [zone.name for zone in data.tracked][0] == "Orchard"
    assert any(zone.name.startswith("AYE") for zone in data.tracked)


async def test_coordinator_refuses_a_stale_table():
    today = date(2026, 11, 23) + MAX_RATES_AGE + timedelta(days=1)
    with pytest.raises(UpdateFailed, match="update the integration"):
        await _coordinator(today=today)._async_update_data()
    # Right up to the limit it still serves.
    data = await _coordinator(
        today=date(2026, 11, 23) + MAX_RATES_AGE
    )._async_update_data()
    assert data.tracked


async def test_coordinator_unreadable_table_fails():
    coordinator = _coordinator()
    with patch(
        "custom_components.singapore.erp_coordinator._load_rates",
        side_effect=OSError("gone"),
    ):
        with pytest.raises(UpdateFailed):
            await coordinator._async_update_data()
    with patch(
        "custom_components.singapore.erp_coordinator._load_rates", return_value={}
    ):
        with pytest.raises(UpdateFailed):
            await coordinator._async_update_data()


# -- sensors ------------------------------------------------------------------


def _sensor_coordinator(holidays=()):
    coordinator = MagicMock()
    coordinator.data = ErpData(date(2026, 11, 23), [_zone()], 35)
    holiday_source = SimpleNamespace(
        data=[SimpleNamespace(name="Holiday", day=day) for day in holidays]
    )
    coordinator.config_entry.runtime_data = SimpleNamespace(holiday=holiday_source)
    return coordinator


def _sensor(coordinator) -> SingaporeErpSensor:
    sensor = SingaporeErpSensor(coordinator, "e1", coordinator.data.tracked[0])
    sensor.hass = MagicMock()
    sensor.hass.config.latitude = 1.3
    sensor.hass.config.longitude = 103.84
    return sensor


def test_sensor_state_and_attributes():
    sensor = _sensor(_sensor_coordinator())
    assert sensor.unique_id == "e1_erp_g13"
    assert sensor._attr_translation_key == "erp_zone"
    assert sensor._attr_translation_placeholders == {"zone": "Orchard"}
    assert sensor.native_unit_of_measurement == "SGD"
    with patch(_SENSOR_NOW, return_value=_sgt(2026, 12, 21, 7, 40)):
        assert sensor.native_value == 1.0
        attrs = sensor.extra_state_attributes
    assert attrs["gantries"] == [4, 13]
    assert attrs["locations"] == ["Orchard Road", "Oxley Road"]
    assert attrs["kind"] == "cordon"
    assert attrs["day_type"] == "weekday"
    assert attrs["rates_effective_from"] == "2026-11-23"
    assert attrs["next_change"] == _sgt(2026, 12, 21, 8, 0).isoformat()
    assert attrs["next_charge"] == 0.0
    assert attrs["latitude"] == 1.3015
    assert 0 < attrs["distance_km"] < 1


def test_sensor_is_free_on_a_public_holiday_from_the_holiday_source():
    sensor = _sensor(_sensor_coordinator(holidays=[date(2026, 12, 25)]))
    with patch(_SENSOR_NOW, return_value=_sgt(2026, 12, 25, 17, 30)):
        assert sensor.native_value == 0
        attrs = sensor.extra_state_attributes
    assert attrs["day_type"] == "public_holiday"
    assert attrs["next_change"] == _sgt(2026, 12, 26, 12, 0).isoformat()


def test_sensor_without_the_holiday_source_assumes_weekdays_charge():
    coordinator = _sensor_coordinator()
    coordinator.config_entry.runtime_data = SimpleNamespace(holiday=None)
    sensor = _sensor(coordinator)
    with patch(_SENSOR_NOW, return_value=_sgt(2026, 12, 25, 17, 30)):
        assert sensor.native_value == 2.0


def test_sensor_without_data():
    coordinator = _sensor_coordinator()
    sensor = _sensor(coordinator)
    coordinator.data = None
    assert sensor.native_value is None
    assert sensor.extra_state_attributes == {}


def test_sensor_timer_follows_the_next_change_or_midnight():
    coordinator = _sensor_coordinator()
    sensor = _sensor(coordinator)
    unsub = MagicMock()
    sensor.async_write_ha_state = MagicMock()
    with (
        patch(_SENSOR_NOW, return_value=_sgt(2026, 12, 21, 7, 40)),
        patch(
            "custom_components.singapore.sensor.async_track_point_in_utc_time",
            return_value=unsub,
        ) as track,
    ):
        sensor._handle_coordinator_update()
        assert track.call_args.args[2] == _sgt(2026, 12, 21, 8, 0)
        sensor._async_timer(_sgt(2026, 12, 21, 8, 0))
        assert track.call_count == 2
        sensor.async_write_ha_state.assert_called()
        unsub.assert_not_called()
        sensor._handle_coordinator_update()
        unsub.assert_called_once()
    # Next change is days away (Sunday): the timer still wakes at midnight.
    with (
        patch(_SENSOR_NOW, return_value=_sgt(2026, 12, 26, 14, 0)),
        patch(
            "custom_components.singapore.sensor.async_track_point_in_utc_time",
            return_value=unsub,
        ) as track,
    ):
        sensor._schedule_next()
        assert track.call_args.args[2] == _sgt(2026, 12, 27, 0, 0)
    sensor._cancel_timer()
    assert sensor._unsub_timer is None


def test_setup_adds_tracked_zones_and_drops_the_rest_from_the_registry():
    coordinator = _sensor_coordinator()
    coordinator.hass = MagicMock()
    stale = SimpleNamespace(
        entity_id="sensor.erp_old", translation_key="erp_zone", unique_id="e1_erp_g1"
    )
    current = SimpleNamespace(
        entity_id="sensor.erp_orchard",
        translation_key="erp_zone",
        unique_id="e1_erp_g13",
    )
    other = SimpleNamespace(
        entity_id="sensor.coe", translation_key="coe_category", unique_id="e1_coe"
    )
    registry = MagicMock()
    added = []
    with (
        patch("custom_components.singapore.sensor.er.async_get", return_value=registry),
        patch(
            "custom_components.singapore.sensor.er.async_entries_for_config_entry",
            return_value=[stale, current, other],
        ),
    ):
        async_setup_erp_sensors(coordinator, "e1", added.extend)
        # A second update with the same zones adds nothing more.
        coordinator.async_add_listener.call_args.args[0]()
    assert [sensor.unique_id for sensor in added] == ["e1_erp_g13"]
    assert [c.args[0] for c in registry.async_remove.call_args_list] == [
        "sensor.erp_old",
        "sensor.erp_old",
    ]
    coordinator.async_add_listener.assert_called_once()
    coordinator.data = None
    coordinator.async_add_listener.call_args.args[0]()
