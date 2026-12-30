import importlib.util
import json
from datetime import date
from pathlib import Path

import pytest
import requests

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("fetch_fixtures", ROOT / "scripts/fetch_fixtures.py")
ff = importlib.util.module_from_spec(spec)
spec.loader.exec_module(ff)

KEY = "not-a-real-key"
ARGS = ["--start", "2026-01-01", "--end", "2026-01-01"]


def fake_get(monkeypatch, status=200, total=24):
    def get(url, params, timeout):
        rows = [{"period": f"2026-01-01T{h:02d}", "value": "1"} for h in range(24)]
        body = {"response": {"total": str(total), "data": rows},
                "request": {"params": {"api_key": params["api_key"]}, "url": f"?k={KEY}"}}
        response = requests.Response()
        response.status_code = status
        response.url = f"{url}?api_key={KEY}"
        response._content = json.dumps(body).encode()
        return response

    monkeypatch.setenv("EIA_API_KEY", KEY)
    monkeypatch.setattr(ff.requests, "get", get)


def test_writes_both_series_without_key(monkeypatch, tmp_path):
    fake_get(monkeypatch)
    assert ff.main([*ARGS, "--out", str(tmp_path)]) == 0
    files = sorted(tmp_path.iterdir())
    assert [f.name for f in files] == ["pjm_demand.json", "pjm_forecast.json"]
    assert all(KEY not in f.read_text() for f in files)


@pytest.mark.parametrize("kwargs", [{"status": 403}, {"total": 9999}])
def test_failure_writes_nothing_and_hides_key(monkeypatch, tmp_path, capsys, kwargs):
    fake_get(monkeypatch, **kwargs)
    assert ff.main([*ARGS, "--out", str(tmp_path)]) == 1
    assert not list(tmp_path.iterdir())
    assert KEY not in capsys.readouterr().err


def test_retries_timeouts(monkeypatch):
    calls = []

    def get(url, params, timeout):
        calls.append(url)
        if len(calls) < 3:
            raise requests.ReadTimeout(f"{url}?api_key={KEY}")
        response = requests.Response()
        response.status_code = 200
        return response

    monkeypatch.setattr(ff.requests, "get", get)
    assert ff.get_with_retry({}).status_code == 200
    assert len(calls) == 3


def test_requires_key(monkeypatch, capsys):
    monkeypatch.delenv("EIA_API_KEY", raising=False)
    assert ff.main(ARGS) == 1
    assert "EIA_API_KEY" in capsys.readouterr().err


def test_missing_hours_counts_gaps_and_nulls():
    rows = [{"period": f"2026-01-01T{h:02d}", "value": "1"} for h in range(23)]
    rows[5]["value"] = None
    assert ff.missing_hours(rows, date(2026, 1, 1), date(2026, 1, 1)) == [
        "2026-01-01T05", "2026-01-01T23"]
