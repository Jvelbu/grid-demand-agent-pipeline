# Notes

How the daily demand table works, how it was checked, and what the AI agent
(Claude Code) got wrong along the way. Drafted by the agent.

## What it does

`daily_demand(path)` in `src/demand.py` reads hourly ISO New England demand and
returns one row per Eastern calendar day:

| Column | Meaning |
|---|---|
| `date` | Eastern calendar day |
| `total_mwh` | Sum of that day's hours, or blank if any hour is missing |
| `hours_counted` | How many usable hours the day had |
| `source` | Which EIA data the total was calculated from |

## The code, step by step

`demand.py` reuses four functions from `src/demand_pipeline.py`, so the rules
live in one place.

| Function | In one sentence |
|---|---|
| `load_rows` | Reads the file, refuses anything that is not demand (type `D`) in megawatthours for one region, and turns the text values into numbers. |
| `prepare_hourly` | Works out which Eastern day each hour belongs to. |
| `check_hourly` | Finds repeated, missing and implausible hours, and drops the ones that cannot be used. |
| `hours_in_day` | Says how many hours a day should have: 24, or 23 or 25 when the clocks change. |

`daily_demand` then does this:

1. **Load the file.** `load_rows` stops with an error if the data is the wrong
   type or unit. A row with no `period` is also an error, because an hour with
   no time cannot be put in a day.
2. **Assign days and check hours.** Every problem hour is logged as a warning.
3. **Walk through every day from first to last.** Going by the calendar, not
   just the days that have data, means a day that is missing completely is
   still reported.
4. **Compare the hours found with the hours expected.** If they differ, log
   `incomplete_day`.
5. **Skip a day with no usable hours.** There is nothing to add up, so it gets
   a warning and no row.
6. **Build the row.** The total is the sum only if the day is complete.
   Otherwise it is blank (`NaN`).
7. **Name the source.** The text gives the EIA route, region, type and the
   first and last hour used, and says the total was calculated.

## Why one hour is subtracted

`period` is in UTC and marks the **end** of the hour. The hour stamped
`2026-12-02T05` ends at midnight Eastern, so it belongs to December 1:

| | Eastern time | Day |
|---|---|---|
| As stamped (hour end) | 2026-12-02 00:00 | December 2, wrong |
| Minus one hour (hour start) | 2026-12-01 23:00 | December 1, right |

The code subtracts the hour in UTC and then converts to Eastern. What matters
is that the hour is subtracted before the date is read. The conversion uses
`America/New_York`, not a fixed offset, so clock changes are handled.

EIA's metadata does not say the stamps mark the end of the hour. The evidence is
that the totals match EIA's only when they are read that way. See
`docs/eia-metadata.md`.

## How the numbers were checked

All seven saved days (December 1 to 7, 2026) match EIA's own daily totals. The
allowed gap is 1 MWh.

Each core test was also run against code broken on purpose, to prove that it
can fail. The code was restored after each one.

| Test | How the code was broken | What the test caught |
|---|---|---|
| 1. Totals match EIA | Added 2 MWh to each total | Every day was off by 2 |
| 2. 24 hours in every day | Did not subtract the hour | The first day had 23 hours, and there was an extra day |
| 3. Missing hour | Returned the partial sum | 303,636 MWh instead of a blank |
| 4. Repeated hour | Stopped logging problem hours | The warning was missing |
| 5. Forecast data (`DF`) | Skipped the type check | The code ran instead of refusing |

Test 5 matters because forecast values look just like demand values. Without
the check, the wrong type code gives believable numbers and no error.

## What the agent got wrong

**It returned a believable total for an incomplete day.**
With one hour missing, December 3 showed 303,636 MWh. The real total is 317,931.
There was a warning in the log, but the number itself looked normal.
*Noticed by:* test 3, which failed on the first version, after it was merged.
*Fixed by:* leaving the total blank, and adding the missing rule to `SKILL.md`.

**It drafted a skill that conflicted with the one already in this repo.**
Working in a new, empty folder, it wrote its own rules: stop with an error on
conflicting repeated hours, and use the file name as the source. This repo's
skill says to report the hour and leave it out, and to name the EIA route,
region, type and period.
*Noticed by:* comparing the two once the agent looked at GitHub.
*Fixed by:* dropping the draft and following this repo's skill.

**It said the fixture was missing when it was in this repo.**
It searched the computer several times before checking GitHub.
*Noticed by:* looking at the repo when asked to do the work on GitHub.
*Fixed by:* working from a clone of this repo.

## Versions tested

GitHub runs all the tests on every pull request, on Python 3.13 with the
versions pinned in `requirements.txt` (pandas 3.1.2, numpy 2.6.0). They pass.
They also pass on Python 3.9 with pandas 2.3.3, which is what the code was first
tested on.
