# EIA codes and where they were checked

Checked against EIA's API v2 metadata on 2026-12-30 (UTC). To check again, open each
path under `https://api.eia.gov/v2/electricity/rto/` with your own API key.

| What we use | EIA's description | Metadata path |
|---|---|---|
| Route `region-data` | Hourly Demand, Demand Forecast, Generation, and Interchange | `region-data/` |
| Route `daily-region-data` | Daily Demand, Demand Forecast, Generation, and Interchange | `daily-region-data/` |
| Respondent `ISNE` | ISO New England | `<route>/facet/respondent/` (both routes) |
| Type `D` | Demand | `<route>/facet/type/` (both routes) |
| Timezone `Eastern` | Eastern ("Time Zone for Determining Date") | `daily-region-data/facet/timezone/` |
| Frequency `hourly` | "One data point for each hour in UTC time" | `region-data/` |
| Frequency `daily` | "One data point for each day" | `daily-region-data/` |
| Unit | megawatthours | both routes |

## Not stated in the metadata

That each hourly stamp marks the END of its hour. We infer it from the data:
for December 1 to 7, 2026, the hourly sums equal EIA's daily totals on all seven
days when stamps are read as hour-ending, and not when they are read as
hour-starting. `test_stamps_are_hour_ending` checks this.
