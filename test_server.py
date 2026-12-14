"""Self-check: python3 test_server.py. Starts the server on a free port and queries it."""

import json
import threading
import unittest
from datetime import date, timedelta
from http.server import ThreadingHTTPServer
from urllib.error import HTTPError
from urllib.request import urlopen

import server


class HotelsApiTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        server.Handler.log_message = lambda *a: None
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls.ci = date.today() + timedelta(days=60)
        cls.co = cls.ci + timedelta(days=3)

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def get(self, path):
        try:
            with urlopen(self.base + path) as r:
                return r.status, json.loads(r.read())
        except HTTPError as e:
            return e.code, json.loads(e.read())

    def search(self, extra="", city="city=Barcelona"):
        return self.get(f"/v1/hotels/search?{city}&check_in_date={self.ci}&check_out_date={self.co}{extra}")

    def test_search_is_consistent(self):
        status, body = self.search("&rooms=2&adults=4&near=camp+nou&limit=100")
        self.assertEqual(status, 200)
        self.assertEqual(body["meta"]["near"]["name"], "Camp Nou")
        self.assertEqual(body["meta"]["city"]["country_code"], "ES")
        dists = [h["distance_km"] for h in body["data"]]
        self.assertEqual(dists, sorted(dists))
        self.assertEqual(body["meta"]["total"] + body["meta"]["unavailable_for_these_dates"],
                         len(server.city_hotels(body["meta"]["city"]["id"])))

    def test_rates_add_up(self):
        _, body = self.search("&rooms=2&adults=4")
        hotel = body["data"][0]
        status, rates = self.get(f"/v1/hotels/{hotel['id']}/rates?check_in_date={self.ci}&check_out_date={self.co}&rooms=2&adults=4")
        self.assertEqual(status, 200)
        all_rates = [r for room in rates["data"]["room_types"] for r in room["rates"]]
        self.assertIn(hotel["cheapest_rate"]["rate_id"], [r["id"] for r in all_rates])
        for r in all_rates:
            self.assertEqual(len(r["nightly_prices"]), 3)
            self.assertAlmostEqual(sum(float(n["amount"]) for n in r["nightly_prices"]), float(r["total_amount"]), places=1)
            self.assertAlmostEqual(float(r["base_amount"]) + float(r["tax_amount"]), float(r["total_amount"]), places=2)
        for room in rates["data"]["room_types"]:
            self.assertEqual(room["available"], room["unavailable_reason"] is None)

    def test_full_hotel_says_why(self):
        # Nine rooms on a long stay: some room type in some hotel is short on some night.
        long_out = self.ci + timedelta(days=server.MAX_NIGHTS)
        reasons = []
        for h in server.city_hotels("2643743")[:15]:
            _, body = self.get(f"/v1/hotels/{h['id']}/rates?check_in_date={self.ci}&check_out_date={long_out}&rooms=9&adults=9")
            reasons += [r["unavailable_reason"] for r in body["data"]["room_types"] if r["unavailable_reason"]]
        self.assertTrue(any("free on" in r or "Sold out" in r for r in reasons))

    def test_deterministic(self):
        self.assertEqual(self.search("&near=41.39,2.16"), self.search("&near=41.39,2.16"))

    def test_cities_worldwide(self):
        status, body = self.get("/v1/cities?q=sao+paulo")
        self.assertEqual(status, 200)
        self.assertEqual(body["data"][0]["country_code"], "BR")
        self.assertTrue(body["data"][0]["airports"])
        self.assertEqual(self.search(city="city=Paris&country_code=US")[1]["meta"]["city"]["country_code"], "US")

    def test_bad_input(self):
        status, body = self.get(f"/v1/hotels/search?city=Barcelona&check_in_date={self.co}&check_out_date={self.ci}")
        self.assertEqual(status, 400)
        self.assertEqual(body["errors"][0]["source"]["parameter"], "check_out_date")
        self.assertEqual(self.search(city="city=Narnia")[0], 404)
        self.assertEqual(self.search("&rooms=10")[0], 400)
        self.assertEqual(self.get("/v1/hotels/htl_3128760_999")[0], 404)

    def test_trial_fixes(self):
        # A group too big for the rooms asked for gets a 400 that says how many rooms to ask for.
        status, body = self.search("&adults=5")
        self.assertEqual(status, 400)
        self.assertEqual(body["errors"][0]["source"]["parameter"], "rooms")
        self.assertIn("at least 2 rooms", body["errors"][0]["detail"])
        # The search's cheapest rate carries the city tax, matching /rates.
        status, body = self.search("&rooms=2&adults=5&limit=1")
        self.assertEqual(status, 200)
        self.assertIn("unavailable_because_rooms_too_small", body["meta"])
        cheap = body["data"][0]["cheapest_rate"]
        _, rates = self.get(f"/v1/hotels/{body['data'][0]['id']}/rates?check_in_date={self.ci}&check_out_date={self.co}&rooms=2&adults=5")
        match = [r for room in rates["data"]["room_types"] for r in room["rates"] if r["id"] == cheap["rate_id"]]
        self.assertEqual(match[0]["due_at_accommodation_amount"], cheap["due_at_accommodation_amount"])
        # City airports have a size.
        _, body = self.get("/v1/cities?q=rome&country_code=IT&limit=1")
        self.assertEqual({a["size"] for a in body["data"][0]["airports"]} - {"large", "medium"}, set())

    def test_trial_2_fixes(self):
        _, body = self.get("/v1/cities?q=heraklion")
        self.assertEqual(body["data"][0]["country_code"], "GR")
        _, body = self.search("&country_code=ES&rooms=1&adults=2&children=1&infants=1&near=Barceloneta+Beach&limit=1")
        self.assertTrue(body["meta"]["near"]["matched"])
        self.assertEqual(body["meta"]["search"]["infants"], 1)
        self.assertNotIn("other_cities_with_this_name", body["meta"])
        tax = float(body["data"][0]["cheapest_rate"]["due_at_accommodation_amount"])
        self.assertAlmostEqual(tax, server.CITY_TAX["ES"] * 2 * 3)   # adults only
        _, body = self.search("", "city=Valencia")
        self.assertIn("ES", [c["country_code"] for c in body["meta"]["other_cities_with_this_name"]])
        status, body = self.search("&infant=1")
        self.assertEqual((status, body["errors"][0]["code"]), (400, "UNKNOWN_PARAMETER"))

    def test_trial_3_fixes(self):
        status, body = self.search("&limit=1&limit=2")
        self.assertEqual((status, body["errors"][0]["code"]), (400, "DUPLICATE_PARAMETER"))
        # Each venue has six hotels near it; Tokyo's postcodes follow the ward (Big Sight is in Koto, 135).
        _, body = self.search("&near=Tokyo+Big+Sight&radius_km=3&rooms=1&adults=1&limit=100", "city=Tokyo")
        self.assertGreaterEqual(body["meta"]["total"] + body["meta"]["unavailable_for_these_dates"], 6)
        for h in body["data"]:
            self.assertTrue(h["location"]["address"]["postal_code"].startswith(("135", "105", "140")))
        _, body = self.search("&board_type=breakfast")
        self.assertTrue(body["data"])
        self.assertEqual({h["cheapest_rate"]["board_type"] for h in body["data"]}, {"breakfast"})
        self.assertIn("without_this_board_type", body["meta"])
        # The reason names the night with the fewest rooms, which is quantity_available.
        for h in server.city_hotels("3128760")[:15]:
            _, body = self.get(f"/v1/hotels/{h['id']}/rates?check_in_date={self.ci}&check_out_date={self.co}&rooms=9&adults=9")
            for rt in body["data"]["room_types"]:
                left = rt["rates"][0]["quantity_available"]
                if 0 < left < 9:
                    self.assertIn(f"Only {left} room", rt["unavailable_reason"])

    def test_trial_4_fixes(self):
        _, body = self.search("&limit=100", "city=Palma&country_code=ES")
        self.assertTrue(all(h["location"]["address"]["postal_code"].startswith("070") for h in body["data"]))
        status, body = self.search("&rooms=1&adults=2&infants=2")
        self.assertEqual(status, 400)
        self.assertIn("one infant per room", body["errors"][0]["detail"])
        _, body = self.get("/v1/cities?q=Faro&country_code=PT&limit=1")
        self.assertNotIn("PRM", [a["iata_code"] for a in body["data"][0]["airports"]])


if __name__ == "__main__":
    unittest.main()
