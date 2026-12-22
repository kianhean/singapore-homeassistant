# Changelog

All notable changes to this integration, newest first. Each entry mirrors a
[GitHub release](https://github.com/kianhean/singapore-homeassistant/releases); the version
is `custom_components/singapore/manifest.json` `version`. Keep this file in step with every
release (see CLAUDE.md).

## 0.24.3 (2026-12-22)
- Fix: with a data.gov.sg API key, requests are paced to the higher limit the key allows, so
  refreshing a weather entity on demand waits about 4 seconds instead of 18 (#93, fixes #90).
- Docs: what `homeassistant.update_entity` on a weather entity waits for.

## 0.24.2 (2026-12-22)
- Fix: SP accounts without EV charging (Eva) or Tengah district cooling (Frosty) no longer log
  two warnings on every 30-minute poll. A service the account doesn't have is asked again once a
  day, and the diagnostics download lists it under `unavailable_services` (#92, fixes #87).

## 0.24.1 (2026-12-22)
- Fix: no more Home Assistant deprecation warnings for `DeviceInfo['configuration_url']` (stops
  working in HA 2027.12), the `CONCENTRATION_*` unit constants (removed in 2027.8) and removing
  the device of a source you turn off (stops working in 2027.8). Units, entities and history
  stay the same (#91, fixes #88 and #89).

## 0.24.0 (2026-12-20)
- New: `sensor.hawker_centres_nearest_closed_today` and `_tomorrow`, the distance from home to
  the nearest hawker centre or market NEA lists as closed that day (every centre island-wide,
  with the closed ones in a `closed` attribute), so an automation can alert you when one
  nearby is closed for its quarterly cleaning (#86).
- New: *Market closed for cleaning* blueprint, which notifies at a time you choose when a
  hawker centre or market within a distance of home you set is closed today or tomorrow (#86).

## 0.23.1 (2026-12-20)
- Fix: the weather entity's daily forecast now has an entry for today in the evening. NEA's
  4-day outlook starts tomorrow once it's evening, so cards matching today's date found no
  high/low; today is filled from the 24-hour forecast's island-wide block (#83, fixes #79).

## 0.23.0 (2026-12-20)
- Use v2 realtime readings endpoints for the live weather readings (#82).
- New sensor `sensor.weather_max_rainfall_nearby`: the heaviest rainfall among the gauges
  within 3 km of home, since a single gauge often misses a localised shower (#82).

## 0.22.5 (2026-12-20)
- Fix: clear weather after sunset is reported as `clear-night` instead of `sunny` (#81).

## 0.22.4 (2026-12-20)
- Fix: more NEA forecast texts map to weather conditions; unknown wording falls back to its
  keywords (thunder, rain, showers, haze, wind) (#80, thanks @kadnaoui).

## 0.22.3 (2026-12-07)
- Fix: beach water quality works again after NEA's site redesign; data is read from the page's
  React Server Components stream (#75).
- Add the ha.kianhean.com microsite and link it from the README (#72, #73).

## 0.22.2 (2026-11-26)
- Adopt HA 2026.12: Marketplace categories, README Marketplace markers, and repair issues
  tied to the config entry / SP subentry (#71).

## 0.22.1 (2026-11-24)
- Fix: EV chargers read the batch link from DataMall's `value` envelope (#70).
- Docs: slimmer README, with the entity reference and recipes moved to `docs/` (#69).

## 0.22.0 (2026-11-22)
- New (opt-in): pump prices from Caltex, SPC and Shell (#68).
- New: NEA beach water quality, one sensor per beach (#68).

## 0.21.0 (2026-11-22)
- New (opt-in, LTA key): mall carpark availability from LTA DataMall (#67).
- New (opt-in): MUIS prayer times (#67).

## 0.20.0 (2026-11-21)
- New: live LTA traffic incidents as `geo_location` map markers (#62).
- New: key-free FX rates (ECB) and MAS/SingStat interest rate sensors (#63, #66).
- New (opt-in, LTA key): train crowd density and EV charger availability (#65).
- Docs: README screenshots show heavy rain warning, advisories, tide level and incidents (#61).

## 0.19.0 (2026-11-21)
- New: NEA weather warnings and earthquake advisories, tide timings, LTA traffic incidents
  and four more traffic cameras (#60).

## 0.18.0 (2026-11-20)
- New: nearest-station weather readings, binary sensors (holidays, lightning/flood nearby,
  in dengue cluster), Malay and Tamil translations (#59).

## 0.17.0 (2026-11-19)
- New (opt-in): CapitaLand mall carpark availability (#58).

## 0.16.0 (2026-11-19)
- New: heat stress (WBGT), hourly PM2.5 and hawker centre closures (#57).
- New (opt-in): HDB carpark availability and free taxis near home (#57).

## 0.15.0 (2026-11-19)
- New: MOE school calendars (holidays, terms, exams) (#56).
- Stale entities and devices are cleaned up, a shared entity base class, translated update
  errors (#56).

## 0.14.0 (2026-11-17)
- SP account insights: similar homes, always-on power, costs, bill status and meter reading
  window (#55).
- Docs: SP Group account support is spotlighted in the README (#54).

## 0.13.0 (2026-11-15)
- New: animated rain radar loops (last hour) (#53).
- HACS installs from a `singapore.zip` release asset; README badges (#53).

## 0.12.0 (2026-11-15)
- New: options flow, data.gov.sg rate limiting (shared per-host limiter), repair issues for
  failing sources, event entities, five blueprints and Simplified Chinese translations (#52).

## 0.11.0 (2026-11-15)
- New (optional): SP Group e-account support (usage, bills, Energy dashboard statistics),
  built on maci0/home-assistant-sp (#49).
- New brand images (#51).

## 0.10.2, 0.10.1, 0.10.0, 0.9.1 (2026-11-13)
- Release-pipeline tags only; no code changes beyond 0.9.0.

## 0.9.0 (2026-11-13)
- New: UV index sensors, automation blueprints and an hourly forecast (#47, #48).

## 0.8.1 / 0.7.2 (2026-11-13)
- Fix: an unreachable SP Group site no longer blocks setup (#45, fixes #44).
- Docs: README overhaul with hero dashboard, recipes and real camera stills; fixed dengue
  icon (#46).

## 0.8.0 (2026-11-09)
- New: NEA lightning sensors (#43).
- Fix: dengue download answering HTTP 201 (#43).

## 0.7.1 / 0.6.1 (2026-11-09)
- Fix: HTTP 429 retry in the dengue coordinator (#42).

## 0.7.0 / 0.6.0 (2026-11-07 – 2026-11-09)
- New: PUB flood alerts, checkpoint traffic cameras (Woodlands, Tuas) and NEA dengue
  clusters (#41).

## 0.5.0 (2026-10-02)
- New: NEA PSI air quality sensors with per-region map markers (#39).

## 0.4.0 (2026-10-02)
- Modernised for current Home Assistant and tested against a real HA (#38).

## 0.3.0 (2026-07-10)
- Fix runtime bugs and move to current HA patterns: device-prefixed entity IDs for new
  installs (existing installs keep theirs) (#35).

## 0.2.6 (2026-06-22)
- Switch HTTP from niquests to aiohttp (#34); manual HACS install instructions (#21).

## 0.2.5, 0.2.4 (2026-04-08)
- Maintenance releases.

## 0.2.3, 0.2.2 (2026-04-06)
- Assorted fixes (#20, #18).

## 0.2.1 (2026-04-06)
- Hourly forecast hidden until supported; fix four-day outlook parsing (#17).

## 0.1.0 (2026-04-06)
- Fix: forecast spinner, by calling `async_update_listeners` on coordinator updates (#15).

## 0.0.9 (2026-04-05)
- Fix: 429 rate limiting in the weather coordinator (#14).

## 0.0.8 (2026-04-05)
- Better performance, reliability and input validation (#13).

## 0.0.7 (2026-04-05)
- Fix: train-status parsing for planned-disruption phrasing (#12).

## 0.0.6 (2026-04-05)
- New: per-line MRT/LRT status sensors; coordinators serve cached data on fetch failures (#11).

## 0.0.5 (2026-04-05)
- New: NEA 2-hour weather (#8), MRT/LRT train status (#9) and public holidays calendar (#10).

## 0.0.4 (2026-04-05)
- Fix: COE API rate limits no longer block setup (#7).

## 0.0.3 (2026-04-04)
- New: COE bidding results sensors, categories A–E (#6).

## 0.0.2 (2026-04-04)
- Fix: `device_class=None` set explicitly to avoid HA unit validation warnings (#4).

## 0.0.1 (2026-04-04)
- Initial release: SP Group electricity tariff (#3).
