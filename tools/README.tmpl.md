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

{{json /v1/hotels/search?city=Porto&check_in_date=2027-05-17&check_out_date=2027-05-14}}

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

{{curl /v1/cities?q=porto&limit=1}}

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

{{curl /v1/hotels/search?city=Porto&check_in_date=2027-05-14&check_out_date=2027-05-17&rooms=2&adults=4&limit=2}}

## `GET /v1/hotels/{id}`

One hotel, with its room types (beds and `max_occupancy`) but no prices.

{{curl /v1/hotels/htl_2735943_015}}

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

{{curl /v1/hotels/htl_2735943_015/rates?check_in_date=2027-05-14&check_out_date=2027-05-17&rooms=2&adults=4|room_types:1}}

## Data and licences

- Cities and countries from [GeoNames](https://www.geonames.org/) (`cities15000`, `countryInfo`), licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). Nearby airports are from [OurAirports](https://ourairports.com/data/) (public domain), through the Fake Flights API's airport list.
- `tools/build_data.py` rebuilds `data/cities.csv` and `data/countries.csv` from those files. The server never needs them.
- This README is generated: edit `tools/README.tmpl.md`, then run `tools/fill_readme.py` and `tools/check_readme.py` with the server running (each script says how).
- Venue and landmark coordinates for the twelve cities were set by hand.
- Hotels, chains, names, addresses, ratings, reviews, rooms, prices and availability are invented. Independent hotels in Spanish, Catalan, French, Italian, Portuguese, German and Dutch-speaking places mostly have local names, and street names follow the local language in more countries; elsewhere names are English. Postcodes fall in the real range for about 25 popular cities (London, Paris, Barcelona, Porto, Prague and others); elsewhere they follow the country's format but are made up. Country price levels, VAT and city tax rates are rough estimates. Any resemblance to a real hotel is coincidental.
