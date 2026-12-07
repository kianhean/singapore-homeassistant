"""NEA beach water quality: parsing, grouping, coordinator, sensors."""

from __future__ import annotations

import copy
import json
from datetime import date
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.singapore.beach_coordinator import (
    BAND_OPTIONS,
    BEACH_PAGE_URL,
    BEACHES,
    BeachWaterQualityCoordinator,
    beach_of,
    page_payload,
    parse_beaches,
    parse_page,
)
from custom_components.singapore.sensor import (
    SingaporeBeachSensor,
    async_setup_beach_sensors,
)

# The real page (fetched 2026-12-07), trimmed to the RSC row holding the map
# records: three weeks, 19 areas, all band 1 except one area without a result.
PAGE = (Path(__file__).parent / "fixtures" / "nea_beach_water_quality.html").read_text()
FIXTURE = page_payload(PAGE)
_SESSION = "custom_components.singapore.beach_coordinator.async_get_clientsession"


def _with_bands(bands: dict[str, str], week: int = 0) -> dict:
    payload = copy.deepcopy(FIXTURE)
    for area in payload["data"][week]["Areas"]:
        if area["Area"] in bands:
            area["Banding"] = bands[area["Area"]]
    return payload


def test_every_area_belongs_to_a_beach():
    areas = [a["Area"] for a in FIXTURE["data"][0]["Areas"]]
    assert all(beach_of(area) for area in areas), areas
    assert beach_of("Siloso Beach") == "sentosa"
    assert beach_of("Somewhere New") is None


def test_page_payload():
    assert [week["Week"] for week in FIXTURE["data"]] == [
        "23/11/2026 - 29/11/2026",
        "16/11/2026 - 22/11/2026",
        "09/11/2026 - 15/11/2026",
    ]
    assert len(FIXTURE["data"][0]["Areas"]) == 19
    assert len(FIXTURE["areas"]) == 19
    # GeoJSON is [lng, lat].
    punggol = next(a for a in FIXTURE["areas"] if a["Area"] == "Punggol Beach")
    assert punggol["Points"][0] == {"Lat": 1.4217057, "Lng": 103.9093292}
    assert set(FIXTURE["banding"]) == {"Band1", "Band2", "Band3", "BandAdvisory"}


@pytest.mark.parametrize(
    "page",
    [
        "",
        "<html>Loading…</html>",
        '<script>self.__next_f.push([1,"5:{\\"records\\":[]}"])</script>',
        '<script>self.__next_f.push([1,"5:{\\"records\\":[{\\"theme\\":'
        '\\"other\\"}]}"])</script>',
    ],
)
def test_page_without_records_raises(page):
    with pytest.raises(UpdateFailed, match="no beach records"):
        parse_page(page)


def test_page_falls_back_to_the_record_point():
    record = (
        '{"title":"Punggol Beach","theme":"beach_quality","lat":1.42,"lng":103.91,'
        '"weeklyStatus":[{"date_start":"2026-11-23","date_end":"2026-11-29",'
        '"band":"Band 2"},"x",{"date_start":null}],"beachAdvisory":"$5c:ref"}'
    )
    row = json.dumps(f'5c:{{"records":[{record}]}}')
    data = parse_page(f"<script>self.__next_f.push([1,{row}])</script>")
    punggol = data.beaches["punggol"]
    assert punggol.band == "elevated"
    assert (punggol.latitude, punggol.longitude) == (1.42, 103.91)
    assert data.advisories == {}


def test_parse_latest_week():
    data = parse_beaches(FIXTURE)
    assert data.week_start == date(2026, 11, 23)
    assert data.week_end == date(2026, 11, 29)
    assert list(data.beaches) == list(BEACHES)
    sentosa = data.beaches["sentosa"]
    assert sentosa.name == "Sentosa"
    assert [a.area for a in sentosa.areas] == [
        "Palawan Beach",
        "Siloso Beach",
        "Tanjong Beach",
    ]
    assert sentosa.band == "normal"
    assert sentosa.previous_bands == ("normal", "normal")
    assert len(data.beaches["east_coast"].areas) == 7
    # "&ndash;" in NEA's descriptions is decoded.
    assert "–" in data.beaches["changi"].areas[0].description
    assert data.beaches["changi"].latitude == pytest.approx(1.385, abs=0.02)
    assert data.advisories["normal"][0] == "Safe to Enter the Water"
    # Footnote marks (<sup>2</sup>) are dropped from the advice.
    assert "<" not in data.advisories["elevated"][1]
    assert data.advisories["elevated"][0] == (
        "Caution Advised For Primary Contact Activities"
    )


def test_a_beach_reports_its_worst_area():
    data = parse_beaches(
        _with_bands(
            {
                "East Coast Beach 3": "2",
                "East Coast Beach 5": "3",
                "Changi Beach 1": "Grey",
            }
        )
    )
    assert data.beaches["east_coast"].band == "high"
    # No result (Grey) for one area: the other one still counts.
    assert data.beaches["changi"].band == "normal"
    assert data.beaches["changi"].areas[0].band is None
    advisory = parse_beaches(_with_bands({"Punggol Beach": "Advisory"}))
    assert advisory.beaches["punggol"].band == "advisory"
    grey = parse_beaches(_with_bands({"Punggol Beach": "Grey"}))
    assert grey.beaches["punggol"].band is None
    assert BAND_OPTIONS.index("advisory") > BAND_OPTIONS.index("high")


@pytest.mark.parametrize(
    "payload",
    [
        None,
        {},
        {"data": []},
        {"data": [{"Areas": []}]},
        {"data": [{"Areas": [{"Area": "Mars"}]}]},
    ],
)
def test_parse_bad_payload_raises(payload):
    with pytest.raises(UpdateFailed):
        parse_beaches(payload)


def test_parse_tolerates_odd_rows():
    data = parse_beaches(
        {
            "data": [
                {
                    "Week": "nonsense",
                    "Areas": ["x", {"Area": "Punggol Beach", "Banding": "1"}],
                }
            ],
            "areas": ["x", {"Area": "Punggol Beach", "Points": [{"Lat": "x"}]}],
            "banding": None,
        }
    )
    assert data.week_start is None
    assert data.beaches["punggol"].latitude is None
    assert data.advisories == {}


def _session(page: str = "", *, status=200):
    response = MagicMock(status=status)
    response.text = AsyncMock(return_value=page)
    cm = MagicMock()
    cm.__aenter__ = AsyncMock(return_value=response)
    cm.__aexit__ = AsyncMock(return_value=False)
    session = MagicMock()
    session.get.return_value = cm
    return session


def _hass() -> MagicMock:
    hass = MagicMock()
    hass.async_add_executor_job = AsyncMock(side_effect=lambda func, *a: func(*a))
    return hass


async def test_coordinator_reads_the_page():
    session = _session(PAGE)
    coordinator = BeachWaterQualityCoordinator(_hass())
    with patch(_SESSION, return_value=session):
        data = await coordinator._async_update_data()
    assert session.get.call_args.args[0] == BEACH_PAGE_URL
    assert list(data.beaches) == list(BEACHES)


async def test_coordinator_errors_and_fallback():
    coordinator = BeachWaterQualityCoordinator(_hass())
    with patch(_SESSION, return_value=_session(status=404)):
        with pytest.raises(UpdateFailed, match="HTTP 404"):
            await coordinator._async_update_data()
    with patch(_SESSION, return_value=_session("<html>redesigned</html>")):
        with pytest.raises(UpdateFailed, match="no beach records"):
            await coordinator._async_update_data()
    failing = MagicMock()
    failing.get.side_effect = aiohttp.ClientError("down")
    with patch(_SESSION, return_value=failing):
        with pytest.raises(UpdateFailed):
            await coordinator._async_update_data()

    coordinator.data = previous = parse_beaches(FIXTURE)
    with patch(_SESSION, return_value=_session(status=503)):
        assert await coordinator._async_update_data() is previous
    with patch(_SESSION, return_value=failing):
        assert await coordinator._async_update_data() is previous


def test_beach_sensor():
    coordinator = BeachWaterQualityCoordinator(MagicMock())
    coordinator.data = parse_beaches(_with_bands({"East Coast Beach 2": "2"}))
    sensor = SingaporeBeachSensor(coordinator, "e1", "east_coast", "East Coast")
    assert sensor.unique_id == "e1_beach_east_coast"
    assert sensor._attr_translation_key == "beach_water_quality"
    assert sensor._attr_translation_placeholders == {"beach": "East Coast"}
    assert sensor._attr_options == BAND_OPTIONS
    assert sensor.native_value == "elevated"
    attrs = sensor.extra_state_attributes
    assert attrs["week_start"] == "2026-11-23"
    assert attrs["week_end"] == "2026-11-29"
    assert attrs["advisory"] == "Caution Advised For Primary Contact Activities"
    assert attrs["areas"][1] == {
        "area": "East Coast Beach 2",
        "description": "Carpark B2 – Siglap Canal (east coast park Area C)",
        "band": "elevated",
    }
    assert attrs["previous_weeks"] == ["normal", "normal"]
    assert "latitude" in attrs and "longitude" in attrs

    gone = SingaporeBeachSensor(coordinator, "e1", "lazarus", "Lazarus")
    assert gone.native_value is None
    assert gone.extra_state_attributes == {}


def test_beach_sensors_added_once():
    coordinator = BeachWaterQualityCoordinator(MagicMock())
    added: list = []
    unsub = async_setup_beach_sensors(coordinator, "e1", added.extend)
    coordinator.data = parse_beaches(FIXTURE)
    coordinator.async_update_listeners()
    coordinator.async_update_listeners()
    assert [s.unique_id for s in added] == [f"e1_beach_{key}" for key in BEACHES]
    unsub()
