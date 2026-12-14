"""Fake Hotels API: a hotel search service that runs on your own machine.

Standard library only. Run with `python3 server.py [port]` (default 8102).

The cities are real (every city of 15,000 people or more, from GeoNames), with
their real centres and time zones; twelve of them also have real venues and
landmarks to search near. The hotels, rooms, prices and availability are
generated: seeded by city, hotel and night, so the same query always returns
the same results, and overlapping stays agree. The server reads data/*.csv,
writes nothing to disk, makes no network calls and listens on 127.0.0.1 only.
"""

import csv
import hashlib
import json
import math
import random
import re
import sys
import unicodedata
from datetime import date, datetime, time, timedelta, timezone
from functools import lru_cache
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse
from zoneinfo import ZoneInfo

DEFAULT_PORT = 8102
CURRENCY = "GBP"
MAX_ROOMS = 9
MAX_GUESTS = 18
MAX_NIGHTS = 30
MAX_DAYS_AHEAD = 330
DATA = Path(__file__).resolve().parent / "data"


def _fold(text):
    """Lower case without accents, so 'sao paulo' finds 'São Paulo'."""
    return "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))


# ----- cities and countries -----

COUNTRIES = {r["code"]: r for r in csv.DictReader(open(DATA / "countries.csv", encoding="utf-8"))}


def _load_cities():
    out = {}
    for r in csv.DictReader(open(DATA / "cities.csv", encoding="utf-8")):
        r["latitude"], r["longitude"], r["population"] = float(r["latitude"]), float(r["longitude"]), int(r["population"] or 0)
        r["_name"], r["_ascii"] = _fold(r["name"]), _fold(r["ascii_name"])
        r["_alts"] = {_fold(n) for n in r["alt_names"].split("|") if n}
        out[r["id"]] = r
    return out


CITIES = _load_cities()

# Real venues and landmarks for twelve cities: (GeoNames id, typical 3-star price per night in GBP, places).
VENUES = {
    "2643743": (150, [("ExCeL London", 51.5085, 0.0295), ("The O2", 51.5030, 0.0032),
                      ("Wembley Stadium", 51.5560, -0.2796), ("British Museum", 51.5194, -0.1270),
                      ("Tower of London", 51.5081, -0.0759), ("Olympia London", 51.4960, -0.2100),
                      ("University College London", 51.5246, -0.1340)]),
    "2988507": (140, [("Eiffel Tower", 48.8584, 2.2945), ("Louvre Museum", 48.8606, 2.3376),
                      ("Stade de France", 48.9245, 2.3602), ("Paris Expo Porte de Versailles", 48.8323, 2.2875),
                      ("Accor Arena", 48.8386, 2.3786), ("Sorbonne University", 48.8487, 2.3431)]),
    "3128760": (110, [("Sagrada Família", 41.4036, 2.1744), ("Fira Barcelona Gran Via", 41.3549, 2.1270),
                      ("Camp Nou", 41.3809, 2.1228), ("Park Güell", 41.4145, 2.1527),
                      ("CCIB Convention Centre", 41.4104, 2.2210), ("La Rambla", 41.3809, 2.1735)]),
    "2759794": (150, [("RAI Amsterdam", 52.3404, 4.8891), ("Rijksmuseum", 52.3600, 4.8852),
                      ("Johan Cruijff ArenA", 52.3144, 4.9419), ("Anne Frank House", 52.3752, 4.8840),
                      ("Ziggo Dome", 52.3134, 4.9375), ("Dam Square", 52.3731, 4.8926)]),
    "2950159": (100, [("Brandenburg Gate", 52.5163, 13.3777), ("Messe Berlin", 52.5065, 13.2797),
                      ("Olympiastadion", 52.5147, 13.2395), ("Museum Island", 52.5169, 13.4019),
                      ("Uber Arena", 52.5053, 13.4430), ("Humboldt University", 52.5180, 13.3934)]),
    "3169070": (115, [("Colosseum", 41.8902, 12.4922), ("Vatican Museums", 41.9065, 12.4536),
                      ("Stadio Olimpico", 41.9341, 12.4547), ("Trevi Fountain", 41.9009, 12.4833),
                      ("Pantheon", 41.8986, 12.4769), ("Fiera di Roma", 41.8043, 12.3638)]),
    "2267057": (95, [("Belém Tower", 38.6916, -9.2160), ("FIL Parque das Nações", 38.7680, -9.0940),
                     ("MEO Arena", 38.7685, -9.0940), ("Estádio da Luz", 38.7527, -9.1847),
                     ("Praça do Comércio", 38.7075, -9.1364), ("São Jorge Castle", 38.7139, -9.1335)]),
    "5128581": (210, [("Times Square", 40.7580, -73.9855), ("Javits Center", 40.7577, -74.0022),
                      ("Madison Square Garden", 40.7505, -73.9934), ("Central Park", 40.7829, -73.9654),
                      ("Barclays Center", 40.6826, -73.9754), ("Metropolitan Museum of Art", 40.7794, -73.9632)]),
    "292223": (120, [("Burj Khalifa", 25.1972, 55.2744), ("Dubai World Trade Centre", 25.2245, 55.2865),
                     ("The Dubai Mall", 25.1985, 55.2796), ("Expo City Dubai", 24.9622, 55.1495),
                     ("Coca-Cola Arena", 25.2048, 55.2620), ("Atlantis, The Palm", 25.1304, 55.1171)]),
    "1850147": (120, [("Tokyo Big Sight", 35.6298, 139.7943), ("Shibuya Crossing", 35.6595, 139.7005),
                      ("Tokyo Dome", 35.7056, 139.7519), ("Senso-ji Temple", 35.7148, 139.7967),
                      ("Tokyo Tower", 35.6586, 139.7454), ("Japan National Stadium", 35.6778, 139.7145)]),
    "1880252": (160, [("Marina Bay Sands", 1.2834, 103.8607), ("Gardens by the Bay", 1.2816, 103.8636),
                      ("Singapore EXPO", 1.3352, 103.9619), ("National Stadium", 1.3040, 103.8746),
                      ("Suntec Convention Centre", 1.2937, 103.8574), ("National University of Singapore", 1.2966, 103.7764)]),
    "2650225": (120, [("Edinburgh Castle", 55.9486, -3.1999), ("EICC", 55.9461, -3.2093),
                      ("Murrayfield Stadium", 55.9422, -3.2409), ("Palace of Holyroodhouse", 55.9527, -3.1722),
                      ("University of Edinburgh", 55.9445, -3.1892), ("Royal Highland Centre", 55.9416, -3.3729)]),
}

# Typical 3-star price per night in a mid-sized city, GBP. Rough estimates; continent default otherwise.
PRICE_LEVEL = {
    "GB": 105, "IE": 120, "FR": 95, "ES": 85, "PT": 75, "IT": 95, "DE": 85, "NL": 115, "BE": 95, "LU": 120,
    "CH": 160, "AT": 95, "DK": 125, "SE": 105, "NO": 125, "FI": 100, "IS": 160, "PL": 60, "CZ": 65, "SK": 60,
    "HU": 60, "SI": 80, "HR": 85, "GR": 85, "CY": 85, "MT": 90, "RO": 50, "BG": 45, "RS": 50, "TR": 60,
    "EE": 70, "LV": 60, "LT": 60, "AL": 45, "ME": 60, "BA": 45, "MK": 40, "UA": 45, "RU": 55, "GE": 45,
    "US": 140, "CA": 120, "MX": 70, "CR": 85, "PA": 80, "CU": 60, "DO": 75, "JM": 110, "BS": 190, "PR": 140,
    "BR": 60, "AR": 55, "CL": 70, "PE": 55, "CO": 50, "EC": 50, "UY": 75, "BO": 40,
    "AE": 110, "QA": 110, "SA": 100, "OM": 85, "IL": 160, "JO": 75, "EG": 45, "MA": 55, "TN": 45,
    "ZA": 65, "KE": 70, "TZ": 75, "NG": 70, "GH": 70, "ET": 55, "MU": 110, "SC": 180,
    "IN": 45, "LK": 45, "NP": 30, "MV": 220, "TH": 45, "VN": 35, "KH": 35, "LA": 30, "MY": 45, "SG": 160,
    "ID": 40, "PH": 50, "CN": 55, "HK": 125, "TW": 75, "KR": 80, "JP": 95, "MN": 45,
    "AU": 120, "NZ": 110, "FJ": 110,
}
CONTINENT_LEVEL = {"EU": 75, "NA": 110, "SA": 50, "AS": 50, "AF": 50, "OC": 100, "AN": 150}
VAT = {"GB": 0.20, "FR": 0.10, "ES": 0.10, "IT": 0.10, "DE": 0.07, "NL": 0.09, "PT": 0.06, "IE": 0.135,
       "US": 0.14, "JP": 0.10, "AE": 0.10, "SG": 0.09, "CH": 0.038, "AU": 0.10}
CITY_TAX = {"FR": 2.5, "IT": 4.0, "ES": 3.0, "PT": 2.0, "NL": 6.0, "DE": 4.0, "AT": 2.5, "BE": 4.0,
            "GR": 3.0, "HR": 1.5, "CZ": 1.5, "HU": 3.0, "CH": 3.0, "JP": 1.5}   # per guest per night, GBP


# More known places (beaches and old towns) for popular warm cities, without changing their prices.
EXTRA_PLACES = {
    "3128760": [("Barceloneta Beach", 41.3784, 2.1925), ("Gothic Quarter", 41.3833, 2.1767)],
    "2267057": [("Alfama", 38.7116, -9.1300)],
    "2735943": [("Ribeira", 41.1407, -8.6131), ("Matosinhos Beach", 41.1770, -8.6900)],
    "2514256": [("Malagueta Beach", 36.7196, -4.4095), ("Málaga Cathedral", 36.7202, -4.4194)],
    "2512989": [("Palma Cathedral", 39.5675, 2.6484), ("Can Pere Antoni Beach", 39.5660, 2.6610)],
    "2268339": [("Faro Old Town", 37.0130, -7.9350), ("Praia de Faro", 37.0050, -7.9900)],
    "3172394": [("Naples Historic Centre", 40.8500, 14.2580), ("Lungomare Caracciolo", 40.8330, 14.2380)],
    "264371": [("Acropolis", 37.9715, 23.7257), ("Plaka", 37.9726, 23.7290)],
    "261745": [("Koules Fortress", 35.3433, 25.1375), ("Knossos", 35.2980, 25.1630)],
    "2990440": [("Promenade des Anglais", 43.6947, 7.2600), ("Vieux Nice", 43.6970, 7.2760)],
    "2509954": [("Malvarrosa Beach", 39.4780, -0.3230), ("Ciutat Vella", 39.4750, -0.3760)],
    "2510911": [("Seville Cathedral", 37.3858, -5.9931), ("Plaza de España", 37.3772, -5.9869)],
    "3201047": [("Dubrovnik Old Town", 42.6407, 18.1085), ("Banje Beach", 42.6410, 18.1170)],
    "3190261": [("Diocletian's Palace", 43.5081, 16.4402), ("Bačvice Beach", 43.5020, 16.4470)],
}


def _places(city_id):
    return VENUES.get(city_id, (0, []))[1] + EXTRA_PLACES.get(city_id, [])


def city_json(c, brief=False):
    country = COUNTRIES.get(c["country_code"], {})
    out = {"id": c["id"], "name": c["name"], "country_code": c["country_code"],
           "country_name": country.get("name"), "latitude": c["latitude"], "longitude": c["longitude"],
           "time_zone": c["time_zone"]}
    if brief:
        return out
    out["population"] = c["population"]
    out["airports"] = [{"iata_code": code, "distance_km": int(d), "size": size}
                       for code, d, size in (a.split(":") for a in c["airports"].split()) if code not in NO_FLIGHTS]
    out["places"] = [{"name": n, "latitude": la, "longitude": lo} for n, la, lo in _places(c["id"])]
    out["hotel_count"] = len(city_hotels(c["id"]))
    return out


def find_cities(q, country=""):
    """Cities matching q, best first: exact name, then exact other name, then names starting with q,
    then containing it; larger cities first within each."""
    q = _fold(q)
    out = []
    for c in CITIES.values():
        if country and c["country_code"] != country:
            continue
        names = (c["_name"], c["_ascii"])
        if q in names:
            rank = 0
        elif q in c["_alts"]:   # another name, such as Heraklion for Irákleion
            rank = 1
        elif any(n.startswith(q) for n in names):
            rank = 2
        elif any(q in n for n in names):
            rank = 3
        else:
            continue
        out.append((rank, -c["population"], c["id"]))
    return [CITIES[i] for _, _, i in sorted(out)]


# ----- geometry -----

def km(la1, lo1, la2, lo2):
    la1, lo1, la2, lo2 = map(math.radians, (la1, lo1, la2, lo2))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def _destination(lat, lon, dist_km, bearing_deg):
    d, b = dist_km / 6371.0, math.radians(bearing_deg)
    la1, lo1 = math.radians(lat), math.radians(lon)
    la2 = math.asin(math.sin(la1) * math.cos(d) + math.cos(la1) * math.sin(d) * math.cos(b))
    lo2 = lo1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(la1), math.cos(d) - math.sin(la1) * math.sin(la2))
    return math.degrees(la2), (math.degrees(lo2) + 540) % 360 - 180


def _rng(*parts):
    seed = hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()
    return random.Random(int(seed[:16], 16))


# ----- hotels (fictional) -----

NAMES = ["The Linden", "Harbourview", "Northgate", "The Alder", "Old Mill", "The Larch", "Kingsway", "Wren & Oak",
         "Stonebridge", "The Foundry", "Copperleaf", "Halcyon", "The Mariner", "Juniper", "Ashcombe", "Lantern House",
         "The Weaver", "Beacon", "Silverbirch", "The Cloister", "Parkside", "Gallery", "Rosemount", "The Quayside",
         "Fernhill", "The Arcade", "Highfield", "Elm Court", "The Cartographer", "Bramble", "Lighthouse", "The Atelier",
         "Hawthorn", "Marlowe", "The Orchard", "Saltmarsh", "The Granary", "Clockhouse", "Ironworks", "The Tannery",
         "Cedar", "Willow Lane", "Garnet", "Riverside", "Hillcrest", "Larkhill", "Meadowbank", "Seabreeze",
         "Corner House", "Bellhouse", "Waterline", "The Mapmaker", "Printworks", "The Kiln", "Signal House",
         "Observatory", "Amber", "Slate", "Harbour Lights", "The Lamplighter", "Postmaster", "Ferry House",
         "Ropewalk", "The Chandler", "Bookbinder", "Glasshouse", "The Apothecary", "Mill Race", "Fountain Court",
         "Old Customs House", "Terrace", "The Belvedere", "Sandstone"]
WARM_NAMES = ["Palm Court", "Cypress", "Olive Grove", "Lemon Tree", "Coral Reef", "Monsoon", "Jasmine",
              "Lotus Garden", "Bamboo", "Saffron", "Tamarind", "Bougainvillea"]   # only within 35 degrees of the equator
KINDS = ["Hotel", "Suites", "Inn", "Residences", "Hotel & Spa", "Apartments", "Rooms", "House"]
# Independent hotels in these languages mostly get local names; a third keep an English one.
LOCAL_NAMES = {   # (patterns, words)
    "es": (["Hotel {w}", "Hostal {w}", "{w} Suites", "Hotel Boutique {w}"],
           ["Alameda", "El Mirador", "Los Olivos", "Casa Alba", "La Fuente", "Las Arenas", "El Patio", "Santa Clara",
            "Del Prado", "La Torre", "Miramar", "Puerta Nueva", "El Jardín", "San Telmo", "Las Golondrinas", "Villa Rosa"]),
    "ca": (["Hotel {w}", "Hostal {w}", "{w} Suites", "Hotel Boutique {w}"],
           ["Casa Verda", "El Mirador", "La Font", "Els Pins", "Mar Blau", "Sant Jordi", "La Riera", "Les Oliveres",
            "Can Roca", "La Pedrera Vella", "Bon Port", "El Pati", "La Muralla", "Sol i Mar", "Montseny", "La Plaça"]),
    "fr": (["Hôtel {w}", "{w} Hôtel", "Hôtel {w}", "Résidence {w}"],
           ["des Arts", "du Parc", "Le Marronnier", "de la Poste", "Les Tilleuls", "du Théâtre", "Le Lion d'Or",
            "des Voyageurs", "La Belle Époque", "du Commerce", "Le Cèdre", "de l'Horloge", "Saint-Laurent", "Les Remparts"]),
    "it": (["Hotel {w}", "Albergo {w}", "{w} Suites", "Locanda {w}"],
           ["Villa Flora", "La Pergola", "Il Glicine", "Dei Mercanti", "Bel Sito", "Le Fontane", "Del Corso",
            "La Corte", "San Marco", "Belvedere", "Il Chiostro", "Ai Cipressi", "La Meridiana", "Palazzo Neri"]),
    "pt": (["Hotel {w}", "Pensão {w}", "{w} Suites", "Casa {w}"],
           ["Do Largo", "Das Flores", "Miradouro", "Da Ribeira", "Bela Vista", "Do Infante", "São Bento",
            "Dos Navegadores", "Jardim", "Da Sé", "Azulejo", "Do Cais", "Alfama Velha", "Oliveira"]),
    "de": (["Hotel {w}", "{w} Hotel", "Gasthof {w}"],
           ["Lindenhof", "Zum Hirschen", "Am Stadtpark", "Goldener Löwe", "Sonnenhof", "Marktplatz", "Rosengarten",
            "Kaiserhof", "Am Dom", "Zur Post", "Bergblick", "Uhrturm", "Alte Mühle", "Brunnenhof"]),
    "nl": (["Hotel {w}", "{w} Hotel", "{w} Suites"],
           ["De Gouden Leeuw", "Het Pakhuis", "De Molen", "Grachtzicht", "De Linde", "Het Wapen", "Prinsenhof",
            "De Zwaan", "Het Arsenaal", "Lindengracht", "De Klok", "Het Veerhuis"]),
}
# Real postcode ranges for the cities with known places, the README's Porto and other popular cities; "L" is a letter.
POSTCODES = {
    "2643743": lambda r: f"{r.choice(['W1', 'WC1', 'WC2', 'EC1', 'EC2', 'SE1', 'SW1', 'E1', 'N1', 'NW1'])} {r.randint(1, 9)}LL",
    "2650225": lambda r: f"EH{r.randint(1, 12)} {r.randint(1, 9)}LL",
    "2988507": lambda r: f"750{r.randint(1, 20):02d}",
    "3128760": lambda r: f"080{r.randint(1, 42):02d}",
    "2759794": lambda r: f"10{r.randint(11, 99)} LL",
    "2950159": lambda r: f"{r.randint(10115, 14199)}",
    "3169070": lambda r: f"001{r.randint(18, 99)}",
    "2267057": lambda r: f"1{r.randint(0, 999):03d}-{r.randint(1, 999):03d}",
    "2735943": lambda r: f"4{r.randint(0, 369):03d}-{r.randint(1, 999):03d}",
    "5128581": lambda r: f"100{r.randint(1, 99):02d}",
    "1880252": lambda r: f"{r.randint(1, 82):02d}{r.randint(0, 9999):04d}",
    "292223": lambda r: None,
    "3067696": lambda r: f"1{r.randint(10, 99)} {r.randint(0, 99):02d}",
    "3054643": lambda r: f"1{r.randint(11, 239):03d}",
    "2618425": lambda r: f"{r.randint(1050, 2450)}",
    "264371": lambda r: f"1{r.randint(4, 18):02d} {r.randint(31, 99)}",
    "745044": lambda r: f"34{r.randint(0, 999):03d}",
    "3094802": lambda r: f"3{r.randint(0, 1)}-{r.randint(1, 999):03d}",
    "2761369": lambda r: f"1{r.randint(1, 23):02d}0",
    "3117735": lambda r: f"280{r.randint(1, 55):02d}",
    "3173435": lambda r: f"201{r.randint(21, 62)}",
    "2867714": lambda r: f"8{r.randint(0, 1)}{r.randint(331, 999)}",
    "2800866": lambda r: f"1{r.randint(0, 2)}{r.randint(0, 9)}0",
    "2673730": lambda r: f"1{r.randint(11, 29)} {r.randint(20, 79)}",
    "2268339": lambda r: f"800{r.choice([0, 5])}-{r.randint(1, 999):03d}",   # the beach cities with known places
    "2512989": lambda r: f"070{r.randint(1, 15):02d}",
    "2514256": lambda r: f"290{r.randint(1, 18):02d}",
    "2509954": lambda r: f"460{r.randint(1, 26):02d}",
    "2510911": lambda r: f"410{r.randint(1, 20):02d}",
    "3172394": lambda r: f"801{r.randint(21, 47)}",
    "2990440": lambda r: f"06{r.choice(['000', '100', '200', '300'])}",
    "261745": lambda r: f"71{r.randint(2, 4)} {r.randint(1, 99):02d}",
    "3201047": lambda r: "20000",
    "3190261": lambda r: "21000",
}
# Tokyo's 23 wards: (ward centre, first and last three-digit prefix); a hotel takes its nearest ward's.
POSTCODE_AREAS = {"1850147": [
    (35.694, 139.754, 100, 102), (35.671, 139.772, 103, 104), (35.658, 139.751, 105, 108),   # Chiyoda, Chuo, Minato
    (35.713, 139.780, 110, 111), (35.708, 139.752, 112, 113), (35.753, 139.734, 114, 115),   # Taito, Bunkyo, Kita
    (35.736, 139.783, 116, 116), (35.775, 139.805, 120, 123), (35.743, 139.847, 124, 125),   # Arakawa, Adachi, Katsushika
    (35.711, 139.801, 130, 131), (35.707, 139.868, 132, 134), (35.673, 139.817, 135, 136),   # Sumida, Edogawa, Koto
    (35.630, 139.790, 135, 135), (35.609, 139.730, 140, 142), (35.561, 139.716, 143, 146),   # Koto (Ariake), Shinagawa, Ota
    (35.664, 139.698, 150, 151), (35.641, 139.698, 152, 153), (35.646, 139.653, 154, 158),   # Shibuya, Meguro, Setagaya
    (35.694, 139.703, 160, 162), (35.708, 139.664, 164, 165), (35.699, 139.636, 166, 168),   # Shinjuku, Nakano, Suginami
    (35.726, 139.716, 170, 171), (35.751, 139.709, 173, 175), (35.736, 139.652, 176, 179)]}  # Toshima, Itabashi, Nerima
NO_FLIGHTS = {"PRM"}   # no scheduled flights, as in the Fake Flights API
NO_POSTCODES = {"AE", "QA", "HK", "IE"}   # IE has Eircodes, too irregular to fake
CHAINS = [   # fictional chains: (chain, brand, stars)
    ("Larkspur Hotels", "Larkspur", 4), ("Larkspur Hotels", "Larkspur Express", 3),
    ("Caravel Hotels & Resorts", "Caravel", 5), ("Caravel Hotels & Resorts", "Caravel Grand", 5),
    ("Halden Group", "Halden", 4), ("Halden Group", "Halden Select", 3),
    ("Tessellate", "Tessellate Suites", 4), ("Nomad Lane", "Nomad Lane", 2), ("Nomad Lane", "Nomad Lane Plus", 3),
    ("Brightwater Collection", "Brightwater", 4)]
STAR_PRICE = {2: 0.62, 3: 1.0, 4: 1.55, 5: 2.5}
AMENITIES = [("wifi", "Free Wi-Fi", 2), ("24_hour_front_desk", "24-hour front desk", 3), ("laundry", "Laundry", 3),
             ("restaurant", "Restaurant", 3), ("parking", "Parking", 2), ("gym", "Gym", 3),
             ("room_service", "Room service", 4), ("business_centre", "Business centre", 4),
             ("accessibility_mobility", "Accessible rooms", 3), ("concierge", "Concierge", 4),
             ("pool", "Pool", 4), ("spa", "Spa", 4), ("lounge", "Lounge", 4), ("pets_allowed", "Pets allowed", 2)]
STREETS = {
    "en": ["{n} {s} Street", "{n} {s} Road", "{n} {s} Lane", "{n} {s} Square"],
    "fr": ["{n} rue {s}", "{n} avenue {s}", "{n} boulevard {s}"], "es": ["Calle {s}, {n}", "Avenida {s}, {n}"],
    "it": ["Via {s}, {n}", "Piazza {s}, {n}"], "pt": ["Rua {s}, {n}", "Avenida {s}, {n}"],
    "de": ["{s}straße {n}", "{s}weg {n}"], "nl": ["{s}straat {n}", "{s}gracht {n}"],
    "ca": ["Carrer {s}, {n}", "Avinguda {s}, {n}", "Passeig {s}, {n}"],
    "cs": ["{s} {n}"], "pl": ["ul. {s} {n}"], "hu": ["{s} utca {n}"], "da": ["{s}gade {n}", "{s}vej {n}"],
    "sv": ["{s}gatan {n}", "{s}vägen {n}"], "no": ["{s} gate {n}"], "el": ["Odos {s} {n}"],
    "tr": ["{s} Caddesi No: {n}", "{s} Sokak No: {n}"], "ja": ["{s} {m}-{k}"],
}
STREET_WORDS = {
    "en": ["Albion", "Mill", "Station", "Church", "Victoria", "Market", "Bridge", "Park", "Castle", "King", "Queen", "Harbour"],
    "fr": ["de la Paix", "Victor Hugo", "des Lilas", "du Port", "Saint-Michel", "de la Gare", "Pasteur"],
    "es": ["Mayor", "del Sol", "de la Paz", "Real", "San Juan", "del Mar", "Nueva"],
    "it": ["Roma", "Garibaldi", "Dante", "del Corso", "Mazzini", "Verdi", "Cavour"],
    "pt": ["Augusta", "do Carmo", "da Liberdade", "das Flores", "do Comércio", "Nova"],
    "de": ["Linden", "Garten", "Bahnhof", "Schiller", "Goethe", "Markt", "Kirch"],
    "nl": ["Heren", "Keizers", "Molen", "Kerk", "Linden", "Prinsen"],
    "cs": ["Masarykova", "Nádražní", "Husova", "Palackého", "Komenského", "Školní", "Na Příkopě"],
    "pl": ["Długa", "Ogrodowa", "Kościuszki", "Mickiewicza", "Słoneczna", "Kwiatowa", "Szkolna"],
    "hu": ["Kossuth Lajos", "Petőfi", "Rákóczi", "Ady Endre", "Arany János", "Dózsa György"],
    "da": ["Nørre", "Kirke", "Strand", "Skole", "Møller", "Østre"],
    "sv": ["Kungs", "Drottning", "Stor", "Kyrko", "Skol", "Hamn"],
    "no": ["Kongens", "Kirke", "Storgata", "Prinsens", "Skole"],
    "el": ["Ermou", "Athinas", "Eleftheriou Venizelou", "Pireos", "Agiou Nikolaou", "Dimokratias"],
    "tr": ["Atatürk", "Cumhuriyet", "İstiklal", "Gazi", "Lale", "Çınar"],
    "ja": ["Chuo", "Honcho", "Sakaecho", "Ekimae", "Midoricho", "Nishiki", "Hikarigaoka"],
    "ca": ["Major", "del Mar", "de la Pau", "de la Llibertat", "de Sant Joan", "de la Riera", "del Sol", "de Mallorca"],
}
LANG = {"GB": "en", "IE": "en", "US": "en", "CA": "en", "AU": "en", "NZ": "en", "FR": "fr", "BE": "fr", "LU": "fr",
        "ES": "es", "MX": "es", "AR": "es", "CO": "es", "CL": "es", "PE": "es", "IT": "it", "PT": "pt", "BR": "pt",
        "DE": "de", "AT": "de", "CH": "de", "NL": "nl", "CZ": "cs", "PL": "pl", "HU": "hu", "DK": "da", "SE": "sv",
        "NO": "no", "GR": "el", "TR": "tr", "JP": "ja"}
MAX_SLEEPS = 4   # the Family Room
ROOM_TYPES = [   # (name, beds, sleeps, price factor, min stars, max stars)
    ("Single Room", [("single", 1)], 1, 0.80, 2, 3),
    ("Standard Double Room", [("double", 1)], 2, 1.00, 2, 4),
    ("Twin Room", [("single", 2)], 2, 1.00, 2, 5),
    ("Superior King Room", [("king", 1)], 2, 1.25, 3, 5),
    ("Family Room", [("double", 1), ("sofabed", 1)], 4, 1.50, 2, 4),
    ("Junior Suite", [("king", 1), ("sofabed", 1)], 3, 1.90, 4, 5),
    ("Suite", [("king", 1)], 2, 2.60, 5, 5),
]


def _lang(city):
    la, lo = float(city["latitude"]), float(city["longitude"])
    if city["country_code"] == "ES" and 40.5 <= la <= 42.9 and 0.15 <= lo <= 3.35:
        return "ca"   # Catalonia
    return LANG.get(city["country_code"], "en")


def _postcode(city, rng, lat, lon):
    if city["id"] in POSTCODE_AREAS:
        *_, lo3, hi3 = min(POSTCODE_AREAS[city["id"]], key=lambda w: km(lat, lon, w[0], w[1]))
        return f"{rng.randint(lo3, hi3)}-{rng.randint(0, 9999):04d}"
    if city["id"] in POSTCODES:
        code = POSTCODES[city["id"]](rng)
        return code and "".join(rng.choice("ABDEFHJLNPQRSTUWXY") if ch == "L" else ch for ch in code)
    if city["country_code"] in NO_POSTCODES:
        return None
    fmt = (COUNTRIES.get(city["country_code"], {}).get("postal_code_format") or "").split("|")[0]
    # shortcut: elsewhere the codes are invented, but the first two characters are fixed per city so
    # a city's hotels share an area; use real postal data if this ever matters.
    head = _rng("postcode", city["id"])
    out = []
    for i, ch in enumerate(fmt):
        r = head if i < 2 else rng
        out.append(str(r.randint(0, 9)) if ch == "#" else r.choice("ABDEFHJLNPRSTUWXY") if ch == "@" else ch)
    return "".join(out) or None


def _address(city, rng, lat, lon):
    lang = _lang(city)
    pattern = rng.choice(STREETS[lang])
    line = pattern.format(n=rng.randint(1, 180), m=rng.randint(1, 9), k=rng.randint(1, 30), s=rng.choice(STREET_WORDS[lang]))
    return {"line_one": line, "city_name": city["name"], "postal_code": _postcode(city, rng, lat, lon),
            "country_code": city["country_code"]}


def _base_price(city):
    if city["id"] in VENUES:
        return VENUES[city["id"]][0]
    country = COUNTRIES.get(city["country_code"], {})
    level = PRICE_LEVEL.get(city["country_code"], CONTINENT_LEVEL.get(country.get("continent"), 70))
    size = min(1.3, max(0.75, 0.82 + 0.14 * math.log10(max(city["population"], 15000) / 100000)))
    return level * size


@lru_cache(maxsize=2048)
def city_hotels(city_id):
    """The city's hotels: most around the centre, six near each venue and three near each beach or old town.
    Seeded by city, so the same hotels appear in every search."""
    city = CITIES[city_id]
    rng = _rng("hotels", city_id)
    scale = math.log10(max(city["population"], 15000) / 15000)
    count = min(60, int(4 + 9 * scale ** 1.5))
    spread = 0.8 + 1.6 * scale
    anchors = [(city["latitude"], city["longitude"], count, spread)]
    # Venues come after the centre so adding them never changes the centre hotels' ids.
    anchors += [(la, lo, 6 if city_id in VENUES else 3, 1.5) for _, la, lo in _places(city_id)]
    pool = NAMES + (WARM_NAMES if abs(city["latitude"]) < 35 else [])
    names = rng.sample(pool, k=len(pool))
    local = LOCAL_NAMES.get(_lang(city))
    local_names = rng.sample(local[1], k=len(local[1])) if local else []
    used_local = 0
    big = city["population"] >= 200000
    base = _base_price(city)
    hotels = []
    for alat, alon, n, sp in anchors:
        for _ in range(n):
            i = len(hotels)
            lat, lon = _destination(alat, alon, sp * rng.random() ** 1.25 + 0.15, rng.uniform(0, 360))
            chain = rng.choice([c for c in CHAINS if big or c[2] <= 4]) if rng.random() < (0.3 if big else 0.12) else None
            if chain:
                stars = chain[2]
                name = f"{chain[1]} {city['name']}"
                taken = {h["name"] for h in hotels}
                if name in taken:   # a second branch is named for where it is
                    near = km(lat, lon, city["latitude"], city["longitude"]) < 1.5
                    side = ("North" if lat > city["latitude"] else "South") if abs(lat - city["latitude"]) > \
                        abs(lon - city["longitude"]) * math.cos(math.radians(lat)) else ("East" if lon > city["longitude"] else "West")
                    free = [x for x in (["Centre", "Old Town"] if near else [side, "Station"]) if f"{name} {x}" not in taken]
                    name = f"{name} {rng.choice(free)}" if free else f"{name} {i + 1}"
            else:
                stars = rng.choices([2, 3, 4, 5], [0.15, 0.42, 0.32, 0.11] if big else [0.25, 0.5, 0.22, 0.03])[0]
                if used_local < len(local_names) and rng.random() < 0.67:
                    name = rng.choice(local[0]).format(w=local_names[used_local])
                    used_local += 1
                else:
                    name = names[i % len(names)]
                    name = name if name.startswith("The ") and rng.random() < 0.5 else f"{name} {rng.choice(KINDS)}"
            from_centre = km(lat, lon, city["latitude"], city["longitude"])
            central = 1.25 if from_centre < 1.5 else (1.0 if from_centre < 5 else 0.82)
            price = base * STAR_PRICE[stars] * central * rng.uniform(0.82, 1.22)
            score = min(9.7, max(6.0, rng.gauss(6.6 + stars * 0.55, 0.45)))
            rooms = [r for r in ROOM_TYPES if r[4] <= stars <= r[5] and rng.random() < 0.8] or [ROOM_TYPES[1]]
            amen = [{"type": t, "description": d} for t, d, min_stars in AMENITIES
                    if stars >= min_stars and rng.random() < 0.75]
            hotels.append({
                "id": f"htl_{city_id}_{i + 1:03d}",
                "name": name,
                "rating": stars,
                "review_score": round(score, 1),
                "review_count": int(rng.lognormvariate(5.5 + stars * 0.3, 0.8)),
                "chain": {"name": chain[0]} if chain else None,
                "brand": {"name": chain[1]} if chain else None,
                "location": {"address": _address(city, rng, lat, lon), "latitude": round(lat, 5), "longitude": round(lon, 5)},
                "distance_from_centre_km": round(from_centre, 1),
                "amenities": amen,
                "check_in_information": {"check_in_after_time": rng.choice(["14:00", "15:00", "15:00", "16:00"]),
                                         "check_out_before_time": rng.choice(["10:00", "11:00", "11:00", "12:00"])},
                "_price": price, "_rooms": rooms, "_inventory": rng.randint(4, 30), "_cancel_days": rng.choice([1, 2, 3, 7]),
                "_flexible": rng.random() < 0.85, "_breakfast": rng.random() < 0.8 and stars >= 3 or rng.random() < 0.3,
            })
    return hotels


def _public(h):
    return {k: v for k, v in h.items() if not k.startswith("_")}


def hotel_by_id(hotel_id):
    m = re.fullmatch(r"htl_(\d+)_(\d{3})", hotel_id)
    if m and m.group(1) in CITIES:
        hotels = city_hotels(m.group(1))
        i = int(m.group(2)) - 1
        if 0 <= i < len(hotels):
            return CITIES[m.group(1)], hotels[i]
    return None, None


# ----- prices and availability -----

def _season(city, night):
    lat = city["latitude"]
    if lat > 23.5:
        months = [0.82, 0.82, 0.9, 0.98, 1.05, 1.15, 1.25, 1.25, 1.08, 0.98, 0.88, 1.05]
    elif lat < -23.5:
        months = [1.25, 1.2, 1.05, 0.95, 0.88, 0.82, 0.85, 0.85, 0.92, 1.0, 1.08, 1.25]
    else:
        months = [1.1, 1.05, 1.0, 1.0, 0.95, 0.92, 0.98, 1.0, 0.92, 0.95, 1.0, 1.15]
    return months[night.month - 1] * (1.12 if night.weekday() in (4, 5) else 1.0)


def _nightly(city, h, room, night):
    """(price of one room for the night in GBP, rooms of this type free that night)."""
    rng = _rng("night", h["id"], room[0], night.isoformat())
    season = _season(city, night)
    stock = max(1, int(h["_inventory"] * (0.5 if room[3] >= 1.9 else 1.0)))
    busy = min(0.97, rng.betavariate(2, 2) * season)
    free = 0 if rng.random() < 0.02 * season else max(0, round(stock * (1 - busy)))
    price = h["_price"] * room[3] * season * rng.uniform(0.94, 1.06) * (1.12 if free <= 2 else 1.0)
    return round(price), free


def _iso_utc(local_day, hhmm, tz):
    dt = datetime.combine(local_day, time(*map(int, hhmm.split(":"))), ZoneInfo(tz))
    return dt.astimezone(timezone.utc).isoformat().replace("+00:00", "Z")


def rates(city, h, check_in, nights, rooms, guests, adults):
    """Every room type and rate of the hotel for the stay, with whether it can take the group."""
    days = [check_in + timedelta(days=i) for i in range(nights)]
    country = city["country_code"]
    vat = VAT.get(country, 0.10)
    breakfast = round(h["_price"] * 0.12 + 6)
    out = []
    for room in h["_rooms"]:
        name, beds, sleeps = room[0], room[1], room[2]
        per_night = [_nightly(city, h, room, d) for d in days]
        free = min(f for _, f in per_night)
        fewest = min(zip(days, (f for _, f in per_night)), key=lambda x: x[1])   # first such night on a tie
        short = fewest if fewest[1] < rooms else None
        fits = sleeps * rooms >= guests
        options = [("room_only", False, 1.0)]
        if h["_flexible"]:
            options.append(("room_only", True, 1.12))
        if h["_breakfast"]:
            options.append(("breakfast", h["_flexible"], 1.12 if h["_flexible"] else 1.0))
        room_rates = []
        for board, flexible, factor in options:
            nightly = [{"date": d.isoformat(),
                        "amount": f"{(p * factor + (breakfast * min(guests, sleeps * rooms) / rooms if board == 'breakfast' else 0)) * rooms:.2f}"}
                       for d, (p, _) in zip(days, per_night)]
            total = round(sum(float(n["amount"]) for n in nightly), 2)
            base = round(total / (1 + vat), 2)
            city_tax = CITY_TAX.get(country, 0) * adults * nights   # children are exempt, as in most cities
            deadline = check_in - timedelta(days=h["_cancel_days"])
            rid = "rat_" + hashlib.sha256(f"{h['id']}|{name}|{board}|{flexible}|{check_in}|{nights}|{rooms}|{guests}"
                                          .encode()).hexdigest()[:16]
            room_rates.append({
                "id": rid,
                "board_type": board,
                "payment_type": "guarantee" if flexible else "pay_now",
                "total_amount": f"{total:.2f}", "base_amount": f"{base:.2f}", "tax_amount": f"{total - base:.2f}",
                "due_at_accommodation_amount": f"{city_tax:.2f}", "total_currency": CURRENCY,
                "nightly_prices": nightly,
                "cancellation_timeline": [{"refund_amount": f"{total:.2f}", "currency": CURRENCY,
                                           "before": _iso_utc(deadline, h["check_in_information"]["check_in_after_time"],
                                                              city["time_zone"])}]
                if flexible and deadline >= date.today() else [],
                "quantity_available": free,
            })
        out.append({
            "name": name, "beds": [{"type": t, "count": c} for t, c in beds], "max_occupancy": sleeps,
            "available": short is None and fits,
            "unavailable_reason": None if short is None and fits else (
                f"Sleeps {sleeps}; {rooms} room{'s' if rooms > 1 else ''} cannot take {guests} guests." if not fits
                else f"Sold out on {short[0].isoformat()}." if short[1] == 0
                else f"Only {short[1]} room{'s' if short[1] != 1 else ''} of this type free on {short[0].isoformat()} "
                     f"(the fewest of the stay); {rooms} requested."),
            "rates": room_rates,
        })
    return out


def _mixable(room_list, rooms, guests):
    """Whether rooms of different types, each sleeping an even share of the group, add up to enough."""
    share = -(-guests // rooms)
    return sum(min(rt["quantity_available"] for rt in r["rates"]) for r in room_list
               if r["max_occupancy"] >= share) >= rooms


def _cheapest(room_list, free_cancellation_only, board="any"):
    best = None
    for r in room_list:
        if not r["available"]:
            continue
        for rate in r["rates"]:
            if free_cancellation_only and not rate["cancellation_timeline"]:
                continue
            if board != "any" and rate["board_type"] != board:
                continue
            if best is None or float(rate["total_amount"]) < float(best[1]["total_amount"]):
                best = (r, rate)
    if not best:
        return None
    r, rate = best
    return {"room_name": r["name"], "board_type": rate["board_type"], "rate_id": rate["id"],
            "total_amount": rate["total_amount"], "total_currency": CURRENCY,
            "due_at_accommodation_amount": rate["due_at_accommodation_amount"],
            "free_cancellation_until": rate["cancellation_timeline"][0]["before"] if rate["cancellation_timeline"] else None}


# ----- HTTP -----

DOCS = f"""Fake Hotels API (v1). JSON in and out. Read-only: search, no booking.

Prices in {CURRENCY}, as decimal strings ("123.45"). Dates are YYYY-MM-DD. Distances in kilometres.
A stay is the nights from check_in_date up to, but not including, check_out_date.
Lists come as {{"data": [...], "meta": {{...}}}}; one item as {{"data": {{...}}}}.
Errors come as {{"errors": [{{"status", "code", "title", "detail", "source": {{"parameter"}}}}]}}.
Unknown or repeated query parameters are a 400 error.

GET /v1/cities?q=TEXT&country_code=PT&limit=10
    Cities of 15,000 people or more, worldwide, best match then largest first. Other spellings match too
    (Heraklion, Seville). Each has an id, centre,
    time zone, nearby airports and, for some, known places. Airports are IATA codes, as in the Fake
    Flights API, with distance_km and size: up to 3 large or medium airports within 150 km, those within
    60 km first, large before medium, then nearest first.
GET /v1/cities/{{id}}
GET /v1/hotels/search?city=Porto&check_in_date=YYYY-MM-DD&check_out_date=YYYY-MM-DD&rooms=2&adults=4
        &children=0&near=TEXT&radius_km=10&min_rating=3&free_cancellation_only=false&board_type=any
        &sort=distance&limit=30
    city is a name (the largest city of that name is used; add country_code=XX to choose) or use
    city_id from /v1/cities. near is a known place name from the city's "places", or "lat,lon";
    distances are from it, otherwise from the city centre. rooms 1 to {MAX_ROOMS}; adults 1 to {MAX_GUESTS}
    (default 2 per room); children 0 to 17 (no city tax); infants (under 2, in a cot) at most one per room,
    not counted towards occupancy; stays 1 to {MAX_NIGHTS} nights; check_in_date from today up to
    {MAX_DAYS_AHEAD} days ahead (check-out may fall later). Without country_code, meta warns when other
    cities share the name (Valencia alone means Venezuela).
    All rooms of a booking are one room type, and the group is shared across them. To mix types (two
    twins and a double), book each type separately; meta.available_with_mixed_room_types lists hotels
    where only that works. Prices are per room: the number of guests in a room changes only breakfast
    and city tax. Rooms sleep 1 to
    {MAX_SLEEPS}, so ask for at least guests / {MAX_SLEEPS} rooms (rounded up), or 400; for most groups,
    guests / 2 rooms fits more hotels.
    Only hotels that can take the group on every night are returned, each with its cheapest rate.
    meta counts the rest: unavailable_for_these_dates (all of them) and
    unavailable_because_rooms_too_small (no room type sleeps the group in that many rooms).
    cheapest_rate.total_amount excludes local city tax, given as due_at_accommodation_amount (paid at the hotel).
    board_type: any (default), room_only or breakfast; cheapest_rate is then the cheapest of that board.
    sort: distance (default), price, rating or review_score.
GET /v1/hotels/{{id}}
    One hotel: address, rating, amenities, room types.
GET /v1/hotels/{{id}}/rates?check_in_date=...&check_out_date=...&rooms=2&adults=4
    Every room type and rate for the stay: board type, nightly prices, cancellation timeline, rooms left (the fewest on any night),
    and, for rooms that cannot take the group, why (for example the night that is sold out).

The same query always returns the same results.
"""


class ApiError(Exception):
    def __init__(self, status, code, detail, parameter=None):
        super().__init__(detail)
        self.status, self.code, self.detail, self.parameter = status, code, detail, parameter

    def json(self):
        titles = {400: "Bad request", 404: "Not found", 405: "Method not allowed"}
        err = {"status": self.status, "code": self.code, "title": titles[self.status], "detail": self.detail}
        if self.parameter:
            err["source"] = {"parameter": self.parameter}
        return {"errors": [err]}


def _one(qs, name, required=False):
    v = qs.get(name, [""])[0].strip()
    if required and not v:
        raise ApiError(400, "MISSING_PARAMETER", f"'{name}' is required.", name)
    return v


def _date_param(qs, name):
    v = _one(qs, name, required=True)
    try:
        d = date.fromisoformat(v)
    except ValueError:
        raise ApiError(400, "INVALID_DATE", f"'{name}' must be a date in the form YYYY-MM-DD, got '{v}'.", name)
    if d < date.today():
        raise ApiError(400, "DATE_IN_PAST", f"'{name}' is in the past ({v}).", name)
    return d


def _int_param(qs, name, default, lo, hi):
    v = _one(qs, name)
    if not v:
        return default
    if not re.fullmatch(r"\d+", v) or not lo <= int(v) <= hi:
        raise ApiError(400, "INVALID_PARAMETER", f"'{name}' must be a whole number from {lo} to {hi}, got '{v}'.", name)
    return int(v)


def _float_param(qs, name, default, lo, hi):
    v = _one(qs, name)
    if not v:
        return default
    try:
        x = float(v)
    except ValueError:
        x = None
    if x is None or not lo <= x <= hi:
        raise ApiError(400, "INVALID_PARAMETER", f"'{name}' must be a number from {lo} to {hi}, got '{v}'.", name)
    return x


def _choice_param(qs, name, options, default):
    v = _one(qs, name).lower() or default
    if v not in options:
        raise ApiError(400, "INVALID_PARAMETER", f"'{name}' must be one of: {', '.join(options)}; got '{v}'.", name)
    return v


def _bool_param(qs, name):
    return _choice_param(qs, name, ["true", "false"], "false") == "true"


def _city_param(qs):
    city_id = _one(qs, "city_id")
    if city_id:
        if city_id not in CITIES:
            raise ApiError(404, "UNKNOWN_CITY", f"No city with id '{city_id}'. Find ids with GET /v1/cities?q=.", "city_id")
        return CITIES[city_id]
    name = _one(qs, "city")
    if not name:
        raise ApiError(400, "MISSING_PARAMETER", "Give 'city' (a name) or 'city_id'.", "city")
    found = find_cities(name, _one(qs, "country_code").upper())
    if not found:
        raise ApiError(404, "UNKNOWN_CITY", f"No city called '{name}' with 15,000 people or more. "
                       "Try GET /v1/cities?q= with part of the name.", "city")
    return found[0]


def _same_name(city, qs):
    """Other sizeable cities the 'city' name could mean, to warn when no country_code was given."""
    if _one(qs, "city_id") or _one(qs, "country_code"):
        return []
    q = _fold(_one(qs, "city"))
    return [{"id": c["id"], "name": c["name"], "country_code": c["country_code"], "population": c["population"]}
            for c in find_cities(q) if c["id"] != city["id"] and c["population"] >= 50000
            and (q in (c["_name"], c["_ascii"]) or q in c["_alts"])][:3]


def _stay_params(qs):
    check_in, check_out = _date_param(qs, "check_in_date"), _date_param(qs, "check_out_date")
    nights = (check_out - check_in).days
    if nights < 1:
        raise ApiError(400, "INVALID_DATE", "'check_out_date' must be after 'check_in_date'.", "check_out_date")
    if nights > MAX_NIGHTS:
        raise ApiError(400, "INVALID_DATE", f"A stay can be at most {MAX_NIGHTS} nights, got {nights}.", "check_out_date")
    last = date.today() + timedelta(days=MAX_DAYS_AHEAD)
    if check_in > last:
        raise ApiError(400, "DATE_TOO_FAR", f"'check_in_date' is more than {MAX_DAYS_AHEAD} days ahead; "
                       f"the last allowed date is {last.isoformat()}.", "check_in_date")
    rooms = _int_param(qs, "rooms", 1, 1, MAX_ROOMS)
    adults = _int_param(qs, "adults", min(2 * rooms, MAX_GUESTS), 1, MAX_GUESTS)
    children = _int_param(qs, "children", 0, 0, MAX_GUESTS)
    if adults + children > MAX_GUESTS:
        raise ApiError(400, "INVALID_PARAMETER", f"At most {MAX_GUESTS} guests per search.", "adults")
    if rooms > adults:
        raise ApiError(400, "INVALID_PARAMETER", "Each room needs at least one adult: 'rooms' must not exceed 'adults'.", "rooms")
    if adults + children > rooms * MAX_SLEEPS:
        need = -(-(adults + children) // MAX_SLEEPS)
        raise ApiError(400, "INVALID_PARAMETER", f"{adults + children} guests do not fit in {rooms} room"
                       f"{'s' if rooms > 1 else ''}: the largest rooms sleep {MAX_SLEEPS}, so ask for at least {need} rooms.",
                       "rooms")
    infants = _int_param(qs, "infants", 0, 0, MAX_GUESTS)
    if infants > rooms:
        raise ApiError(400, "INVALID_PARAMETER", f"At most one infant per room (one cot each): {infants} infants "
                       f"need at least {infants} rooms, got {rooms}.", "infants")
    return check_in, check_out, nights, rooms, adults, children, infants


def _near_param(qs, city):
    text = _one(qs, "near")
    if not text:
        return {"name": f"{city['name']} city centre", "latitude": city["latitude"],
                "longitude": city["longitude"], "matched": None}
    m = re.fullmatch(r"\s*(-?\d+(?:\.\d+)?)\s*,\s*(-?\d+(?:\.\d+)?)\s*", text)
    if m:
        la, lo = float(m.group(1)), float(m.group(2))
        if not (-90 <= la <= 90 and -180 <= lo <= 180):
            raise ApiError(400, "INVALID_PARAMETER", "'near' coordinates must be 'latitude,longitude'.", "near")
        return {"name": f"{la},{lo}", "latitude": la, "longitude": lo, "matched": True}
    t, words = _fold(text), set(re.findall(r"\w+", _fold(text)))
    places = _places(city["id"])
    for n, la, lo in places:
        name = _fold(n)
        if name == t or words <= set(re.findall(r"\w+", name)) or name in t:
            return {"name": n, "latitude": la, "longitude": lo, "matched": True}
    return {"name": f"{city['name']} city centre", "latitude": city["latitude"], "longitude": city["longitude"],
            "matched": False, "note": f"'{text}' is not a known place in {city['name']}; distances are from the "
                                      "city centre. Pass 'near' as 'latitude,longitude' for any other place."}


def _known(qs, *names):
    unknown = sorted(set(qs) - set(names))
    if unknown:
        hint = f"Parameters here: {', '.join(names)}." if names else "This endpoint takes no parameters."
        raise ApiError(400, "UNKNOWN_PARAMETER", f"Unknown parameter '{unknown[0]}'. {hint}", unknown[0])
    twice = sorted(k for k, v in qs.items() if len(v) > 1)
    if twice:
        raise ApiError(400, "DUPLICATE_PARAMETER", f"'{twice[0]}' is given more than once; give it once.", twice[0])


STAY = ("check_in_date", "check_out_date", "rooms", "adults", "children", "infants")


def route(path, qs):
    """Return (status, body) for a GET request; body is a dict, or a str for plain text."""
    path = path.rstrip("/") or "/"
    if path in ("/", "/v1", "/v1/docs"):
        return 200, DOCS
    if path == "/v1/cities":
        _known(qs, "q", "country_code", "limit")
        q = _one(qs, "q", required=True)
        found = find_cities(q, _one(qs, "country_code").upper())
        limit = _int_param(qs, "limit", 10, 1, 100)
        return 200, {"data": [city_json(c) for c in found[:limit]],
                     "meta": {"count": min(len(found), limit), "total": len(found)}}
    m = re.fullmatch(r"/v1/cities/(\d+)", path)
    if m:
        _known(qs)
        if m.group(1) not in CITIES:
            raise ApiError(404, "UNKNOWN_CITY", f"No city with id '{m.group(1)}'.")
        return 200, {"data": city_json(CITIES[m.group(1)])}
    if path == "/v1/hotels/search":
        _known(qs, "city", "city_id", "country_code", *STAY, "near", "radius_km", "min_rating",
               "free_cancellation_only", "board_type", "sort", "limit")
        city = _city_param(qs)
        others = _same_name(city, qs)
        check_in, check_out, nights, rooms, adults, children, infants = _stay_params(qs)
        near = _near_param(qs, city)
        radius = _float_param(qs, "radius_km", 50, 0.1, 100)
        min_rating = _int_param(qs, "min_rating", 1, 1, 5)
        free_cancel = _bool_param(qs, "free_cancellation_only")
        board = _choice_param(qs, "board_type", ["any", "room_only", "breakfast"], "any")
        sort = _choice_param(qs, "sort", ["distance", "price", "rating", "review_score"], "distance")
        limit = _int_param(qs, "limit", 30, 1, 100)
        guests = adults + children
        results, unavailable, too_small, no_board, mixed = [], 0, 0, 0, []
        for h in city_hotels(city["id"]):
            dist = km(h["location"]["latitude"], h["location"]["longitude"], near["latitude"], near["longitude"])
            if dist > radius or h["rating"] < min_rating:
                continue
            room_list = rates(city, h, check_in, nights, rooms, guests, adults)
            cheapest = _cheapest(room_list, free_cancel, board)
            if not cheapest:
                if board != "any" and not any(rt["board_type"] == board for r in room_list for rt in r["rates"]):
                    no_board += 1
                    continue
                unavailable += 1
                too_small += all(r["max_occupancy"] * rooms < guests for r in room_list)
                if _mixable(room_list, rooms, guests):
                    mixed.append(h["id"])
                continue
            results.append({**_public(h), "distance_km": round(dist, 1), "cheapest_rate": cheapest})
        key = {"distance": lambda r: (r["distance_km"], float(r["cheapest_rate"]["total_amount"])),
               "price": lambda r: (float(r["cheapest_rate"]["total_amount"]), r["distance_km"]),
               "rating": lambda r: (-r["rating"], -r["review_score"], r["distance_km"]),
               "review_score": lambda r: (-r["review_score"], r["distance_km"])}[sort]
        results.sort(key=key)
        return 200, {"data": results[:limit], "meta": {
            "count": min(len(results), limit), "total": len(results), "unavailable_for_these_dates": unavailable,
            "unavailable_because_rooms_too_small": too_small,
            **({"without_this_board_type": no_board} if board != "any" else {}),
            **({"available_with_mixed_room_types": {
                "hotel_ids": mixed[:20], "count": len(mixed),
                "note": "No single room type of these hotels has enough rooms for the whole stay, but their "
                        "room types together do. Book each type as its own search or /rates call with fewer "
                        "rooms (for example rooms=2 and rooms=1 instead of rooms=3)."}} if mixed else {}),
            "currency": CURRENCY, "city": city_json(city, brief=True), "near": near,
            **({"other_cities_with_this_name": others,
                "note": f"'{_one(qs, 'city')}' also names other cities; add country_code (for example "
                        f"country_code={others[0]['country_code']}) or use city_id to choose."} if others else {}),
            "search": {"check_in_date": check_in.isoformat(), "check_out_date": check_out.isoformat(), "nights": nights,
                       "rooms": rooms, "adults": adults, "children": children, "infants": infants, "radius_km": radius,
                       "min_rating": min_rating, "free_cancellation_only": free_cancel, "board_type": board,
                       "sort": sort}}}
    m = re.fullmatch(r"/v1/hotels/([^/]+)(/rates)?", path)
    if m:
        city, h = hotel_by_id(m.group(1))
        if not h:
            raise ApiError(404, "UNKNOWN_HOTEL", f"No hotel with id '{m.group(1)}'. Ids come from GET /v1/hotels/search.")
        _known(qs, *STAY) if m.group(2) else _known(qs)
        if not m.group(2):
            rooms = [{"name": r[0], "beds": [{"type": t, "count": c} for t, c in r[1]], "max_occupancy": r[2]}
                     for r in h["_rooms"]]
            return 200, {"data": {**_public(h), "city": city_json(city, brief=True), "rooms": rooms}}
        check_in, check_out, nights, rooms, adults, children, infants = _stay_params(qs)
        return 200, {"data": {"hotel_id": h["id"], "name": h["name"], "check_in_date": check_in.isoformat(),
                              "check_out_date": check_out.isoformat(), "nights": nights, "rooms": rooms,
                              "adults": adults, "children": children,
                              "infants": infants,
                              "room_types": rates(city, h, check_in, nights, rooms, adults + children, adults)}}
    raise ApiError(404, "NOT_FOUND", f"No endpoint at '{path}'. See GET /v1/docs.")


class Handler(BaseHTTPRequestHandler):
    server_version = "FakeHotelsAPI/1.0"

    def _send(self, status, body):
        if isinstance(body, str):
            data, ctype = body.encode(), "text/plain; charset=utf-8"
        else:
            data, ctype = json.dumps(body, ensure_ascii=False, indent=2).encode(), "application/json; charset=utf-8"
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Access-Control-Allow-Origin", "*")
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        url = urlparse(self.path)
        try:
            status, body = route(url.path, parse_qs(url.query))
        except ApiError as e:
            status, body = e.status, e.json()
        self._send(status, body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def _not_allowed(self):
        self._send(405, ApiError(405, "METHOD_NOT_ALLOWED", "This API is read-only: use GET.").json())

    do_POST = do_PUT = do_PATCH = do_DELETE = _not_allowed


def main():
    port = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PORT
    httpd = ThreadingHTTPServer(("127.0.0.1", port), Handler)
    print(f"Fake Hotels API on http://127.0.0.1:{port}  (GET /v1/docs for the endpoints; Ctrl+C to stop)", flush=True)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
