"""Fake Hotels API: a small, self-contained hotel search service.

Standard library only. Run with `python3 server.py [port]` (default 8102).
Hotels are generated from a seed made of the city, and availability from a
seed made of the city, hotel and night, so the same query always returns the
same results. Nothing is written to disk and no network calls are made; the
server listens on 127.0.0.1 only.
"""

import hashlib
import json
import math
import random
import re
import sys
from datetime import date, timedelta
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, unquote, urlparse

DEFAULT_PORT = 8102
CURRENCY = "GBP"
MAX_ROOMS = 9
MAX_NIGHTS = 30
MAX_DAYS_AHEAD = 365

# key: (name, country, nearest airport, time zone, centre (lat, lon), typical 3-star price per night in GBP,
#       [(place, lat, lon), ...])
CITIES = {
    "london": ("London", "United Kingdom", "LHR", "Europe/London", (51.5074, -0.1278), 150, [
        ("ExCeL London", 51.5085, 0.0295), ("The O2", 51.5030, 0.0032),
        ("Wembley Stadium", 51.5560, -0.2796), ("British Museum", 51.5194, -0.1270),
        ("Tower of London", 51.5081, -0.0759), ("Olympia London", 51.4960, -0.2100),
        ("University College London", 51.5246, -0.1340)]),
    "paris": ("Paris", "France", "CDG", "Europe/Paris", (48.8566, 2.3522), 140, [
        ("Eiffel Tower", 48.8584, 2.2945), ("Louvre Museum", 48.8606, 2.3376),
        ("Stade de France", 48.9245, 2.3602), ("Paris Expo Porte de Versailles", 48.8323, 2.2875),
        ("Accor Arena", 48.8386, 2.3786), ("Sorbonne University", 48.8487, 2.3431)]),
    "barcelona": ("Barcelona", "Spain", "BCN", "Europe/Madrid", (41.3874, 2.1686), 110, [
        ("Sagrada Família", 41.4036, 2.1744), ("Fira Barcelona Gran Via", 41.3549, 2.1270),
        ("Camp Nou", 41.3809, 2.1228), ("Park Güell", 41.4145, 2.1527),
        ("CCIB Convention Centre", 41.4104, 2.2210), ("La Rambla", 41.3809, 2.1735)]),
    "amsterdam": ("Amsterdam", "Netherlands", "AMS", "Europe/Amsterdam", (52.3676, 4.9041), 150, [
        ("RAI Amsterdam", 52.3404, 4.8891), ("Rijksmuseum", 52.3600, 4.8852),
        ("Johan Cruijff ArenA", 52.3144, 4.9419), ("Anne Frank House", 52.3752, 4.8840),
        ("Ziggo Dome", 52.3134, 4.9375), ("Dam Square", 52.3731, 4.8926)]),
    "berlin": ("Berlin", "Germany", "BER", "Europe/Berlin", (52.5200, 13.4050), 100, [
        ("Brandenburg Gate", 52.5163, 13.3777), ("Messe Berlin", 52.5065, 13.2797),
        ("Olympiastadion", 52.5147, 13.2395), ("Museum Island", 52.5169, 13.4019),
        ("Uber Arena", 52.5053, 13.4430), ("Humboldt University", 52.5180, 13.3934)]),
    "rome": ("Rome", "Italy", "FCO", "Europe/Rome", (41.9028, 12.4964), 115, [
        ("Colosseum", 41.8902, 12.4922), ("Vatican Museums", 41.9065, 12.4536),
        ("Stadio Olimpico", 41.9341, 12.4547), ("Trevi Fountain", 41.9009, 12.4833),
        ("Pantheon", 41.8986, 12.4769), ("Fiera di Roma", 41.8043, 12.3638)]),
    "lisbon": ("Lisbon", "Portugal", "LIS", "Europe/Lisbon", (38.7223, -9.1393), 95, [
        ("Belém Tower", 38.6916, -9.2160), ("FIL Parque das Nações", 38.7680, -9.0940),
        ("MEO Arena", 38.7685, -9.0940), ("Estádio da Luz", 38.7527, -9.1847),
        ("Praça do Comércio", 38.7075, -9.1364), ("São Jorge Castle", 38.7139, -9.1335)]),
    "new-york": ("New York", "United States", "JFK", "America/New_York", (40.7549, -73.9840), 210, [
        ("Times Square", 40.7580, -73.9855), ("Javits Center", 40.7577, -74.0022),
        ("Madison Square Garden", 40.7505, -73.9934), ("Central Park", 40.7829, -73.9654),
        ("Barclays Center", 40.6826, -73.9754), ("Metropolitan Museum of Art", 40.7794, -73.9632)]),
    "dubai": ("Dubai", "United Arab Emirates", "DXB", "Asia/Dubai", (25.1972, 55.2744), 120, [
        ("Burj Khalifa", 25.1972, 55.2744), ("Dubai World Trade Centre", 25.2245, 55.2865),
        ("The Dubai Mall", 25.1985, 55.2796), ("Expo City Dubai", 24.9622, 55.1495),
        ("Coca-Cola Arena", 25.2048, 55.2620), ("Atlantis, The Palm", 25.1304, 55.1171)]),
    "tokyo": ("Tokyo", "Japan", "HND", "Asia/Tokyo", (35.6812, 139.7671), 120, [
        ("Tokyo Big Sight", 35.6298, 139.7943), ("Shibuya Crossing", 35.6595, 139.7005),
        ("Tokyo Dome", 35.7056, 139.7519), ("Senso-ji Temple", 35.7148, 139.7967),
        ("Tokyo Tower", 35.6586, 139.7454), ("Japan National Stadium", 35.6778, 139.7145)]),
    "singapore": ("Singapore", "Singapore", "SIN", "Asia/Singapore", (1.2903, 103.8520), 160, [
        ("Marina Bay Sands", 1.2834, 103.8607), ("Gardens by the Bay", 1.2816, 103.8636),
        ("Singapore EXPO", 1.3352, 103.9619), ("National Stadium", 1.3040, 103.8746),
        ("Suntec Convention Centre", 1.2937, 103.8574), ("National University of Singapore", 1.2966, 103.7764)]),
    "edinburgh": ("Edinburgh", "United Kingdom", "EDI", "Europe/London", (55.9533, -3.1883), 120, [
        ("Edinburgh Castle", 55.9486, -3.1999), ("EICC", 55.9461, -3.2093),
        ("Murrayfield Stadium", 55.9422, -3.2409), ("Palace of Holyroodhouse", 55.9527, -3.1722),
        ("University of Edinburgh", 55.9445, -3.1892), ("Royal Highland Centre", 55.9416, -3.3729)]),
}

NAMES = ["The Linden", "Harbourview", "Northgate", "Meridian House", "The Alder", "Brightwater",
         "Old Mill", "The Larch", "Kingsway", "Wren & Oak", "Stonebridge", "The Foundry",
         "Copperleaf", "Halcyon", "The Mariner", "Juniper", "Ashcombe", "Lantern House",
         "The Weaver", "Beacon", "Silverbirch", "The Cloister", "Parkside", "Gallery",
         "Rosemount", "The Quayside", "Fernhill", "The Arcade", "Highfield", "Elm Court",
         "The Cartographer", "Bramble", "Lighthouse", "The Atelier", "Hawthorn", "Marlowe"]
KINDS = ["Hotel", "Suites", "Inn", "Residences", "Hotel & Spa", "Apartments", "Rooms"]
STAR_PRICE = {2: 0.62, 3: 1.0, 4: 1.55, 5: 2.5}
SOLD_OUT_CHANCE = 0.03   # chance a hotel has no rooms at all on a given night
TIGHT_CHANCE = 0.05      # chance it has only 1 to 3 rooms left that night
MAX_ROOMS_FREE = 20      # otherwise 6 to 20 rooms free

DOCS = f"""Fake Hotels API (v1). JSON in and out. Prices in {CURRENCY}.
Dates are ISO 8601 (YYYY-MM-DD). Distances in kilometres.

GET /v1/cities
    Cities this API covers, each with its key, centre and known places (venues and landmarks).

GET /v1/hotels/search?city=barcelona&check_in=YYYY-MM-DD&check_out=YYYY-MM-DD&rooms=2&near=Camp+Nou
    Hotels in the city for the stay, nearest first. city is a key or name from /v1/cities.
    check_out must be after check_in (1 to {MAX_NIGHTS} nights); dates from today up to {MAX_DAYS_AHEAD} days ahead.
    rooms is 1 to {MAX_ROOMS} (default 1). near (optional) is a known place in the city; distances are
    measured from it, or from the city centre when it is left out or not recognised (see "near.matched").
    A hotel is available only if it has the rooms on every night; otherwise "unavailable_night" gives
    the first night that fails and how many rooms were free.

GET /v1/hotels/ID
    One hotel by the id a search returned.

Errors: {{"error": {{"status": 400, "message": "..."}}}} with HTTP status 400 or 404.
The same query always returns the same hotels.
"""


class ApiError(Exception):
    def __init__(self, status, message):
        super().__init__(message)
        self.status, self.message = status, message


def _rng(*parts) -> random.Random:
    seed = hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()
    return random.Random(int(seed[:16], 16))


def _km(lat1, lon1, lat2, lon2) -> float:
    """Great-circle distance."""
    la1, lo1, la2, lo2 = map(math.radians, (lat1, lon1, lat2, lon2))
    h = math.sin((la2 - la1) / 2) ** 2 + math.cos(la1) * math.cos(la2) * math.sin((lo2 - lo1) / 2) ** 2
    return 2 * 6371.0 * math.asin(math.sqrt(h))


def _destination(lat, lon, km, bearing_deg):
    """The point `km` away from (lat, lon) on the given bearing."""
    d, b = km / 6371.0, math.radians(bearing_deg)
    la1, lo1 = math.radians(lat), math.radians(lon)
    la2 = math.asin(math.sin(la1) * math.cos(d) + math.cos(la1) * math.sin(d) * math.cos(b))
    lo2 = lo1 + math.atan2(math.sin(b) * math.sin(d) * math.cos(la1), math.cos(d) - math.sin(la1) * math.sin(la2))
    return math.degrees(la2), math.degrees(lo2)


def _city_json(key):
    name, country, airport, tz, (lat, lon), _, places = CITIES[key]
    return {"key": key, "name": name, "country": country, "airport": airport, "time_zone": tz,
            "centre": {"latitude": lat, "longitude": lon},
            "places": [{"name": n, "latitude": la, "longitude": lo} for n, la, lo in places]}


def city_hotels(key):
    """The city's hotels: most around the centre, two near each known place.
    Seeded by city, so the same hotels appear whatever place is chosen."""
    name, country, _, _, centre, base, places = CITIES[key]
    rng = _rng("hotels", key)
    anchors = [(centre, 14, 4.5)] + [((la, lo), 2, 1.2) for _, la, lo in places]
    names = [f"{n} {rng.choice(KINDS)}" for n in rng.sample(NAMES, k=len(NAMES))]  # each name used once
    hotels = []
    for (alat, alon), count, spread_km in anchors:
        for _ in range(count):
            lat, lon = _destination(alat, alon, spread_km * rng.random() ** 1.6 + 0.08, rng.uniform(0, 360))
            stars = rng.choices([2, 3, 4, 5], [0.15, 0.4, 0.33, 0.12])[0]
            from_centre = _km(lat, lon, *centre)
            central = 1.25 if from_centre < 1.5 else (1.0 if from_centre < 5 else 0.82)
            price = base * STAR_PRICE[stars] * central * rng.uniform(0.82, 1.22)
            score = min(9.7, max(6.0, rng.gauss(6.6 + stars * 0.55, 0.45)))
            hotels.append({
                "id": f"{key}-{len(hotels) + 1:02d}",
                "name": names[len(hotels)],
                "city": key,
                "stars": stars,
                "guest_score": round(score, 1),
                "latitude": round(lat, 5), "longitude": round(lon, 5),
                "distance_from_centre_km": round(from_centre, 1),
                "price_per_night": int(round(price)),
                "currency": CURRENCY,
                "free_cancellation": rng.random() < 0.55,
            })
    return hotels


def rooms_free(key, hotel_id, night) -> int:
    """Rooms free on one night. Seeded by city, hotel and night, so overlapping
    stays agree and the same dates always give the same answer."""
    rng = _rng("rooms", key, hotel_id, night.isoformat())
    roll = rng.random()
    if roll < SOLD_OUT_CHANCE:
        return 0
    if roll < SOLD_OUT_CHANCE + TIGHT_CHANCE:
        return rng.randint(1, 3)
    return rng.randint(6, MAX_ROOMS_FREE)


def first_short_night(key, hotel_id, check_in, nights, rooms):
    """The first night without enough rooms, or None if every night has them."""
    for i in range(nights):
        night = check_in + timedelta(days=i)
        free = rooms_free(key, hotel_id, night)
        if free < rooms:
            msg = f"Sold out on {night.isoformat()}." if free == 0 else \
                f"Only {free} room{'s' if free != 1 else ''} free on {night.isoformat()}; {rooms} requested."
            return {"date": night.isoformat(), "rooms_free": free, "message": msg}
    return None


def find_place(key, text):
    """Return (name, lat, lon, matched). Matches a known place by name, ignoring case:
    exactly, or when every word typed appears in the place's name ("fira gran via"),
    or the place's name appears in what was typed ("Rijksmuseum, Museumstraat 1").
    Otherwise falls back to the city centre."""
    name, _, _, _, (clat, clon), _, places = CITIES[key]
    t = (text or "").strip().lower()
    if t:
        words = set(re.findall(r"\w+", t))
        for p in places:
            if p[0].lower() == t:
                return (*p, True)
        for p in places:
            n = p[0].lower()
            if words <= set(re.findall(r"\w+", n)) or n in t:
                return (*p, True)
    return f"{name} city centre", clat, clon, False


def search(key, check_in, nights, rooms, near):
    pname, plat, plon, matched = find_place(key, near)
    out = []
    for h in city_hotels(key):
        short = first_short_night(key, h["id"], check_in, nights, rooms)
        out.append({**h, "distance_km": round(_km(h["latitude"], h["longitude"], plat, plon), 1),
                    "nights": nights, "rooms": rooms,
                    "total_price": h["price_per_night"] * nights * rooms,
                    "available": short is None, "unavailable_night": short})
    out.sort(key=lambda h: (h["distance_km"], h["price_per_night"]))
    return {"name": pname, "latitude": plat, "longitude": plon, "matched": matched}, out


# ----- request parsing -----

def _one(qs, name, required=False):
    v = qs.get(name, [""])[0].strip()
    if required and not v:
        raise ApiError(400, f"Missing required parameter '{name}'.")
    return v


def _city(qs):
    v = _one(qs, "city", required=True)
    for key, c in CITIES.items():
        if v.lower() in (key, c[0].lower()):
            return key
    raise ApiError(404, f"Unknown city '{v}'. Known cities: {', '.join(CITIES)}. See GET /v1/cities.")


def _date(qs, name):
    v = _one(qs, name, required=True)
    try:
        d = date.fromisoformat(v)
    except ValueError:
        raise ApiError(400, f"'{name}' must be a date in the form YYYY-MM-DD, got '{v}'.")
    if d < date.today():
        raise ApiError(400, f"'{name}' is in the past ({v}).")
    return d


def _int(qs, name, default, lo, hi):
    v = _one(qs, name)
    if not v:
        return default
    if not re.fullmatch(r"\d+", v) or not lo <= int(v) <= hi:
        raise ApiError(400, f"'{name}' must be a whole number from {lo} to {hi}, got '{v}'.")
    return int(v)


def route(path, qs):
    """Return (status, body) for a GET request. body is a dict, or a str for plain text."""
    path = path.rstrip("/") or "/"
    if path in ("/", "/v1", "/v1/docs"):
        return 200, DOCS
    if path == "/v1/cities":
        return 200, {"cities": [_city_json(k) for k in CITIES]}
    if path == "/v1/hotels/search":
        key = _city(qs)
        check_in, check_out = _date(qs, "check_in"), _date(qs, "check_out")
        nights = (check_out - check_in).days
        if nights < 1:
            raise ApiError(400, "'check_out' must be after 'check_in'.")
        if nights > MAX_NIGHTS:
            raise ApiError(400, f"A stay can be at most {MAX_NIGHTS} nights, got {nights}.")
        if check_in > date.today() + timedelta(days=MAX_DAYS_AHEAD):
            raise ApiError(400, f"'check_in' is more than {MAX_DAYS_AHEAD} days ahead ({check_in}).")
        rooms = _int(qs, "rooms", 1, 1, MAX_ROOMS)
        near, hotels = search(key, check_in, nights, rooms, _one(qs, "near"))
        return 200, {
            "query": {"city": key, "check_in": check_in.isoformat(), "check_out": check_out.isoformat(),
                      "nights": nights, "rooms": rooms, "near": _one(qs, "near") or None},
            "near": near, "currency": CURRENCY, "hotels": hotels,
        }
    m = re.fullmatch(r"/v1/hotels/([^/]+)", path)
    if m:
        hotel_id = unquote(m.group(1)).lower()
        key = hotel_id.rsplit("-", 1)[0]
        if key in CITIES:
            for h in city_hotels(key):
                if h["id"] == hotel_id:
                    return 200, h
        raise ApiError(404, f"No hotel with id '{hotel_id}'. Ids come from GET /v1/hotels/search.")
    raise ApiError(404, f"No endpoint at '{path}'. See GET /v1/docs.")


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
            status, body = e.status, {"error": {"status": e.status, "message": e.message}}
        self._send(status, body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")
        self.end_headers()

    def _not_allowed(self):
        self._send(405, {"error": {"status": 405, "message": "This API is read-only: use GET."}})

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
