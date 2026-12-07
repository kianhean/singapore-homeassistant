"""Tests for the MSS/NEA weather warnings and regional advisories coordinator and entities."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.singapore.binary_sensor import (
    SingaporeHeavyRainWarningBinarySensor,
)
from custom_components.singapore.sensor import (
    SingaporeLatestEarthquakeSensor,
    SingaporeWeatherAdvisoriesSensor,
)
from custom_components.singapore.warning_coordinator import (
    SEISMIC_URL,
    WARNINGS_URL,
    WeatherWarningsCoordinator,
    _parse_seismic,
    _parse_warnings,
)

_PATCH_SESSION = (
    "custom_components.singapore.warning_coordinator.async_get_clientsession"
)
_SGT = timezone(timedelta(hours=8))
# The real seismic page (fetched 2026-12-07), trimmed to its initMap() script.
SEISMIC_HTML = (Path(__file__).parent / "fixtures" / "mss_seismic.html").read_text()

# The warning bar answered [] while this was written; this follows the fields the
# page's own script reads (module, content, show, id). Times are not confirmed.
_SAMPLE_PAYLOAD = [
    {
        "warnings": [
            {
                "id": "101",
                "module": "H",
                "content": "Heavy rain warning: thundery showers over "
                "<b>northern</b> areas &amp; Woodlands.",
                "show": True,
                "issued_datetime": "2026-12-07 16:30:00",
                "expiry_datetime": "2026-12-07 18:00:00",
            },
            {"id": "102", "module": "Z", "content": "Hidden", "show": False},
        ],
        "advs": [
            {
                "id": "201",
                "module": "R",
                "content": "A magnitude 6.4 earthquake occurred in northern Sumatra.",
                "show": True,
            },
            {"id": "202", "module": "V", "content": "Ash plume.", "show": True},
            {"id": "203", "module": "V", "content": "Second eruption.", "show": True},
            {"id": "204", "module": "D", "content": "High heat stress.", "show": True},
            {"id": "205", "module": "T", "content": "NIL", "show": True},
            "junk",
        ],
    }
]


def test_parse_warnings():
    data = _parse_warnings(_SAMPLE_PAYLOAD)
    assert list(data.advisories) == [
        "Heavy Rain",
        "Earthquake",
        "Volcanic",
        "Haze",
        "Tropical Cyclone",
        "Heat Stress",
    ]
    rain = data.heavy_rain
    assert rain is not None and rain.active is True
    assert rain.text == (
        "Heavy rain warning: thundery showers over northern areas & Woodlands."
    )
    assert rain.issued == datetime(2026, 12, 7, 16, 30, tzinfo=_SGT)
    assert rain.expires == datetime(2026, 12, 7, 18, 0, tzinfo=_SGT)
    assert rain.link == "https://www.weather.gov.sg/warning-heavy-rain/"
    assert data.advisories["Haze"].active is False  # show: false
    assert data.advisories["Tropical Cyclone"].active is False  # "NIL"
    assert data.advisories["Volcanic"].text == "Ash plume. | Second eruption."
    assert data.advisories["Earthquake"].issued is None
    assert [a.category for a in data.active_advisories] == [
        "Heavy Rain",
        "Earthquake",
        "Volcanic",
        "Heat Stress",
    ]
    # No seismic page yet: the magnitude comes from the advisory text.
    assert data.earthquake_magnitude == 6.4


def test_parse_no_warnings():
    data = _parse_warnings([])
    assert len(data.advisories) == 5
    assert data.active_advisories == []
    assert data.heavy_rain is not None and data.heavy_rain.active is False
    assert data.earthquake_magnitude is None
    # An unknown module is kept under its own code.
    odd = _parse_warnings([{"warnings": [{"module": "Q", "content": "New"}]}])
    assert odd.advisories["Q"].active is True
    assert odd.advisories["Q"].link is None


@pytest.mark.parametrize("bad", [{}, None, "x", ["x"]])
def test_parse_bad_payload_raises(bad):
    with pytest.raises(UpdateFailed):
        _parse_warnings(bad)


def test_parse_seismic():
    quake = _parse_seismic(SEISMIC_HTML)
    assert quake is not None
    assert quake.magnitude == 5.1
    assert quake.region == "Savu Sea"
    assert quake.detected == datetime(2026, 12, 7, 1, 33, tzinfo=_SGT)
    assert quake.location == "205 km SSE of Ende, 2429 km ESE of Singapore"
    assert quake.depth_km == 10.0
    assert (quake.latitude, quake.longitude) == (-10.58, 122.3)
    assert quake.assessment == "No reports of tremors. Nil tsunami advisory."


def _seismic_page(seisms: str) -> str:
    return f'if ("most_recent" == str) {{ var seisms = {seisms};'


def test_parse_seismic_edge_cases():
    assert _parse_seismic(_seismic_page("[]")) is None
    assert _parse_seismic(_seismic_page('["x", {"magnitude": "?"}]')) is None
    with pytest.raises(UpdateFailed, match="no earthquake list"):
        _parse_seismic("<html>redesigned</html>")
    with pytest.raises(UpdateFailed, match="not JSON"):
        _parse_seismic(_seismic_page("[{oops}]"))


def _response(status: int = 200, text: str = ""):
    response = AsyncMock()
    response.status = status
    response.text = AsyncMock(return_value=text)
    response.__aenter__ = AsyncMock(return_value=response)
    response.__aexit__ = AsyncMock(return_value=False)
    return response


def _hass():
    hass = MagicMock()

    async def _exec(fn, *args):
        return fn(*args)

    hass.async_add_executor_job = _exec
    return hass


def _session(warnings=_SAMPLE_PAYLOAD, seismic=SEISMIC_HTML):
    session = MagicMock()
    session.post = MagicMock(return_value=_response(text=json.dumps(warnings)))
    session.get = MagicMock(return_value=_response(text=seismic))
    return session


@pytest.mark.asyncio
async def test_coordinator_reads_warnings_and_the_latest_earthquake():
    session = _session()
    coordinator = WeatherWarningsCoordinator(_hass())
    clock = "custom_components.singapore.warning_coordinator.time.monotonic"
    with patch(_PATCH_SESSION, return_value=session), patch(clock, return_value=0):
        data = await coordinator._async_update_data()
    assert session.post.call_args.args[0] == WARNINGS_URL
    assert session.get.call_args.args[0] == SEISMIC_URL
    assert data.heavy_rain.active is True
    # The seismic page wins over the advisory text.
    assert data.earthquake_magnitude == 5.1

    # The seismic page is read at most every 30 minutes...
    with patch(_PATCH_SESSION, return_value=session), patch(clock, return_value=600):
        data = await coordinator._async_update_data()
    assert session.get.call_count == 1
    assert data.latest_earthquake.region == "Savu Sea"

    # ...and a failure there keeps the previous earthquake.
    session.get = MagicMock(side_effect=aiohttp.ClientError("down"))
    with patch(_PATCH_SESSION, return_value=session), patch(clock, return_value=2000):
        data = await coordinator._async_update_data()
    assert data.latest_earthquake.region == "Savu Sea"
    session.get = MagicMock(return_value=_response(text="<html>new</html>"))
    with patch(_PATCH_SESSION, return_value=session), patch(clock, return_value=2100):
        data = await coordinator._async_update_data()
    assert data.latest_earthquake.magnitude == 5.1


@pytest.mark.asyncio
async def test_coordinator_fetch_and_fallback():
    session = _session()
    coordinator = WeatherWarningsCoordinator(_hass())
    with patch(_PATCH_SESSION, return_value=session):
        await coordinator.async_refresh()
        assert coordinator.last_update_success is True
        cached = coordinator.data

        session.post = MagicMock(return_value=_response(status=503))
        await coordinator.async_refresh()
        assert coordinator.last_update_success is True
        assert coordinator.data is cached

        session.post = MagicMock(side_effect=aiohttp.ClientError("down"))
        await coordinator.async_refresh()
        assert coordinator.last_update_success is True
        assert coordinator.data is cached

        session.post = MagicMock(return_value=_response(text="<html>moved</html>"))
        await coordinator.async_refresh()
        assert coordinator.last_update_success is False

        session.post = MagicMock(return_value=_response(text="{}"))
        await coordinator.async_refresh()
        assert coordinator.last_update_success is False


@pytest.mark.asyncio
async def test_coordinator_error_without_cache_fails():
    session = _session()
    session.post = MagicMock(return_value=_response(status=404))
    coordinator = WeatherWarningsCoordinator(_hass())
    with patch(_PATCH_SESSION, return_value=session):
        await coordinator.async_refresh()
        assert coordinator.last_update_success is False

    session.post = MagicMock(side_effect=TimeoutError("timeout"))
    coordinator2 = WeatherWarningsCoordinator(_hass())
    with patch(_PATCH_SESSION, return_value=session):
        await coordinator2.async_refresh()
        assert coordinator2.last_update_success is False


def test_warning_entities():
    data = _parse_warnings(_SAMPLE_PAYLOAD)
    coord = MagicMock()
    coord.data = data
    coord.last_update_success = True

    adv = SingaporeWeatherAdvisoriesSensor(coord, "e1")
    assert adv.unique_id == "e1_weather_advisories"
    assert adv.native_value == 4
    assert adv.extra_state_attributes["active_categories"] == [
        "Heavy Rain",
        "Earthquake",
        "Volcanic",
        "Heat Stress",
    ]

    eq = SingaporeLatestEarthquakeSensor(coord, "e1")
    assert eq.unique_id == "e1_latest_earthquake"
    assert eq.native_value == 6.4
    attrs = eq.extra_state_attributes
    assert "northern Sumatra" in attrs["advisory"]
    assert attrs["url"] == SEISMIC_URL
    assert "region" not in attrs

    # With the seismic page: magnitude and details of the latest earthquake,
    # while the active advisory's text stays the advisory.
    data.latest_earthquake = _parse_seismic(SEISMIC_HTML)
    assert eq.native_value == 5.1
    attrs = eq.extra_state_attributes
    assert "northern Sumatra" in attrs["advisory"]
    assert attrs["region"] == "Savu Sea"
    assert attrs["depth_km"] == 10.0
    assert attrs["latitude"] == -10.58

    # No advisory: the assessment and detection time.
    coord.data = quiet = _parse_warnings([])
    quiet.latest_earthquake = data.latest_earthquake
    attrs = eq.extra_state_attributes
    assert attrs["advisory"] == "No reports of tremors. Nil tsunami advisory."
    assert attrs["issued"] == "2026-12-07T01:33:00+08:00"
    assert attrs["expires"] is None

    rain = SingaporeHeavyRainWarningBinarySensor(coord, "e1")
    assert rain.unique_id == "e1_heavy_rain_warning"
    assert rain.is_on is False
    assert rain.extra_state_attributes["warning"] is None

    coord.data = data
    assert rain.is_on is True
    assert "thundery showers" in rain.extra_state_attributes["warning"]
    assert rain.extra_state_attributes["expires"] == "2026-12-07T18:00:00+08:00"

    coord.data = None
    assert adv.native_value is None
    assert adv.extra_state_attributes == {}
    assert eq.native_value is None
    assert eq.extra_state_attributes == {}
    assert rain.is_on is None
    assert rain.extra_state_attributes == {}
