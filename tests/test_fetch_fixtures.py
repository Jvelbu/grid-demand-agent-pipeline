import json

import pytest
import requests

import fetch_fixtures as ff

KEY = "not-a-real-key"


def reply(status=200, rows=()):
    r = requests.Response()
    r.status_code = status
    r.url = f"https://api.eia.gov/?api_key={KEY}"
    r._content = json.dumps({"response": {"data": list(rows)}}).encode()
    return r


@pytest.fixture
def eia(monkeypatch, tmp_path):
    """Queue fake EIA replies; returns (queue, output folder)."""
    queue = []

    def get(url, params, timeout):
        item = queue.pop(0)
        if isinstance(item, Exception):
            raise item
        return item

    monkeypatch.setenv("EIA_API_KEY", KEY)
    monkeypatch.setattr(ff.requests, "get", get)
    monkeypatch.setattr(ff.time, "sleep", lambda s: None)
    monkeypatch.setattr(ff, "OUT", tmp_path / "out")
    return queue, tmp_path / "out"


def timeout():
    return requests.ReadTimeout(f"https://api.eia.gov/?api_key={KEY}")


def test_retries_then_saves(eia):
    queue, out = eia
    queue += [timeout(), reply(503), reply(rows=[{"v": 1}] * 168), reply(rows=[{"v": 1}] * 7)]
    ff.main()
    assert len(json.loads((out / "isne_hourly.json").read_text())) == 168
    assert len(json.loads((out / "isne_daily.json").read_text())) == 7


@pytest.mark.parametrize("replies,message", [
    ([timeout(), timeout(), timeout()], "ReadTimeout"),
    ([reply(403)], "HTTP 403"),  # not retried
    ([reply(rows=[{}] * 167), reply(rows=[{}] * 7)], "167 hourly rows"),
])
def test_failure_hides_key_and_saves_nothing(eia, capsys, replies, message):
    queue, out = eia
    queue += replies
    with pytest.raises(SystemExit) as exc:
        ff.main()
    assert message in str(exc.value)
    assert KEY not in str(exc.value) + capsys.readouterr().err
    assert not queue and not out.exists()


def test_requires_key(monkeypatch):
    monkeypatch.delenv("EIA_API_KEY", raising=False)
    with pytest.raises(SystemExit, match="EIA_API_KEY"):
        ff.main()
