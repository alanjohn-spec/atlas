# © 2026 Alan John. All rights reserved.
# ATLAS — proprietary and confidential.
# Unauthorized copying or distribution of this file is prohibited.
"""Write data/facilities/eia_us_refineries.yaml: every US refinery in EIA's Refinery Capacity
Report (public domain) with its crude capacity, matched to the map's refineries.

Capacity is EIA's operable atmospheric crude distillation capacity in barrels per calendar day
on 1 January of the report year (Form EIA-820; the workbook's "TOTAL OPERABLE CAPACITY" rows).
EIA gives a refinery's company, state and site (its town), not a position, so each site is placed
at its town's centroid from the Census Bureau's place gazetteer (public domain); SITE_PLACE names
the town where EIA's site is not a place name. A refinery is matched to the nearest OpenStreetMap
refinery within MATCH_KM of its town that shares a word with its company or site (or, with no
word shared, within ALONE_KM), the most words first, then the nearest; one map refinery takes
one EIA refinery, except when the same company reports one plant as several sites (Commerce
City East and West). A refinery with no map refinery nearby is written with no match: the loader
adds it at its town, labelled approximate.

Usage: .venv/bin/python scripts/generate_eia_refineries.py
(needs .data/eia/refcapYY.xlsx from https://www.eia.gov/petroleum/refinerycapacity/ and
.data/census/2024_Gaz_place_national.txt from the Census Bureau's gazetteer files)
"""

from __future__ import annotations

import csv
import math
import re
from pathlib import Path
from typing import Any

import openpyxl
import yaml

ROOT = Path(__file__).resolve().parents[1]
EIA_DIR = ROOT / ".data" / "eia"
GAZETTEER = ROOT / ".data" / "census" / "2024_Gaz_place_national.txt"
OSM_FILE = ROOT / "data" / "facilities" / "osm_refineries.yaml"
OUT = ROOT / "data" / "facilities" / "eia_us_refineries.yaml"
MATCH_KM = 25.0
ALONE_KM = 3.0

STATES = {
    "Alabama": "AL", "Alaska": "AK", "Arkansas": "AR", "California": "CA", "Colorado": "CO",
    "Delaware": "DE", "Hawaii": "HI", "Illinois": "IL", "Indiana": "IN", "Kansas": "KS",
    "Kentucky": "KY", "Louisiana": "LA", "Michigan": "MI", "Minnesota": "MN",
    "Mississippi": "MS", "Montana": "MT", "Nevada": "NV", "New Jersey": "NJ",
    "New Mexico": "NM", "North Dakota": "ND", "Ohio": "OH", "Oklahoma": "OK",
    "Pennsylvania": "PA", "Tennessee": "TN", "Texas": "TX", "Utah": "UT",
    "Washington": "WA", "West Virginia": "WV", "Wisconsin": "WI", "Wyoming": "WY",
}  # fmt: skip
# EIA sites that are not a Census place name, and the place they sit in or beside.
SITE_PLACE = {
    ("TX", "GALVESTON BAY"): "Texas City",
    ("CA", "KERN"): "Bakersfield",
    ("MN", "SAINT PAUL"): "Rosemount",  # Flint Hills' Pine Bend refinery
    ("CA", "WILMINGTON REFINERY"): "Los Angeles",
    ("CA", "WILMINGTON ASPHALT PLANT"): "Los Angeles",
    ("LA", "PRINCETON"): "Haughton",  # unincorporated Princeton, Bossier Parish
}
# Map refineries that have closed, so never take an operating plant's capacity (checked by hand,
# 2026-10-06): Flint Hills' North Pole refinery (closed 2014; Petro Star's is its neighbour) and
# LyondellBasell's Houston refinery (closed 2025; not in EIA's 2026 list).
CLOSED_ON_MAP = {"osm-w60950041", "osm-n585369735"}
SUFFIX = re.compile(r"\s+(EAST|WEST|REFINERY|ASPHALT PLANT)$")
LSAD = re.compile(
    r"\s+(city|town|CDP|village|borough|municipality|city and borough|consolidated government"
    r".*|metropolitan government.*|unified government.*|urban county)$"
)
STOP = {
    "refinery", "refining", "refg", "company", "co", "inc", "llc", "lp", "ltd", "corp", "the",
    "oil", "petroleum", "of", "and", "usa", "us", "products", "north", "america", "energy",
    "corporation", "plant", "partners", "operating", "group", "holdings", "marketing",
    "supply", "resources", "coop", "states", "systems", "processing",
}  # fmt: skip


def km(a: tuple[float, float], b: tuple[float, float]) -> float:
    (lat1, lon1), (lat2, lon2) = a, b
    p1, p2 = math.radians(lat1), math.radians(lat2)
    h = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 6371 * 2 * math.asin(math.sqrt(h))


def words(*texts: str | None) -> set[str]:
    return {
        w
        for t in texts
        for w in re.findall(r"[a-z]+", (t or "").lower())
        if w not in STOP and (len(w) > 2 or w == "bp")
    }


def eia_refineries() -> tuple[str, list[dict[str, Any]]]:
    book = sorted(EIA_DIR.glob("refcap*.xlsx"))[-1]
    rows = list(
        openpyxl.load_workbook(book, read_only=True).worksheets[0].iter_rows(values_only=True)
    )
    head = [str(h) for h in rows[0]]
    out = []
    for r in rows[1:]:
        d = dict(zip(head, r, strict=False))
        if d["PRODUCT"] == "TOTAL OPERABLE CAPACITY" and "calendar day" in str(d["SUPPLY"]):
            out.append(d)
    return book.name, out


def places() -> dict[tuple[str, str], tuple[float, float, str]]:
    found: dict[tuple[str, str], tuple[float, float, str]] = {}
    with GAZETTEER.open(encoding="latin-1") as f:
        for r in csv.DictReader(f, delimiter="\t"):
            r = {k.strip(): v.strip() for k, v in r.items()}
            name = LSAD.sub("", r["NAME"]).upper().replace("ST. ", "SAINT ")
            key = (r["USPS"], name)
            # A town and a CDP of one name: keep the first (incorporated places sort first).
            found.setdefault(key, (float(r["INTPTLAT"]), float(r["INTPTLONG"]), r["NAME"]))
    return found


def main() -> None:
    book, eia = eia_refineries()
    gaz = places()
    osm = yaml.safe_load(OSM_FILE.read_text(encoding="utf-8"))["refineries"]
    records: list[dict[str, Any]] = []
    for d in eia:
        state = STATES[d["STATE_NAME"]]
        site = str(d["SITE"]).strip()
        town = SITE_PLACE.get((state, site), SUFFIX.sub("", site)).upper().replace("ST. ", "SAINT ")
        lat, lon, place = gaz[(state, town)]
        records.append(
            {
                "key": "eia-"
                + re.sub(r"[^a-z0-9]+", "-", f"{state} {site} {d['COMPANY_NAME']}".lower()).strip(
                    "-"
                ),
                "company": d["COMPANY_NAME"],
                "corporation": d["CORPORATION"],
                "state": state,
                "site": site,
                "capacity_bpcd": int(d["QUANTITY"]),
                "place": f"{place}, {state}",
                "lat": round(lat, 4),
                "lon": round(lon, 4),
            }
        )
    # Every (EIA, map) pair within reach, best first: shared name words, then distance.
    pairs = []
    for i, r in enumerate(records):
        mine = words(r["company"], r["corporation"], r["site"])
        for o in osm:
            dist = km((r["lat"], r["lon"]), (o["lat"], o["lon"]))
            shared = len(mine & words(o["name"], o.get("operator")))
            # Distance alone is not enough in a refinery town (Ferndale, Carson, Paulsboro):
            # a match shares a name word, or sits on the town's point.
            if o["key"] in CLOSED_ON_MAP:
                continue
            if dist <= MATCH_KM and (shared or dist <= ALONE_KM):
                pairs.append((-shared, dist, i, o["key"]))
    taken: dict[str, int] = {}
    for _, dist, i, key in sorted(pairs):
        r = records[i]
        if "match" in r:
            continue
        owner = taken.get(key)
        same_plant = owner is not None and (
            records[owner]["company"] == r["company"]
            and SUFFIX.sub("", records[owner]["site"]) == SUFFIX.sub("", r["site"])
        )
        if owner is None or same_plant:
            taken.setdefault(key, i)
            r["match"] = key
            r["match_km"] = round(dist, 1)
    matched = sum("match" in r for r in records)
    total = sum(r["capacity_bpcd"] for r in records)
    header = (
        "# © 2026 Alan John. All rights reserved.\n"
        "# ATLAS — proprietary and confidential.\n"
        "# Unauthorized copying or distribution of this file is prohibited.\n"
        "#\n"
        "# Generated by scripts/generate_eia_refineries.py from EIA's Refinery Capacity\n"
        f"# Report ({book}, public domain): operable atmospheric crude distillation\n"
        "# capacity, barrels per calendar day, on 1 January.\n"
        f"# {len(records)} refineries, {total:,} b/cd in all; {matched} matched to an\n"
        f"# OpenStreetMap refinery within {MATCH_KM:.0f} km of the site's town (Census\n"
        "# gazetteer centroid, `place`); the rest are added at their town.\n"
        "# Re-run to refresh; review the diff.\n\n"
    )
    body = yaml.safe_dump(
        {
            "report": book,
            "refineries": sorted(records, key=lambda r: (r["state"], r["site"], r["company"])),
        },
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=None,
        width=200,
    )
    OUT.write_text(header + body, encoding="utf-8")
    print(f"{len(records)} refineries, {total:,} b/cd, {matched} matched")


if __name__ == "__main__":
    main()
