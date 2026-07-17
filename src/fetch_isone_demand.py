"""
Fetch actual hourly electricity demand for the ISO New England footprint.

Source: ISO-NE Web Services REST API (v1.1).
    https://webservices.iso-ne.com/api/v1.1

The API needs a free account (HTTP Basic auth). Register here, then put the
credentials in a local .env file:
    https://www.iso-ne.com/participate/support/web-services-data

Primary endpoint used:
    /hourlysysload/day/{YYYYMMDD}   -> hourly total system load for one day

Response is JSON. We flatten it to one tidy row per hour.
"""

import datetime as dt
import sys

import pandas as pd
import requests

from config import ISONE_BASE_URL, ISONE_CSV, ISONE_PASSWORD, ISONE_USERNAME
from db import save


def _require_credentials():
    if not ISONE_USERNAME or not ISONE_PASSWORD:
        sys.exit(
            "\n[iso-ne] Missing credentials.\n"
            "  1. Register (free): "
            "https://www.iso-ne.com/participate/support/web-services-data\n"
            "  2. Copy .env.example to .env and fill in ISONE_USERNAME / "
            "ISONE_PASSWORD\n"
        )


def fetch_hourly_load(day: dt.date) -> dict:
    """Return the raw JSON for one day of hourly system load."""
    _require_credentials()
    url = f"{ISONE_BASE_URL}/hourlysysload/day/{day:%Y%m%d}"
    resp = requests.get(
        url,
        auth=(ISONE_USERNAME, ISONE_PASSWORD),
        headers={"Accept": "application/json"},
        timeout=60,
    )
    resp.raise_for_status()
    return resp.json()


def to_dataframe(payload: dict) -> pd.DataFrame:
    """Flatten ISO-NE's nested JSON into tidy hourly rows.

    The shape is roughly:
        {"HourlySystemLoads": {"HourlySystemLoad": [ {...}, {...} ]}}
    We pull the inner list and normalize it. Nested objects (like Location)
    get flattened with dotted column names.
    """
    container = payload.get("HourlySystemLoads", payload)
    records = container.get("HourlySystemLoad", []) if isinstance(container, dict) else container
    if isinstance(records, dict):  # single-hour responses aren't wrapped in a list
        records = [records]

    df = pd.json_normalize(records)
    if not df.empty:
        df.insert(0, "source", "ISO-NE hourlysysload")
    return df


def fetch_range(start: dt.date, end: dt.date) -> pd.DataFrame:
    """Fetch every day in [start, end] inclusive and concatenate."""
    frames = []
    day = start
    while day <= end:
        print(f"[iso-ne] fetching hourly load for {day:%Y-%m-%d}")
        try:
            frames.append(to_dataframe(fetch_hourly_load(day)))
        except requests.HTTPError as e:
            print(f"[iso-ne]   skipped {day} ({e.response.status_code})")
        day += dt.timedelta(days=1)
    return pd.concat(frames, ignore_index=True) if frames else pd.DataFrame()


def main(days_back: int = 3):
    end = dt.date.today() - dt.timedelta(days=1)  # yesterday is the last settled day
    start = end - dt.timedelta(days=days_back - 1)
    df = fetch_range(start, end)
    if df.empty:
        print("[iso-ne] no rows returned")
        return df

    # BeginDate is the natural per-hour key for de-duplication.
    key = "BeginDate" if "BeginDate" in df.columns else df.columns[1]
    save(df, table="isone_demand", csv_path=ISONE_CSV, dedupe_on=[key])
    return df


if __name__ == "__main__":
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 3
    main(days_back=n)
