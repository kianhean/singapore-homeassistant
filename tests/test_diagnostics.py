"""Tests for the diagnostics platform."""

from datetime import date
from unittest.mock import MagicMock

from homeassistant.config_entries import ConfigEntry

from custom_components.singapore import SingaporeData
from custom_components.singapore.beach_coordinator import BeachData
from custom_components.singapore.capitaland_coordinator import (
    CapitaLandData,
    CapitaLandSite,
)
from custom_components.singapore.carpark_coordinator import (
    CarparkAvailability,
    CarparkData,
    LotCount,
)
from custom_components.singapore.dengue_coordinator import DengueData
from custom_components.singapore.diagnostics import (
    async_get_config_entry_diagnostics,
)
from custom_components.singapore.erp_coordinator import ErpData
from custom_components.singapore.ev_charger_coordinator import EvChargerData
from custom_components.singapore.flood_coordinator import FloodAlertData
from custom_components.singapore.fx_coordinator import FxData
from custom_components.singapore.hawker_coordinator import HawkerData
from custom_components.singapore.holiday_coordinator import PublicHoliday
from custom_components.singapore.interest_coordinator import InterestData, InterestRate
from custom_components.singapore.lightning_coordinator import LightningData
from custom_components.singapore.mall_carpark_coordinator import MallCarparkData
from custom_components.singapore.prayer_coordinator import PrayerData
from custom_components.singapore.psi_coordinator import PsiData
from custom_components.singapore.pump_coordinator import PumpPriceData
from custom_components.singapore.radar_coordinator import RadarData
from custom_components.singapore.school_coordinator import SchoolEvent
from custom_components.singapore.taxi_coordinator import TaxiData, TaxiPosition
from custom_components.singapore.tide_coordinator import TideData
from custom_components.singapore.traffic_coordinator import TrafficImagesData
from custom_components.singapore.traffic_incidents_coordinator import (
    TrafficIncidentsData,
)
from custom_components.singapore.train_coordinator import TrainStatusData
from custom_components.singapore.train_crowd_coordinator import TrainCrowdData
from custom_components.singapore.uv_coordinator import UvData
from custom_components.singapore.warning_coordinator import WeatherWarningsData
from custom_components.singapore.wbgt_coordinator import WbgtData


def _coordinator(data, success=True, exc=None):
    coordinator = MagicMock()
    coordinator.data = data
    coordinator.last_update_success = success
    coordinator.last_exception = exc
    return coordinator


async def test_diagnostics_serializes_all_coordinators():
    entry = ConfigEntry()
    entry.runtime_data = SingaporeData(
        tariff=_coordinator(None, success=False, exc=RuntimeError("boom")),
        coe=_coordinator(None),
        weather=_coordinator(None),
        holiday=_coordinator([PublicHoliday(name="New Year", day=date(2026, 1, 1))]),
        train=_coordinator(
            TrainStatusData(status="normal", details="", line_statuses={})
        ),
        psi=_coordinator(PsiData(national={"psi_twenty_four_hourly": 39.0})),
        flood=_coordinator(FloodAlertData()),
        traffic=_coordinator(TrafficImagesData()),
        dengue=_coordinator(DengueData()),
        lightning=_coordinator(LightningData()),
        uv=_coordinator(UvData()),
        radar=_coordinator(RadarData()),
        school=_coordinator(
            [SchoolEvent("Term 1", "terms", date(2026, 1, 2), date(2026, 3, 13))]
        ),
        wbgt=_coordinator(WbgtData()),
        warnings=_coordinator(WeatherWarningsData()),
        tides=_coordinator(TideData()),
        hawker=_coordinator(HawkerData()),
        traffic_incidents=_coordinator(TrafficIncidentsData()),
        fx=_coordinator(FxData(date="2026-11-20", rates={"USD": 1.288444})),
        interest=_coordinator(
            InterestData(
                rates={"sora": InterestRate(1.5526, "2026 Oct", "SORA")},
                data_last_updated="13/11/2026",
            )
        ),
        carpark=_coordinator(
            CarparkData(
                tracked=["BJ55"],
                availability={
                    "BJ55": CarparkAvailability("BJ55", {"C": LotCount(10, 100)})
                },
            )
        ),
        taxi=_coordinator(
            TaxiData(3000, 1, 4, 12, 0.3, None, (TaxiPosition(1.3, 103.8, 0.3),))
        ),
        capitaland=_coordinator(
            CapitaLandData(
                {"BM": CapitaLandSite("BM", "Bedok Mall", "Retail", 39, 264, False)}
            )
        ),
        train_crowd=_coordinator(TrainCrowdData()),
        ev_chargers=_coordinator(EvChargerData()),
        mall_carpark=_coordinator(MallCarparkData()),
        prayer=_coordinator(PrayerData()),
        pump_prices=_coordinator(PumpPriceData()),
        beaches=_coordinator(BeachData(None, None)),
        erp=_coordinator(ErpData(date(2026, 11, 23), [], 35)),
    )

    result = await async_get_config_entry_diagnostics(MagicMock(), entry)

    coordinators = result["coordinators"]
    assert set(coordinators) == {
        "tariff",
        "coe",
        "weather",
        "holiday",
        "train",
        "psi",
        "flood",
        "traffic",
        "dengue",
        "lightning",
        "uv",
        "radar",
        "school",
        "wbgt",
        "warnings",
        "tides",
        "hawker",
        "traffic_incidents",
        "fx",
        "interest",
        "carpark",
        "taxi",
        "capitaland",
        "train_crowd",
        "ev_chargers",
        "mall_carpark",
        "prayer",
        "pump_prices",
        "beaches",
        "erp",
    }
    assert coordinators["tariff"]["last_update_success"] is False
    assert "boom" in coordinators["tariff"]["last_exception"]
    assert coordinators["holiday"]["data"] == [
        {"name": "New Year", "day": date(2026, 1, 1)}
    ]
    assert coordinators["train"]["data"]["status"] == "normal"
    assert coordinators["coe"]["data"] is None
    assert coordinators["psi"]["data"]["national"]["psi_twenty_four_hourly"] == 39.0
    assert coordinators["flood"]["data"]["alerts"] == []
    assert coordinators["dengue"]["data"]["clusters"] == []
    assert coordinators["lightning"]["data"]["strikes"] == []
    assert coordinators["uv"]["data"]["readings"] == []
    assert coordinators["school"]["data"][0]["kind"] == "terms"
    assert coordinators["carpark"]["data"]["availability"]["BJ55"]["lots"] == {
        "C": {"available": 10, "total": 100}
    }
    assert coordinators["taxi"]["data"]["within_1_km"] == 4
    # Taxi positions near home would reveal it: never in diagnostics.
    assert "nearby_taxis" not in coordinators["taxi"]["data"]
    assert coordinators["capitaland"]["data"]["sites"]["BM"]["available"] == 39
    assert result["options"]["disabled_school_events"] == []
