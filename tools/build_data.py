"""Rebuild data/cities.csv and data/countries.csv from open datasets. Not needed to run the server.

    python3 tools/build_data.py GEONAMES_cities15000.txt GEONAMES_countryInfo.txt FAKE_FLIGHTS_airports.csv

Sources (downloaded 2026-12-13):
- GeoNames cities15000.txt and countryInfo.txt, https://download.geonames.org/export/dump/
  (CC BY 4.0): every city of 15,000 people or more, with its centre, population and time zone.
- data/airports.csv of the Fake Flights API (built from OurAirports, public domain): up to three
  large or medium airports within 150 km of each city, so the two APIs link up.
"""

import csv
import math
import sys
import unicodedata
from collections import defaultdict
from pathlib import Path


def km(la1, lo1, la2, lo2):
    la1, lo1, la2, lo2 = map(math.radians, (la1, lo1, la2, lo2))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def fold(text):
    return "".join(ch for ch in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(ch))


def alt_names(r):
    """Other names in Latin script (Heraklion for Irákleion, Seville for Sevilla), for cities of 50,000 or
    more. Spellings that differ only by accents are kept once."""
    if int(r[14] or 0) < 50000:
        return ""
    seen, out = {fold(r[1]), fold(r[2])}, []
    for n in r[3].split(","):
        n = n.strip()
        if (2 < len(n) <= 30 and not n.isupper() and all(ord(ch) < 0x250 or ch in " -'" for ch in n)
                and fold(n) not in seen):
            seen.add(fold(n))
            out.append(n)
    return "|".join(out)


def main(cities_path, countries_path, airports_path):
    grid = defaultdict(list)   # (lat cell, lon cell): airports, 2-degree cells
    for a in csv.DictReader(open(airports_path, encoding="utf-8")):
        if a["size"] in ("large", "medium"):
            la, lo = float(a["latitude"]), float(a["longitude"])
            grid[(int(la // 2), int(lo // 2))].append((a["iata_code"], la, lo, a["size"]))
    out_dir = Path(__file__).resolve().parent.parent / "data"
    out_dir.mkdir(exist_ok=True)

    rows = []
    for r in csv.reader(open(cities_path, encoding="utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE):
        la, lo = float(r[4]), float(r[5])
        cy, cx = int(la // 2), int(lo // 2)
        near = [(km(la, lo, a[1], a[2]), a) for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                for a in grid.get((cy + dy, (cx + dx + 90) % 180 - 90), [])]
        near = sorted((d, a) for d, a in near if d <= 150)
        best = sorted(near, key=lambda x: (x[0] > 60, x[1][3] != "large", x[0]))[:3]
        rows.append([r[0], r[1], r[2], r[8], f"{la:.4f}", f"{lo:.4f}", r[14], r[17],
                     " ".join(f"{a[0]}:{round(d)}:{a[3]}" for d, a in best), alt_names(r)])
    with open(out_dir / "cities.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["id", "name", "ascii_name", "country_code", "latitude", "longitude", "population",
                    "time_zone", "airports", "alt_names"])
        w.writerows(rows)

    countries = []
    for line in open(countries_path, encoding="utf-8"):
        if line.startswith("#") or not line.strip():
            continue
        p = line.rstrip("\n").split("\t")
        countries.append([p[0], p[4], p[8], p[13]])   # code, name, continent, postal code format
    with open(out_dir / "countries.csv", "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["code", "name", "continent", "postal_code_format"])
        w.writerows(countries)
    print(f"{len(rows)} cities and {len(countries)} countries written to {out_dir}")


if __name__ == "__main__":
    main(*sys.argv[1:4])
