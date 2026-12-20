"""End-to-end tests that hit live external APIs used by the integration.

Run with:
    pytest tests/test_e2e.py -v -m e2e

Skipped by default in CI (no ``-m e2e`` flag).  These tests are the canary
for upstream payload/markup changes across every external source.
"""

from __future__ import annotations

import asyncio
import json
from unittest.mock import MagicMock, patch

import aiohttp
import pytest

# Skip entire module unless -m e2e is explicitly passed
pytestmark = pytest.mark.e2e


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------

_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (X11; Linux x86_64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/124.0.0.0 Safari/537.36"
    ),
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "en-SG,en;q=0.9",
    "Accept-Encoding": "gzip, deflate, br",
    "Cache-Control": "no-cache",
}

_SP_URL = "https://www.spgroup.com.sg/our-services/utilities/tariff-information"
_COE_URL = (
    "https://data.gov.sg/api/action/datastore_search"
    "?resource_id=d_69b3380ad7e51aff3a7dcc84eba52b8a"
    "&limit=10"
    "&sort=month%20desc%2Cbidding_no%20desc"
)
_WEATHER_URL = "https://api-open.data.gov.sg/v2/real-time/api/two-hr-forecast"
_FOUR_DAY_URL = "https://api-open.data.gov.sg/v2/real-time/api/four-day-outlook"
_WEATHER_READING_URL = "https://api-open.data.gov.sg/v2/real-time/api/air-temperature"
_PSI_URL = "https://api-open.data.gov.sg/v2/real-time/api/psi"
_HOLIDAY_URL = "https://www.mom.gov.sg/employment-practices/public-holidays"
_TRAIN_URL = "https://www.mytransport.sg/trainstatus#"

# Sanity-check bounds: tariffs that fall outside these ranges almost certainly
# indicate a parse error rather than a real rate.
_ELECTRICITY_MIN, _ELECTRICITY_MAX = 10.0, 60.0  # ¢/kWh
_GAS_MIN, _GAS_MAX = 5.0, 50.0  # ¢/kWh
_WATER_MIN, _WATER_MAX = 1.0, 10.0  # SGD/m³
_NETWORK_MIN, _NETWORK_MAX = 1.0, 20.0  # ¢/kWh


async def _async_get_text(url: str, headers: dict | None = None) -> str:
    async with aiohttp.ClientSession() as session:
        async with session.get(
            url, headers=headers, timeout=aiohttp.ClientTimeout(total=30)
        ) as response:
            response.raise_for_status()
            return await response.text()


async def _async_get_json(url: str, headers: dict | None = None) -> dict:
    async with aiohttp.ClientSession() as session:
        async with session.get(
            url, headers=headers, timeout=aiohttp.ClientTimeout(total=30)
        ) as response:
            response.raise_for_status()
            return await response.json()


def _fetch_url_html(url: str) -> str:
    try:
        return asyncio.run(_async_get_text(url, headers=_HEADERS))
    except Exception as err:
        pytest.skip(
            f"Skipping e2e due to external network/proxy error for {url}: {err}"
        )


def _fetch_json(url: str) -> dict:
    try:
        return asyncio.run(_async_get_json(url))
    except Exception as err:
        pytest.skip(
            f"Skipping e2e due to external network/proxy error for {url}: {err}"
        )


# ---------------------------------------------------------------------------
# Live fetch → parse (all external APIs)
# ---------------------------------------------------------------------------


def test_e2e_fetch_and_parse():
    """Fetch the live page and assert the parser returns plausible values."""
    from custom_components.singapore.coordinator import _parse_tariff

    html = _fetch_url_html(_SP_URL)
    assert len(html) > 1000, (
        f"Page suspiciously short ({len(html)} bytes) — likely a bot-block page"
    )

    data = _parse_tariff(html)

    assert _ELECTRICITY_MIN < data.electricity_price < _ELECTRICITY_MAX, (
        f"electricity_price={data.electricity_price} out of expected range "
        f"[{_ELECTRICITY_MIN}, {_ELECTRICITY_MAX}] ¢/kWh"
    )
    assert _NETWORK_MIN < data.network_cost < _NETWORK_MAX, (
        f"network_cost={data.network_cost} out of expected range "
        f"[{_NETWORK_MIN}, {_NETWORK_MAX}] ¢/kWh"
    )
    assert _GAS_MIN < data.gas_price < _GAS_MAX, (
        f"gas_price={data.gas_price} out of expected range "
        f"[{_GAS_MIN}, {_GAS_MAX}] ¢/kWh"
    )
    assert _WATER_MIN < data.water_price < _WATER_MAX, (
        f"water_price={data.water_price} out of expected range "
        f"[{_WATER_MIN}, {_WATER_MAX}] SGD/m³"
    )
    assert data.solar_export_price > 0, "solar_export_price must be positive"
    assert data.quarter in (
        "Q1",
        "Q2",
        "Q3",
        "Q4",
    ), f"quarter={data.quarter!r} not recognised — date parsing may be broken"
    assert data.year >= 2024, f"year={data.year} looks wrong"


def test_e2e_coe_api_fetch_and_parse():
    """Fetch live COE API and assert parser returns a recent exercise."""
    from custom_components.singapore.coe_coordinator import _parse_coe

    payload = _fetch_json(_COE_URL)
    data = _parse_coe(payload)

    assert data.month.count("-") == 1, f"month={data.month!r} has unexpected format"
    assert data.bidding_no in (1, 2), f"bidding_no={data.bidding_no} is invalid"
    assert data.premiums, "Expected at least one COE premium"
    assert all(v > 0 for v in data.premiums.values()), (
        f"Non-positive COE premium found: {data.premiums}"
    )


def test_e2e_weather_forecast_api_fetch_and_parse():
    """Fetch live 2-hour forecast endpoint and assert at least one area forecast."""
    from custom_components.singapore.weather_coordinator import _parse_weather

    payload = _fetch_json(_WEATHER_URL)
    data = _parse_weather(payload)

    assert data.areas, "No forecast areas parsed from data.gov.sg weather payload"
    first_area = next(iter(data.areas.values()))
    assert first_area.area, "Parsed area name is empty"
    assert first_area.condition_text, "Parsed condition text is empty"


def test_e2e_four_day_forecast_api_raw_shape(capsys):
    """Dump the raw four-day-outlook payload so we can see the actual structure."""
    import json

    payload = _fetch_json(_FOUR_DAY_URL)
    with capsys.disabled():
        print("\n=== four-day-outlook raw payload ===")
        print(json.dumps(payload, indent=2)[:4000])
        print("=== end ===\n")


def test_e2e_four_day_forecast_api_fetch_and_parse():
    """Fetch live 4-day outlook endpoint and assert plausible daily forecasts."""
    from custom_components.singapore.weather_coordinator import _parse_four_day

    payload = _fetch_json(_FOUR_DAY_URL)
    entries = _parse_four_day(payload)

    assert entries, "No four-day forecast entries parsed from data.gov.sg payload"
    assert len(entries) <= 5, f"Unexpectedly many entries: {len(entries)}"

    for entry in entries:
        assert entry.condition_text, f"Entry has empty condition_text: {entry}"
        assert entry.date.tzinfo is not None, "date must be timezone-aware"
        if entry.temp_high is not None and entry.temp_low is not None:
            assert 15.0 < entry.temp_low < entry.temp_high < 45.0, (
                f"Temperature range looks wrong: {entry.temp_low}–{entry.temp_high}°C"
            )
        if entry.humidity_high is not None and entry.humidity_low is not None:
            assert 0 <= entry.humidity_low <= entry.humidity_high <= 100, (
                f"Humidity range out of bounds: {entry.humidity_low}–{entry.humidity_high}%"
            )
        if entry.wind_speed_high is not None:
            assert 0 <= entry.wind_speed_high <= 150, (
                f"Wind speed looks wrong: {entry.wind_speed_high} km/h"
            )


def test_e2e_weather_reading_api_shape():
    """Fetch one live reading endpoint and verify expected rows exist."""
    from custom_components.singapore.weather_coordinator import _extract_readings_rows

    payload = _fetch_json(_WEATHER_READING_URL)
    rows = _extract_readings_rows(payload)

    assert rows, "No reading rows parsed from live air-temperature payload"
    assert any("value" in row for row in rows), "No 'value' key found in readings rows"


def test_e2e_psi_api_fetch_and_parse():
    """Fetch live PSI endpoint and assert all regions parse with sane values."""
    from custom_components.singapore.psi_coordinator import PSI_REGIONS, _parse_psi

    payload = _fetch_json(_PSI_URL)
    data = _parse_psi(payload)

    psi = data.readings.get("psi_twenty_four_hourly")
    assert psi, "No 24-hour PSI readings parsed from live payload"
    assert set(psi) == set(PSI_REGIONS), f"Unexpected PSI regions: {sorted(psi)}"
    assert all(0 <= v <= 500 for v in psi.values()), f"PSI out of range: {psi}"
    assert data.national["psi_twenty_four_hourly"] == max(psi.values())
    assert data.timestamp is not None, "PSI payload has no parseable timestamp"


def test_e2e_holiday_page_fetch_and_parse():
    """Fetch live MOM public holiday page and assert holidays parse."""
    from custom_components.singapore.holiday_coordinator import _parse_public_holidays

    html = _fetch_url_html(_HOLIDAY_URL)
    holidays = _parse_public_holidays(html)

    assert holidays, "No holidays parsed from MOM public holidays page"
    assert all(h.name for h in holidays), "Found holiday with empty name"


def test_e2e_moe_school_calendar_fetch_and_parse():
    """Fetch the live MOE calendar and check terms, holidays and exams parse."""
    from custom_components.singapore.school_coordinator import (
        SCHOOL_CALENDAR_URL,
        _parse_school_calendar,
        is_bot_check,
    )

    html = _fetch_url_html(SCHOOL_CALENDAR_URL)
    if is_bot_check(html):
        # moe.gov.sg serves a JavaScript bot check to some datacenter IPs
        # (GitHub Actions among them); the integration treats it as transient.
        pytest.skip("moe.gov.sg answered with its bot check from this network")
    events = _parse_school_calendar(html)
    kinds = {event.kind for event in events}
    assert kinds == {"holidays", "terms", "exams"}, kinds
    assert all(event.name and event.end >= event.start for event in events)


async def _async_post_json(url: str, *, data: dict, headers: dict) -> dict:
    async with aiohttp.ClientSession() as session:
        async with session.post(
            url, data=data, headers=headers, timeout=aiohttp.ClientTimeout(total=30)
        ) as response:
            response.raise_for_status()
            return await response.json(content_type=None)


def test_e2e_train_status_page_fetch_and_parse():
    """Fetch live train status API and assert parser emits overall + per-line status."""
    from custom_components.singapore.train_coordinator import (
        _TRAIN_STATUS_REFERER,
        TRAIN_LINES,
        TRAIN_STATUS_URL,
        _parse_train_status,
    )

    try:
        payload = asyncio.run(
            _async_post_json(
                TRAIN_STATUS_URL,
                data={"serviceName": "LTAGOVTrainServiceAlerts", "param": ""},
                headers={
                    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                    "Accept": "application/json, text/javascript, */*; q=0.01",
                    "X-Requested-With": "XMLHttpRequest",
                    "Referer": _TRAIN_STATUS_REFERER,
                },
            )
        )
    except Exception as err:
        pytest.skip(f"Skipping e2e due to network error: {err}")

    data = _parse_train_status(payload)

    assert data.status in {"normal", "planned", "disruption"}, (
        f"Unexpected network status: {data.status}"
    )
    assert data.line_statuses, "No per-line statuses parsed"
    assert set(data.line_statuses) == set(TRAIN_LINES), "Per-line status keys mismatch"


def test_e2e_traffic_incidents_fetch_and_parse():
    """Fetch live LTA traffic incidents via mytransport.sg and assert parser works."""
    from custom_components.singapore.traffic_incidents_coordinator import (
        _TRAFFIC_INCIDENTS_REFERER,
        TRAFFIC_INCIDENTS_URL,
        _parse_traffic_incidents,
    )

    try:
        payload = asyncio.run(
            _async_post_json(
                TRAFFIC_INCIDENTS_URL,
                data={"serviceName": "TrafficIncidents", "param": ""},
                headers={
                    "Content-Type": "application/x-www-form-urlencoded; charset=UTF-8",
                    "Accept": "application/json, text/javascript, */*; q=0.01",
                    "X-Requested-With": "XMLHttpRequest",
                    "Referer": _TRAFFIC_INCIDENTS_REFERER,
                },
            )
        )
    except Exception as err:
        pytest.skip(f"Skipping e2e due to network error: {err}")

    data = _parse_traffic_incidents(payload)
    for incident in data.incidents:
        assert incident.type
        assert incident.message


def test_e2e_flood_alerts_fetch_and_parse():
    """Fetch live PUB flood alerts and assert the envelope still parses."""
    from custom_components.singapore.flood_coordinator import (
        FLOOD_ALERTS_URL,
        _parse_flood_messages,
    )

    try:
        payload = asyncio.run(_async_get_json(FLOOD_ALERTS_URL))
    except Exception as err:
        pytest.skip(f"Skipping e2e due to network error: {err}")

    messages, latest = _parse_flood_messages(payload)
    assert latest is not None, "No observation timestamps in flood-alerts payload"
    for msg in messages:
        assert msg.msg_type in {"Alert", "Cancel"}, msg.msg_type


def test_e2e_traffic_images_checkpoint_cameras():
    """Fetch live LTA traffic images and assert checkpoint cameras still appear."""
    from custom_components.singapore.traffic_coordinator import (
        TRAFFIC_IMAGES_URL,
        _parse_traffic_images,
    )

    try:
        payload = asyncio.run(_async_get_json(TRAFFIC_IMAGES_URL))
    except Exception as err:
        pytest.skip(f"Skipping e2e due to network error: {err}")

    data = _parse_traffic_images(payload)
    assert data.cameras, "No Woodlands/Tuas checkpoint cameras in traffic-images feed"
    for cam in data.cameras.values():
        assert cam.image_url.startswith("https://"), cam.image_url


def test_e2e_rain_radar_images():
    """Fetch the live NEA radar feed for every range and assert it still parses."""
    from custom_components.singapore.radar_coordinator import (
        RADAR_RANGES,
        RADAR_URL,
        _parse_radar,
    )

    for radar_range in RADAR_RANGES:
        try:
            payload = asyncio.run(_async_get_json(RADAR_URL.format(range=radar_range)))
        except Exception as err:
            pytest.skip(f"Skipping e2e due to network error: {err}")
        image = _parse_radar(payload, radar_range)
        assert image.image_url.startswith("https://"), image.image_url
        assert image.timestamp is not None
        assert image.north is not None and image.south is not None


def test_e2e_rain_radar_nea_basemaps():
    """NEA's rain-areas base maps must still exist at the size the crop assumes."""
    import io

    from PIL import Image

    from custom_components.singapore.radar_image import BASEMAPS

    async def _get_bytes(url: str) -> bytes:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                url, timeout=aiohttp.ClientTimeout(total=30)
            ) as response:
                response.raise_for_status()
                return await response.read()

    expected = {"70km": (853, 479), "240km": (853, 853), "480km": (853, 853)}
    for radar_range, spec in BASEMAPS.items():
        try:
            body = asyncio.run(_get_bytes(spec.url))
        except Exception as err:
            pytest.skip(f"Skipping e2e due to network error: {err}")
        assert Image.open(io.BytesIO(body)).size == expected[radar_range]


def test_e2e_dengue_clusters_download_and_parse():
    """Download the live NEA dengue clusters GeoJSON and assert it parses."""
    from custom_components.singapore.dengue_coordinator import (
        POLL_DOWNLOAD_URL,
        _parse_dengue_geojson,
    )

    try:
        poll = asyncio.run(_async_get_json(POLL_DOWNLOAD_URL))
        file_url = poll["data"]["url"]
        # S3 serves the file as binary/octet-stream, so decode the text manually.
        payload = json.loads(asyncio.run(_async_get_text(file_url)))
    except Exception as err:
        pytest.skip(f"Skipping e2e due to network error: {err}")

    data = _parse_dengue_geojson(payload)
    for cluster in data.clusters:
        assert cluster.locality, "Cluster missing LOCALITY"
        assert cluster.polygons, f"Cluster {cluster.locality} has no geometry"
        assert 1.1 < cluster.latitude < 1.5, cluster.latitude


def test_e2e_lightning_fetch_and_parse():
    """Fetch live NEA lightning observations and assert the envelope still parses."""
    from custom_components.singapore.lightning_coordinator import (
        LIGHTNING_URL,
        _parse_lightning,
    )

    try:
        payload = asyncio.run(_async_get_json(LIGHTNING_URL))
    except Exception as err:
        pytest.skip(f"Skipping e2e due to network error: {err}")

    strikes, latest = _parse_lightning(payload)
    assert latest is not None, "No observation timestamp in lightning payload"
    for strike in strikes:
        assert strike.type in {"cloud_to_ground", "cloud_to_cloud"}, strike.type
        assert 0 < strike.latitude < 3 and 102 < strike.longitude < 106, strike


def _live_json(url: str) -> dict:
    try:
        return asyncio.run(_async_get_json(url))
    except Exception as err:
        pytest.skip(f"Skipping e2e due to network error: {err}")


def test_e2e_hourly_pm25_fetch_and_parse():
    """Fetch live 1-hour PM2.5 and assert every region still has a reading."""
    from custom_components.singapore.psi_coordinator import (
        PM25_ONE_HOUR_KEY,
        PM25_URL,
        PSI_REGIONS,
        _parse_psi,
    )

    data = _parse_psi(_live_json(PM25_URL))
    assert set(data.readings[PM25_ONE_HOUR_KEY]) == set(PSI_REGIONS)
    assert 0 <= data.national[PM25_ONE_HOUR_KEY] < 1000


def test_e2e_wbgt_fetch_and_parse():
    """Fetch live NEA WBGT readings and assert stations still parse."""
    from custom_components.singapore.wbgt_coordinator import (
        HEAT_STRESS_OPTIONS,
        WBGT_URL,
        _parse_wbgt,
    )

    data = _parse_wbgt(_live_json(WBGT_URL))
    assert data.readings, "No WBGT stations"
    for reading in data.readings:
        assert 15 < reading.wbgt < 40, reading
        assert reading.heat_stress in HEAT_STRESS_OPTIONS
        assert 1.1 < reading.latitude < 1.5, reading


def test_e2e_weather_warnings_fetch_and_parse():
    """weather.gov.sg's warning bar answers a JSON list that parses."""
    import json
    import urllib.request

    from custom_components.singapore.warning_coordinator import (
        WARNINGS_URL,
        _parse_warnings,
    )

    request = urllib.request.Request(
        WARNINGS_URL, data=b"", method="POST", headers={"User-Agent": "Mozilla/5.0"}
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            payload = json.loads(response.read())
    except OSError as err:
        pytest.skip(f"Skipping e2e due to network error: {err}")
    data = _parse_warnings(payload)
    assert "Heavy Rain" in data.advisories
    assert "Earthquake" in data.advisories


def test_e2e_latest_earthquake_fetch_and_parse():
    """weather.gov.sg's seismic page still embeds the latest earthquake."""
    from custom_components.singapore.warning_coordinator import (
        SEISMIC_URL,
        _parse_seismic,
    )

    quake = _parse_seismic(_fetch_url_html(SEISMIC_URL))
    # MSS lists the most recent earthquake (magnitude 5+) in the region.
    assert quake is not None
    assert quake.magnitude >= 4
    assert quake.detected is not None


def test_e2e_tide_timings_fetch_and_parse():
    """weather.gov.sg answers this month's and next month's tide tables."""
    import urllib.parse
    import urllib.request
    from datetime import datetime

    from custom_components.singapore.tide_coordinator import (
        _MONTH_NAMES,
        _SGT,
        TIDES_URL,
        _months,
        _parse_tides,
    )

    months = []
    for year, month in _months(datetime.now(_SGT)):
        body = urllib.parse.urlencode(
            {"smt_year": year, "smt_month": _MONTH_NAMES[month - 1]}
        ).encode()
        request = urllib.request.Request(
            TIDES_URL, data=body, headers={"User-Agent": "Mozilla/5.0"}
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                months.append((year, month, response.read().decode()))
        except OSError as err:
            pytest.skip(f"Skipping e2e due to network error: {err}")
    data = _parse_tides(months)
    assert len(data.tides) > 100, len(data.tides)
    assert all(t.state in ("high", "low") for t in data.tides)


def test_e2e_hawker_closures_fetch_and_parse():
    """Fetch NEA's hawker centre closure dates and assert dates still parse."""
    from custom_components.singapore.hawker_coordinator import (
        HAWKER_URL,
        _parse_hawker,
    )

    data = _parse_hawker(_live_json(HAWKER_URL))
    assert len(data.centres) > 100, len(data.centres)
    located = [c for c in data.centres if c.latitude is not None]
    assert len(located) > 100
    # Most centres have at least one dated quarterly cleaning.
    assert sum(1 for c in data.centres if c.closures) > len(data.centres) / 2


def test_e2e_carpark_availability_and_info():
    """Fetch HDB carpark availability + information and join them."""
    from custom_components.singapore.carpark_coordinator import (
        CARPARK_AVAILABILITY_URL,
        CARPARK_INFO_URL,
        LOT_CAR,
        _parse_availability,
        _parse_info,
        nearest_carparks,
    )

    availability, _ = _parse_availability(_live_json(CARPARK_AVAILABILITY_URL))
    info = _parse_info(_live_json(CARPARK_INFO_URL))
    assert len(availability) > 1000, len(availability)
    assert len(info) > 1500, len(info)
    assert sum(1 for c in availability.values() if LOT_CAR in c.lots) > 1000
    # Converted locations land in Singapore, and most live carparks have one.
    for carpark in info.values():
        if carpark.latitude is not None:
            assert 1.2 < carpark.latitude < 1.5, carpark
            assert 103.6 < carpark.longitude < 104.1, carpark
    joined = set(availability) & set(info)
    assert len(joined) > 0.8 * len(availability)
    # Albert Centre's own basement carpark is the nearest to it.
    assert nearest_carparks(info, 1.30106, 103.85412, 1, set(availability)) == ["ACB"]


def test_e2e_taxi_availability_fetch_and_parse():
    """Fetch live taxi positions and assert some are near Raffles Place."""
    from custom_components.singapore.taxi_coordinator import (
        TAXI_AVAILABILITY_URL,
        _parse_taxis,
    )

    data = _parse_taxis(_live_json(TAXI_AVAILABILITY_URL), 1.2840, 103.8514)
    assert data.total > 100, data.total
    assert data.nearest_km is not None and data.nearest_km < 5


def test_e2e_capitaland_carparks_fetch_and_parse():
    """Load the JustPark page, then post for the lots the way the page does."""
    from custom_components.singapore.capitaland_coordinator import (
        CapitaLandCarparkCoordinator,
    )

    async def _fetch():
        hass = MagicMock()
        async with aiohttp.ClientSession(trust_env=True) as session:
            coordinator = CapitaLandCarparkCoordinator(hass)
            with patch(
                "custom_components.singapore.capitaland_coordinator"
                ".async_get_clientsession",
                return_value=session,
            ):
                return await coordinator._async_update_data()

    from homeassistant.helpers.update_coordinator import UpdateFailed

    try:
        data = asyncio.run(_fetch())
    except UpdateFailed as err:
        if isinstance(err.__cause__, (aiohttp.ClientError, TimeoutError)):
            pytest.skip(f"Skipping e2e due to network error: {err}")
        raise
    malls = {site.name for site in data.malls()}
    assert len(malls) >= 5, malls
    assert "Plaza Singapura" in malls
    for site in data.malls():
        assert site.total is None or 0 <= site.available <= site.total * 2, site


def test_e2e_raw_html_debug(capsys):
    """Fetch and print diagnostic info to aid parser debugging.

    Always passes. Run with ``pytest tests/test_e2e.py -v -s -m e2e`` to see output.
    """
    import json
    import re

    from bs4 import BeautifulSoup

    html = _fetch_url_html(_SP_URL)
    soup = BeautifulSoup(html, "html.parser")

    with capsys.disabled():
        print(f"\n=== SP Group page ({len(html)} bytes) ===")

        # __NEXT_DATA__ — the motherlode for Next.js SSR pages
        next_data_tag = soup.find("script", {"id": "__NEXT_DATA__"})
        if next_data_tag and next_data_tag.string:
            try:
                nd = json.loads(next_data_tag.string)
                print("\n--- __NEXT_DATA__ (pretty, first 3000 chars) ---")
                print(json.dumps(nd, indent=2)[:3000])
            except json.JSONDecodeError:
                print("\n--- __NEXT_DATA__ raw (first 3000 chars) ---")
                print(next_data_tag.string[:3000])
        else:
            print("\n[no __NEXT_DATA__ script tag found]")

        # All floats found anywhere in page text, with surrounding context
        page_text = soup.get_text(" ", strip=True)
        floats = re.findall(r"\b\d{1,3}\.\d{1,2}\b", page_text)
        print(f"\n--- floats in page text: {floats[:40]} ---")
        for f in floats[:20]:
            idx = page_text.find(f)
            if idx >= 0:
                ctx = page_text[max(0, idx - 120) : idx + 120]
                print(f"  {f!r:>8}  context: ...{ctx}...")

        # Inline <script> tags that contain tariff-like numbers
        for i, script in enumerate(soup.find_all("script")):
            src = script.string or ""
            if re.search(r"\b(2[0-9]\.\d{2}|3[0-9]\.\d{2})\b", src):
                print(f"\n--- inline script {i} snippet (first 500 chars) ---")
                print(src[:500])

        print("\n=== end of debug ===\n")


def test_e2e_prayer_times_fetch_and_parse():
    """MUIS timetable rows for today and the next days parse into six times."""
    from custom_components.singapore.prayer_coordinator import (
        PRAYERS,
        PrayerTimesCoordinator,
    )

    async def _fetch():
        hass = MagicMock()
        async with aiohttp.ClientSession(trust_env=True) as session:
            coordinator = PrayerTimesCoordinator(hass)
            with patch(
                "custom_components.singapore.prayer_coordinator.async_get_clientsession",
                return_value=session,
            ):
                return await coordinator._async_update_data()

    from homeassistant.helpers.update_coordinator import UpdateFailed

    try:
        data = asyncio.run(_fetch())
    except UpdateFailed as err:
        if isinstance(err.__cause__, (aiohttp.ClientError, TimeoutError)):
            pytest.skip(f"Skipping e2e due to network error: {err}")
        raise
    assert data.days, "no timetable rows"
    times = list(data.days[0].times.values())
    assert len(times) == 6 and times == sorted(times)
    assert set(PRAYERS) <= set(data.days[0].times)


def test_e2e_pump_prices_fetch_and_parse():
    """Caltex, SPC and Shell pages (and Shell's sheet) still parse."""
    from custom_components.singapore.pump_coordinator import PumpPriceCoordinator

    async def _fetch():
        hass = MagicMock()

        async def _executor(func, *args):
            return func(*args)

        hass.async_add_executor_job = _executor
        async with aiohttp.ClientSession(trust_env=True) as session:
            coordinator = PumpPriceCoordinator(hass)
            with patch(
                "custom_components.singapore.pump_coordinator.async_get_clientsession",
                return_value=session,
            ):
                return await coordinator._async_update_data()

    from homeassistant.helpers.update_coordinator import UpdateFailed

    try:
        data = asyncio.run(_fetch())
    except UpdateFailed as err:
        if "ClientError" in str(err) or "Timeout" in str(err):
            pytest.skip(f"Skipping e2e due to network error: {err}")
        raise
    # Every brand parses (one failing alone would be hidden by the others).
    assert set(data.brands) == {"caltex", "spc", "shell"}, data.brands
    for brand, prices in data.brands.items():
        assert "95" in prices.prices, brand
        assert 1 < prices.prices["95"].price < 10, (brand, prices)


def test_e2e_beach_water_quality_fetch_and_parse():
    """NEA's beach page embeds its records and every area maps to a known beach."""
    from custom_components.singapore.beach_coordinator import (
        BEACHES,
        BeachWaterQualityCoordinator,
    )

    async def _fetch():
        hass = MagicMock()

        async def _executor(func, *args):
            return func(*args)

        hass.async_add_executor_job = _executor
        async with aiohttp.ClientSession(trust_env=True) as session:
            coordinator = BeachWaterQualityCoordinator(hass)
            with patch(
                "custom_components.singapore.beach_coordinator.async_get_clientsession",
                return_value=session,
            ):
                return await coordinator._async_update_data()

    from homeassistant.helpers.update_coordinator import UpdateFailed

    try:
        data = asyncio.run(_fetch())
    except UpdateFailed as err:
        if isinstance(err.__cause__, (aiohttp.ClientError, TimeoutError)):
            pytest.skip(f"Skipping e2e due to network error: {err}")
        # NEA's CloudFront WAF answers datacenter IPs (GitHub Actions) with a
        # 202 bot challenge instead of the page; home connections get a 200.
        if "HTTP 202" in str(err):
            pytest.skip(f"Skipping e2e: NEA served a bot challenge ({err})")
        raise
    assert set(data.beaches) == set(BEACHES)
    assert data.week_start is not None
