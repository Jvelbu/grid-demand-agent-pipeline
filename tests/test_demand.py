import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

import demand_pipeline as dp
from demand import daily_demand

FIXTURES = Path(__file__).parent / "fixtures"
HOURLY = FIXTURES / "isne_hourly.json"
DEC_3 = date(2026, 12, 3)


@pytest.fixture
def hourly():
    return json.loads(HOURLY.read_text())


@pytest.fixture
def run(tmp_path):
    def _run(rows):
        path = tmp_path / "hourly.json"
        path.write_text(json.dumps(rows))
        return daily_demand(path)
    return _run


def hour(rows, period):
    return next(r for r in rows if r["period"] == period)


def on(result, day):
    return result.set_index("date").loc[day]


def hours_ending(first, last):
    """Made-up 100 MWh hours, for days the saved week does not cover."""
    return [{"period": t.strftime("%Y-%m-%dT%H"), "respondent": "ISNE", "type": "D",
             "value": "100", "value-units": "megawatthours"}
            for t in pd.date_range(first, last, freq=pd.Timedelta(hours=1))]


def test_matches_eia_daily_totals(caplog):
    result = daily_demand(HOURLY)
    daily = json.loads((FIXTURES / "isne_daily.json").read_text())
    official = {date.fromisoformat(r["period"]): int(r["value"]) for r in daily}

    assert list(result.columns) == ["date", "total_mwh", "hours_counted", "source"]
    assert list(result["date"]) == sorted(official)
    for row in result.itertuples():
        assert abs(row.total_mwh - official[row.date]) <= dp.TOLERANCE_MWH
    assert set(result["hours_counted"]) == {24}
    assert not caplog.records


def test_source_names_route_and_period():
    assert daily_demand(HOURLY)["source"][0] == (
        "calculated from EIA electricity/rto/region-data, ISNE, type D, "
        "hours ending 2026-12-01T06 to 2026-12-02T05 UTC")


def test_hour_ending_at_midnight_belongs_to_previous_day(hourly, run):
    result = run([hour(hourly, "2026-12-02T05"), hour(hourly, "2026-12-02T06")])
    assert list(result["date"]) == [date(2026, 12, 1), date(2026, 12, 2)]
    assert list(result["hours_counted"]) == [1, 1]


@pytest.mark.parametrize("first,last,day,count", [
    ("2026-03-08T06", "2026-03-09T04", date(2026, 3, 8), 23),
    ("2026-11-01T05", "2026-11-02T05", date(2026, 11, 1), 25)])
def test_clock_change_days_are_complete(run, caplog, first, last, day, count):
    result = run(hours_ending(first, last))
    assert list(result["date"]) == [day]
    assert result["hours_counted"][0] == count
    assert result["total_mwh"][0] == 100 * count
    assert not caplog.records


@pytest.mark.parametrize("value", ["removed", None, "n/a"])
def test_missing_hour_is_reported_not_filled(hourly, run, caplog, value):
    row = hour(hourly, "2026-12-03T12")
    lost = int(row["value"])
    if value == "removed":
        hourly.remove(row)
    else:
        row["value"] = value
    result = on(run(hourly), DEC_3)
    assert result["hours_counted"] == 23
    assert result["total_mwh"] == on(daily_demand(HOURLY), DEC_3)["total_mwh"] - lost
    assert "incomplete_day: 2026-12-03 has 23 of 24 hours" in caplog.text


def test_missing_whole_day_is_reported(hourly, run, caplog):
    result = run([r for r in hourly if not "2026-12-03T06" <= r["period"] <= "2026-12-04T05"])
    assert DEC_3 not in set(result["date"])
    assert "incomplete_day: 2026-12-03 has 0 of 24 hours" in caplog.text


def test_identical_duplicate_is_counted_once_and_reported(hourly, run, caplog):
    result = run(hourly + [dict(hour(hourly, "2026-12-03T12"))])
    pd.testing.assert_frame_equal(result, daily_demand(HOURLY))
    assert caplog.messages == ["duplicate_hour: hour ending 2026-12-03T12 UTC"]


def test_conflicting_duplicate_is_excluded(hourly, run, caplog):
    row = hour(hourly, "2026-12-03T12")
    result = on(run(hourly + [{**row, "value": "1"}]), DEC_3)
    assert result["hours_counted"] == 23
    assert result["total_mwh"] == on(daily_demand(HOURLY), DEC_3)["total_mwh"] - int(row["value"])
    assert "duplicate_hour: hour ending 2026-12-03T12 UTC" in caplog.text
    assert "incomplete_day: 2026-12-03" in caplog.text


def test_wrong_value_no_longer_matches_eia(hourly, run):
    row = hour(hourly, "2026-12-03T12")
    row["value"] = str(int(row["value"]) + 50)
    assert on(run(hourly), DEC_3)["total_mwh"] - 317931 == 50  # EIA's total for the day


def test_missing_period_is_rejected(hourly, run):
    hourly[0]["period"] = None
    with pytest.raises(dp.InputError, match="no period"):
        run(hourly)
