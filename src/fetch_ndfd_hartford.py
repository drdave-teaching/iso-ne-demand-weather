"""
Fetch the full NDFD forecast for Hartford, CT and store it in tidy (long) form.

NDFD returns DWML (an XML dialect). Each forecast element (temperature, wind,
sky cover, ...) carries its own "time-layout", i.e. its own list of valid
times. We flatten all of that into one tidy table:

    issued_time | valid_time | element | value | units

Long format is deliberate: it stores every field the service returns without
us having to know the columns in advance, and it's trivial to pivot later.
"""

import datetime as dt
import xml.etree.ElementTree as ET

import pandas as pd
import requests

from config import (HARTFORD_LAT, HARTFORD_LON, LOCATION_LABEL, NDFD_CSV,
                    NDFD_ELEMENTS, NDFD_URL)
from db import save


def fetch_dwml() -> str:
    """Call the NDFD REST endpoint for our point, asking for every element."""
    params = {
        "lat": HARTFORD_LAT,
        "lon": HARTFORD_LON,
        "product": "time-series",
        "Unit": "e",  # English units (F, mph, inches)
    }
    # Each element is passed as name=name, e.g. temp=temp.
    for el in NDFD_ELEMENTS:
        params[el] = el

    resp = requests.get(NDFD_URL, params=params, timeout=60)
    resp.raise_for_status()
    return resp.text


def parse_dwml(xml_text: str) -> pd.DataFrame:
    """Turn DWML into tidy rows: one per (element, valid_time)."""
    root = ET.fromstring(xml_text)
    data = root.find("data")
    if data is None:
        raise ValueError("No <data> block in NDFD response (check lat/lon).")

    # 1) Build a map of time-layout key -> list of valid times.
    layouts = {}
    for tl in data.findall("time-layout"):
        key = tl.findtext("layout-key")
        times = [t.text for t in tl.findall("start-valid-time")]
        layouts[key] = times

    # Forecast issuance time lives under <head><product><creation-date>.
    issued = root.findtext("head/product/creation-date")
    if not issued:
        issued = dt.datetime.utcnow().isoformat()

    # 2) Walk every parameter element and align its values to its time-layout.
    rows = []
    params = data.find("parameters")
    if params is None:
        raise ValueError("No <parameters> block in NDFD response.")

    for el in params:
        layout_key = el.get("time-layout")
        times = layouts.get(layout_key, [])
        el_type = el.get("type") or el.tag
        name = el.findtext("name") or el.tag
        units = el.get("units", "")

        values = el.findall("value")
        for i, v in enumerate(values):
            valid_time = times[i] if i < len(times) else None
            rows.append({
                "location": LOCATION_LABEL,
                "issued_time": issued,
                "valid_time": valid_time,
                # `series` is the true unique field name: DWML reuses tags like
                # <temperature> for hourly / dew point / apparent, so the type
                # attribute is what distinguishes them.
                "series": f"{el.tag}:{el_type}",
                "element": el.tag,
                "element_type": el_type,
                "name": name,
                "value": (v.text or "").strip(),
                "units": units,
            })

    df = pd.DataFrame(rows)
    return df


def main():
    print(f"[ndfd] fetching all elements for {LOCATION_LABEL} "
          f"({HARTFORD_LAT}, {HARTFORD_LON})")
    xml_text = fetch_dwml()
    df = parse_dwml(xml_text)
    print(f"[ndfd] parsed {len(df)} observations across "
          f"{df['series'].nunique()} series")
    save(
        df,
        table="ndfd_hartford",
        csv_path=NDFD_CSV,
        dedupe_on=["location", "issued_time", "valid_time", "series"],
    )
    return df


if __name__ == "__main__":
    main()
