"""Save one settled week of ISO New England demand as test fixtures."""
import json
import os
from pathlib import Path

import requests

BASE = "https://api.eia.gov/v2/electricity/rto"
KEY = os.environ["EIA_API_KEY"]          # never write the key in this file
OUT = Path("tests/fixtures")


def fetch(route, params):
    r = requests.get(f"{BASE}/{route}/data/",
                     params={"api_key": KEY, "length": 5000, **params},
                     timeout=60)
    r.raise_for_status()
    return r.json()["response"]["data"]  # rows only, so the key is never saved


common = {"data[0]": "value",
          "facets[respondent][]": "ISNE",
          "facets[type][]": "D"}

# Dec 1 to Dec 7 Eastern, as hour-ending UTC stamps: 7 x 24 = 168 rows
hourly = fetch("region-data", {**common, "frequency": "hourly",
               "start": "2026-12-01T06", "end": "2026-12-08T05"})

daily = fetch("daily-region-data", {**common, "frequency": "daily",
              "facets[timezone][]": "Eastern",
              "start": "2026-12-01", "end": "2026-12-07"})

OUT.mkdir(parents=True, exist_ok=True)
(OUT / "isne_hourly.json").write_text(json.dumps(hourly, indent=1))
(OUT / "isne_daily.json").write_text(json.dumps(daily, indent=1))
print(len(hourly), "hourly rows (expect 168)")
print(len(daily), "daily rows (expect 7)")
