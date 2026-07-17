"""
Central configuration for the ISO-NE demand + NDFD weather pipeline.

Nothing secret lives here. Credentials come from environment variables
(see .env.example) so we never commit them to GitHub.
"""

import os
from pathlib import Path

# --- Paths -------------------------------------------------------------------
PROJECT_ROOT = Path(__file__).resolve().parent.parent

# Load a local .env file if present (never committed). Safe no-op if the
# package or the file is missing.
try:
    from dotenv import load_dotenv
    load_dotenv(PROJECT_ROOT / ".env")
except ImportError:
    pass

DATA_DIR = PROJECT_ROOT / "data"
DATA_DIR.mkdir(exist_ok=True)

SQLITE_PATH = DATA_DIR / "energy_weather.db"
ISONE_CSV = DATA_DIR / "isone_demand.csv"
NDFD_CSV = DATA_DIR / "ndfd_hartford.csv"
NWS_CSV = DATA_DIR / "nws_hourly_hartford.csv"

# --- Location: Hartford, Connecticut ----------------------------------------
# Downtown Hartford. Override with env vars if you want a different point.
HARTFORD_LAT = float(os.getenv("HARTFORD_LAT", "41.7658"))
HARTFORD_LON = float(os.getenv("HARTFORD_LON", "-72.6734"))
LOCATION_LABEL = os.getenv("LOCATION_LABEL", "Hartford, CT")

# --- ISO New England Web Services API ---------------------------------------
# Register for a free account to get these:
#   https://www.iso-ne.com/participate/support/web-services-data
# Then put them in a local .env file (never committed).
ISONE_BASE_URL = "https://webservices.iso-ne.com/api/v1.1"
ISONE_USERNAME = os.getenv("ISONE_USERNAME", "")
ISONE_PASSWORD = os.getenv("ISONE_PASSWORD", "")

# --- NDFD (National Digital Forecast Database) REST endpoint -----------------
# Public, no authentication required.
NDFD_URL = (
    "https://digital.weather.gov/xml/sample_products/"
    "browser_interface/ndfdXMLclient.php"
)

# --- NWS hourly graphical forecast (MapClick digitalDWML) --------------------
# Machine-readable feed behind forecast.weather.gov's hourly weather graph
# (FcstType=graphical page). Public, no auth. 168 hourly steps.
NWS_HOURLY_URL = "https://forecast.weather.gov/MapClick.php"

# Every single-point NDFD "time-series" element we know about. We request them
# all; the service simply omits any that aren't available for this point/time.
NDFD_ELEMENTS = [
    "maxt", "mint", "temp", "dew", "appt", "pop12", "qpf", "snow", "sky",
    "rh", "wspd", "wdir", "wx", "waveh", "wgust", "iceaccum", "maxrh",
    "minrh", "wwa", "ptornado", "phail", "ptstmwinds", "pxtornado",
    "pxhail", "pxtstmwinds", "ptotsvrtstm", "pxtotsvrtstm", "critfireo",
    "dryfireo", "conhazo", "snowlvl", "wbgt", "ceil", "vis", "heatrisk",
]
