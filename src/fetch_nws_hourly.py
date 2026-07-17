"""
Fetch the NWS *hourly graphical forecast* for Hartford, CT.

This is the machine-readable feed behind the point-and-click page Dave shared:
    https://forecast.weather.gov/MapClick.php?lat=..&lon=..&FcstType=graphical
Swap FcstType=graphical for FcstType=digitalDWML and you get DWML XML with
every field on that graph at true hourly resolution for ~7 days (168 hours):

    temperature (hourly / dew point / heat index or wind chill),
    probability-of-precipitation, wind-speed (sustained / gust),
    wind direction, cloud cover, relative humidity, hourly QPF, weather text.

Same tidy long output shape as fetch_ndfd_hartford.py, stored alongside it,
so the two "versions of weather" can be compared later.
"""

import datetime as dt
import xml.etree.ElementTree as ET

import pandas as pd
import requests

from config import (HARTFORD_LAT, HARTFORD_LON, LOCATION_LABEL, NWS_CSV,
                    NWS_HOURLY_URL)
from db import save

HEADERS = {"User-Agent": "drdave-teaching-demo (david.w.wanik@gmail.com)"}


def fetch_dwml() -> str:
    params = {
        "lat": HARTFORD_LAT,
        "lon": HARTFORD_LON,
        "FcstType": "digitalDWML",
    }
    resp = requests.get(NWS_HOURLY_URL, params=params,
                        headers=HEADERS, timeout=60)
    resp.raise_for_status()
    return resp.text


def _weather_summary(wc) -> str:
    """Flatten a <weather-conditions> node to text like 'chance:rain showers'."""
    parts = []
    for v in wc.findall("value"):
        bits = [v.get("coverage"), v.get("intensity"), v.get("weather-type")]
        parts.append(" ".join(b for b in bits if b and b != "none"))
    return "; ".join(p for p in parts if p)


def parse_dwml(xml_text: str) -> pd.DataFrame:
    root = ET.fromstring(xml_text)
    data = root.find("data")
    if data is None:
        raise ValueError("No <data> block in digitalDWML response.")

    layouts = {}
    for tl in data.findall("time-layout"):
        layouts[tl.findtext("layout-key")] = \
            [t.text for t in tl.findall("start-valid-time")]

    issued = (root.findtext("head/product/creation-date")
              or dt.datetime.utcnow().isoformat())
    point_desc = data.findtext("location/description") or LOCATION_LABEL

    rows = []
    for el in data.find("parameters"):
        times = layouts.get(el.get("time-layout"), [])
        el_type = el.get("type") or el.tag
        units = el.get("units", "")

        # Most parameters carry <value> children; <weather> carries
        # <weather-conditions> nodes instead. Handle both.
        children = el.findall("value") or el.findall("weather-conditions")
        for i, v in enumerate(children):
            if v.tag == "value":
                val = (v.text or "").strip()
            else:
                val = _weather_summary(v)
            rows.append({
                "location": point_desc,
                "issued_time": issued,
                "valid_time": times[i] if i < len(times) else None,
                "series": f"{el.tag}:{el_type}",
                "element": el.tag,
                "element_type": el_type,
                "name": el.findtext("name") or el.tag,
                "value": val,
                "units": units,
            })
    return pd.DataFrame(rows)


def main():
    print(f"[nws-hourly] fetching digitalDWML for {LOCATION_LABEL} "
          f"({HARTFORD_LAT}, {HARTFORD_LON})")
    df = parse_dwml(fetch_dwml())
    print(f"[nws-hourly] parsed {len(df)} observations across "
          f"{df['series'].nunique()} series")
    save(
        df,
        table="nws_hourly_hartford",
        csv_path=NWS_CSV,
        dedupe_on=["location", "issued_time", "valid_time", "series"],
    )
    return df


if __name__ == "__main__":
    main()
