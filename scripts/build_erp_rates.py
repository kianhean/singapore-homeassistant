# /// script
# requires-python = ">=3.12"
# dependencies = ["pdfplumber"]
# ///
"""Build custom_components/singapore/erp_rates.json from LTA's published ERP rates.

LTA no longer serves ERP rates through an API: DataMall's guide points to a static
dataset, ``ERP Rates.zip``, whose PDF is the base rate table for cars, taxis and light
goods vehicles. Run this after LTA revises the rates (a few times a year), commit the
JSON and bump the integration's version:

    uv run scripts/build_erp_rates.py

Inputs (both public, no key):
- LTA DataMall "ERP Rates" zip (the PDF: one column per gantry group, one row per
  time band, weekday and Saturday charges for the Orchard Cordon and rest of the CBD,
  weekday charges for arterial roads and expressways).
- data.gov.sg "LTA Gantry (GEOJSON)" (d_753090823cc9920ac41efaa6530c5893): gantry
  lines, matched to the PDF's gantry numbers for a position per zone. About a quarter
  of the lines carry no gantry number, so a zone can end up without a position.

The output keeps only the non-zero time bands of each zone. Everything else is free.
"""

from __future__ import annotations

import io
import json
import re
import sys
import urllib.request
import zipfile
from pathlib import Path

import pdfplumber

RATES_URL = (
    "https://datamall.lta.gov.sg/content/dam/datamall/datasets/Facts_Figures/"
    "Traffic_and_Trips/ERP%20Rates.zip"
)
GANTRY_API = (
    "https://api-open.data.gov.sg/v1/public/api/datasets/"
    "d_753090823cc9920ac41efaa6530c5893/poll-download"
)
OUT = (
    Path(__file__).resolve().parent.parent
    / "custom_components"
    / "singapore"
    / "erp_rates.json"
)
_USER_AGENT = {"User-Agent": "singapore-homeassistant-erp-builder"}
_MONTHS = {
    m: i
    for i, m in enumerate(
        "Jan Feb Mar Apr May Jun Jul Aug Sep Oct Nov Dec".split(), start=1
    )
}


def _get(url: str) -> bytes:
    request = urllib.request.Request(url, headers=_USER_AGENT)
    with urllib.request.urlopen(request, timeout=60) as response:  # noqa: S310
        return response.read()


def _clean(text: str | None) -> str:
    """Collapse a header cell's line breaks ("Shenton Way-\\nChinatown")."""
    joined = re.sub(r"(?<=\w)-\s*\n\s*", "-", text or "")
    return " ".join(joined.split())


def _numbers(text: str) -> list[int]:
    return [int(n) for n in re.findall(r"\d+", text)]


def _forward_fill(row: list[str | None]) -> list[str]:
    filled, last = [], ""
    for cell in row:
        if cell and cell.strip():
            last = _clean(cell)
        filled.append(last)
    return filled


def parse_pdf(pdf_bytes: bytes) -> tuple[str, list[dict]]:
    """The effective date (ISO) and one zone per (area, name) column."""
    zones: dict[tuple[str, str], dict] = {}
    refer: dict[str, dict] = {}
    effective = ""
    with pdfplumber.open(io.BytesIO(pdf_bytes)) as pdf:
        for page in pdf.pages:
            for table in page.extract_tables():
                first = _clean(table[0][0])
                if match := re.search(
                    r"With Effect From (\d+) (\w{3})\w* (\d{4})", first
                ):
                    day, month, year = match.groups()
                    effective = f"{year}-{_MONTHS[month]:02d}-{int(day):02d}"
                if first.startswith("BASE ERP RATE TABLE"):
                    _read_rate_table(table, zones)
                elif first.startswith("Refer #"):
                    refer[first.split("#")[1].rstrip(":")] = _read_refer(table)
    if not effective or not zones:
        sys.exit("Could not read the rate table: has LTA changed the PDF's layout?")
    for zone in zones.values():
        for ref in zone.pop("refer"):
            zone["gantries"] += refer[ref]["gantries"]
            zone["locations"] += refer[ref]["locations"]
        zone["gantries"] = sorted(set(zone["gantries"]))
        zone["locations"] = list(dict.fromkeys(zone["locations"]))
    return effective, list(zones.values())


def _read_refer(table: list[list[str | None]]) -> dict:
    gantries, locations = [], []
    for number, location in table[2:]:
        if number and number.strip().isdigit():
            gantries.append(int(number))
            locations.append(_clean(location))
    return {"gantries": gantries, "locations": locations}


def _read_rate_table(table: list[list[str | None]], zones: dict) -> None:
    head = next(i for i, row in enumerate(table) if _clean(row[0]) == "Time")
    names = [_clean(cell) for cell in table[head]]
    numbers = [_clean(cell) for cell in table[head + 1]]
    areas = days = None
    for row in table[1:head]:
        labels = _forward_fill(row)
        if any("Weekdays" in label or "Saturdays" in label for label in labels):
            days = labels
        elif any(label for label in labels):
            areas = labels
    assert areas and days, "area/day header rows not found"
    columns = []
    for col in range(1, len(names)):
        key = (areas[col], names[col])
        zone = zones.setdefault(
            key,
            {
                "name": names[col],
                "area": areas[col],
                "gantries": [],
                "locations": [],
                "refer": [],
                "weekday": [],
                "saturday": [],
            },
        )
        if "Weekdays" in days[col]:
            day = "weekday"
            if match := re.fullmatch(r"Refer to (\d+)", numbers[col]):
                zone["refer"].append(match.group(1))
            else:
                zone["gantries"] += _numbers(numbers[col])
        else:
            day = "saturday"
        columns.append((col, zone[day]))
    for row in table[head + 2 :]:
        band = re.fullmatch(r"(\d\d:\d\d)\s*-\s*(\d\d:\d\d)", _clean(row[0]))
        if not band:
            continue
        for col, bands in columns:
            if charge := re.fullmatch(r"\$(\d+(?:\.\d+)?)", _clean(row[col])):
                value = float(charge.group(1))
                start, end = band.groups()
                if bands and bands[-1][1] == start and bands[-1][2] == value:
                    bands[-1][1] = end
                else:
                    bands.append([start, end, value])


def gantry_positions(geojson: dict) -> dict[int, tuple[float, float]]:
    """Mean (lat, lon) of each numbered gantry's lines (a gantry can have several)."""
    points: dict[int, list[tuple[float, float]]] = {}
    for feature in geojson["features"]:
        description = feature["properties"].get("Description", "")
        match = re.search(r"GNTRY_NUM</th>\s*<td>\s*(\d+)\s*</td>", description)
        coords = feature["geometry"]["coordinates"]
        if not match or not coords:
            continue
        lon = sum(c[0] for c in coords) / len(coords)
        lat = sum(c[1] for c in coords) / len(coords)
        points.setdefault(int(match.group(1)), []).append((lat, lon))
    return {
        number: (
            sum(p[0] for p in pts) / len(pts),
            sum(p[1] for p in pts) / len(pts),
        )
        for number, pts in points.items()
    }


def main() -> None:
    archive = zipfile.ZipFile(io.BytesIO(_get(RATES_URL)))
    pdf_name = next(n for n in archive.namelist() if n.lower().endswith(".pdf"))
    effective, zones = parse_pdf(archive.read(pdf_name))

    link = json.loads(_get(GANTRY_API))["data"]["url"]
    positions = gantry_positions(json.loads(_get(link)))

    output = []
    for zone in zones:
        known = [positions[n] for n in zone["gantries"] if n in positions]
        area = zone["area"]
        kind = (
            "cordon"
            if "Cordon" in area
            else "expressway"
            if "Expressway" in area
            else "arterial"
        )
        entry = {
            # Gantry numbers outlast LTA rewording a column's heading.
            "id": "g" + "_".join(str(n) for n in zone["gantries"]),
            "name": zone["name"],
            "kind": kind,
            "gantries": zone["gantries"],
        }
        if zone["locations"]:
            entry["locations"] = zone["locations"]
        if known:
            entry["latitude"] = round(sum(p[0] for p in known) / len(known), 5)
            entry["longitude"] = round(sum(p[1] for p in known) / len(known), 5)
        entry["weekday"] = zone["weekday"]
        entry["saturday"] = zone["saturday"]
        output.append(entry)
    ids = [z["id"] for z in output]
    assert len(ids) == len(set(ids)), "zone ids are not unique"

    OUT.write_text(
        json.dumps(
            {"effective_from": effective, "source": RATES_URL, "zones": output},
            indent=1,
            ensure_ascii=False,
        )
        + "\n",
        encoding="utf-8",
    )
    located = sum("latitude" in z for z in output)
    print(f"{OUT}: {len(output)} zones from {effective}, {located} with a position")


if __name__ == "__main__":
    main()
