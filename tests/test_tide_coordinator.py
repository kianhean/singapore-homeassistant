"""Tests for the MSS/NEA tide timings coordinator and sensors."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock, patch

import aiohttp
import pytest
from homeassistant.helpers.update_coordinator import UpdateFailed

from custom_components.singapore.sensor import (
    SingaporeNextTideLevelSensor,
    SingaporeNextTideSensor,
)
from custom_components.singapore.tide_coordinator import (
    TIDES_URL,
    TideCoordinator,
    _months,
    _parse_month,
    _parse_tides,
    _parse_time,
)

_PATCH_SESSION = "custom_components.singapore.tide_coordinator.async_get_clientsession"
_SGT = timezone(timedelta(hours=8))
_FIXTURES = Path(__file__).parent / "fixtures"
# Real answers from weather.gov.sg's sun/moon/tide endpoint (fetched 2026-12-07).
DECEMBER = (_FIXTURES / "mss_tides_2026_12.html").read_text()
JANUARY = (_FIXTURES / "mss_tides_2027_01.html").read_text()


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("5.00 am", (5, 0)),
        ("12.10 am", (0, 10)),
        ("12.10 pm", (12, 10)),
        ("10.54 pm", (22, 54)),
        ("3:48 PM", (15, 48)),
        ("0500", None),
        ("13.00 pm", None),
        ("5.61 am", None),
    ],
)
def test_parse_time(text, expected):
    assert _parse_time(text) == expected


def test_parse_month():
    tides = _parse_month(DECEMBER, 2026, 12)
    assert len(tides) == 120
    first, second = tides[:2]
    assert first.time == datetime(2026, 12, 1, 5, 0, tzinfo=_SGT)
    assert (first.height, first.state) == (2.7, "high")
    assert second.time == datetime(2026, 12, 1, 10, 3, tzinfo=_SGT)
    assert (second.height, second.state) == (1.8, "low")
    # Days with three tides (the fourth falls on the next day) parse too.
    assert sum(1 for t in tides if t.time.day == 2) == 3
    assert {t.time.day for t in tides} == set(range(1, 32))


def test_parse_tides_spans_months_in_order():
    data = _parse_tides([(2027, 1, JANUARY), (2026, 12, DECEMBER)])
    assert len(data.tides) == 240
    assert data.tides == sorted(data.tides, key=lambda t: t.time)

    now = datetime(2026, 12, 31, 23, 30, tzinfo=_SGT)
    nxt = data.next_tide(now)
    assert nxt is not None and nxt.time.year == 2027
    assert (
        data.next_of_state(datetime(2026, 12, 1, 6, 0, tzinfo=_SGT), "low")
        == (data.tides[1])
    )


@pytest.mark.parametrize(
    "html",
    [
        "",
        "<html><body><p>No tables</p></body></html>",
        "<tbody><tr><td>x</td><td>1</td><td>2</td><td>3</td><td>4</td><td>5</td>"
        "<td>6</td><td>5.00 am</td><td>2.7 m</td></tr>"
        "<tr><td>5.00 am</td><td>2.7 m</td><td>H</td></tr></tbody>",
        "<tbody><tr><td>31</td><td>a</td><td>b</td><td>c</td><td>d</td><td>e</td>"
        "<td>noon</td><td>?</td><td>X</td></tr></tbody>",
    ],
)
def test_parse_without_tides_raises(html):
    with pytest.raises(UpdateFailed, match="no tide rows"):
        _parse_tides([(2026, 2, html)])


def test_months():
    assert _months(datetime(2026, 12, 7, tzinfo=_SGT)) == [(2026, 12), (2027, 1)]
    assert _months(datetime(2026, 6, 30, tzinfo=_SGT)) == [(2026, 6), (2026, 7)]


def _response(status: int = 200, text: str = DECEMBER):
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


def _by_month(next_month):
    """Answer December, then whatever ``next_month`` gives for January."""

    def post(url, *, data, timeout):
        assert url == TIDES_URL
        if data["smt_month"] == "December":
            return _response(text=DECEMBER)
        return next_month()

    return post


_DEC_7 = datetime(2026, 12, 7, 9, 0, tzinfo=_SGT)


@pytest.mark.asyncio
async def test_coordinator_reads_this_month_and_next():
    session = MagicMock()
    session.post = MagicMock(side_effect=_by_month(lambda: _response(text=JANUARY)))
    coordinator = TideCoordinator(_hass())
    with (
        patch(_PATCH_SESSION, return_value=session),
        patch(
            "custom_components.singapore.tide_coordinator.datetime", wraps=datetime
        ) as clock,
    ):
        clock.now.return_value = _DEC_7
        data = await coordinator._async_update_data()
    assert len(data.tides) == 240
    assert [c.kwargs["data"] for c in session.post.call_args_list] == [
        {"smt_year": "2026", "smt_month": "December"},
        {"smt_year": "2027", "smt_month": "January"},
    ]


@pytest.mark.parametrize(
    "failure",
    [
        lambda: _response(status=500),
        MagicMock(side_effect=aiohttp.ClientError("down")),
    ],
)
@pytest.mark.asyncio
async def test_next_month_is_soft(failure):
    session = MagicMock()
    session.post = MagicMock(side_effect=_by_month(failure))
    coordinator = TideCoordinator(_hass())
    with (
        patch(_PATCH_SESSION, return_value=session),
        patch(
            "custom_components.singapore.tide_coordinator.datetime", wraps=datetime
        ) as clock,
    ):
        clock.now.return_value = _DEC_7
        data = await coordinator._async_update_data()
    assert len(data.tides) == 120


@pytest.mark.asyncio
async def test_coordinator_fetch_and_fallback():
    session = MagicMock()
    session.post = MagicMock(return_value=_response())
    coordinator = TideCoordinator(_hass())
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

        session.post = MagicMock(return_value=_response(text="<html></html>"))
        await coordinator.async_refresh()
        assert coordinator.last_update_success is False


@pytest.mark.asyncio
async def test_coordinator_error_without_cache_fails():
    session = MagicMock()
    session.post = MagicMock(return_value=_response(status=502))
    coordinator = TideCoordinator(_hass())
    with patch(_PATCH_SESSION, return_value=session):
        await coordinator.async_refresh()
        assert coordinator.last_update_success is False

    session.post = MagicMock(side_effect=TimeoutError("timeout"))
    coordinator2 = TideCoordinator(_hass())
    with patch(_PATCH_SESSION, return_value=session):
        await coordinator2.async_refresh()
        assert coordinator2.last_update_success is False


def test_tide_sensors():
    data = _parse_tides([(2026, 12, DECEMBER)])
    coord = MagicMock()
    coord.data = data

    next_sensor = SingaporeNextTideSensor(coord, "e1")
    level_sensor = SingaporeNextTideLevelSensor(coord, "e1")
    assert next_sensor.unique_id == "e1_next_tide"
    assert level_sensor.unique_id == "e1_next_tide_level"

    with patch(
        "custom_components.singapore.sensor.dt_util.now",
        return_value=datetime(2026, 12, 1, 6, 0, tzinfo=_SGT),
    ):
        # 1 Dec: 5.00 am H 2.7, 10.03 am L 1.8, 3.48 pm H 2.8, 10.54 pm L 0.9
        assert next_sensor.native_value == "low"
        assert level_sensor.native_value == 1.8
        attrs = next_sensor.extra_state_attributes
        assert attrs["height_m"] == 1.8
        assert attrs["next_high_height_m"] == 2.8
        assert len(attrs["upcoming"]) == 8
        assert level_sensor.extra_state_attributes["tide"] == "low"

    coord.data = None
    assert next_sensor.native_value is None
    assert next_sensor.extra_state_attributes == {}
    assert level_sensor.native_value is None
    assert level_sensor.extra_state_attributes == {}
