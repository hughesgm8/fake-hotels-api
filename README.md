# Fake Hotels API

A small hotel search API that runs on your own machine. It is not connected to
any hotel or booking site: the hotels are generated, but they sit around real
city centres and real venues, so distances, star ratings and prices behave like
a real search. Room availability is set per night, so a hotel can be full on one
night of a stay. The same query always returns the same hotels.

- Python 3.9 or later, standard library only. Nothing to install.
- Listens on `127.0.0.1` only. Makes no outbound network calls and writes nothing to disk.
- Read-only: there is search, but no booking.

## Run it

```bash
python3 server.py          # http://127.0.0.1:8102
python3 server.py 9000     # another port
```

Self-check: `python3 test_server.py`.

## Conventions

- Base URL `http://127.0.0.1:8102`. All endpoints are `GET` and versioned under `/v1/`.
- Responses are JSON (`application/json; charset=utf-8`). `GET /` and `GET /v1/docs` return a plain-text summary.
- Prices are whole pounds sterling (`GBP`). Distances are in kilometres.
- Dates are ISO 8601 `YYYY-MM-DD`. A stay is the nights from `check_in` up to, but not including, `check_out`.
- `check_in` must be from today up to 365 days ahead; a stay is 1 to 30 nights.
- CORS is open (`Access-Control-Allow-Origin: *`), so a browser page can call it directly.
- Errors use one shape, with HTTP status 400 (bad input) or 404 (unknown city, hotel or path):

```json
{
  "error": {
    "status": 400,
    "message": "'check_out' must be after 'check_in'."
  }
}
```

## `GET /v1/cities`

The 12 cities this API covers: `london`, `paris`, `barcelona`, `amsterdam`,
`berlin`, `rome`, `lisbon`, `new-york`, `dubai`, `tokyo`, `singapore`,
`edinburgh`. Each has its centre, the code of its main airport (matching the
Fake Flights API), its time zone and the known places (venues and landmarks)
you can search near.

```bash
curl "http://127.0.0.1:8102/v1/cities"
```

Response, shortened to one city and its first two places:

```json
{
  "cities": [
    {
      "key": "barcelona",
      "name": "Barcelona",
      "country": "Spain",
      "airport": "BCN",
      "time_zone": "Europe/Madrid",
      "centre": {
        "latitude": 41.3874,
        "longitude": 2.1686
      },
      "places": [
        {
          "name": "Sagrada Família",
          "latitude": 41.4036,
          "longitude": 2.1744
        },
        {
          "name": "Fira Barcelona Gran Via",
          "latitude": 41.3549,
          "longitude": 2.127
        }
      ]
    }
  ]
}
```

## `GET /v1/hotels/search`

Every hotel in the city (26 to 28 of them), with its distance from the place you
give, the price of the stay and whether it has the rooms on every night. Nearest
first, then cheapest. Unavailable hotels are included, marked `"available": false`.

| Parameter | Required | Meaning |
|---|---|---|
| `city` | yes | A city key or name from `/v1/cities`, ignoring case (`barcelona`, `New York`). |
| `check_in` | yes | First night, `YYYY-MM-DD`. |
| `check_out` | yes | Day of departure, after `check_in`. |
| `rooms` | no | Rooms needed on every night, 1 to 9. Default 1. |
| `near` | no | A known place in the city. Matched by name, ignoring case: the full name (`Camp Nou`), some of its words (`fira gran via`), or text that contains the name (`Rijksmuseum, Museumstraat 1`). If it is left out or not recognised, distances are from the city centre and `near.matched` is `false`. |

Fields of a hotel:

| Field | Meaning |
|---|---|
| `id` | Stable id, `<city>-<number>`, for example `barcelona-07`. Use it with `/v1/hotels/{id}`. |
| `name`, `stars` (2 to 5), `guest_score` (6.0 to 9.7) | |
| `latitude`, `longitude`, `distance_from_centre_km` | |
| `distance_km` | Distance from the `near` place (or the centre). |
| `price_per_night` | Price of one room for one night, in GBP. The same every night. |
| `nights`, `rooms` | As requested. |
| `total_price` | `price_per_night` times `nights` times `rooms`. |
| `free_cancellation` | `true` or `false`. |
| `available` | `true` if the hotel has at least `rooms` free on every night of the stay. |
| `unavailable_night` | `null` when available; otherwise the first night that fails: `{ "date", "rooms_free", "message" }`. |

```bash
curl "http://127.0.0.1:8102/v1/hotels/search?city=barcelona&check_in=2027-03-12&check_out=2027-03-15&rooms=2&near=Camp+Nou"
```

Response, shortened to the first two hotels:

```json
{
  "query": {
    "city": "barcelona",
    "check_in": "2027-03-12",
    "check_out": "2027-03-15",
    "nights": 3,
    "rooms": 2,
    "near": "Camp Nou"
  },
  "near": {
    "name": "Camp Nou",
    "latitude": 41.3809,
    "longitude": 2.1228,
    "matched": true
  },
  "currency": "GBP",
  "hotels": [
    {
      "id": "barcelona-19",
      "name": "Old Mill Inn",
      "city": "barcelona",
      "stars": 3,
      "guest_score": 8.8,
      "latitude": 41.38391,
      "longitude": 2.12818,
      "distance_from_centre_km": 3.4,
      "price_per_night": 117,
      "currency": "GBP",
      "free_cancellation": true,
      "distance_km": 0.6,
      "nights": 3,
      "rooms": 2,
      "total_price": 702,
      "available": true,
      "unavailable_night": null
    },
    {
      "id": "barcelona-20",
      "name": "Hawthorn Inn",
      "city": "barcelona",
      "stars": 5,
      "guest_score": 9.7,
      "latitude": 41.38402,
      "longitude": 2.13616,
      "distance_from_centre_km": 2.7,
      "price_per_night": 251,
      "currency": "GBP",
      "free_cancellation": true,
      "distance_km": 1.2,
      "nights": 3,
      "rooms": 2,
      "total_price": 1506,
      "available": true,
      "unavailable_night": null
    }
  ]
}
```

An unavailable hotel in the same search looks like this (other fields as above):

```json
{
  "id": "barcelona-07",
  "available": false,
  "unavailable_night": {
    "date": "2027-03-14",
    "rooms_free": 0,
    "message": "Sold out on 2027-03-14."
  }
}
```

When some rooms are left but not enough, the message reads
`"Only 1 room free on 2027-03-13; 3 requested."`

## `GET /v1/hotels/{id}`

One hotel by the id a search returned, without stay details.

```bash
curl "http://127.0.0.1:8102/v1/hotels/barcelona-07"
```

```json
{
  "id": "barcelona-07",
  "name": "The Foundry Rooms",
  "city": "barcelona",
  "stars": 4,
  "guest_score": 8.0,
  "latitude": 41.3976,
  "longitude": 2.14347,
  "distance_from_centre_km": 2.4,
  "price_per_night": 186,
  "currency": "GBP",
  "free_cancellation": true
}
```

Errors:

```bash
curl "http://127.0.0.1:8102/v1/hotels/search?city=Oslo&check_in=2027-03-12&check_out=2027-03-15"
# 404 {"error": {"status": 404, "message": "Unknown city 'Oslo'. Known cities: london, paris, barcelona, amsterdam, berlin, rome, lisbon, new-york, dubai, tokyo, singapore, edinburgh. See GET /v1/cities."}}
curl "http://127.0.0.1:8102/v1/hotels/search?city=barcelona&check_in=2027-03-15&check_out=2027-03-12"
# 400 {"error": {"status": 400, "message": "'check_out' must be after 'check_in'."}}
```
