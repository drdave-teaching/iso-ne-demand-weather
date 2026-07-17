# cloud_function/collector/main.py
# Hourly collector: pulls the full NDFD forecast for Hartford, CT plus ISO-NE
# hourly system demand, and lands both as CSVs in a GCS bucket.
#
# Self-contained on purpose (no imports from src/): gcloud deploys only this
# directory, exactly like the myscrapers-labs functions.
import datetime as dt
import io
import os
import xml.etree.ElementTree as ET

import pandas as pd
import requests
from flask import Request, jsonify
from google.cloud import storage

# ---- Config (set via GitHub Variables/Secrets -> --set-env-vars) ------------
BUCKET_NAME = os.environ["BUCKET_NAME"]
ISONE_USERNAME = os.environ.get("ISONE_USERNAME", "")
ISONE_PASSWORD = os.environ.get("ISONE_PASSWORD", "")
HARTFORD_LAT = float(os.environ.get("HARTFORD_LAT", "41.7658"))
HARTFORD_LON = float(os.environ.get("HARTFORD_LON", "-72.6734"))
LOCATION_LABEL = os.environ.get("LOCATION_LABEL", "Hartford, CT")

NDFD_URL = ("https://digital.weather.gov/xml/sample_products/"
            "browser_interface/ndfdXMLclient.php")
# Hourly weather graph feed (the FcstType=graphical page, as XML)
NWS_HOURLY_URL = "https://forecast.weather.gov/MapClick.php"
ISONE_BASE_URL = "https://webservices.iso-ne.com/api/v1.1"
NWS_HEADERS = {"User-Agent": "drdave-teaching-demo (david.w.wanik@gmail.com)"}

NDFD_ELEMENTS = [
    "maxt", "mint", "temp", "dew", "appt", "pop12", "qpf", "snow", "sky",
    "rh", "wspd", "wdir", "wx", "waveh", "wgust", "iceaccum", "maxrh",
    "minrh", "wwa", "ptornado", "phail", "ptstmwinds", "pxtornado",
    "pxhail", "pxtstmwinds", "ptotsvrtstm", "pxtotsvrtstm", "critfireo",
    "dryfireo", "conhazo", "snowlvl", "wbgt", "ceil", "vis", "heatrisk",
]

# ---- NDFD --------------------------------------------------------------------

def fetch_ndfd() -> pd.DataFrame:
    """Fetch every NDFD element for the point and return tidy long rows."""
    params = {"lat": HARTFORD_LAT, "lon": HARTFORD_LON,
              "product": "time-series", "Unit": "e"}
    for el in NDFD_ELEMENTS:
        params[el] = el
    resp = requests.get(NDFD_URL, params=params, timeout=60)
    resp.raise_for_status()

    root = ET.fromstring(resp.text)
    data = root.find("data")
    if data is None:
        raise ValueError("No <data> block in NDFD response")

    layouts = {}
    for tl in data.findall("time-layout"):
        layouts[tl.findtext("layout-key")] = \
            [t.text for t in tl.findall("start-valid-time")]

    issued = (root.findtext("head/product/creation-date")
              or dt.datetime.utcnow().isoformat())

    rows = []
    for el in data.find("parameters"):
        times = layouts.get(el.get("time-layout"), [])
        el_type = el.get("type") or el.tag
        for i, v in enumerate(el.findall("value")):
            rows.append({
                "location": LOCATION_LABEL,
                "issued_time": issued,
                "valid_time": times[i] if i < len(times) else None,
                "series": f"{el.tag}:{el_type}",   # tag alone is not unique
                "element": el.tag,
                "element_type": el_type,
                "name": el.findtext("name") or el.tag,
                "value": (v.text or "").strip(),
                "units": el.get("units", ""),
            })
    return pd.DataFrame(rows), issued


# ---- NWS hourly graphical forecast (digitalDWML) ----------------------------

def _weather_summary(wc) -> str:
    parts = []
    for v in wc.findall("value"):
        bits = [v.get("coverage"), v.get("intensity"), v.get("weather-type")]
        parts.append(" ".join(b for b in bits if b and b != "none"))
    return "; ".join(p for p in parts if p)


def fetch_nws_hourly() -> pd.DataFrame:
    """168-hour hourly forecast: the feed behind the hourly weather graph."""
    resp = requests.get(
        NWS_HOURLY_URL,
        params={"lat": HARTFORD_LAT, "lon": HARTFORD_LON,
                "FcstType": "digitalDWML"},
        headers=NWS_HEADERS, timeout=60)
    resp.raise_for_status()

    root = ET.fromstring(resp.text)
    data = root.find("data")
    if data is None:
        raise ValueError("No <data> block in digitalDWML response")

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
        children = el.findall("value") or el.findall("weather-conditions")
        for i, v in enumerate(children):
            val = ((v.text or "").strip() if v.tag == "value"
                   else _weather_summary(v))
            rows.append({
                "location": point_desc,
                "issued_time": issued,
                "valid_time": times[i] if i < len(times) else None,
                "series": f"{el.tag}:{el_type}",
                "element": el.tag,
                "element_type": el_type,
                "name": el.findtext("name") or el.tag,
                "value": val,
                "units": el.get("units", ""),
            })
    return pd.DataFrame(rows)


# ---- ISO-NE ------------------------------------------------------------------

def fetch_isone(day: dt.date) -> pd.DataFrame:
    """One day of hourly system load, flattened to tidy rows."""
    url = f"{ISONE_BASE_URL}/hourlysysload/day/{day:%Y%m%d}"
    resp = requests.get(url, auth=(ISONE_USERNAME, ISONE_PASSWORD),
                        headers={"Accept": "application/json"}, timeout=60)
    resp.raise_for_status()
    payload = resp.json()
    container = payload.get("HourlySystemLoads", payload)
    records = (container.get("HourlySystemLoad", [])
               if isinstance(container, dict) else container)
    if isinstance(records, dict):
        records = [records]
    df = pd.json_normalize(records)
    if not df.empty:
        df.insert(0, "source", "ISO-NE hourlysysload")
    return df


# ---- GCS ---------------------------------------------------------------------

def upload_csv(df: pd.DataFrame, blob_path: str) -> str:
    client = storage.Client()
    buf = io.StringIO()
    df.to_csv(buf, index=False)
    blob = client.bucket(BUCKET_NAME).blob(blob_path)
    blob.upload_from_string(buf.getvalue(), content_type="text/csv")
    return f"gs://{BUCKET_NAME}/{blob_path}"


# ---- Entry point -------------------------------------------------------------

def entrypoint(request: Request):
    body = request.get_json(silent=True) or {}
    days_back = int(body.get("days_back", 1))
    now = dt.datetime.utcnow()
    written, errors = [], []

    # 1) Weather: every run captures a fresh forecast snapshot, keyed by
    #    run time so we accumulate forecast "vintages" over time.
    try:
        ndfd_df, issued = fetch_ndfd()
        path = f"ndfd/dt={now:%Y-%m-%d}/ndfd_{now:%H%M}.csv"
        written.append(upload_csv(ndfd_df, path))
    except Exception as e:  # keep going -- one source failing shouldn't kill the rest
        errors.append(f"ndfd: {e}")

    # 2) Weather, hourly-graph version: 168 hourly steps, a second "vintage"
    #    of the forecast to compare against NDFD.
    try:
        nws_df = fetch_nws_hourly()
        path = f"nws_hourly/dt={now:%Y-%m-%d}/nws_{now:%H%M}.csv"
        written.append(upload_csv(nws_df, path))
    except Exception as e:
        errors.append(f"nws_hourly: {e}")

    # 3) Demand: grab recent settled days (re-writing a day is fine, the
    #    blob is simply replaced with the latest version).
    if ISONE_USERNAME and ISONE_PASSWORD:
        end = now.date() - dt.timedelta(days=1)
        for d in range(days_back):
            day = end - dt.timedelta(days=d)
            try:
                df = fetch_isone(day)
                if not df.empty:
                    written.append(
                        upload_csv(df, f"isone/day={day:%Y-%m-%d}.csv"))
            except Exception as e:
                errors.append(f"isone {day}: {e}")
    else:
        errors.append("isone: credentials not configured (set ISONE_USERNAME/"
                      "ISONE_PASSWORD secrets)")

    status = 200 if written else 500
    return jsonify({"written": written, "errors": errors}), status
