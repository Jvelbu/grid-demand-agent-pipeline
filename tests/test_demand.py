import copy
import json
from datetime import date
from pathlib import Path

import pandas as pd
import pytest

import demand_pipeline as dp
from demand import daily_demand

FIXTURES = Path(__file__).parent / "fixtures"
HOURLY = FIXTURES / "isne_hourly.json"
DAILY = FIXTURES / "isne_daily.json"
DEC_3 = date(2026, 12, 3)
TOLERANCE_MWH = 1  # from the demand-pipeline skill; never raise it to pass
SAVED = json.loads(HOURLY.read_text())


@pytest.fixture
def hourly():
    """A copy of the saved hours that a test can damage."""
    return copy.deepcopy(SAVED)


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


# The five core cases

def test_1_daily_totals_match_eia():
    official = {date.fromisoformat(r["period"]): int(r["value"])
                for r in json.loads(DAILY.read_text())}
    totals = daily_demand(HOURLY).set_index("date")["total_mwh"]
    assert set(totals.index) == set(official)
    gaps = {str(day): totals[day] - official[day] for day in official}
    assert all(abs(gap) <= TOLERANCE_MWH for gap in gaps.values()), gaps


def test_2_every_day_has_24_hours_none_missing_or_repeated(caplog):
    periods = [r["period"] for r in SAVED]
    week = pd.date_range("2026-12-01T06", "2026-12-08T05", freq=pd.Timedelta(hours=1))
    assert sorted(periods) == list(week.strftime("%Y-%m-%dT%H"))

    result = daily_demand(HOURLY)
    assert list(result["hours_counted"]) == [24] * 7
    assert not caplog.records


def test_3_missing_hour_is_reported_without_a_total(hourly, run, caplog):
    hourly.remove(hour(hourly, "2026-12-03T12"))
    result = run(hourly)
    assert "incomplete_day: 2026-12-03 has 23 of 24 hours" in caplog.text
    assert on(result, DEC_3)["hours_counted"] == 23
    assert pd.isna(on(result, DEC_3)["total_mwh"])  # blank, not a believable number
    assert result["total_mwh"].isna().sum() == 1  # the other days are unaffected


def test_4_repeated_hour_is_reported(hourly, run, caplog):
    hourly.append(dict(hour(hourly, "2026-12-03T12")))
    result = run(hourly)
    assert caplog.messages == ["duplicate_hour: hour ending 2026-12-03T12 UTC"]
    pd.testing.assert_frame_equal(result, daily_demand(HOURLY))  # counted once


def test_5_forecast_data_is_refused(hourly, run):
    for row in hourly:
        row["type"] = "DF"
    with pytest.raises(dp.InputError, match="type D"):
        run(hourly)


# Further cases from the demand-pipeline skill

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


@pytest.mark.parametrize("value", [None, "n/a"])
def test_unusable_value_is_a_missing_hour(hourly, run, caplog, value):
    hour(hourly, "2026-12-03T12")["value"] = value
    result = on(run(hourly), DEC_3)
    assert result["hours_counted"] == 23
    assert pd.isna(result["total_mwh"])
    assert "missing_value: hour ending 2026-12-03T12 UTC" in caplog.text


def test_missing_whole_day_is_reported(hourly, run, caplog):
    result = run([r for r in hourly if not "2026-12-03T06" <= r["period"] <= "2026-12-04T05"])
    assert DEC_3 not in set(result["date"])
    assert "incomplete_day: 2026-12-03 has 0 of 24 hours" in caplog.text


def test_conflicting_duplicate_is_excluded(hourly, run, caplog):
    row = hour(hourly, "2026-12-03T12")
    result = on(run(hourly + [{**row, "value": "1"}]), DEC_3)
    assert result["hours_counted"] == 23
    assert pd.isna(result["total_mwh"])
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
