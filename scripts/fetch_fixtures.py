"""Save hourly EIA-930 demand and day-ahead forecast responses as test fixtures.

Usage:
    export EIA_API_KEY=...
    python scripts/fetch_fixtures.py [--respondent PJM] [--start 2026-12-01 --end 2026-12-07]

Dates are UTC and inclusive. The default is the last seven complete UTC days.
"""

import argparse
import json
import os
import sys
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import requests

URL = "https://api.eia.gov/v2/electricity/rto/region-data/data/"
SERIES = {"demand": "D", "forecast": "DF"}
MAX_ROWS = 5000  # EIA's limit for one JSON response
TIMEOUT = (10, 120)  # connect, read; EIA can take a minute to answer
ATTEMPTS = 3
DEFAULT_OUT = Path(__file__).resolve().parents[1] / "tests" / "fixtures"


class FetchError(Exception):
    """A failure whose message is safe to print (never contains the API key)."""


def get_with_retry(params):
    """Retry timeouts, dropped connections and server errors, but not bad requests."""
    for attempt in range(1, ATTEMPTS + 1):
        last = attempt == ATTEMPTS
        try:
            response = requests.get(URL, params=params, timeout=TIMEOUT)
        except (requests.Timeout, requests.ConnectionError):
            if last:
                raise
            continue
        if response.status_code < 500 or last:
            return response


def fetch(api_key, respondent, series_type, start, end):
    params = {
        "api_key": api_key,
        "frequency": "hourly",
        "data[0]": "value",
        "facets[respondent][]": respondent,
        "facets[type][]": series_type,
        "start": f"{start}T00",
        "end": f"{end}T23",
        "sort[0][column]": "period",
        "sort[0][direction]": "asc",
        "length": MAX_ROWS,
    }
    try:
        response = get_with_retry(params)
        response.raise_for_status()
        payload = response.json()
    except requests.HTTPError as exc:
        # The default message includes the URL, and so the key.
        raise FetchError(f"EIA returned HTTP {exc.response.status_code}") from None
    except requests.RequestException as exc:
        raise FetchError(f"EIA request failed ({type(exc).__name__})") from None

    try:
        rows = payload["response"]["data"]
        total = int(payload["response"]["total"])
    except (KeyError, TypeError, ValueError):
        raise FetchError("EIA returned an unexpected response format") from None
    if not rows:
        raise FetchError(f"no {series_type} data for {respondent}, {start} to {end}")
    if len(rows) < total:
        raise FetchError(f"got {len(rows)} of {total} rows; use a shorter date range")
    return payload


def redact(value, secret):
    """Remove the key in case EIA echoes the request back."""
    if isinstance(value, dict):
        return {k: redact(v, secret) for k, v in value.items() if k != "api_key"}
    if isinstance(value, list):
        return [redact(v, secret) for v in value]
    if isinstance(value, str):
        return value.replace(secret, "REDACTED")
    return value


def missing_hours(rows, start, end):
    present = {row["period"] for row in rows if row.get("value") is not None}
    first = datetime(start.year, start.month, start.day)
    hours = ((end - start).days + 1) * 24
    expected = [(first + timedelta(hours=h)).strftime("%Y-%m-%dT%H") for h in range(hours)]
    return [period for period in expected if period not in present]


def parse_args(argv=None):
    yesterday = datetime.now(timezone.utc).date() - timedelta(days=1)
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--respondent", default="PJM", help="EIA balancing authority code")
    parser.add_argument("--start", type=date.fromisoformat, help="first UTC day, YYYY-MM-DD")
    parser.add_argument("--end", type=date.fromisoformat, default=yesterday,
                        help="last UTC day, YYYY-MM-DD")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help="output folder")
    args = parser.parse_args(argv)
    args.respondent = args.respondent.upper()
    if not args.respondent.isalnum():
        parser.error("--respondent must be letters and digits only")
    if args.start is None:
        args.start = args.end - timedelta(days=6)
    if args.start > args.end:
        parser.error("--start must not be after --end")
    return args


def main(argv=None):
    args = parse_args(argv)
    api_key = os.environ.get("EIA_API_KEY", "").strip()
    if not api_key:
        print("error: set EIA_API_KEY first", file=sys.stderr)
        return 1

    try:
        # Fetch everything before writing, so a failure never leaves a mixed set.
        with ThreadPoolExecutor(len(SERIES)) as pool:
            jobs = {
                name: pool.submit(fetch, api_key, args.respondent, code, args.start, args.end)
                for name, code in SERIES.items()
            }
            payloads = {name: job.result() for name, job in jobs.items()}
    except FetchError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1

    args.out.mkdir(parents=True, exist_ok=True)
    for name, payload in payloads.items():
        path = args.out / f"{args.respondent.lower()}_{name}.json"
        path.write_text(json.dumps(redact(payload, api_key), indent=2) + "\n")
        rows = payload["response"]["data"]
        print(f"{path}: {len(rows)} rows, {rows[0]['period']} to {rows[-1]['period']} UTC")
        gaps = missing_hours(rows, args.start, args.end)
        if gaps:
            print(f"warning: {name} is missing {len(gaps)} hours, first {gaps[0]}",
                  file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
