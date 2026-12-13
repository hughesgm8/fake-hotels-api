# Fake Hotels API

A hotel search API that runs on your own machine, for prototypes and studies
that need hotel data without a real supplier.

**Real:** the places. Every city in the world with 15,000 people or more
(34,278 of them) is covered, with its real centre, population, time zone and
nearest airports. The airport codes match the Fake Flights API, so a trip
planner can join the two. Twelve cities also have real venues and landmarks to
search near: London, Paris, Barcelona, Amsterdam, Berlin, Rome, Lisbon, New
York, Dubai, Tokyo, Singapore and Edinburgh. For anywhere else, `near` takes
coordinates.

**Generated:** the hotels and everything about them. Larger cities have more
hotels (up to about 60), spread around the centre, with a mix of independents
and six fictional chains. Each hotel has a star rating, review score, address,
amenities, check-in times and room types with beds and occupancy. Prices follow
the country's price level, city size, stars, distance from the centre, season
(by hemisphere) and weekends. Availability is set per room type per night, so a
hotel can be full on one night of a stay. Rates come with breakfast or without,
and are flexible or non-refundable, with a cancellation timeline, VAT and local
city tax.

The same query always returns the same results, and overlapping stays agree.

- Python 3.9 or later, standard library only. Nothing to install.
- Listens on `127.0.0.1` only. Makes no network calls and writes nothing to disk.
- Read-only: there is search, but no booking.

The response shapes follow real hotel APIs, in a simplified form:
[Duffel Stays](https://duffel.com/docs/api/v2/search) (accommodation, rooms,
rates, board types, cancellation timeline) and
[Amadeus Hotel Search](https://github.com/amadeus4dev/amadeus-open-api-specification)
(nightly price changes, error format).

## Run it

```bash
python3 server.py          # http://127.0.0.1:8102
python3 server.py 9000     # another port
```

Self-check: `python3 test_server.py`.

## Conventions

- Base URL `http://127.0.0.1:8102`. All endpoints are `GET`, under `/v1/`.
- `GET /` and `GET /v1/docs` return a plain-text summary of the endpoints.
- A list comes as `{"data": [...], "meta": {...}}` and a single item as `{"data": {...}}`.
- Money is pounds sterling (`GBP`), given as decimal strings such as `"123.45"`, as real hotel APIs do. Parse them before doing arithmetic.
- Dates are `YYYY-MM-DD`. A stay is the nights from `check_in_date` up to, but not including, `check_out_date`: 1 to 30 nights, checking in from today to 330 days ahead (the error for a later date names the last allowed date).
- Cancellation deadlines (`before`) are in UTC, for example `"2027-05-11T15:00:00Z"`.
- Distances are in kilometres. `rating` is the star rating, 1 to 5. `review_score` runs from 6.0 to 9.7.
- CORS is open (`Access-Control-Allow-Origin: *`), so a web page can call the API directly.
- Errors come as a list, with HTTP status 400 (bad input) or 404 (unknown city, hotel or path):

```bash
curl "http://127.0.0.1:8102/v1/hotels/search?city=Porto&check_in_date=2027-05-17&check_out_date=2027-05-14"
# HTTP 400
```

```json
{
  "errors": [
    {
      "status": 400,
      "code": "INVALID_DATE",
      "title": "Bad request",
      "detail": "'check_out_date' must be after 'check_in_date'.",
      "source": {
        "parameter": "check_out_date"
      }
    }
  ]
}
```

## `GET /v1/cities`

Find a city. Exact name matches come first, then names starting with the text,
then names containing it, with larger cities first within each group.

| Parameter | Required | Meaning |
|---|---|---|
| `q` | yes | City name or part of it. Case and accents are ignored. |
| `country_code` | no | ISO 3166 two-letter code, to tell apart places with the same name (`Paris` in `FR` or `US`). |
| `limit` | no | 1 to 100. Default 10. |

Each city has an `id`, centre, `time_zone`, `population`, up to three `airports`
within 150 km (IATA codes as in the Fake Flights API, each with `distance_km`
and `size`; those within 60 km come first, large before medium, then nearest
first, so check all of them: Rome lists Ciampino before Fiumicino), its known `places` (empty for most cities) and `hotel_count`.

```bash
curl "http://127.0.0.1:8102/v1/cities?q=porto&limit=1"
```

```json
{
  "data": [
    {
      "id": "2735943",
      "name": "Porto",
      "country_code": "PT",
      "country_name": "Portugal",
      "latitude": 41.1485,
      "longitude": -8.611,
      "time_zone": "Europe/Lisbon",
      "population": 252687,
      "airports": [
        {
          "iata_code": "OPO",
          "distance_km": 13,
          "size": "large"
        },
        {
          "iata_code": "VRL",
          "distance_km": 76,
          "size": "medium"
        },
        {
          "iata_code": "VSE",
          "distance_km": 77,
          "size": "medium"
        }
      ],
      "places": [],
      "hotel_count": 16
    }
  ],
  "meta": {
    "count": 1,
    "total": 27
  }
}
```

`GET /v1/cities/{id}` returns one city.

## `GET /v1/hotels/search`

The hotels that can take the whole group on every night of the stay, each with
its cheapest rate.

| Parameter | Required | Meaning |
|---|---|---|
| `city` or `city_id` | yes | A city name (the largest city of that name; add `country_code` to choose another) or an `id` from `/v1/cities`. |
| `check_in_date`, `check_out_date` | yes | The stay. |
| `rooms` | no | Rooms needed every night, 1 to 9. Default 1. All rooms are one room type, and rooms sleep at most 4, so ask for at least guests / 4 rooms (rounded up), or the search returns 400. Guests / 2 rooms fits most hotels. |
| `adults` | no | 1 to 18, at least one per room. Default 2 per room. |
| `children` | no | 0 to 17. Children count towards room occupancy. Default 0. |
| `near` | no | A known place in the city, by name (`Camp Nou`, `fira gran via`), or `latitude,longitude` for any other place. Distances are measured from it, or from the city centre without it. `meta.near.matched` is `false` if the name was not recognised. |
| `radius_km` | no | Only hotels within this distance of `near` or the centre. 0.1 to 100. Default 50. |
| `min_rating` | no | Minimum stars, 1 to 5. |
| `free_cancellation_only` | no | `true` to use only rates that can be cancelled for a full refund. Default `false`. |
| `sort` | no | `distance` (default), `price`, `rating` or `review_score`. |
| `limit` | no | 1 to 100. Default 30. |

`meta.unavailable_for_these_dates` counts the city's hotels left out because
they cannot take the group for the whole stay, and
`meta.unavailable_because_rooms_too_small` counts those of them where no room
type sleeps the group in that many rooms (ask for more rooms to see them). `GET /v1/hotels/{id}/rates`
shows why.

Each result has the hotel's details, `distance_km` and `cheapest_rate`: room
name, board type, `rate_id`, `total_amount` for the whole stay and all rooms,
`due_at_accommodation_amount` (local city tax, paid at the hotel on top of
`total_amount`), and `free_cancellation_until` (`null` if non-refundable).

Example: two rooms for four adults in Porto, Friday to Monday (the full response
has 15 hotels):

```bash
curl "http://127.0.0.1:8102/v1/hotels/search?city=Porto&check_in_date=2027-05-14&check_out_date=2027-05-17&rooms=2&adults=4&limit=2"
```

```json
{
  "data": [
    {
      "id": "htl_2735943_015",
      "name": "The Lamplighter",
      "rating": 3,
      "review_score": 8.2,
      "review_count": 695,
      "chain": null,
      "brand": null,
      "location": {
        "address": {
          "line_one": "Avenida do Carmo, 40",
          "city_name": "Porto",
          "postal_code": "4421-676",
          "country_code": "PT"
        },
        "latitude": 41.14732,
        "longitude": -8.61264
      },
      "distance_from_centre_km": 0.2,
      "amenities": [
        {
          "type": "wifi",
          "description": "Free Wi-Fi"
        },
        {
          "type": "24_hour_front_desk",
          "description": "24-hour front desk"
        },
        {
          "type": "laundry",
          "description": "Laundry"
        },
        {
          "type": "restaurant",
          "description": "Restaurant"
        },
        {
          "type": "parking",
          "description": "Parking"
        },
        {
          "type": "gym",
          "description": "Gym"
        },
        {
          "type": "accessibility_mobility",
          "description": "Accessible rooms"
        },
        {
          "type": "pets_allowed",
          "description": "Pets allowed"
        }
      ],
      "check_in_information": {
        "check_in_after_time": "14:00",
        "check_out_before_time": "11:00"
      },
      "distance_km": 0.2,
      "cheapest_rate": {
        "room_name": "Standard Double Room",
        "board_type": "room_only",
        "rate_id": "rat_b72d80cebacde569",
        "total_amount": "570.00",
        "total_currency": "GBP",
        "due_at_accommodation_amount": "24.00",
        "free_cancellation_until": null
      }
    },
    {
      "id": "htl_2735943_009",
      "name": "Signal House Hotel",
      "rating": 4,
      "review_score": 8.3,
      "review_count": 484,
      "chain": null,
      "brand": null,
      "location": {
        "address": {
          "line_one": "Rua das Flores, 103",
          "city_name": "Porto",
          "postal_code": "9235-111",
          "country_code": "PT"
        },
        "latitude": 41.14731,
        "longitude": -8.61186
      },
      "distance_from_centre_km": 0.2,
      "amenities": [
        {
          "type": "wifi",
          "description": "Free Wi-Fi"
        },
        {
          "type": "24_hour_front_desk",
          "description": "24-hour front desk"
        },
        {
          "type": "laundry",
          "description": "Laundry"
        },
        {
          "type": "restaurant",
          "description": "Restaurant"
        },
        {
          "type": "parking",
          "description": "Parking"
        },
        {
          "type": "gym",
          "description": "Gym"
        },
        {
          "type": "room_service",
          "description": "Room service"
        },
        {
          "type": "business_centre",
          "description": "Business centre"
        },
        {
          "type": "accessibility_mobility",
          "description": "Accessible rooms"
        },
        {
          "type": "concierge",
          "description": "Concierge"
        },
        {
          "type": "pool",
          "description": "Pool"
        },
        {
          "type": "spa",
          "description": "Spa"
        },
        {
          "type": "lounge",
          "description": "Lounge"
        },
        {
          "type": "pets_allowed",
          "description": "Pets allowed"
        }
      ],
      "check_in_information": {
        "check_in_after_time": "14:00",
        "check_out_before_time": "11:00"
      },
      "distance_km": 0.2,
      "cheapest_rate": {
        "room_name": "Twin Room",
        "board_type": "room_only",
        "rate_id": "rat_fd3fb03b26cce64e",
        "total_amount": "786.00",
        "total_currency": "GBP",
        "due_at_accommodation_amount": "24.00",
        "free_cancellation_until": null
      }
    }
  ],
  "meta": {
    "count": 2,
    "total": 15,
    "unavailable_for_these_dates": 1,
    "unavailable_because_rooms_too_small": 0,
    "currency": "GBP",
    "city": {
      "id": "2735943",
      "name": "Porto",
      "country_code": "PT",
      "country_name": "Portugal",
      "latitude": 41.1485,
      "longitude": -8.611,
      "time_zone": "Europe/Lisbon"
    },
    "near": {
      "name": "Porto city centre",
      "latitude": 41.1485,
      "longitude": -8.611,
      "matched": null
    },
    "search": {
      "check_in_date": "2027-05-14",
      "check_out_date": "2027-05-17",
      "nights": 3,
      "rooms": 2,
      "adults": 4,
      "children": 0,
      "radius_km": 50,
      "min_rating": 1,
      "free_cancellation_only": false,
      "sort": "distance"
    }
  }
}
```

## `GET /v1/hotels/{id}`

One hotel, with its room types (beds and `max_occupancy`) but no prices.

```bash
curl "http://127.0.0.1:8102/v1/hotels/htl_2735943_015"
```

```json
{
  "data": {
    "id": "htl_2735943_015",
    "name": "The Lamplighter",
    "rating": 3,
    "review_score": 8.2,
    "review_count": 695,
    "chain": null,
    "brand": null,
    "location": {
      "address": {
        "line_one": "Avenida do Carmo, 40",
        "city_name": "Porto",
        "postal_code": "4421-676",
        "country_code": "PT"
      },
      "latitude": 41.14732,
      "longitude": -8.61264
    },
    "distance_from_centre_km": 0.2,
    "amenities": [
      {
        "type": "wifi",
        "description": "Free Wi-Fi"
      },
      {
        "type": "24_hour_front_desk",
        "description": "24-hour front desk"
      },
      {
        "type": "laundry",
        "description": "Laundry"
      },
      {
        "type": "restaurant",
        "description": "Restaurant"
      },
      {
        "type": "parking",
        "description": "Parking"
      },
      {
        "type": "gym",
        "description": "Gym"
      },
      {
        "type": "accessibility_mobility",
        "description": "Accessible rooms"
      },
      {
        "type": "pets_allowed",
        "description": "Pets allowed"
      }
    ],
    "check_in_information": {
      "check_in_after_time": "14:00",
      "check_out_before_time": "11:00"
    },
    "city": {
      "id": "2735943",
      "name": "Porto",
      "country_code": "PT",
      "country_name": "Portugal",
      "latitude": 41.1485,
      "longitude": -8.611,
      "time_zone": "Europe/Lisbon"
    },
    "rooms": [
      {
        "name": "Standard Double Room",
        "beds": [
          {
            "type": "double",
            "count": 1
          }
        ],
        "max_occupancy": 2
      },
      {
        "name": "Superior King Room",
        "beds": [
          {
            "type": "king",
            "count": 1
          }
        ],
        "max_occupancy": 2
      },
      {
        "name": "Family Room",
        "beds": [
          {
            "type": "double",
            "count": 1
          },
          {
            "type": "sofabed",
            "count": 1
          }
        ],
        "max_occupancy": 4
      }
    ]
  }
}
```

## `GET /v1/hotels/{id}/rates`

Every room type of one hotel for a stay, with all its rates. It takes the same
`check_in_date`, `check_out_date`, `rooms`, `adults` and `children` as search.

Each room type has `available` and, when `false`, an `unavailable_reason`. That
is either the first night without enough rooms of that type ("Sold out on
2027-05-15.", "Only 1 room of this type free on 2027-05-15; 2 requested.") or a
room too small for the group.

Each rate has:

| Field | Meaning |
|---|---|
| `id` | Unique for the stay; matches `cheapest_rate.rate_id` in search. |
| `board_type` | `room_only` or `breakfast`. |
| `payment_type` | `pay_now` (non-refundable, paid at booking) or `guarantee` (card held, pay at the hotel). |
| `total_amount` | For all rooms and nights: `base_amount` plus `tax_amount` (VAT). |
| `due_at_accommodation_amount` | Local city tax, paid at the hotel on top of `total_amount`; `"0.00"` where there is none. |
| `nightly_prices` | One entry per night (all rooms together); weekends and busy nights cost more. |
| `cancellation_timeline` | `[{"refund_amount", "currency", "before"}]`: a full refund before that time. An empty list means non-refundable. |
| `quantity_available` | Rooms of this type free on every night of the stay. |

Example, shortened to the first room type:

```bash
curl "http://127.0.0.1:8102/v1/hotels/htl_2735943_015/rates?check_in_date=2027-05-14&check_out_date=2027-05-17&rooms=2&adults=4"
```

```json
{
  "data": {
    "hotel_id": "htl_2735943_015",
    "name": "The Lamplighter",
    "check_in_date": "2027-05-14",
    "check_out_date": "2027-05-17",
    "nights": 3,
    "rooms": 2,
    "adults": 4,
    "children": 0,
    "room_types": [
      {
        "name": "Standard Double Room",
        "beds": [
          {
            "type": "double",
            "count": 1
          }
        ],
        "max_occupancy": 2,
        "available": true,
        "unavailable_reason": null,
        "rates": [
          {
            "id": "rat_b72d80cebacde569",
            "board_type": "room_only",
            "payment_type": "pay_now",
            "total_amount": "570.00",
            "base_amount": "537.74",
            "tax_amount": "32.26",
            "due_at_accommodation_amount": "24.00",
            "total_currency": "GBP",
            "nightly_prices": [
              {
                "date": "2027-05-14",
                "amount": "194.00"
              },
              {
                "date": "2027-05-15",
                "amount": "202.00"
              },
              {
                "date": "2027-05-16",
                "amount": "174.00"
              }
            ],
            "cancellation_timeline": [],
            "quantity_available": 6
          },
          {
            "id": "rat_8dd3eabd1e5ac319",
            "board_type": "room_only",
            "payment_type": "guarantee",
            "total_amount": "638.40",
            "base_amount": "602.26",
            "tax_amount": "36.14",
            "due_at_accommodation_amount": "24.00",
            "total_currency": "GBP",
            "nightly_prices": [
              {
                "date": "2027-05-14",
                "amount": "217.28"
              },
              {
                "date": "2027-05-15",
                "amount": "226.24"
              },
              {
                "date": "2027-05-16",
                "amount": "194.88"
              }
            ],
            "cancellation_timeline": [
              {
                "refund_amount": "638.40",
                "currency": "GBP",
                "before": "2027-05-11T13:00:00Z"
              }
            ],
            "quantity_available": 6
          },
          {
            "id": "rat_82ffab066bfe6a1e",
            "board_type": "breakfast",
            "payment_type": "guarantee",
            "total_amount": "830.40",
            "base_amount": "783.40",
            "tax_amount": "47.00",
            "due_at_accommodation_amount": "24.00",
            "total_currency": "GBP",
            "nightly_prices": [
              {
                "date": "2027-05-14",
                "amount": "281.28"
              },
              {
                "date": "2027-05-15",
                "amount": "290.24"
              },
              {
                "date": "2027-05-16",
                "amount": "258.88"
              }
            ],
            "cancellation_timeline": [
              {
                "refund_amount": "830.40",
                "currency": "GBP",
                "before": "2027-05-11T13:00:00Z"
              }
            ],
            "quantity_available": 6
          }
        ]
      }
    ]
  }
}
```

## Data and licences

- Cities and countries from [GeoNames](https://www.geonames.org/) (`cities15000`, `countryInfo`), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Nearby airports are from [OurAirports](https://ourairports.com/data/) (public domain), through the Fake Flights API's airport list.
- `tools/build_data.py` rebuilds `data/cities.csv` and `data/countries.csv` from those files. The server never needs them.
- Venue and landmark coordinates for the twelve cities were set by hand.
- Hotels, chains, names, addresses, postcodes, ratings, reviews, rooms, prices and availability are invented. Country price levels, VAT and city tax rates are rough estimates. Any resemblance to a real hotel is coincidental.
