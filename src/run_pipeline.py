"""
One command to run the whole demo: pull NDFD weather + ISO-NE demand and
store both. The weather half needs no credentials, so it always runs; the
demand half runs only if ISO-NE credentials are present.
"""

import fetch_ndfd_hartford
import fetch_nws_hourly
import fetch_isone_demand
from config import ISONE_PASSWORD, ISONE_USERNAME


def main():
    print("=" * 60)
    print("NDFD weather forecast  ->  Hartford, CT")
    print("=" * 60)
    fetch_ndfd_hartford.main()

    print("\n" + "=" * 60)
    print("NWS hourly graphical forecast (digitalDWML)  ->  Hartford, CT")
    print("=" * 60)
    fetch_nws_hourly.main()

    print("\n" + "=" * 60)
    print("ISO-NE hourly demand")
    print("=" * 60)
    if ISONE_USERNAME and ISONE_PASSWORD:
        fetch_isone_demand.main(days_back=3)
    else:
        print("[skip] ISO-NE credentials not set -- see .env.example. "
              "Weather data was still collected.")


if __name__ == "__main__":
    main()
