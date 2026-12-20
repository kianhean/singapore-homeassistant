# Singapore Home Assistant Integration

A general-purpose HACS integration for Singapore-specific Home Assistant entities.
The integration domain is `singapore`.

## Structure

```
custom_components/singapore/
├── __init__.py             # Entry setup/teardown; creates and stores coordinators
├── const.py                # DOMAIN, option keys, SOURCES + helpers (enabled_sources, data_gov_headers,
│                           #   scaled_interval); imported by config_flow without pulling in coordinators
├── datagov.py              # Shared per-host data.gov.sg limiter (pacing + host-wide 429 pause/retry)
├── health.py               # SourceHealthMonitor: hourly check, "source_failing_<source>" repair issues
├── entity.py               # SingaporeEntity base, DEVICES (device per source group), ENTITY_SOURCES
├── errors.py               # source_error(): translated UpdateFailed (http_error/fetch_failed/bad_payload)
├── coordinator.py          # SPGroupCoordinator: fetches + parses SP Group tariff page
├── coe_coordinator.py      # CoeCoordinator: fetches COE results from data.gov.sg API
├── holiday_coordinator.py  # PublicHolidayCoordinator: fetches + parses MOM holidays
├── school_coordinator.py   # SchoolCalendarCoordinator: MOE school holidays/terms/exams (moe.gov.sg/calendar)
├── weather_coordinator.py  # SingaporeWeatherCoordinator: 2-hour forecasts + collection 1459 readings
├── train_coordinator.py    # TrainStatusCoordinator: scrapes mytransport.sg MRT/LRT status
├── psi_coordinator.py      # PsiCoordinator: NEA PSI + pollutant readings per region
├── flood_coordinator.py    # FloodAlertCoordinator: PUB flash-flood alerts from data.gov.sg
├── traffic_coordinator.py  # TrafficImagesCoordinator: LTA checkpoint/gateway camera stills (Woodlands/Tuas/Sentosa)
├── traffic_incidents_coordinator.py # TrafficIncidentsCoordinator: LTA traffic incidents from mytransport.sg
├── dengue_coordinator.py   # DengueClusterCoordinator: NEA dengue cluster GeoJSON + distance helpers
├── lightning_coordinator.py # LightningCoordinator: NEA lightning strikes, 30-min rolling window
├── uv_coordinator.py       # UvCoordinator: NEA hourly UV index + exposure bands
├── wbgt_coordinator.py     # WbgtCoordinator: NEA WBGT heat stress per station (nearest home)
├── warning_coordinator.py  # WeatherWarningsCoordinator: MSS warning bar + latest earthquake (weather.gov.sg)
├── tide_coordinator.py     # TideCoordinator: MSS/MPA high/low tide tables (weather.gov.sg)
├── hawker_coordinator.py   # HawkerClosureCoordinator: NEA hawker centre cleaning/works dates
├── carpark_coordinator.py  # CarparkCoordinator: HDB lot availability + carpark info (SVY21→WGS84)
├── taxi_coordinator.py     # TaxiAvailabilityCoordinator: free taxis island-wide, counted near home
├── capitaland_coordinator.py # CapitaLandCarparkCoordinator: CapitaLand JustPark mall lots (opt-in)
├── fx_coordinator.py       # FxCoordinator: ECB daily reference rates → SGD crosses (key-free)
├── interest_coordinator.py # InterestRateCoordinator: MAS SORA/T-bill/SGS yields via SingStat M700071
├── train_crowd_coordinator.py # TrainCrowdCoordinator: LTA DataMall PCDRealTime (opt-in, LTA key)
├── ev_charger_coordinator.py # EvChargerCoordinator: LTA DataMall EV charger availability (opt-in, LTA key)
├── mall_carpark_coordinator.py # MallCarparkCoordinator: LTA DataMall CarParkAvailabilityv2 malls (opt-in, LTA key)
├── prayer_coordinator.py   # PrayerTimesCoordinator: MUIS prayer timetable via data.gov.sg CKAN (opt-in)
├── pump_coordinator.py     # PumpPriceCoordinator: Caltex/SPC/Shell pump prices from their own sites (opt-in)
├── erp_coordinator.py      # ErpCoordinator + charge/next-change logic: bundled ERP rate table (opt-in, no requests)
├── erp_rates.json          # LTA ERP base rates + gantry positions, built by scripts/build_erp_rates.py
├── beach_coordinator.py    # BeachWaterQualityCoordinator: NEA weekly beach Enterococcus bands
├── radar_coordinator.py    # RadarCoordinator: NEA rain radar PNGs (70/240/480 km)
├── radar_image.py          # Pure-Pillow compositing of radar onto NEA base maps (BASEMAPS) + GIF loops
├── basemaps/               # Bundled copies of the radar base maps (fallback when weather.gov.sg fails)
├── sp_account_coordinator.py # SpAccountCoordinator: one per SP e-account subentry (usage, bills, stats)
├── sp_account_sensor.py    # SP e-account sensors built from mapper SensorSpecs (added dynamically)
├── sp_account_insights.py  # Derived SP sensors (always-on, yesterday, costs, projection, vs similar
│                           #   homes, goal remaining, bill status, meter reading window); no HA imports
├── sp_account_calendar.py  # Per-account calendar: bill due dates + meter reading window
├── sp_account/             # Vendored from maci0/home-assistant-sp (MIT, see its LICENSE); no HA imports
│   ├── client.py           # Sync urllib Auth0/Jarvis/Njord client (runs in the executor), MFA, cooldown
│   ├── const.py / models.py / mapper.py / history.py  # constants, dataclasses, specs, statistics
│   └── LICENSE             # Upstream MIT licence: must ship with the vendored code
├── binary_sensor.py        # Binary sensors: public/school holiday today, lightning/flood nearby, in dengue cluster
├── camera.py               # Camera entities (checkpoint traffic cameras + rain radar still/animated)
├── calendar.py             # Calendar entities (public holidays; MOE school holidays/terms/exams;
│                           #   hawker centre closures)
├── event.py                # Event entities: COE new results, MRT/LRT service alerts
├── geo_location.py         # Free taxis within 1 km + live traffic incidents as geo_location entities (Map card markers)
├── weather.py              # Weather entities (one per Singapore forecast area)
├── config_flow.py          # UI config flow (name; single instance), options flow, SP account subentry flow
├── quality_scale.yaml      # Self-assessed HA quality scale rules (hassfest skips it for custom integrations)
├── diagnostics.py          # "Download diagnostics": coordinator status + parsed data
├── sensor.py               # Sensor entities (tariff, COE, weather, PSI, trains, flood, dengue, lightning, UV,
│                           #   heat stress, HDB carparks (added dynamically), taxis)
├── manifest.json           # Integration metadata; beautifulsoup4 dep, single_config_entry, Marketplace
│                           #   categories (local_services, weather_alerts, energy)
├── icons.json              # Icon translations (entity icons live here, not in _attr_icon)
├── strings.json            # Config flow UI strings + entity names + enum state names
└── translations/
    ├── en.json             # English translations (mirrors strings.json)
    ├── ms.json             # Malay: same keys + placeholders (tests/test_translations.py)
    ├── ta.json             # Tamil: same keys + placeholders (tests/test_translations.py)
    └── zh-Hans.json        # Simplified Chinese: same keys + placeholders (tests/test_translations.py)

CHANGELOG.md                     # Release history, newest first; add an entry with every version bump

tests/
├── conftest.py                  # Mocks HA modules so tests run without installing homeassistant
├── test_init.py                 # Domain constant check + async_setup_entry wiring tests
├── test_config_flow.py          # Config flow schema check
├── test_coordinator.py          # SP Group parser unit tests + coordinator HTTP mock tests
├── test_coe_coordinator.py      # COE parser unit tests + coordinator HTTP mock tests
├── test_holiday_coordinator.py  # MOM parser unit tests + coordinator HTTP mock tests
├── test_weather_coordinator.py  # Weather coordinator parser + HTTP mock tests
├── test_train_coordinator.py    # Train status parser + HTTP mock tests
├── test_psi_coordinator.py      # PSI parser, band mapping + HTTP mock tests
├── test_flood_coordinator.py    # Flood alert parser, Alert/Cancel tracking, HTTP mock tests
├── test_traffic_cameras.py      # Traffic images parser, coordinator, camera entity + image cache
├── test_dengue_coordinator.py   # Dengue GeoJSON parser, distance math, coordinator, sensors
├── test_lightning_coordinator.py # Lightning parser, rolling window, coordinator, sensors
├── test_uv_coordinator.py       # UV parser (v1/v2), exposure bands, coordinator, sensors
├── test_wbgt_coordinator.py     # WBGT parser, heat stress bands, nearest station, sensors
├── test_hawker_coordinator.py   # Hawker closure parser (d/m/yyyy, TBC), nearest centres, calendar
├── test_carpark_coordinator.py  # SVY21 conversion, availability/info parsers, nearest/chosen, sensors
├── test_taxi_coordinator.py     # Taxi GeoJSON parser, counts around home, sensors
├── test_capitaland_coordinator.py # JustPark parser (tests/fixtures/capitaland_lots.json), token reuse, sensors
├── test_mall_carpark_coordinator.py # DataMall carpark rows, name/ID matching, nearest, paging, sensors
├── test_prayer_coordinator.py   # MUIS rows (12-hour pre-2026, 24-hour), next prayer, timer, sensors
├── test_pump_coordinator.py     # Caltex/SPC/Shell parsers (tests/fixtures: real trimmed pages + sheet), fallback
├── test_erp_coordinator.py      # Bundled table, charge/next change, zone choice, coordinator staleness, sensors
├── test_beach_coordinator.py    # NEA beach page RSC (tests/fixtures/nea_beach_water_quality.html), worst band, sensors
├── test_sp_account.py           # SP account coordinator, sensors, flow helpers, reload listener
├── test_sp_account_insights.py  # Derived SP sensors, account calendar, peer (similar homes) statistics
├── sp_account/                  # Vendored upstream client/mapper/history tests + recorded fixtures
├── test_radar.py                # Radar parser, per-range fallback, radar camera entity + cache
├── test_binary_sensor.py        # Binary sensors (holidays today, lightning/flood nearby, in dengue cluster)
├── test_calendar.py             # Calendar event and range query tests
├── test_school_calendar.py      # MOE parser (tests/fixtures/moe_calendar.html), calendars, school options
├── test_sensor.py               # Sensor value, unit, attributes, unique_id, None-safety
├── test_weather.py              # Weather entity condition mapping + forecast tests
├── test_diagnostics.py          # Diagnostics serialization
├── test_datagov.py              # Limiter pacing vs the measured limit, 429 pause/retry, API key scoping
├── test_options.py              # Option helpers, sources off, health monitor, event entities
├── test_entity.py               # Entity→source/device mapping, stale entity/device cleanup, device delete
├── test_errors.py               # Translated update errors match strings.json
├── test_sp_account_flow.py      # SP subentry flow (sign-in, MFA, reconfigure) + entry user step
├── test_sp_account_statistics.py # SP statistics import against a fake recorder
├── test_translations.py         # Every translations/*.json mirrors strings.json keys + placeholders
└── test_e2e.py                  # Live scrape tests (run with -m e2e, skipped in CI by default)

tests_ha/                        # Runs against a REAL Home Assistant (no module mocks)
├── conftest.py                  # pytest-homeassistant-custom-component + canned HTTP responses
├── test_integration.py          # Full entry setup/unload, config flow, diagnostics
├── test_options.py              # Options form over HTTP, sources off + reload, API key header, repairs, events
├── test_sp_account.py           # SP subentry flow over HTTP (schema serialization), MFA, repairs
└── test_sp_account_statistics.py # SP Energy statistics land in a real recorder

.github/workflows/tests.yml   # CI: unit tests, real-HA compat matrix, e2e scrape, ruff lint

blueprints/automation/singapore/  # Importable automation blueprints (README "Import" buttons)
tests_ha/test_blueprints.py      # Runs every blueprint in real HA (one test per blueprint, required)
examples/dashboard.yaml          # Built-in-cards dashboard: view 1 = images/hero.jpg (hero.html),
                                 # view 2 "Driving & parking" (HDB, CapitaLand malls, taxis, pump prices; opt-in)
                                 # = images/carparks-taxis.png (carparks.html), view 3 "Daily life" (prayer
                                 # times, beaches) = images/daily-life.png (daily.html); tests_ha checks every
                                 # entity/attribute in it exists
examples/sp_account_dashboard.yaml # SP account dashboard (built-in cards); tests_ha checks every
                                 # entity/statistic in it exists (test_sp_account_statistics.py)
                                 # docs/mockups/sp_account.html mirrors it → images/sp-account-dashboard.png
docs/entities.md                 # Entity reference (every source's entities + attributes), linked from the README
docs/recipes.md                  # Copy-paste automation YAML, linked from the README's Recipes section
docs/mockups/                    # HTML sources for the README images (node build.mjs → images/*.png)
├── fetch_cameras.py             # uv run: pulls real checkpoint stills into docs/mockups/cameras/
└── fetch_radar.py               # uv run: renders real radar (via radar_image.py) into docs/mockups/radar/
```

The README is the landing page (hero, what's inside, setup, options, blueprints, dashboards, FAQ);
text between `<!-- ha-marketplace:exclude-start -->` / `-end -->` (the HACS buttons and install steps)
is shown on GitHub only, not on the HA 2026.12+ Marketplace page, which has its own install button;
a new source gets a row in "What's inside", "Data sources at a glance" and "Data sources", and its
entities go in `docs/entities.md` (README links point at `docs/entities.md#<anchor>`).

README images must only show what Home Assistant really renders from this integration's
entities with built-in cards (no custom cards, invented attributes or reworded states), and
`hero.html` / `carparks.html` / `daily.html` must stay in sync with the three views of
`examples/dashboard.yaml` (mall carparks from LTA DataMall are left out: no live values without
a key) (and `sp_account.html` with `examples/sp_account_dashboard.yaml`). Camera stills are real LTA images,
not illustrations.

Entry data is stored on `entry.runtime_data` as a `SingaporeData` dataclass (not
`hass.data[DOMAIN]`, which is the legacy pattern). Each field is named after its source key
in `const.SOURCES` and is **None when that source is turned off in the options**, so every
platform must check before creating entities:
```python
@dataclass
class SingaporeData:
    tariff: SPGroupCoordinator | None
    coe: CoeCoordinator | None
    weather: SingaporeWeatherCoordinator | None
    holiday: PublicHolidayCoordinator | None
    train: TrainStatusCoordinator | None
    psi: PsiCoordinator | None
    flood: FloodAlertCoordinator | None
    traffic: TrafficImagesCoordinator | None
    dengue: DengueClusterCoordinator | None
    lightning: LightningCoordinator | None
    uv: UvCoordinator | None
    radar: RadarCoordinator | None
    school: SchoolCalendarCoordinator | None
    wbgt: WbgtCoordinator | None
    hawker: HawkerClosureCoordinator | None
    carpark: CarparkCoordinator | None   # opt-in (off by default)
    taxi: TaxiAvailabilityCoordinator | None  # opt-in (off by default)
    capitaland: CapitaLandCarparkCoordinator | None  # opt-in (off by default)
    train_crowd / ev_chargers / mall_carpark: ... | None  # opt-in, need the LTA key
    prayer: PrayerTimesCoordinator | None  # opt-in (off by default)
    erp: ErpCoordinator | None  # opt-in (off by default)
    sp_accounts: dict[str, SpAccountCoordinator]  # keyed by subentry id
    options: dict  # the options this setup used; a change reloads the entry
    def coordinators(self) -> dict[str, DataUpdateCoordinator]: ...  # enabled ones

type SingaporeConfigEntry = ConfigEntry[SingaporeData]
```
Every coordinator takes the config entry (`Coordinator(hass, entry)`) and passes
`config_entry=` to `DataUpdateCoordinator`. This is required, not cosmetic:
`SingleCoordinatorWeatherEntity` uses `coordinator.config_entry` to schedule forecast
updates, and HA otherwise falls back to a deprecated ContextVar lookup.
Platforms read it via `entry.runtime_data.<coordinator>` (see `sensor.py`, `weather.py`,
`calendar.py`). The COE refresh-time unsubscribe callable is registered with
`entry.async_on_unload(unsub_coe)` instead of being stored manually and unsubscribed in
`async_unload_entry`.

## Options flow

`SingaporeOptionsFlow` (Configure button) has five fields; all serializable selectors:

- `sources` — multi-select of `SOURCES` (labels under `selector.sources` in strings.json).
  Stored inverted as `options["disabled_sources"]`, so a source added in a later release is
  on for existing users. **Except `OPT_IN_SOURCES`** (`carpark`, `taxi`: each poll downloads an
  island-wide payload of ~300 KB / ~80 KB for a few local numbers; `capitaland`: scraped from a
  mall operator's website, not open data): those are off by default
  and stored the other way round, as `options["enabled_sources"]` (only when non-empty), never
  in `disabled_sources`. `enabled_sources(entry)` reads both. Empty with no SP subentries is
  rejected (`no_sources`).
- `school_events` — multi-select of `SCHOOL_EVENT_KINDS` (`holidays` / `terms` / `exams`, labels
  under `selector.school_events`), stored inverted as `options["disabled_school_events"]` (only
  when non-empty); `enabled_school_events(entry)` reads it. Each kind is one calendar
  (`school_<kind>`); unticked ones are removed by `async_remove_stale`. Empty while the school
  source is on is rejected (`no_school_events`).
- `api_key` — optional data.gov.sg key, sent as `x-api-key` by `data_gov_headers(entry)` on
  every data.gov.sg request (COE, weather, PSI, flood, traffic, dengue, lightning, UV, radar);
  **never** to SP Group, MOM or mytransport.sg. data.gov.sg answers 200 even for a bogus key,
  so it is not validated. Diagnostics report `has_api_key` only.
- `carparks` — optional text: HDB carpark numbers, comma/space/semicolon separated.
  `carpark_numbers(entry)` normalises them (upper-case, de-duplicated, in order) and
  `options_from_input` stores them as `"BJ55, TM24"` (absent when empty). Empty → the
  `NEAREST_CARPARKS` (3) carparks nearest `hass.config` home that report availability.
  `async_remove_stale` drops carpark sensors whose number left the list (only when a list is
  set: in nearest mode the set isn't known until the first poll).
- `erp_zones` — optional text for the opt-in ERP source: gantry numbers or name/road parts, comma or
  semicolon separated (`erp_zone_terms(entry)`; see "How the ERP Rates Work"). Empty → the nearest
  3 charging zones. Sensors for zones that left the list are dropped by `async_setup_erp_sensors`.
- `polling` — `normal` / `reduced`. Each coordinator passes
  `update_interval=scaled_interval(config_entry, UPDATE_INTERVAL)`; reduced multiplies
  sub-hourly intervals by 3 (daily/6-hourly ones are unchanged).

Saving options fires the update listener; `_async_entry_updated` reloads when
`entry.options != runtime_data.options` (before the SP-subentry check). A new data source
must be added to `SOURCES`, `SOURCE_NAMES`, `_COORDINATORS` in `__init__.py`, a
`SingaporeData` field, `selector.sources.options` in strings.json, a `DEVICES` entry (or an
existing device's `sources`) and `ENTITY_SOURCES` keys in `entity.py`, and use both helpers.

Turning a source off removes its entities and devices on the reload: `async_remove_stale`
(`__init__.py`) maps each registry entry to a source with `entity.entity_source(platform,
translation_key)` and drops a service device once every source in `DEVICES[key].sources` is off
(Weather is shared by weather + radar; NEA by dengue + lightning + UV + WBGT). Devices are looked up
with `dr.async_entries_for_config_entry`: `async_get_device(identifiers=...)` is deprecated in
2026.10 and its replacement doesn't exist in 2025.4. `async_remove_config_entry_device` lets
the user delete any device that is no longer provided. **A new entity's translation key must be
added to `ENTITY_SOURCES`** (`tests/test_entity.py` fails otherwise).

Weather, holidays and trains are the blocking first refreshes (`_BLOCKING_SOURCES`); every
other source loads in the background.

## data.gov.sg rate limits (datagov.py)

Measured 2026-11-15 without a key: `api-open.data.gov.sg` allows ~6 requests per ~10 s per
client **across all endpoints**, then 429s everything for ~10 s. The 429 has no `Retry-After`;
the body says "try again in 10 seconds". `api.data.gov.sg` (v1) didn't throttle 40 in a row.

Every data.gov.sg request (including the CKAN `data.gov.sg/api/action` and v1 `api.data.gov.sg`
hosts used by COE, hawker, carparks and taxis) goes through `data_gov_get(hass, session, url, **kwargs)` (an
`async with` drop-in for `session.get`) or, in the weather coordinator, `_fetch_with_retry(...,
limiter=limiter_for(hass, url))`. One `HostLimiter` per host lives in `hass.data`, shared by
all coordinators:
- `api-open` is paced: burst `_BURST` (2), then one per `_INTERVAL` (3 s), ≤5 per 10 s
  (GCRA: the slot is booked without awaiting, then one sleep). Other hosts aren't paced.
- A 429 (any host) → `retry_seconds()` (Retry-After, else the body's "try again in N
  seconds", else 10 s, cap 60) → `pause()` the **whole host**, retry up to `MAX_RETRIES` (2);
  the last 429 goes back to the caller (transient: last-known data).
- `x-api-key` is stripped for non-data.gov.sg hosts (dengue's file is a presigned S3 URL).
- Tests: `tests/conftest.py` has an autouse fake clock (`datagov_time`: sleeps advance it and
  are recorded); `tests_ha/conftest.py` makes the sleeps no-ops. Don't call `asyncio.sleep`
  for 429s in coordinators; don't add per-coordinator 429 loops.
- `test_startup_burst_stays_under_the_measured_limit` replays startup (13 api-open requests,
  incl. hourly PM2.5 and WBGT) + 30 min of polling
  against that limit; it fails on the earlier, too-fast pacing (burst 3 / 2.5 s), which got a
  live 429.

## Repairs for failing sources

`health.py` checks the enabled coordinators hourly (`async_track_time_interval`). A source
whose `last_update_success` has been False for `FAILING_THRESHOLD` (24 h) gets a
`source_failing_<source>` issue (placeholders `source`, `error`, `issue_tracker`); the next
success, turning the source off, or removing the entry deletes it. Transient network errors
don't trigger it because coordinators serve last-known data through those (see Key
Conventions); it catches parse failures and sources that never loaded.

Create repair issues with `**health.issue_owner(entry_id[, subentry_id])`: it passes
`config_entry_id` (HA 2026.11+) / `config_subentry_id` (2026.12+) only when the running HA's
`async_create_issue` takes them, so HA deletes the issue with the entry or SP subentry; older HA
gets neither (the explicit `async_delete_issue` calls stay for those).

## Event entities

`event.py`: `event.coe_new_results` fires `new_results` once per bidding exercise. It
compares `"{month} #{bidding_no}"` with the `exercise` attribute EventEntity restored, so
results published while HA was down still fire; a fresh install only records the baseline.
`event.mrt_lrt_service_alert` fires `disruption` / `planned` / `resolved` per line from
`train_transitions(previous, current)`; the first poll is only a baseline. Event entities are
on the COE and MRT/LRT devices; names/states under `entity.event` in strings.json.

## Sensors

Entity IDs below are what a **new install** gets: with `_attr_has_entity_name = True`, HA
builds the ID from device name + entity name (e.g. device *Energy* + *Electricity Tariff*
→ `sensor.energy_electricity_tariff`). Installs created before v0.3.0 (the naming
migration) keep their legacy `sensor.singapore_*` IDs because the unique IDs didn't change.
`tests_ha/test_integration.py` asserts the new-install IDs.

### SP Group Utility Tariffs

| Entity ID | Name | Unit | Description |
|-----------|------|------|-------------|
| `sensor.energy_electricity_tariff` | Energy Electricity Tariff | ¢/kWh | Total residential electricity tariff (with GST) |
| `sensor.energy_solar_export_price` | Energy Solar Export Price | ¢/kWh | Tariff minus network costs |
| `sensor.energy_gas_tariff` | Energy Gas Tariff | ¢/kWh | Piped natural gas tariff (with GST) |
| `sensor.energy_water_tariff` | Energy Water Tariff | SGD/m³ | Water tariff, lower residential tier (≤40 m³, with GST) |

### COE Bidding Results

| Entity ID | Name | Unit | Description |
|-----------|------|------|-------------|
| `sensor.coe_category_a` | COE Category A | SGD | Cars ≤1600cc / ≤97kW electric |
| `sensor.coe_category_b` | COE Category B | SGD | Cars >1600cc / >97kW electric |
| `sensor.coe_category_c` | COE Category C | SGD | Goods vehicles and buses |
| `sensor.coe_category_d` | COE Category D | SGD | Motorcycles |
| `sensor.coe_category_e` | COE Category E | SGD | All except motorcycles |

### NEA Realtime Weather Readings (Collection 1459)

| Entity ID | Name | Unit | Description |
|-----------|------|------|-------------|
| `sensor.weather_temperature` | Weather Temperature | °C | Aggregated air temperature |
| `sensor.weather_humidity` | Weather Humidity | % | Aggregated relative humidity |
| `sensor.weather_wind_speed` | Weather Wind Speed | km/h | Aggregated wind speed |
| `sensor.weather_wind_bearing` | Weather Wind Bearing | ° | Aggregated wind direction |
| `sensor.weather_rainfall` | Weather Rainfall | mm | Aggregated rainfall |

### NEA Air Quality / PSI

| Entity ID | Name | Unit | Description |
|-----------|------|------|-------------|
| `sensor.air_quality_psi` | PSI | — (`AQI`) | 24-hour PSI, highest region; `band` + `regions` attributes |
| `sensor.air_quality_psi_<region>` | PSI \<Region\> | — (`AQI`) | Per-region 24-hour PSI; carries `latitude`/`longitude` + every reading for the region (map card) |
| `sensor.air_quality_pm2_5` | PM2.5 | µg/m³ | 24-hour PM2.5, highest region |
| `sensor.air_quality_pm10` | PM10 | µg/m³ | 24-hour PM10, highest region |
| `sensor.air_quality_ozone` | Ozone | µg/m³ | 8-hour max O3, highest region |
| `sensor.air_quality_nitrogen_dioxide` | Nitrogen Dioxide | µg/m³ | 1-hour max NO2, highest region |
| `sensor.air_quality_sulphur_dioxide` | Sulphur Dioxide | µg/m³ | 24-hour SO2, highest region |
| `sensor.air_quality_carbon_monoxide` | Carbon Monoxide | mg/m³ | 8-hour max CO, highest region (no device class: HA 2025.4 CO only accepts ppm) |

### Weather Entities (collection 1456)

One `weather` entity is created per forecast area (e.g. `weather.weather_bedok`; the name is
the raw area via `_attr_name`, under the *Weather* device). Current condition comes from the
area's 2-hour forecast; current temperature/humidity/wind from the collection 1459 readings.
`FORECAST_DAILY` comes from the Singapore-wide 4-day outlook (same for every area);
`FORECAST_HOURLY` from the 24-hour forecast for the area's region (see below).

### Train Status Sensors

| Entity ID | Name | Description |
|-----------|------|-------------|
| `sensor.mrt_lrt_status` | MRT/LRT Status | Overall MRT/LRT network status (`normal` / `planned` / `disruption`) |
| `sensor.mrt_lrt_<line>_status` | MRT/LRT \<Line\> Status | Per-line status for NSL, EWL, NEL, CCL, DTL, TEL, BPLRT, SKLRT, PGLRT |

Train status sensors are `SensorDeviceClass.ENUM` with `options = TRAIN_STATUS_OPTIONS`;
state display names live under `entity.sensor.<key>.state` in `strings.json`, state
icons in `icons.json`. A sensor value outside `options` is an error in HA, so return
`None` rather than ad-hoc strings like `"unknown"`.

Train status data is fetched every **5 minutes** via a POST to the LTA DataMall AEM servlet
(the page itself is JS-rendered and returns only a "Loading…" shell when scraped as HTML).

## Development Setup

No full Home Assistant installation required. Tests mock all HA modules via `conftest.py`.

Run tests with:
```bash
python3 -m pytest tests/ -v -m "not e2e"
```
(Note: `pip install` requires `--break-system-packages` on macOS system Python. Use
`python3 -m pytest` directly — `pytest` binary may not be on PATH.)

## Running Tests

Unit tests (no network, always fast; HA is fully stubbed by `tests/conftest.py`):

```bash
pytest tests/ -v -m "not e2e"
```

Live e2e tests (hit real external APIs — run locally when a scraper may have broken):

```bash
pytest tests/test_e2e.py -v -s -m e2e
```

Real Home Assistant compatibility tests (`tests_ha/`). These catch HA API changes the
stubbed unit tests cannot. Each `pytest-homeassistant-custom-component` release pins an
exact HA version; CI runs the minimum (`0.13.232` → HA 2025.4.0, Python 3.13), current
stable (`0.13.375` → HA 2026.10.4, Python 3.14) and newest (non-blocking) harness:

```bash
uv venv --python 3.14 .venv-ha
uv pip install --python .venv-ha/bin/python pytest-homeassistant-custom-component==0.13.375 "beautifulsoup4>=4.12.3" PyTurboJPEG
.venv-ha/bin/python -m pytest tests_ha -v
```

When bumping the minimum HA version, update `hacs.json` and the "minimum" matrix entry in
`.github/workflows/tests.yml` together. Bump the "stable" entry as new HA releases ship.

With coverage:

```bash
pytest tests/ -v -m "not e2e" --cov=custom_components/singapore --cov-report=term-missing
```

## How the COE Fetcher Works

`coe_coordinator.py` calls the data.gov.sg CKAN API:

```
https://data.gov.sg/api/action/datastore_search
  ?resource_id=d_69b3380ad7e51aff3a7dcc84eba52b8a
  &limit=10
  &sort=month%20desc%2Cbidding_no%20desc
```

The response contains records with fields `month`, `bidding_no`, `vehicle_class`, `quota`,
`bids_success`, and `premium`. The coordinator picks the most recent bidding exercise
(first record's `month` + `bidding_no`) and builds a `CoeData.premiums` dict keyed
by category letter (`"A"`–`"E"`).

The coordinator has `update_interval=None` (no automatic polling). Instead, `__init__.py`
registers an `async_track_time_change` callback that triggers a refresh every day at
**19:30** — after LTA typically publishes bidding results.

## How the SP Group Scraper Works

`coordinator.py` fetches `https://www.spgroup.com.sg/our-services/utilities/tariff-information`
with browser-like headers. The full corpus searched includes visible page text and all
inline `<script>` content (covering both classic HTML and Next.js `__NEXT_DATA__` JSON).

Parsing uses three strategies per value, tried in order:

1. **Banner format** (`_extract_banner_cents_kwh`) — matches SP Group's current layout:
   `"29.72 cents/kWh 27.27 cents/kWh (w/o GST) ELECTRICITY TARIFF"`.
   Always returns the with-GST price (the first value).

2. **Tiered water format** (`_extract_water_tiered`) — matches `"$1.56 or $1.97/m"`.
   Returns the lower residential tier (≤40 m³).

3. **Keyword + float search** (`_extract_by_keywords`) — fallback for classic table
   layouts; scans for a float within 80 non-digit chars of a keyword.

Quarter is inferred from date strings in two formats:
- Full: `"1 January 2025 to 31 March 2025"`
- Abbreviated: `"wef 1 Apr - 30 Jun 26"` (maps via `_MONTH_ABBR_TO_Q`)

Solar export price = total electricity tariff − network costs.

The tariff first refresh runs as a background task (like COE/PSI), so an unreachable
SP Group site (e.g. the TLS handshake failures in issue #44) never blocks integration setup;
the tariff sensors just stay unavailable until a fetch succeeds.

## How the Weather Coordinator Works

`weather_coordinator.py` fetches (every **10 minutes**):

- 2-hour forecast areas from `https://api-open.data.gov.sg/v2/real-time/api/two-hr-forecast`
- realtime readings from collection 1459 endpoints (`air-temperature`, `relative-humidity`,
  `wind-speed`, `wind-direction`, `rainfall`)

HTTP is handled via HA's **`async_get_clientsession`** (the standard aiohttp session managed by
Home Assistant) with manual retry on HTTP 429.  The coordinator uses
`aiohttp.ClientTimeout` for request timeouts and an `asyncio.Semaphore`
(`_READINGS_CONCURRENCY = 2`) to cap parallel readings requests, avoiding 429s
from data.gov.sg.

- `_READINGS_CONCURRENCY = 2` — `asyncio.Semaphore` caps the 5 parallel readings requests
  to 2 in-flight at a time.
- `_fetch_with_retry()` — goes through the shared `datagov` limiter (pacing on api-open,
  host-wide pause + up to 2 retries on 429); see "data.gov.sg rate limits".

Forecast parsing supports both common payload styles:
- `items[0].forecasts` (legacy shape)
- `data.records[0].periods[0].regions` (newer shape)

The 2-hour forecast sets each area entity's current condition. The four-day outlook
(see below) feeds `_async_forecast_daily()`; the 24-hour forecast feeds
`_async_forecast_hourly()`.

### Forecast Subscription Pattern

In HA 2024.3+, weather forecast data is subscription-based. `SingaporeAreaWeatherEntity`
subclasses HA's `SingleCoordinatorWeatherEntity`, which calls `async_update_listeners`
after every coordinator refresh so forecast subscribers (the frontend weather card) get
new data. Implement forecasts as the synchronous `@callback _async_forecast_daily()`;
do not override `_handle_coordinator_update` to push listeners manually.

### Collection 1456 — Other Forecast APIs

Both are integrated: `four-day-outlook` → daily forecasts, `twenty-four-hr-forecast` → hourly:

| Endpoint | Coverage | Periods | Has temp/humidity? |
|----------|----------|---------|-------------------|
| `twenty-four-hr-forecast` | 5 regions (N/S/E/W/central) | ~4 × 6-hour periods | No |
| `four-day-outlook` | Singapore-wide | 4 daily forecasts | Yes (high/low ranges) |

`twenty-four-hr-forecast` (v2: `data.records[0].periods[]` with `timePeriod{start,end}` and
`regions{<region>: {code, text}}`) is parsed into `RegionalForecastPeriod`s. Each 2-hour
area gets a `region` from `_area_regions()`: the nearest PSI region centre
(`DEFAULT_REGION_LOCATIONS`) to the area's `area_metadata[].label_location`. Hourly
forecast = one entry per period that hasn't ended, condition only (NEA gives no per-period
temperature). A non-200 24-hour response is soft (logged, `regional_forecast = None`), like
the four-day outlook.

## Blueprints

`blueprints/automation/singapore/*.yaml` are automation blueprints linked from the README
with my.home-assistant.io import buttons (which point at `main`). Each sets
`homeassistant.min_version` to the minimum supported HA version and takes the notify action
as a text input (default `notify.notify`). Template triggers must read inputs through
`trigger_variables` (plain `variables` are evaluated after the trigger). Blueprints:
lightning_nearby, mrt_line_disruption, flood_alert, haze_purifier, coe_results,
rain_forecast (weather entity turns wet), uv_high, dengue_nearby, holiday_tomorrow
(`calendar.get_events` for tomorrow at a set time), sp_bill (new bill + due-date reminder;
blueprint variables are stored as plain values, so a date must be re-parsed in each template). `tests_ha/test_blueprints.py` loads each one
with `use_blueprint` and drives sensor states, so it runs on every HA version in the CI
matrix; `test_every_blueprint_is_tested` fails if a blueprint has no test.

#### four-day-outlook payload caveat (2026-04-06)

The live `v2/real-time/api/four-day-outlook` payload may arrive in either shape:

- Legacy-ish: `items[0].forecasts[]` with direct daily entries.
- Current nested shape: `data.records[0].forecasts[]`, where each forecast row can include
  `timestamp` and object-style forecast text:
  - `forecast.text` (canonical short condition, e.g. `Thundery Showers`)
  - `forecast.summary` (longer narrative)

Parser guidance used in this repo:

- Prefer per-row `date`; else derive from per-row `timestamp`; else fall back to parent
  `record.date`.
- Prefer `forecast.text` over `forecast.summary` for condition mapping consistency.
- Support both `relative_humidity` and `relativeHumidity` field names.

## How the Train Status Coordinator Works

`train_coordinator.py` POSTs to the AEM/LTA DataMall servlet every **5 minutes**:

```
POST https://www.mytransport.sg/content/ltagov/en/map/train/jcr:content/left-menu/ltaDatamallAPI.ltaDatamallAPI.POST.html
Content-Type: application/x-www-form-urlencoded
X-Requested-With: XMLHttpRequest
Referer: https://www.mytransport.sg/trainstatus#

serviceName=LTAGOVTrainServiceAlerts&param=
```

Response shape: `{ "value": { "Status": int, "AffectedSegments": [...], "Message": [...] } }`
- `AffectedSegments` — real-time disruptions (line is currently down)
- `Message[].Content` — planned/informational notices, format: `"HH:MM-{LINE}-{description}"`

**Do not attempt to scrape the HTML page** — it is fully JS-rendered.

`TrainStatusData` contains:
- `status` — `"normal"`, `"planned"`, or `"disruption"` (overall network)
- `details` — all message content joined with ` | ` (empty string when normal); exposed as `details` attribute on `sensor.mrt_lrt_status`
- `line_statuses` — dict mapping each line name to `"normal"`, `"planned"`, or `"disruption"`

## How the PSI Coordinator Works

`psi_coordinator.py` GETs `https://api-open.data.gov.sg/v2/real-time/api/psi` every
**15 minutes** (matching the data.gov.sg refresh rate). Payload shape (v2):

```
{"code": 0, "data": {"regionMetadata": [{"name": "West", "labelLocation": {...}}],
  "items": [{"timestamp": "...", "readings": {"psi_twenty_four_hourly": {"north": 3, ...}, ...}}]}}
```

- Every numeric reading key is kept in `PsiData.readings[key][region]` (regions:
  north/south/east/west/central; region names are lowercase in `readings`).
- `PsiData.national[key]` = the API's `national` value if present (v1 shape), else the max
  across regions (NEA headlines the highest regional PSI).
- `PsiData.region_locations` comes from `regionMetadata` (names are capitalised there,
  lowercase-matched) with `DEFAULT_REGION_LOCATIONS` fallbacks; the regional PSI sensors
  expose these as `latitude`/`longitude` so they render on HA Map cards.
- A payload with no `psi_twenty_four_hourly` raises `UpdateFailed`.
- The first refresh runs as a background task (like COE) so a PSI outage never blocks
  integration setup.

## How the Flood Alert Coordinator Works

`flood_coordinator.py` GETs `https://api-open.data.gov.sg/v2/real-time/api/weather/flood-alerts`
every **2 minutes** (no API key). Exposed as `sensor.pub_flood_alerts` (state = active
alert count; `alerts` / `locations` attributes).

Payload is CAP-style: `data.records[]` (newest first, ~25 records ≈ last 50 min), each with
`datetime` and `item`. Routine records have empty `readings` and no `msgType`. Alert records
carry `item.identifier`, `item.msgType` (`Alert` / `Cancel`), `item.references`
(`"sender, identifier, sentTime"` of the alert being cancelled) and `readings[]` with
`description`, `area.areaDesc`, `area.circle` (`[lat, lng, broadcast_radius_km]`),
`severity`, `urgency`, `headline`, `instruction`. The full OpenAPI spec is the dataset's
download (`d_f1404e08587ce555b9ea3f565e2eb9a3`).

Because the response only covers a short window, the coordinator keeps **state across polls**
(`self._active`, keyed by identifier): messages are applied oldest-first, an Alert adds,
a Cancel removes any active identifier contained in its `references`. Alerts with no Cancel
are dropped after `ALERT_MAX_AGE` (3 h). The first refresh runs as a background task so a
data.gov.sg 429 can't block setup (same for the traffic, dengue and lightning coordinators).

## How the Traffic Camera Coordinator Works

`traffic_coordinator.py` GETs `https://api.data.gov.sg/v1/transport/traffic-images` every
**2 minutes** (the v2 `api-open` route doesn't exist for this dataset). Payload:
`items[0].cameras[]` with `camera_id`, `image` (JPEG URL on images.data.gov.sg), `timestamp`,
`location`. Only IDs in `CHECKPOINT_CAMERAS` (2701, 2702 Woodlands; 4703, 4713 Tuas) are kept.
The feed sometimes omits cameras (2702 was missing on 2026-11-07), so `camera.py` reports
a camera as unavailable when its ID is absent. `async_camera_image` downloads the JPEG and
caches it until the URL changes.

## How the Dengue Cluster Coordinator Works

`dengue_coordinator.py` downloads dataset `d_dbfabf16158d1b0e1c420627c0819168` (GeoJSON)
every **6 hours**: GET `.../v1/public/api/datasets/{id}/poll-download` → `data.url`
(signed S3 link; if absent, call `initiate-download`), then GET the file. Each feature has
`properties.LOCALITY`, `properties.CASE_SIZE`, and Polygon/MultiPolygon geometry in lon/lat.
`nearest_cluster()` computes the distance from `hass.config` home lat/lon to the nearest
polygon edge (0 if inside; ray casting + local equirectangular projection), which feeds
`sensor.nea_nearest_dengue_cluster`. Zero features is valid (no active clusters).
`_get_json` goes through `data_gov_get` (shared limiter; 429 retried there). While no data has loaded, a failed refresh sets `update_interval` to
`RETRY_INTERVAL` (10 min) instead of waiting the full 6 h; the next success restores it.

## How the Lightning Coordinator Works

`lightning_coordinator.py` GETs `https://api-open.data.gov.sg/v2/real-time/api/weather?api=lightning`
every **2 minutes** (dataset `d_08238953fe0f6dd13f10714ebfbcb9f9`, MSS Lightning Detection
System). Payload: `data.records[]` with `datetime` and `item.readings[]`, each with
`location.latitude` / `location.longitude` (strings), `type` (`G` = cloud-to-ground,
`C` = cloud-to-cloud, mapped via `STRIKE_TYPES`), `text`, and `datetime` (variable fractional
seconds, e.g. `.96+08:00`). No lightning means empty `readings`; a missing `records` list
raises `UpdateFailed`. Coverage extends beyond Singapore (strikes near Batam are common).

Each response only holds the latest observation, so the coordinator keeps a set of
`LightningStrike`s (frozen dataclass, so duplicates across polls collapse) and drops any older
than `STRIKE_WINDOW` (30 min), also on failed polls. `sensor.nea_lightning_strikes` = count in
window; `sensor.nea_nearest_lightning` = haversine km from `hass.config` home to the nearest
strike (`None` when there are none) plus `strikes_within_10_km`. Both sit on the shared *NEA*
device with the dengue sensors (`_nea_device_info` in `sensor.py`).

## How the UV Coordinator Works

`uv_coordinator.py` GETs `https://api-open.data.gov.sg/v2/real-time/api/uv` every
**15 minutes**. NEA publishes one reading per hour from 7 am to 7 pm, ~10 min after the hour.
Payload (v2): `data.records[0].index[{hour, value}]`, newest first; v1 (`items[0].index[{timestamp,
value}]`) is also parsed. `UvData.readings` is today's readings oldest-first (`latest`, `peak`
properties; ties keep the earliest hour). A payload with no `index` list raises `UpdateFailed`;
an empty list is valid. `sensor.nea_uv_index` (unit `UV_INDEX`, measurement) and
`sensor.nea_uv_exposure` (ENUM, `UV_EXPOSURE_OPTIONS`: low/moderate/high/very_high/extreme,
NEA's WHO-based bands via `uv_exposure()`) sit on the shared *NEA* device. First refresh runs
in the background.

## How the SP Group e-account support works

Credit: built on [maci0/home-assistant-sp](https://github.com/maci0/home-assistant-sp) by
Marcel W. Wysocki (MIT). Keep the attribution (README "Credits", `sp_account/LICENSE`, file
headers) when touching this code.

- `sp_account/` is vendored from upstream v1.8.0 with minimal changes (listed in its
  `__init__.py`) so upstream fixes can be diffed in. It must not import Home Assistant
  (`tests/sp_account/test_layering.py`). Its client is synchronous `urllib` and runs via
  `hass.async_add_executor_job`; this is the one deliberate exception to the aiohttp
  convention (rewriting a 2,000-line protocol client was not worth the risk).
- Each e-account is a **config subentry** (`subentry_type = "sp_account"`) of the single
  `singapore` entry, offered by `async_get_supported_subentry_types`. Subentry data holds the
  username and Auth0 tokens, never the password.
- `SpAccountSubentryFlow`: `user` (credentials) → `mfa` when Auth0 says `mfa_required` (TOTP
  preferred, SMS/email OOB otherwise) → subentry. `reconfigure` is the same sign-in form
  (unique id must match).
- No price input (upstream had an "electricity price" option): the cost series is priced from
  the integration's own tariff scrape, `SpAccountCoordinator.electricity_price` =
  `SPGroupCoordinator.data.electricity_price / 100` (¢ → SGD/kWh). `__init__.py` adds a tariff
  coordinator listener that calls `async_tariff_updated()` on each account, which re-imports
  the cost series when the price changed. No tariff yet → the cost series is skipped.
- **Form schemas must be serializable** (upstream issue #21: a bare function validator made HA
  return 500 "Unable to convert schema" when the form loaded). Use selectors / plain types only
  and run custom rules in the step handler, reporting field errors.
  `tests_ha/test_sp_account.py::test_subentry_forms_serialize_over_http` loads every form via
  the HTTP API to guard this.
- `SpAccountCoordinator` polls every 30 min (first refresh in the background). An Auth0
  rejection raises `UpdateFailed` and opens the `sp_account_auth_failed_<subentry_id>` repair
  issue (never `ConfigEntryAuthFailed`, which would reauth the whole entry and take every other
  sensor down); success deletes it. Refreshed tokens are persisted with
  `async_update_subentry`, which fires the entry update listener: `_async_entry_updated`
  reloads only when the set of SP subentries changed, otherwise it calls
  `coordinator.async_subentry_updated()` (new tokens → new client + refresh).
- Energy statistics are imported with `async_add_external_statistics` as
  `singapore:<premise_id>_<key>` (`electricity`, `electricity_cost`, `gas`, `water`,
  `last_bill`). `water` (billed months, m³ only) is ours, not upstream's.
  `unit_class` is only included when the running HA's `StatisticMetaData` has it (2025.4
  rejects it, newer HA warns without it). The poll passes its readings into the import task
  because HA starts tasks eagerly, before `coordinator.data` is set.
- **Insights** (`sp_account_insights.py`): sensors worked out from the same poll, no extra
  requests: always-on power (median of the last 7 full days' lowest half-hour, in W), electricity
  yesterday (once its 23:30 slot is in) and its cost, cost today / this month, projected cost
  (month so far + 7-day daily average for the rest), electricity/water vs similar homes (%),
  Green Goals remaining, bill status (`paid`/`due`/`overdue` from amount due + latest bill's due
  date; payment transactions are deliberately not read) and meter reading window
  (`upcoming`/`open`/`closed` from SMRD `latest_submission_period`). Cost insights need the
  tariff price; `async_tariff_updated` calls `async_update_listeners` so they appear/re-price
  without waiting for the next poll. Enum options are in `INSIGHT_OPTIONS` (SensorSpec has none).
  The coordinator merges them into `sensor_specs` / `spec_for` / `extra_attributes`, cached per
  (data, now, price).
- **Similar homes**: Jarvis charts carry `peer_comparison.{average,efficient}` per billed period;
  the vendored `_parse_utility` keeps them on `PeriodReading` (a listed local change). They are
  imported as monthly state series `singapore:<premise>_{electricity,water}_{monthly,peer_average,
  peer_efficient}` (one row per billing month, value as state and sum, like `last_bill`).
- `sp_account_calendar.py`: one calendar per account (`sp_account_dates`), added when the
  account's data first loads, on the account device: all-day events on each bill's due date and
  a timed event for the meter reading window.
- Sensor translation keys are the mapper keys prefixed with `sp_` (`entity.sensor.sp_*`);
  unique ids are `{entry_id}_sp_{premise_id}_{key}`; entities are added with
  `config_subentry_id`. Diagnostics report SP accounts as flags/counts only (no address,
  account number, premise id, username or tokens).

## How the Heat Stress (WBGT) Coordinator Works

`wbgt_coordinator.py` GETs `https://api-open.data.gov.sg/v2/real-time/api/weather?api=wbgt`
every **15 minutes**. Payload: `data.records[0]` with `datetime` and `item.readings[]`, each with
`station{id, name, townCenter}`, `location{latitude, longitude}` (strings), `wbgt` (string, °C)
and `heatStress` (`Low` / `Moderate` / `High`, lower-cased into `HEAT_STRESS_OPTIONS`; an
unknown value falls back to `heat_stress()`: <31 low, <33 moderate, else high). A missing
readings list raises `UpdateFailed`; an empty one is valid. `sensor.nea_heat_stress_wbgt`
(temperature) and `sensor.nea_heat_stress` (ENUM) use `WbgtData.nearest(home)`, on the *NEA*
device.

## How Hourly PM2.5 Works

NEA publishes no 1-hour PSI (the 3-hour PSI was dropped in 2014); its 1-hour guide is
`pm25_one_hourly` from `https://api-open.data.gov.sg/v2/real-time/api/pm25` (same shape as
PSI v2, so `_parse_psi` reads it). `PsiCoordinator` fetches it after each successful PSI fetch
and merges it into `readings` / `national` under `PM25_ONE_HOUR_KEY`. It is **soft**: a
failed/malformed PM2.5 response keeps the previous hourly readings (or leaves the key out) and
never fails the PSI update. `sensor.air_quality_pm2_5_1_hour` is a `PSI_POLLUTANT_SENSORS`
entry whose `band` attribute is `pm25_band()` (NEA: ≤55 normal, ≤150 elevated, ≤250 high,
else very_high); the regional PSI sensors pick the reading up automatically.

## How the Hawker Centre Closure Coordinator Works

`hawker_coordinator.py` GETs the CKAN `datastore_search` for dataset
`d_bda4baa634dd1cc7a6c7cad5f19e2d68` (`limit=1000`, ~123 centres) every **24 hours** (background
first refresh). Each row has `q{1..4}_cleaningstartdate/enddate` + `remarks_q{n}` and
`other_works_startdate/enddate` + `remarks_other_works`, dates as `d/m/yyyy`; "TBC", "NA",
"nil" are blanks (`_BLANK`). A missing end = one day; swapped dates are put in order. No
records raises `UpdateFailed`. `calendar.hawker_centres_closures` (device *Hawker Centres*)
shows the closures of the `NEAREST_CENTRES` (5) centres nearest home (centres without a
location are skipped), all-day, with HA's exclusive end, the address as `location`.

## How the HDB Carpark Coordinator Works (opt-in)

`carpark_coordinator.py` polls `https://api.data.gov.sg/v1/transport/carpark-availability`
every **5 minutes** (`items[0].carpark_data[]`: `carpark_number`, `update_datetime` in SGT
without offset, `carpark_info[{lot_type C/Y/H, lots_available, total_lots}]`; a lot type listed
twice is summed). It has no location, so the *HDB Carpark Information* CKAN dataset
(`d_23f946fa557947f93a8043bbef41dd09`, ~2,270 rows, `limit=5000`) is read at most once per
`INFO_MAX_AGE` (24 h) for address, type, free/night parking and `x_coord`/`y_coord` in SVY21,
converted by `svy21_to_wgs84()` (SLA transverse Mercator; tested against known locations).
An info failure is soft (warned, retried next poll): chosen carparks still work, nearest mode
just tracks nothing yet. `CarparkData.tracked` = the options list, else the nearest 3 that
appear in the live feed. Sensors (`translation_key="carpark"`, name `{number}`, unique id
`{entry_id}_carpark_{number.lower()}` → `sensor.hdb_carparks_bj55`) are added by
`async_setup_carpark_sensors` from a coordinator listener as numbers appear, like the SP account
sensors. State = car lots available (`lots`); `latitude`/`longitude` attributes for Map cards.

## How the Taxi Availability Coordinator Works (opt-in)

`taxi_coordinator.py` polls `https://api.data.gov.sg/v1/transport/taxi-availability` every
**5 minutes** (GeoJSON, one MultiPoint of `[lon, lat]`, `properties.taxi_count` /
`timestamp`). Positions (thousands) are reduced in the coordinator to counts within 500 m /
1 km / 2 km of `hass.config` home and the nearest distance (`TaxiData`, flat fields so
diagnostics stay small and JSON-safe). `sensor.taxis_available` (total) and
`sensor.taxis_nearby` (within `NEARBY_KM`), device *Taxis*.

The taxis within `NEARBY_KM` also keep their position (`TaxiData.nearby_taxis`, nearest first,
at most `MAX_TAXI_MARKERS` = 50) for `geo_location.py`: one `GeolocationEvent` per taxi
(`source: singapore`, translation key `taxi`, name "Free taxi {number}", state = distance in
km) for a Map card with `geo_location_sources: [singapore]`. LTA gives taxis no id, so the
entities are slots (1 = nearest) that move each poll; surplus slots are removed, new ones added.
Like HA's feed-based geo location entities they have **no unique id**, so they are not in the
entity registry, need no `ENTITY_SOURCES` entry and are not in `tests/test_entity.py`'s platform
sweep. `nearby_taxis` is declared with `metadata={"diagnostics": False}`, which
`diagnostics._serialize` drops: positions around home would reveal it in a public issue.
The map card isn't in `examples/dashboard.yaml` / the README image: CARTO (the tiles HA's map
uses) serves "API KEY REQUIRED" tiles to scripts, so a real map can't be rendered for the mockup.

## How the CapitaLand Mall Carpark Coordinator Works (opt-in)

`capitaland_coordinator.py` polls https://justpark.capitaland.com/Lot-Availability every
**5 minutes**. The page is a Vue app; its lots come from a form POST to
`https://justpark.capitaland.com/AjaxNoAuth/OnHttpPost` with `JData={"DisplayType":"LotAvail",
"LotType":null}` and the headers `X-APIAction: SelectSiteNoAuth/OnSelectSite`, `x-ModID:
FELotAvail` and `__RequestVerificationToken` (the page's hidden input), plus the
`__RequestVerificationToken` cookie the page sets. Without the token/cookie the endpoint answers
an HTML error page. The coordinator loads the page once, keeps the token and cookies (passed as an
explicit `Cookie` header, not via HA's shared cookie jar), and reloads the page once when the POST
stops answering JSON. Answer: `{"HasError": false, "Result": "<JSON string>"}`; each site has
`SiteCode`, `SiteDesc`, `BusinessUnit` (`Retail` = malls; `Commercial` and business parks are
skipped), `LotBalance` / `LotTotal` (strings, `"NA"` / null when not reported) and `IsFull`.
HTTP errors / network errors keep last-known data; a non-JSON answer from a fresh token, a missing
token or `HasError` raise `UpdateFailed`. Sensors (`translation_key="capitaland_carpark"`, name
`{mall}`, unique id `{entry_id}_capitaland_{code.lower()}` → `sensor.capitaland_carparks_bedok_mall`)
are added by `async_setup_capitaland_sensors` as malls with a lot count appear. Not a data.gov.sg
host, so it doesn't go through `datagov.py`. `tests/fixtures/capitaland_lots.json` is a real
answer trimmed to a few sites (unit tests + `tests_ha`).

## How the Mall Carpark Coordinator Works (opt-in, LTA key)

Frasers, Lendlease, Mapletree (VivoCity) and Changi/Jewel publish no live lot counts on their
websites (checked 2026-11-22: Frasers' FRx API only has member carpark-wallet calls; the others
are static rate pages), so other operators' malls come from LTA DataMall instead.
`mall_carpark_coordinator.py` pages through `CarParkAvailabilityv2` (`$skip` in steps of 500,
`MAX_PAGES` 20) every **5 minutes** with `lta_datamall_headers`. Rows (`CarParkID`, `Area`,
`Development`, `Location` = `"lat lon"`, `AvailableLots`, `LotType` C/Y/H, `Agency`) are merged
per `{agency}_{id}` (lower-case: the unique id suffix); HDB rows are skipped. `mall_carparks`
(option, comma/semicolon separated, spaces kept) matches a CarParkID exactly or a part of the
development name (casefolded), in the options' order; empty = the `NEAREST_MALL_CARPARKS` (5)
LTA-agency carparks nearest home. Only tracked carparks are kept in `MallCarparkData`. Sensors
(`translation_key="mall_carpark"`, name `{development}`, unique id `{entry_id}_mall_carpark_{key}`
→ `sensor.mall_carparks_suntec_city`) are added by `async_setup_mall_carpark_sensors` as they
appear. `tests/fixtures/lta_carpark_availability.json` follows DataMall's documented shape but its
values are illustrative (no key was available to record a live answer).

## How the Prayer Times Coordinator Works (opt-in)

`prayer_coordinator.py` reads the *Muslim Prayer Timetable (consolidated)* CKAN dataset
`d_a6a206cba471fe04b62dd886ef5eaf22` (2024 onwards, one row per day, published yearly) with
`filters={"Date": [today, +1, +2]}` (Singapore dates) every **12 hours**, through `data_gov_get`.
Rows before 2026 are 12-hour times **without am/pm** (Zohor `01:10`); `_parse_day` makes each time
later than the previous one in `PRAYER_TIMES` order (+12 h), which reads both formats. No rows
raises `UpdateFailed`. Sensors: `prayer_<key>` (TIMESTAMP, today's time; `date`, `next`
attributes) for the six columns and `next_prayer` (Syuruk, sunrise, excluded; `prayer`
attribute), on the *Prayer Times* device. `_PrayerSensor` schedules
`async_track_point_in_utc_time` at `PrayerData.next_change()` (the next time in the table, or SGT
midnight) so states roll over without a poll.

## How the ERP Rates Work (opt-in)

LTA's `ERPRates` API is gone: DataMall's guide points to a static dataset (`ERP Rates.zip`, a
PDF base-rate table for cars, taxis and light goods vehicles, revised a few times a year), so
nothing is fetched at runtime. `scripts/build_erp_rates.py` (`uv run`, pdfplumber) turns that
PDF plus data.gov.sg's *LTA Gantry (GEOJSON)* (`d_753090823cc9920ac41efaa6530c5893`; a quarter
of its lines carry no gantry number, so some zones have no position) into
`custom_components/singapore/erp_rates.json`: per zone (one column of the table, id =
`g<gantry numbers>`) the non-zero weekday and Saturday bands. **After LTA revises the rates, rerun
it, commit the JSON and bump the version.** `ErpCoordinator` (daily, no network) loads the file
in the executor, picks the tracked zones (`erp_zones` option: gantry numbers or name/road parts,
else the `NEAREST_ERP_ZONES` (3) charging zones nearest home) and raises `UpdateFailed` when the
table is older than `MAX_RATES_AGE` (150 days): the usual `source_failing_erp` repair then
tells users to update. `SingaporeErpSensor` works the charge out from the clock (`ErpZone.charge_at`
/ `next_change`, Singapore time) and a timer rewrites it at the next change or midnight; Sundays
and public holidays (read from the holiday coordinator when that source is on) are free. Sensors
are added by `async_setup_erp_sensors`; zones that left the list are dropped from the registry
there. `tracked` is excluded from diagnostics (it hints where home is). Tests patch the
coordinator's `_today` (and `MAX_RATES_AGE` in `tests_ha`) so the table's age never breaks CI.

## How the Pump Price Coordinator Works (opt-in)

`pump_coordinator.py` reads three companies' own websites every **6 hours** (concurrently):
Caltex's homepage `<fuelprice-content list="...">` (HTML-escaped JSON: `fuelName`, `fuelPrice`,
`discountFuelPrice` as `"SGD 3.600"`; "Last updated: 04 Nov 2026, 1:00 PM"); SPC's
latest-pump-price page (`data-price` after an icon named `pump-prices-levo-95.png` /
`-diesel.png`; "Last updated on 16 Oct 2026 at 1130hrs"); Shell's price board `.model.json`,
whose link to `fuel-price-update-singapore.xlsx` changes per update (sheet 1: A fuel, B listed,
C/D nett prices; read with `zipfile` + ElementTree in the executor; `docProps/core.xml`
modified = updated). `grade_of()` maps names to `GRADES` (`92`, `95`, `98`, `premium` = V-Power,
`diesel`, `premium_diesel`). Per brand: a network error keeps its last prices, a parse failure
drops it (sensors unavailable); no brand at all raises `UpdateFailed`. Esso refuses automated
requests (Akamai 403) and must not be worked around; no official Sinopec site was found.
Devices are one per brand (`pump_<brand>` in `DEVICES`, the only source on several devices;
`test_every_source_has_a_device` allows it); sensors `pump_<grade>` added as they appear →
`sensor.caltex_95`. The default aiohttp User-Agent works for all three. Fixtures are the real
pages trimmed to the price sections; the Shell sheet fixture keeps only workbook parts (the
original's metadata names a Shell employee).

## How the Beach Water Quality Coordinator Works

`beach_coordinator.py` GETs NEA's beach page (`BEACH_PAGE_URL`) every **6 hours**. Since NEA's
December 2026 redesign (Next.js; the old `/api/BeachWaterQuality/GetNeaData/<ts>` answers 404) the
map's data is only in the page's React Server Components stream (`self.__next_f.push([1, "..."])`
scripts): a `"records":[...]` array of 19 areas (`title`, `description`, `theme: beach_quality`,
`weeklyStatus[{date_start, date_end, band}]` newest first, `beachAdvisory[{bandKey, advisoryHeader,
advisoryDescription}]` on the first record (later ones hold `$ref` strings), `geometry` GeoJSON
`[lng, lat]`). `page_payload()` (run in the executor) rebuilds the old API shape: `data[]` = last
three weeks, newest first (`Week` "dd/mm/yyyy - dd/mm/yyyy", `Areas[]` with `Area`, `Description`,
`Banding` `1`/`2`/`3`/`Advisory`, empty or `Grey` = no result); no records raises `UpdateFailed`.
`areas[]` = outline points; `banding` = advisory header/text per band. The 19 areas map to 7
beaches via `BEACHES` patterns (Sentosa = Siloso/Palawan/Tanjong); each beach's state is its
worst area (`BAND_OPTIONS` normal < elevated < high < advisory), centre = mean of its points.
On by default (official NEA, one page every 6 h); sensors (`beach_water_quality`, name `{beach}`,
unique id `{entry_id}_beach_<key>` → `sensor.beaches_east_coast`) added as beaches appear.

## How the Weather Warnings and Tide Coordinators Work (weather.gov.sg)

NEA's December 2026 redesign dropped `/api/Warning/GetAllWarning` and the tide-timings page; both
now link to the Meteorological Service Singapore (MSS) site, a WordPress theme whose pages load
data by **POST**ing to `wp-content/themes/wiptheme/page-functions/*.php`.

`warning_coordinator.py` POSTs (no body) to `functions-ajax-warningbar.php` every **5 minutes**:
JSON `[{"warnings": [...], "advs": [...]}]`, `[]` when quiet. Items have `id`, `module`
(`MODULES`: H heavy rain, R earthquake/tsunami, V volcanic, Z haze, T tropical cyclone, D heat
stress, O other, S notice), `content` (HTML) and `show` (false = hidden, skipped). Only those
fields are confirmed (from the page's script; the bar was empty when this was written), so
`issued`/`expires` are read from a few plausible keys when present. The five categories in
`_ALWAYS_LISTED` are always in `advisories` (inactive when absent), keeping the old categories.
A non-list or non-JSON answer raises `UpdateFailed`. The latest earthquake comes from
`SEISMIC_URL` (the page's `initMap()` embeds `var seisms = [...]` for `"most_recent"`: magnitude,
`detection_datetime` in SGT, region, depth, lat/long, azimuth/distance, assessment), read at most
every `SEISMIC_INTERVAL` (30 min) and **soft**: a failure keeps the previous one.
`sensor.nea_latest_earthquake` = that magnitude, else the one in an active R advisory's text.
Fixture: `tests/fixtures/mss_seismic.html` (real page, trimmed to `initMap()`).

`tide_coordinator.py` POSTs `smt_year=2026&smt_month=December` to
`functions-sun-moon-tide-ajax.php` for this month and next (next is soft) every **24 hours**.
The answer is a `<thead>/<tbody>` fragment: a day's first row has 9 cells (day, sun rise/set,
moon rise/set/fraction, then time `5.00 am`, height `2.7 m`, `H`/`L`), its other tides 3-cell
rows. Year and month come from the request. Fixtures: `tests/fixtures/mss_tides_2026_12.html`,
`mss_tides_2027_01.html` (real answers); `tests_ha` answers the current month empty and next
month with January so the next tide is fixed whatever the date.

## How the Rain Radar Coordinator Works

`radar_coordinator.py` GETs `https://api-open.data.gov.sg/v2/real-time/api/weather-radar-images/{range}`
for each range in `RADAR_RANGES` (`70km`, `240km`, `480km`) every **5 minutes**, sequentially
(data.gov.sg rate-limits bursts). Dataset `d_418e9ac3414fd927b7405631e0a7bc82` (beta); its
OpenAPI spec is the dataset download. Payload: `data.records[0]` with `timestamp` and
`image.url` (presigned S3 PNG, **expires ~20 min** after the call, so the URL changes every poll)
plus `data.boundaryBox` (EPSG:4326 upper-left / lower-right) and `data.projection.center`.

A range whose fetch fails (HTTP error/429, network) keeps its previous `RadarImage`; only when
every range fails with nothing cached does the update fail. A payload with no record/image URL
raises `UpdateFailed` (parse errors propagate). `SingaporeRainRadarCamera` (`camera.py`, on the
*Weather* device) caches its image keyed by capture `timestamp` (+ whether the base map was
used), not URL, because the URL is re-signed on every poll.

The radar PNGs are transparent overlays with no map. `radar_image.py` (Pillow only, no HA
imports, so `docs/mockups/fetch_radar.py` loads it by path) draws every range on a base map:
70 km and 240 km on the ones NEA's rain-areas page used (`base-853.png`, 853 × 479;
`240km-v2.jpg`, 853 × 853), 480 km on MSS's `480km-v2.jpg` (853 × 853). NEA's
copies 404 since its December 2026 redesign; the identical files (checked against our earlier
composites: every differing pixel is rain) are on weather.gov.sg (`BASEMAP_URL`,
`wp-content/themes/wiptheme/assets/img/`), replicating that page: both images at the same width,
top-left aligned. The crop boxes in `BASEMAPS` were found by matching NEA's own overlays to
data.gov.sg's image of the same capture (pixel-exact): NEA's 240 km overlay *is* the full
480 × 480 image; its 70 km overlay is the crop `(83, 193, 300, 313)`; MSS's 480 km overlay is
the full data.gov.sg 480 km image too (checked pixel-identical for one capture). A range without
a `BASEMAPS` entry would serve the bare PNG and be disabled by default
(`_attr_entity_registry_enabled_default`). Base maps are downloaded at runtime (once, retried
after `BASEMAP_RETRY_SECONDS`); until a download succeeds the camera uses the bundled copy in
`basemaps/` (`Basemap.path`, read in the executor). A map that won't draw is dropped
(`_drop_basemap`); a broken bundled copy is not read again (`_bundled_broken`). Composited output is JPEG (`content_type` is set per image). Pillow is a Home
Assistant core dependency, so it isn't in `manifest.json`; it is in `requirements_test.txt`.
### Animated radar

Each range is fetched with `?date=YYYY-MM-DD` (Singapore date, `SGT`): the same endpoint then
returns the day's images newest first (~2 h, 25 records on the first page), each with its own
presigned URL, so `records[0]` is still the latest image and **the loop costs no extra API
call**. `_parse_radar` keeps the records within `ANIMATION_WINDOW` (1 h) of the latest as
`RadarImage.frames` (oldest first, deduplicated by timestamp). Until `_EARLIER_DAY_UNTIL`
after midnight the previous day is fetched too (a failure there is only logged; today's list
may even be empty then). `_now()` exists so tests can pin the clock (`tests/test_radar.py`
pins midday by default).

`SingaporeRainRadarAnimationCamera` (subclass of the still camera, `rain_radar_animation`
translation key, unique id `{entry_id}_rain_radar_animation_{range}`) exists only for ranges
in `BASEMAPS` (all three today). It keeps each frame's overlay bytes keyed by timestamp (one download per new
frame; a failed frame is skipped and retried next request) and rebuilds the GIF only when the
set of frames changes. `animate_radar()` draws every frame like `composite_radar()`, adds the
HH:MM label, and quantizes all frames to one palette built from a half-size stack of the loop
(no flicker, rain colours from any frame kept): ~250 KB (70 km) / ~650 KB (240 km), <1 s.
No base map → no new GIF (the last one is served).

data.gov.sg returns 403 to urllib's default User-Agent (aiohttp's is fine), which is why
`fetch_radar.py` sets one.

### Camera platform test dependency

HA's `camera` component imports `turbojpeg`, which a real HA install provides but the
`pytest-homeassistant-custom-component` harness does not, so `tests_ha` installs
`PyTurboJPEG` explicitly (CI workflow + the local command above).

### MOE School Calendar

`school_coordinator.py` GETs `https://www.moe.gov.sg/calendar` every **24 hours** (first refresh
in the background) and parses it in the executor. The page is server-rendered: each event is a
`tr.fc-list-item` row with ISO `data-start` / `data-end` (no `data-end` = one day), an
`.event-l-title` and an `.event-l-type`. `MOE_EVENT_TYPES` keeps *School holidays*, *School
terms* and *National exams*; *Public holidays* (MOM has them) and *GIRO deductions* are skipped.
No rows at all raises `UpdateFailed` (markup changed). The page shows the current year only.
From datacenter IPs (GitHub Actions) MOE can serve a JavaScript "not a bot" page instead:
`is_bot_check()` spots it and the coordinator treats it as a failed request (last-known data,
`fetch_failed`), and the e2e test skips on it rather than failing CI.
`SingaporeSchoolCalendar` (one per chosen kind, device *School*, unique id
`{entry_id}_school_<kind>`, so `calendar.school_holidays` / `_terms` / `_exams`) turns MOE's
inclusive end date into HA's exclusive one. Titles carry the level ("MK, Primary & Secondary",
"Post-secondary"), so events overlap. `tests/fixtures/moe_calendar.html` holds real rows and
feeds both the unit tests and `tests_ha`.

### Calendar Entity

| Entity ID | Name | Description |
|-----------|------|-------------|
| `calendar.public_holidays` | Public Holidays | Singapore public holiday all-day events (year >= current year) |

Holiday data source: `https://www.mom.gov.sg/employment-practices/public-holidays`

`holiday_coordinator.py` refreshes every 24 hours and parses holiday rows from MOM.

## Adding a New Sensor

### SP Group tariff sensor
1. Add new field(s) to `TariffData` in `coordinator.py`
2. Parse the new value(s) in `_parse_tariff` — use `_extract_banner_cents_kwh` for
   ¢/kWh values or `_extract_by_keywords` as a fallback
3. Add a new sensor class in `sensor.py`, register it in `async_setup_entry`
4. Add tests in `tests/test_sensor.py` and `tests/test_coordinator.py`

### COE sensor
COE sensors are generated automatically for every category in `COE_CATEGORIES` in
`coe_coordinator.py`. To add a new COE-based sensor with different logic, subclass
`CoordinatorEntity[CoeCoordinator]` in `sensor.py` and register it in `async_setup_entry`.

## Brand Assets — Do Not Remove

`custom_components/singapore/brand/` holds the integration's brand images, which Home Assistant
2026.3 and newer loads for a custom integration: `icon.png` (256×256) and `icon@2x.png` (512×512),
`logo.png` (128 high) and `logo@2x.png` (256 high), and `dark_logo.png` / `dark_logo@2x.png` with
white lettering for the dark theme. All are trimmed PNGs on a transparent background, the sizes
`home-assistant/brands` asks for. The `hacs/action` CI check (`.github/workflows/hacs.yaml`) also
validates them locally, as this repo isn't in `home-assistant/brands`, so **do not delete them**:
removing `brand/` fails the `<Validation brands>` check.

The mark is a red disc (Singapore red, `#EF3340`, the little red dot) holding a white house with a
red dot inside; the logo sets it beside "Singapore" and "for Home Assistant" in Inter. It keeps
clear of the flag, the crescent and stars, and the Merlion, whose use is restricted. The sources are
`images/brand/*.svg`: edit them, then run `cd docs/mockups && node build.mjs brand social.html`
(Inter must be installed), which trims each to its drawing at the sizes above, and redraws the
social preview, whose kicker carries the mark. The README's header is `logo@2x.png`, with
`dark_logo@2x.png` on GitHub's dark theme. The red is `--sg-red` in `docs/mockups/ha.css` too.
`custom_components/singapore/images/icon.png` is a copy of `icon@2x.png`.

## Linting and Formatting

After every code change, always run and fix before committing:

```bash
ruff check custom_components/ tests/ tests_ha/ --fix
ruff format custom_components/ tests/ tests_ha/
```

Both commands must exit cleanly — CI will fail otherwise.

## Key Conventions

- All HA I/O must be `async`; use `async_`-prefixed HA helpers
- Use `async_get_clientsession(hass)` for aiohttp — never create a bare `aiohttp.ClientSession`
- All coordinators use `async_get_clientsession(hass)` for aiohttp requests
- Every data.gov.sg request goes through the shared limiter in `datagov.py`
  (`data_gov_get` / `limiter_for`), which paces api-open.data.gov.sg and handles HTTP 429
  for all coordinators at once
- Entity unique IDs must be stable: `{entry_id}_{suffix}`
- Public-source entities subclass `entity.SingaporeEntity[Coordinator]`, set `_device` (a
  `DEVICES` key) and pass the unique-id suffix to `super().__init__(coordinator, entry_id,
  suffix)`; don't build `DeviceInfo` by hand. (SP account entities keep their own per-premise
  device.)
- Raise update errors with `errors.source_error(ERROR_HTTP | ERROR_FETCH | ERROR_PAYLOAD,
  SOURCE_X, ...)`, not a bare `UpdateFailed("...")`, so they are translated.
- Entities use `_attr_attribution` for data credit, and icons come from `icons.json`
  (icon translations) keyed by translation key — do not set `_attr_icon`
- Platforms use `AddConfigEntryEntitiesCallback` (not the legacy `AddEntitiesCallback`)
- Entities use `_attr_has_entity_name = True` with `_attr_translation_key`
  (+ `_attr_translation_placeholders` where dynamic) and `DeviceInfo` (not a raw dict) with
  `entry_type=DeviceEntryType.SERVICE`. Entity strings live under `entity.sensor.<key>` in
  `strings.json`/`translations/en.json`. Unique IDs are unaffected by naming, so existing
  installs keep their entity IDs across the naming migration; new installs get
  device-prefixed IDs (see "Sensors" above).
- Coordinator `_async_update_data()` exception handling: only catch `(aiohttp.ClientError,
  TimeoutError)` and an explicit `UpdateFailed` raised for a bad HTTP status — those fall back
  to last-known data with a warning (transient network resilience). Do **not** catch bare
  `Exception`: a parsing failure (site markup changed, no data found) must raise `UpdateFailed`
  and propagate so the coordinator reports the update as failed and entities go unavailable,
  rather than silently reporting stale data as "successful" forever.
- `coordinator.py` and `holiday_coordinator.py` parse HTML with BeautifulSoup + regex, which is
  blocking; parsing is offloaded via `await hass.async_add_executor_job(_parse_x, html)` rather
  than run inline on the event loop.
- Always bump `custom_components/singapore/manifest.json` `version` for every PR that changes
  shipped integration behavior/code, so merge-to-main release automation can create the next
  GitHub release tag from that version.
- Every version bump also adds an entry at the top of `CHANGELOG.md` (newest first, same
  version and date as the release, one bullet per user-visible change with its PR number:
  Fix / New / Docs). The file consolidates the GitHub release notes; keep it in step with them.
  If the PR changes behaviour the README, `docs/entities.md` or the `site/` microsite describe,
  update those too.
- HACS installs the `singapore.zip` release asset (`hacs.json`: `zip_release` + `filename`),
  which `release.yml` builds with `git archive <tag>:custom_components/singapore` (files at
  the zip root). It feeds the README downloads badge. A release without that asset can't be
  installed via HACS; every `release.yml` run (merge, `workflow_dispatch`, or a release
  published by hand) attaches one, built from its own tag, to any release that lacks it.
- Translations live in `translations/en.json` and must mirror `strings.json`. Other languages
  (`zh-Hans.json`, `ms.json`, `ta.json`) must have exactly the same keys and `{placeholders}`;
  when you add a string, add its translation to every language (`tests/test_translations.py`
  fails otherwise). Non-English translations aren't in HA's `NATIVE_ENTITY_IDS`, so entity IDs
  stay English-derived.
- For quick one-off API/scraping investigations, use `uv run script.py` with inline `# /// script` dependency blocks — avoids venv setup entirely
