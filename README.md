# Fake Hotels API

A hotel search API that runs on your own machine, for prototypes and studies
that need hotel data without a real supplier.

**Real:** the places. Every city in the world with 15,000 people or more
(34,278 of them) is covered, with its real centre, population, time zone and
nearest airports. The airport codes match the Fake Flights API, so a trip
planner can join the two. Twelve cities also have real venues and landmarks to
search near: London, Paris, Barcelona, Amsterdam, Berlin, Rome, Lisbon, New
York, Dubai, Tokyo, Singapore and Edinburgh. Beaches and old towns are known
for Barcelona, Lisbon, Porto, Málaga, Palma, Faro, Naples, Athens, Heraklion,
Nice, Valencia, Seville, Dubrovnik and Split. For anywhere else, `near` takes
coordinates (positions of places are approximate).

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
- Dates are `YYYY-MM-DD`. A stay is the nights from `check_in_date` up to, but not including, `check_out_date`: 1 to 30 nights, checking in from today to 330 days ahead (only `check_in_date` is limited; checking out may fall later) (the error for a later date names the last allowed date).
- Cancellation deadlines (`before`) are in UTC, for example `"2027-05-11T15:00:00Z"`.
- Distances are in kilometres. `rating` is the star rating, 1 to 5. `review_score` runs from 6.0 to 9.7.
- CORS is open (`Access-Control-Allow-Origin: *`), so a web page can call the API directly.
- Unknown or repeated query parameters are an error (400), so a misspelt one is never silently ignored.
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

Find a city. Exact name matches come first, then exact matches of other names
(English and other spellings, so `Heraklion` finds Irákleion and `Seville` finds
Sevilla), then names starting with the text, then names containing it, with
larger cities first within each group.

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
      "places": [
        {
          "name": "Ribeira",
          "latitude": 41.1407,
          "longitude": -8.6131
        },
        {
          "name": "Matosinhos Beach",
          "latitude": 41.177,
          "longitude": -8.69
        }
      ],
      "hotel_count": 22
    }
  ],
  "meta": {
    "count": 1,
    "total": 30
  }
}
```

`GET /v1/cities/{id}` returns one city.

## `GET /v1/hotels/search`

The hotels that can take the whole group on every night of the stay, each with
its cheapest rate.

| Parameter | Required | Meaning |
|---|---|---|
| `city` or `city_id` | yes | A city name (the largest city of that name; add `country_code` to choose another) or an `id` from `/v1/cities`. If other cities of 50,000 or more share the name and no `country_code` was given, `meta.other_cities_with_this_name` lists them and `meta.note` says so: `city=Valencia` alone means Valencia in Venezuela. |
| `check_in_date`, `check_out_date` | yes | The stay. |
| `rooms` | no | Rooms needed every night, 1 to 9. Default 1. All rooms are one room type, and rooms sleep at most 4, so ask for at least guests / 4 rooms (rounded up), or the search returns 400. Guests / 2 rooms fits most hotels. To mix room types (two twins and a double), book each type as its own search or rates call. |
| `adults` | no | 1 to 18, at least one per room. Default 2 per room. |
| `children` | no | 0 to 17. Children count towards room occupancy but pay no city tax. Default 0. |
| `infants` | no | Babies under 2 who sleep in a cot: free, at most one per room, not counted towards occupancy. Default 0. |
| `near` | no | A known place in the city, by name (`Camp Nou`, `fira gran via`), or `latitude,longitude` for any other place. Distances are measured from it, or from the city centre without it. `meta.near.matched` is `true` for a recognised place or coordinates, `false` if the name was not recognised (distances are then from the centre, and `meta.near.note` says so), and `null` without `near`. |
| `radius_km` | no | Only hotels within this distance of `near` or the centre. 0.1 to 100. Default 50. |
| `min_rating` | no | Minimum stars, 1 to 5. |
| `free_cancellation_only` | no | `true` to use only rates that can be cancelled for a full refund. Default `false`. |
| `board_type` | no | `any` (default), `room_only` or `breakfast`: use only rates with that board, so `cheapest_rate` is the cheapest breakfast rate. `meta.without_this_board_type` counts hotels that never offer it. |
| `sort` | no | `distance` (default), `price`, `rating` or `review_score`. |
| `limit` | no | 1 to 100. Default 30. |

`meta.unavailable_for_these_dates` counts the city's hotels left out because
they cannot take the group for the whole stay, and
`meta.unavailable_because_rooms_too_small` counts those of them where no room
type sleeps the group in that many rooms (ask for more rooms to see them). `GET /v1/hotels/{id}/rates`
shows why. When some of them could take the group across different room types
(two of one type, one of another), `meta.available_with_mixed_room_types` lists
their `hotel_ids`: book each type separately there.

To put two parties in one hotel (grandparents in their own room), search for each
party, keep the hotels in both results, and check each room type's
`quantity_available` covers both parties if they want the same type. Two
smaller rooms are often cheaper than one family room, so try both.

Prices are per room, not per guest: guests in a room change only breakfast and
city tax.

Each result has the hotel's details, `distance_km` and `cheapest_rate`: room
name, board type, `rate_id`, `total_amount` for the whole stay and all rooms,
`due_at_accommodation_amount` (local city tax, paid at the hotel on top of
`total_amount`), and `free_cancellation_until` (`null` if non-refundable).

Example: two rooms for four adults in Porto, Friday to Monday (the full response
has 21 hotels):

```bash
curl "http://127.0.0.1:8102/v1/hotels/search?city=Porto&check_in_date=2027-05-14&check_out_date=2027-05-17&rooms=2&adults=4&limit=2"
```

```json
{
  "data": [
    {
      "id": "htl_2735943_012",
      "name": "Do Infante Suites",
      "rating": 3,
      "review_score": 7.9,
      "review_count": 221,
      "chain": null,
      "brand": null,
      "location": {
        "address": {
          "line_one": "Avenida das Flores, 128",
          "city_name": "Porto",
          "postal_code": "4120-694",
          "country_code": "PT"
        },
        "latitude": 41.14704,
        "longitude": -8.61051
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
        "check_in_after_time": "15:00",
        "check_out_before_time": "10:00"
      },
      "distance_km": 0.2,
      "cheapest_rate": {
        "room_name": "Standard Double Room",
        "board_type": "room_only",
        "rate_id": "rat_d613e16ffeb37667",
        "total_amount": "530.00",
        "total_currency": "GBP",
        "due_at_accommodation_amount": "24.00",
        "free_cancellation_until": null
      }
    },
    {
      "id": "htl_2735943_015",
      "name": "Hotel São Bento",
      "rating": 3,
      "review_score": 7.9,
      "review_count": 477,
      "chain": null,
      "brand": null,
      "location": {
        "address": {
          "line_one": "Rua Nova, 154",
          "city_name": "Porto",
          "postal_code": "4011-786",
          "country_code": "PT"
        },
        "latitude": 41.14762,
        "longitude": -8.61243
      },
      "distance_from_centre_km": 0.2,
      "amenities": [
        {
          "type": "wifi",
          "description": "Free Wi-Fi"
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
          "type": "pets_allowed",
          "description": "Pets allowed"
        }
      ],
      "check_in_information": {
        "check_in_after_time": "16:00",
        "check_out_before_time": "12:00"
      },
      "distance_km": 0.2,
      "cheapest_rate": {
        "room_name": "Twin Room",
        "board_type": "room_only",
        "rate_id": "rat_d53e78aa2a959d57",
        "total_amount": "546.00",
        "total_currency": "GBP",
        "due_at_accommodation_amount": "24.00",
        "free_cancellation_until": null
      }
    }
  ],
  "meta": {
    "count": 2,
    "total": 21,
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
    "other_cities_with_this_name": [
      {
        "id": "3031582",
        "name": "Bordeaux",
        "country_code": "FR",
        "population": 265328
      },
      {
        "id": "3391360",
        "name": "Santana",
        "country_code": "BR",
        "population": 118803
      },
      {
        "id": "2035610",
        "name": "Nehe",
        "country_code": "CN",
        "population": 108253
      }
    ],
    "note": "'Porto' also names other cities; add country_code (for example country_code=FR) or use city_id to choose.",
    "search": {
      "check_in_date": "2027-05-14",
      "check_out_date": "2027-05-17",
      "nights": 3,
      "rooms": 2,
      "adults": 4,
      "children": 0,
      "infants": 0,
      "radius_km": 50,
      "min_rating": 1,
      "free_cancellation_only": false,
      "board_type": "any",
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
    "name": "Hotel São Bento",
    "rating": 3,
    "review_score": 7.9,
    "review_count": 477,
    "chain": null,
    "brand": null,
    "location": {
      "address": {
        "line_one": "Rua Nova, 154",
        "city_name": "Porto",
        "postal_code": "4011-786",
        "country_code": "PT"
      },
      "latitude": 41.14762,
      "longitude": -8.61243
    },
    "distance_from_centre_km": 0.2,
    "amenities": [
      {
        "type": "wifi",
        "description": "Free Wi-Fi"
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
        "type": "pets_allowed",
        "description": "Pets allowed"
      }
    ],
    "check_in_information": {
      "check_in_after_time": "16:00",
      "check_out_before_time": "12:00"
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
        "name": "Twin Room",
        "beds": [
          {
            "type": "single",
            "count": 2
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
`check_in_date`, `check_out_date`, `rooms`, `adults`, `children` and `infants` as search.

Each room type has `available` and, when `false`, an `unavailable_reason`. That
is either the night with the fewest rooms of that type ("Sold out on
2027-05-15.", "Only 1 room of this type free on 2027-05-15 (the fewest of the
stay); 2 requested."), matching `quantity_available`, or a room too small for
the group (then `quantity_available` is still the rooms free, which may be 0).

Each rate has:

| Field | Meaning |
|---|---|
| `id` | Unique for the stay; matches `cheapest_rate.rate_id` in search. |
| `board_type` | `room_only` or `breakfast`. |
| `payment_type` | `pay_now` (non-refundable, paid at booking) or `guarantee` (card held, pay at the hotel). |
| `total_amount` | For all rooms and nights: `base_amount` plus `tax_amount` (VAT). |
| `due_at_accommodation_amount` | Local city tax for the adults, paid at the hotel on top of `total_amount`; `"0.00"` where there is none. |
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
    "name": "Hotel São Bento",
    "check_in_date": "2027-05-14",
    "check_out_date": "2027-05-17",
    "nights": 3,
    "rooms": 2,
    "adults": 4,
    "children": 0,
    "infants": 0,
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
            "total_amount": "554.00",
            "base_amount": "522.64",
            "tax_amount": "31.36",
            "due_at_accommodation_amount": "24.00",
            "total_currency": "GBP",
            "nightly_prices": [
              {
                "date": "2027-05-14",
                "amount": "188.00"
              },
              {
                "date": "2027-05-15",
                "amount": "196.00"
              },
              {
                "date": "2027-05-16",
                "amount": "170.00"
              }
            ],
            "cancellation_timeline": [],
            "quantity_available": 3
          },
          {
            "id": "rat_8dd3eabd1e5ac319",
            "board_type": "room_only",
            "payment_type": "guarantee",
            "total_amount": "620.48",
            "base_amount": "585.36",
            "tax_amount": "35.12",
            "due_at_accommodation_amount": "24.00",
            "total_currency": "GBP",
            "nightly_prices": [
              {
                "date": "2027-05-14",
                "amount": "210.56"
              },
              {
                "date": "2027-05-15",
                "amount": "219.52"
              },
              {
                "date": "2027-05-16",
                "amount": "190.40"
              }
            ],
            "cancellation_timeline": [
              {
                "refund_amount": "620.48",
                "currency": "GBP",
                "before": "2027-05-12T15:00:00Z"
              }
            ],
            "quantity_available": 3
          },
          {
            "id": "rat_82ffab066bfe6a1e",
            "board_type": "breakfast",
            "payment_type": "guarantee",
            "total_amount": "812.48",
            "base_amount": "766.49",
            "tax_amount": "45.99",
            "due_at_accommodation_amount": "24.00",
            "total_currency": "GBP",
            "nightly_prices": [
              {
                "date": "2027-05-14",
                "amount": "274.56"
              },
              {
                "date": "2027-05-15",
                "amount": "283.52"
              },
              {
                "date": "2027-05-16",
                "amount": "254.40"
              }
            ],
            "cancellation_timeline": [
              {
                "refund_amount": "812.48",
                "currency": "GBP",
                "before": "2027-05-12T15:00:00Z"
              }
            ],
            "quantity_available": 3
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
- This README is generated: edit `tools/README.tmpl.md`, then run `tools/fill_readme.py` and `tools/check_readme.py` with the server running (each script says how).
- Venue and landmark coordinates for the twelve cities were set by hand.
- Hotels, chains, names, addresses, ratings, reviews, rooms, prices and availability are invented. Independent hotels in Spanish, Catalan, French, Italian, Portuguese, German and Dutch-speaking places mostly have local names, and street names follow the local language in more countries; elsewhere names are English. Postcodes fall in the real range for about 25 popular cities (London, Paris, Barcelona, Porto, Prague and others); elsewhere they follow the country's format but are made up. Country price levels, VAT and city tax rates are rough estimates. Any resemblance to a real hotel is coincidental.
