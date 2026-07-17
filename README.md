# ISO-NE Demand + NDFD Weather Pipeline

A small, teachable data pipeline that pulls **real hourly electricity demand**
for New England and the **full weather forecast** for Hartford, CT, then stores
both in a local database. Built as an in-class demo of a production-shaped ETL
pipeline: fetch → tidy → store, with a clean seam for swapping the storage
backend to Google Cloud (BigQuery) later.

## What it collects

| Dataset | Source | Auth | Resolution |
|---|---|---|---|
| Electricity demand | [ISO-NE Web Services API](https://www.iso-ne.com/participate/support/web-services-data) (`/hourlysysload`) | Free account (HTTP Basic) | Hourly |
| Weather forecast | [NDFD REST](https://digital.weather.gov/xml/rest.php) (`ndfdXMLclient.php`) | None | All forecast elements |

The weather side grabs **every** NDFD element the service exposes for the point
(temperature, dewpoint, apparent temp, wind speed/direction/gust, sky cover,
relative humidity, precip probability, QPF, snow, visibility, ceiling, heat
risk, hazards, and more) and stores them in tidy long form.

## Layout

```
src/
  config.py               # paths, location, endpoints, credentials-from-env
  db.py                   # storage layer: CSV + SQLite (BigQuery hook stubbed)
  fetch_ndfd_hartford.py  # NDFD DWML -> tidy rows
  fetch_isone_demand.py   # ISO-NE JSON -> tidy hourly rows
  run_pipeline.py         # runs both
data/                     # CSV + SQLite outputs land here
```

## Quick start

```bash
pip install -r requirements.txt

# Weather works with no setup:
python src/fetch_ndfd_hartford.py

# For demand, register (free) then add credentials:
#   https://www.iso-ne.com/participate/support/web-services-data
cp .env.example .env        # then edit ISONE_USERNAME / ISONE_PASSWORD

# Run the whole thing:
python src/run_pipeline.py
```

Outputs:
- `data/ndfd_hartford.csv` and `data/isone_demand.csv`
- `data/energy_weather.db` (SQLite tables `ndfd_hartford`, `isone_demand`)

## Storage design (why it looks like this)

All writes go through `db.save()`. Today it mirrors to CSV and SQLite and
de-duplicates on a natural key so re-running never double-counts. When we move
to GCP, only `db.py` changes — the fetch scripts stay identical. The BigQuery
write is stubbed at the bottom of `db.py` so students can see exactly where it
plugs in.

## Roadmap

- [ ] Add BigQuery / GCP storage backend
- [ ] Swap in alternate weather sources (NWS gridpoint API, observations)
- [ ] Schedule hourly collection (cron / Cloud Scheduler)
- [ ] Join demand vs. forecast for a load-vs-weather teaching notebook
