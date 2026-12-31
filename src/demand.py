"""Daily ISO New England demand, one row per Eastern calendar day."""
import logging

import pandas as pd

import demand_pipeline as dp

log = logging.getLogger(__name__)
COLUMNS = ["date", "total_mwh", "hours_counted", "source"]


def daily_demand(path):
    """Return a DataFrame with date, total_mwh, hours_counted and source.

    Missing hours are never filled in. Problem hours and incomplete days are
    logged as warnings. An incomplete day keeps its row and hours_counted, but
    total_mwh is blank (NaN) because a partial sum looks like a real total.
    A day with no usable hours has no row.
    """
    raw = dp.load_rows(path)
    if raw["period"].isna().any():
        raise dp.InputError(f"{path}: a row has no period")
    respondent = raw["respondent"].iloc[0]
    prepared = dp.prepare_hourly(raw)
    usable, issues = dp.check_hourly(prepared)
    for issue in issues:
        log.warning("%s: hour ending %s UTC", issue["check"], issue["hour_ending_utc"])

    by_day = dict(list(usable.groupby("day")))
    rows = []
    # Every day in the span, so a day that is missing entirely is reported too.
    for stamp in pd.date_range(prepared["day"].min(), prepared["day"].max()):
        day = stamp.strftime("%Y-%m-%d")
        hours = by_day.get(day)
        count = 0 if hours is None else len(hours)
        expected = dp.hours_in_day(day)
        if count != expected:
            log.warning("incomplete_day: %s has %d of %d hours", day, count, expected)
        if hours is None:
            continue
        first, last = (t.strftime("%Y-%m-%dT%H") for t in
                       (hours["hour_end"].min(), hours["hour_end"].max()))
        rows.append({
            "date": stamp.date(),
            "total_mwh": float(hours["value"].sum()) if count == expected else float("nan"),
            "hours_counted": count,
            "source": f"calculated from EIA {dp.HOURLY_ROUTE}, {respondent}, type D, "
                      f"hours ending {first} to {last} UTC",
        })
    return pd.DataFrame(rows, columns=COLUMNS)
