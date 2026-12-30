import json
from pathlib import Path

import pytest

import demand_pipeline as dp

FIXTURES = Path(__file__).parent / "fixtures"


@pytest.fixture
def data():
    return [json.loads((FIXTURES / f"isne_{n}.json").read_text()) for n in ("hourly", "daily")]


@pytest.fixture
def run(tmp_path):
    def _run(hourly, daily):
        paths = tmp_path / "hourly.json", tmp_path / "daily.json"
        for path, rows in zip(paths, (hourly, daily)):
            path.write_text(json.dumps(rows))
        return dp.run(*paths)
    return _run


def hour(rows, period):
    return next(r for r in rows if r["period"] == period)


def checks(report):
    return [i["check"] for i in report["issues"]]


def test_real_week_reconciles(data, run):
    report = run(*data)
    assert report["status"] == "ok"
    assert len(report["days"]) == 7
    assert report["days"][0]["hourly_sum_mwh"] == 315854
    assert all(d["hourly_sum_mwh"] == d["eia_daily_mwh"] for d in report["days"])


def test_hour_ending_at_midnight_belongs_to_previous_day(data):
    df = dp.prepare_hourly(dp.pd.DataFrame(data[0]))
    days = df.set_index("period")["day"]
    assert days["2026-12-02T05"] == "2026-12-01"  # 23:00-24:00 Eastern
    assert days["2026-12-02T06"] == "2026-12-02"


def test_stamps_are_hour_ending(data):
    hourly, daily = (dp.pd.DataFrame(rows) for rows in data)
    official = daily.set_index("period")["value"].astype(int).sort_index()
    hourly["value"] = hourly["value"].astype(int)

    ending = dp.prepare_hourly(hourly).groupby("day")["value"].sum()
    assert (ending == official).all()

    # Reading the same stamps as hour-starting must not reconcile.
    stamps = dp.pd.to_datetime(hourly["period"], utc=True).dt.tz_convert(dp.TIMEZONE)
    starting = hourly.groupby(stamps.dt.strftime("%Y-%m-%d"))["value"].sum()
    assert not (starting[official.index] == official).any()


def test_every_number_names_its_source(data, run):
    report = run(*data)
    for day in report["days"]:
        numbers = {k for k, v in day.items() if isinstance(v, (int, float))}
        assert numbers == set(report["sources"])
    assert report["sources"]["eia_daily_mwh"]["origin"] == "eia"
    assert report["sources"]["hourly_sum_mwh"]["origin"] == "calculated"
    assert report["days"][0]["hours_ending_utc"] == ["2026-12-01T06", "2026-12-02T05"]


def test_wrong_units_are_rejected(data, run):
    data[0][0]["value-units"] = "megawatts"
    with pytest.raises(dp.InputError, match="megawatthours"):
        run(*data)


@pytest.mark.parametrize("day,hours", [
    ("2026-12-01", 24), ("2026-03-08", 23), ("2026-11-01", 25)])
def test_clock_changes(day, hours):
    assert dp.hours_in_day(day) == hours


def test_missing_hour(data, run):
    hourly, daily = data
    hourly.remove(hour(hourly, "2026-12-03T12"))
    report = run(hourly, daily)
    assert report["issues"] == [{"check": "incomplete_day", "day": "2026-12-03"}]


def test_missing_whole_day(data, run):
    hourly, daily = data
    report = run([r for r in hourly if not "2026-12-07T06" <= r["period"]], daily)
    assert report["issues"] == [{"check": "incomplete_day", "day": "2026-12-07"}]


def test_null_value_is_not_filled(data, run):
    hour(data[0], "2026-12-03T12")["value"] = None
    assert checks(run(*data)) == ["missing_value", "incomplete_day"]


def test_identical_duplicate_is_counted_once(data, run):
    data[0].append(dict(hour(data[0], "2026-12-03T12")))
    assert checks(run(*data)) == ["duplicate_hour"]


def test_conflicting_duplicate_is_excluded(data, run):
    data[0].append({**hour(data[0], "2026-12-03T12"), "value": "1"})
    assert checks(run(*data)) == ["duplicate_hour", "incomplete_day"]


def test_dropped_digit(data, run):
    row = hour(data[0], "2026-12-03T12")
    row["value"] = row["value"][:-1]
    assert checks(run(*data)) == ["implausible_value", "total_mismatch"]


def test_small_revision_is_caught_by_daily_total(data, run):
    row = hour(data[0], "2026-12-03T12")
    row["value"] = str(int(row["value"]) + 50)
    assert checks(run(*data)) == ["total_mismatch"]


def test_missing_daily_total(data, run):
    hourly, daily = data
    assert checks(run(hourly, daily[1:])) == ["no_daily_total"]


def test_exit_codes(data, tmp_path, capsys):
    hourly, daily = (str(FIXTURES / f"isne_{n}.json") for n in ("hourly", "daily"))
    assert dp.main([hourly, daily]) == 0
    short = tmp_path / "short.json"
    short.write_text(json.dumps(data[0][1:]))
    assert dp.main([str(short), daily]) == 1
    short.write_text("[]")
    assert dp.main([str(short), daily]) == 2
    assert "non-empty" in capsys.readouterr().err
