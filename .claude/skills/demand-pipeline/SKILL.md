---
name: demand-pipeline
description: Use when adding or changing any pipeline that loads EIA electricity demand data in this repo.
---

# Building a demand pipeline

## Before writing code
- Confirm every route, region code and type code against EIA's own
  metadata. Never rely on memory. Record where you checked it.
- Write down the unit (MWh), the time zone of the raw stamps (UTC), the time
  zone that defines a day (Eastern), and that each stamp marks the END of its
  hour. The hour ending at local midnight belongs to the day before.

## While building
- Missing hour: report it and mark the day incomplete. Never fill it in,
  interpolate it or count it as zero, and never compare that day's total.
  In a table of daily totals, leave that day's total blank: a partial sum
  looks like a real one.
- Hour that appears twice: always report it. If the values match, count it
  once. If they differ, exclude the hour and mark the day incomplete. Never
  pick one or average them.
- Every output number names its source: the EIA route, region, type and period
  it came from, and whether it is EIA's value or one we calculated.

## Before calling it done
- Tests must compare our hourly sum for each local day with EIA's own daily
  total, using saved real data. Tests must also break that data on purpose
  (missing hour, matching and conflicting duplicates, wrong value) and cover
  the midnight boundary and the 23 and 25 hour days. They run without a key.
- Tolerance is 1 MWh per day. EIA publishes whole MWh and our settled week
  matched exactly, so a larger gap is a real difference, not rounding. Never
  raise the tolerance to make a test pass.

## Stop and ask me when
- Hourly and daily totals disagree and the cause is not proven.
- A change would alter the tolerance, the plausible range, the time zone, or
  how missing or duplicate hours are handled.
- A change would add a region or data source, or replace saved fixtures.
- A step would delete data, or put the API key anywhere but the environment.
