"""Save one settled week of ISO New England demand as test fixtures."""
import json
import os
import sys
import time
from pathlib import Path

import requests

BASE = "https://api.eia.gov/v2/electricity/rto"
OUT = Path("tests/fixtures")
ATTEMPTS = 3   # EIA is sometimes very slow, then fine on the next try
TIMEOUT = 60   # seconds per attempt


def fetch(route, params, key):
    """Return the data rows only, so the key is never saved.

    Errors are reworded because the originals can include the URL, and so the key.
    """
    for attempt in range(1, ATTEMPTS + 1):
        try:
            r = requests.get(f"{BASE}/{route}/data/",
                             params={"api_key": key, "length": 5000, **params},
                             timeout=TIMEOUT)
        except (requests.Timeout, requests.ConnectionError) as exc:
            problem = type(exc).__name__
        else:
            if r.ok:
                return r.json()["response"]["data"]
            problem = f"HTTP {r.status_code}"
            if r.status_code < 500:  # a bad key or request won't fix itself
                break
        if attempt < ATTEMPTS:
            print(f"{route}: {problem}, retrying", file=sys.stderr)
            time.sleep(2)
    sys.exit(f"error: {route} failed: {problem}")


def main():
    key = os.environ.get("EIA_API_KEY")  # never write the key in this file
    if not key:
        sys.exit("error: set EIA_API_KEY first")

    common = {"data[0]": "value",
              "facets[respondent][]": "ISNE",
              "facets[type][]": "D"}

    # Dec 1 to Dec 7 Eastern, as hour-ending UTC stamps: 7 x 24 = 168 rows
    hourly = fetch("region-data", {**common, "frequency": "hourly",
                   "start": "2026-12-01T06", "end": "2026-12-08T05"}, key)

    daily = fetch("daily-region-data", {**common, "frequency": "daily",
                  "facets[timezone][]": "Eastern",
                  "start": "2026-12-01", "end": "2026-12-07"}, key)

    # Never replace good fixtures with a partial week
    if len(hourly) != 168 or len(daily) != 7:
        sys.exit(f"error: got {len(hourly)} hourly rows (expected 168) and "
                 f"{len(daily)} daily rows (expected 7); fixtures not changed")

    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "isne_hourly.json").write_text(json.dumps(hourly, indent=1))
    (OUT / "isne_daily.json").write_text(json.dumps(daily, indent=1))
    print(f"saved {len(hourly)} hourly rows and {len(daily)} daily rows to {OUT}")


if __name__ == "__main__":
    main()
