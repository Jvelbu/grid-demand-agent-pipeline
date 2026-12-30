"""Validate hourly EIA demand and reconcile it with EIA's own daily totals.

Usage: python src/demand_pipeline.py HOURLY_JSON DAILY_JSON

Prints a JSON report. Exit code: 0 = ok, 1 = data issues found, 2 = unusable input.
"""
import argparse
import json
import sys

import pandas as pd

TIMEZONE = "America/New_York"
UNITS = "megawatthours"
# Codes checked against EIA's metadata: see docs/eia-metadata.md
HOURLY_ROUTE = "electricity/rto/region-data"
DAILY_ROUTE = "electricity/rto/daily-region-data"
TOLERANCE_MWH = 1.0  # allowed gap between the hourly sum and the daily total
# Hours outside this multiple of the median are flagged. A rough sanity check,
# not a statistical test: it is meant to catch unit errors and dropped digits.
PLAUSIBLE_RANGE = (0.4, 2.5)


class InputError(Exception):
    """The input cannot be analyzed at all."""


def load_rows(path):
    try:
        with open(path) as f:
            rows = json.load(f)
    except (OSError, ValueError) as exc:
        raise InputError(f"cannot read {path}: {exc}") from exc
    if not isinstance(rows, list) or not rows:
        raise InputError(f"{path}: expected a non-empty list of rows")
    df = pd.DataFrame(rows)
    missing = {"period", "respondent", "type", "value", "value-units"} - set(df.columns)
    if missing:
        raise InputError(f"{path}: missing columns {sorted(missing)}")
    if df["respondent"].nunique() != 1 or set(df["type"]) != {"D"}:
        raise InputError(f"{path}: expected demand (type D) for one respondent")
    if set(df["value-units"]) != {UNITS}:
        raise InputError(f"{path}: expected values in {UNITS}")
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    return df


def parse_periods(df, fmt, utc=False):
    try:
        return pd.to_datetime(df["period"], format=fmt, utc=utc)
    except ValueError as exc:
        raise InputError(f"bad period: {exc}") from exc


def prepare_hourly(df, tz=TIMEZONE):
    """Add the hour's end and the local day it belongs to.

    EIA stamps mark the END of the hour, so the hour ending at local midnight
    belongs to the day before. Subtracting an hour first gives the right day.
    """
    end = parse_periods(df, "%Y-%m-%dT%H", utc=True)
    start = (end - pd.Timedelta(hours=1)).dt.tz_convert(tz)
    return (df.assign(hour_end=end, day=start.dt.strftime("%Y-%m-%d"))
              .sort_values("hour_end", ignore_index=True))


def hours_in_day(day, tz=TIMEZONE):
    """24, except 23 or 25 when the clocks change."""
    start = pd.Timestamp(day)
    end = start + pd.Timedelta(days=1)
    return int((end.tz_localize(tz) - start.tz_localize(tz)) / pd.Timedelta(hours=1))


def check_hourly(df):
    """Return (usable rows, issues). Unusable hours are dropped, never filled in."""
    issues = []

    def flag(check, rows):
        for hour in rows["hour_end"].drop_duplicates():
            issues.append({"check": check, "hour_ending_utc": hour.strftime("%Y-%m-%dT%H")})

    flag("duplicate_hour", df[df.duplicated("hour_end")])
    df = df.drop_duplicates(["hour_end", "value"])
    # Two different values for one hour: there is no way to know which is right.
    df = df[~df.duplicated("hour_end", keep=False)]

    flag("missing_value", df[df["value"].isna()])
    df = df.dropna(subset=["value"])

    median = df["value"].median()
    low, high = (median * m for m in PLAUSIBLE_RANGE)
    # Still counted: the value is suspicious, not known to be wrong.
    flag("implausible_value", df[(df["value"] <= 0) | ~df["value"].between(low, high)])
    return df, issues


def reconcile(hourly, daily):
    """Compare hourly sums with EIA's daily totals. Return (daily rows, issues)."""
    if daily["period"].duplicated().any():
        raise InputError("daily data has duplicate days; request a single timezone")
    parse_periods(daily, "%Y-%m-%d")
    official = daily.set_index("period")["value"]
    by_day = dict(list(hourly.groupby("day")))
    results, issues = [], []

    for day in sorted(set(official.index) | set(by_day)):
        rows = by_day.get(day)
        count = 0 if rows is None else len(rows)
        expected = hours_in_day(day)
        total = None if rows is None else float(rows["value"].sum())
        eia = official.get(day)
        eia = None if pd.isna(eia) else float(eia)

        if count != expected:
            status = "incomplete_day"  # a sum over missing hours proves nothing
        elif eia is None:
            status = "no_daily_total"
        elif abs(total - eia) > TOLERANCE_MWH:
            status = "total_mismatch"
        else:
            status = "ok"

        result = {"day": day, "status": status, "hours": count, "expected_hours": expected,
                  "hourly_sum_mwh": total, "eia_daily_mwh": eia}
        if rows is not None:
            result["hours_ending_utc"] = [t.strftime("%Y-%m-%dT%H") for t in
                                          (rows["hour_end"].min(), rows["hour_end"].max())]
            peak = rows.loc[rows["value"].idxmax()]
            result["peak_mwh"] = float(peak["value"])
            result["peak_hour_ending"] = peak["hour_end"].tz_convert(TIMEZONE).isoformat()
        results.append(result)
        if status != "ok":
            issues.append({"check": status, "day": day})
    return results, issues


def describe_sources(respondent):
    """Say where each number in the daily results comes from.

    The period is in each daily result: `day`, `hours_ending_utc` and
    `peak_hour_ending`. The input files hold rows only, so the routes are the
    ones scripts/fetch_fixtures.py uses, not something read from the files.
    """
    hourly = {"route": HOURLY_ROUTE, "respondent": respondent, "type": "D"}
    daily = {"route": DAILY_ROUTE, "respondent": respondent, "type": "D",
             "timezone": "Eastern"}
    return {
        "hours": {"origin": "calculated", "how": "count of usable hourly values", **hourly},
        "expected_hours": {"origin": "calculated", "how": f"length of the day in {TIMEZONE}"},
        "hourly_sum_mwh": {"origin": "calculated", "how": "sum of usable hourly values",
                           "units": UNITS, **hourly},
        "eia_daily_mwh": {"origin": "eia", "how": "published daily total",
                          "units": UNITS, **daily},
        "peak_mwh": {"origin": "eia", "how": "highest usable hourly value",
                     "units": UNITS, **hourly},
    }


def run(hourly_path, daily_path):
    raw_hourly, raw_daily = load_rows(hourly_path), load_rows(daily_path)
    respondent = raw_hourly["respondent"].iloc[0]
    if raw_daily["respondent"].iloc[0] != respondent:
        raise InputError("hourly and daily files are for different respondents")
    if "timezone" in raw_daily and set(raw_daily["timezone"]) != {"Eastern"}:
        raise InputError("daily totals must use the Eastern timezone")

    hourly, hour_issues = check_hourly(prepare_hourly(raw_hourly))
    days, day_issues = reconcile(hourly, raw_daily)
    issues = hour_issues + day_issues
    return {"respondent": respondent, "timezone": TIMEZONE,
            "status": "issues_found" if issues else "ok",
            "issues": issues, "sources": describe_sources(respondent), "days": days}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("hourly")
    parser.add_argument("daily")
    args = parser.parse_args(argv)
    try:
        report = run(args.hourly, args.daily)
    except InputError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    print(json.dumps(report, indent=2))
    return 0 if report["status"] == "ok" else 1


if __name__ == "__main__":
    sys.exit(main())
