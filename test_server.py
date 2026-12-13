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
        cls.httpd = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
        server.Handler.log_message = lambda *a: None
        threading.Thread(target=cls.httpd.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.httpd.server_address[1]}"
        cls.check_in = date.today() + timedelta(days=60)
        cls.check_out = cls.check_in + timedelta(days=4)

    @classmethod
    def tearDownClass(cls):
        cls.httpd.shutdown()

    def get(self, path):
        try:
            with urlopen(self.base + path) as r:
                return r.status, json.loads(r.read())
        except HTTPError as e:
            return e.code, json.loads(e.read())

    def search(self, extra=""):
        return self.get(f"/v1/hotels/search?city=barcelona&check_in={self.check_in}&check_out={self.check_out}{extra}")

    def test_search_is_valid(self):
        status, body = self.search("&rooms=3&near=camp+nou")
        self.assertEqual(status, 200)
        self.assertEqual(body["near"]["name"], "Camp Nou")
        self.assertTrue(body["near"]["matched"])
        dists = [h["distance_km"] for h in body["hotels"]]
        self.assertEqual(dists, sorted(dists))
        for h in body["hotels"]:
            self.assertEqual(h["total_price"], h["price_per_night"] * 4 * 3)
            self.assertEqual(h["available"], h["unavailable_night"] is None)

    def test_unavailable_night_is_reported(self):
        # Across a long stay and many rooms some hotel will be short on some night.
        out = self.check_in + timedelta(days=server.MAX_NIGHTS)
        _, body = self.get(f"/v1/hotels/search?city=london&check_in={self.check_in}&check_out={out}&rooms=9")
        short = [h for h in body["hotels"] if not h["available"]]
        self.assertTrue(short)
        self.assertLess(short[0]["unavailable_night"]["rooms_free"], 9)

    def test_deterministic(self):
        self.assertEqual(self.search("&near=Sagrada"), self.search("&near=Sagrada"))

    def test_hotel_by_id(self):
        _, body = self.search()
        first = body["hotels"][0]
        status, hotel = self.get(f"/v1/hotels/{first['id']}")
        self.assertEqual(status, 200)
        self.assertEqual(hotel["name"], first["name"])
        self.assertEqual(self.get("/v1/hotels/barcelona-99")[0], 404)

    def test_bad_input(self):
        status, body = self.get(f"/v1/hotels/search?city=barcelona&check_in={self.check_out}&check_out={self.check_in}")
        self.assertEqual(status, 400)
        self.assertIn("after", body["error"]["message"])
        self.assertEqual(self.search("&rooms=10")[0], 400)
        self.assertEqual(self.get(f"/v1/hotels/search?city=atlantis&check_in={self.check_in}&check_out={self.check_out}")[0], 404)


if __name__ == "__main__":
    unittest.main()
