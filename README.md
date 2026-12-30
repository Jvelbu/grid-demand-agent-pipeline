# grid-demand-agent-pipeline
Grid interview prep

Checks hourly ISO New England demand from the EIA API and reconciles it with
EIA's own daily totals.

```bash
python3 -m venv .venv && source .venv/bin/activate
pip install -r requirements.txt
python src/demand_pipeline.py tests/fixtures/isne_hourly.json tests/fixtures/isne_daily.json
pytest
```

To refresh the fixtures, set `EIA_API_KEY` and run `python scripts/fetch_fixtures.py`.
