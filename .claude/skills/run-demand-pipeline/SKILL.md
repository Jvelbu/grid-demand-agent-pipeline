---
name: run-demand-pipeline
description: Validate hourly EIA electricity demand for ISO New England and reconcile it with EIA's daily totals. Use when asked to run the demand pipeline, check demand data quality, or summarize daily demand and peaks.
---

# Run the demand pipeline

Run from the repository root with the virtual environment active:

```bash
python src/demand_pipeline.py tests/fixtures/isne_hourly.json tests/fixtures/isne_daily.json
```

Pass other files in the same format to check other weeks. The bundled fixtures
cover December 1 to 7, 2026 (Eastern).

Only run `python scripts/fetch_fixtures.py` if the user asks to refresh the
fixtures. It needs `EIA_API_KEY` in the environment and overwrites them. Never
print the key or write it to a file.

## Read the result

Exit code 0 means every check passed, 1 means issues were found (the report is
still valid), and 2 means the input could not be used.

| Check | Meaning |
|---|---|
| `duplicate_hour` | An hour appears twice. If the values differ, the hour is excluded. |
| `missing_value` | An hour has no numeric value. It is excluded, not filled in. |
| `implausible_value` | Zero, negative, or far from the median. Still counted. |
| `incomplete_day` | The day lacks usable hours, so its total cannot be compared. |
| `no_daily_total` | EIA's daily total is absent. |
| `total_mismatch` | The hourly sum differs from EIA's total by more than 1 MWh. |

## Report back

1. Say first whether the data reconciles, and for how many days.
2. List each issue with its day or hour.
3. Give daily totals and the highest peak, with units (MWh) and Eastern time.

Say which numbers are EIA's and which we calculated, using `sources` in the
report. Take every number from the report. Never estimate or fill in missing hours, and
do not state a cause for a mismatch unless you have checked it.
