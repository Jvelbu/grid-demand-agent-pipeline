# Notes

I built this with an AI agent (Claude Code), which also drafted these notes.

## What the code does

It takes hourly electricity demand for New England and adds it up into one total
per day, in Eastern time.

Each row has the date, the total in MWh, how many hours were counted, and where
the data came from. If any hour is missing, the total is left blank.

## How it works

`daily_demand` in `src/demand.py` does the job in five steps:

1. **Read the file.** Stop if it is not demand data in megawatthours.
2. **Put each hour in the right Eastern day.**
3. **Look for problems.** Warn about repeated or missing hours.
4. **Count the hours in each day.** A normal day has 24. Clock-change days have
   23 or 25.
5. **Add up the complete days.** An incomplete day gets a blank total. A day
   with no usable hours gets a warning and no row.

It uses four helpers from `src/demand_pipeline.py`:

- `load_rows` reads the file and refuses the wrong kind of data.
- `prepare_hourly` works out which day each hour belongs to.
- `check_hourly` finds bad hours and removes the ones that can't be used.
- `hours_in_day` says how many hours a day should have.

## The tricky part: midnight

Each time stamp is in UTC and marks the **end** of its hour.

So the hour stamped `2026-12-02T05` ends at midnight Eastern. It covers 11 pm to
midnight on **December 1**, but reading the stamp directly would put it on
December 2.

The fix is to subtract one hour before reading the date.

## How I know the numbers are right

The totals match the ones EIA publishes for all seven saved days, December 1 to
7, 2026. A gap of more than 1 MWh counts as a mismatch.

There are five main tests. Each one was run against code broken on purpose, to
prove that it can fail:

| Test | What was broken | Result |
|---|---|---|
| 1. Totals match EIA | Added 2 MWh to every total | Failed, as it should |
| 2. Every day has 24 hours | Skipped the one-hour shift | Failed, as it should |
| 3. A missing hour is reported | Returned a partial total | Failed, as it should |
| 4. A repeated hour is reported | Turned off the warning | Failed, as it should |
| 5. Forecast data is refused | Skipped the type check | Failed, as it should |

Test 5 matters most. Forecast numbers look just like demand numbers, so using
the wrong code (`DF` instead of `D`) would give wrong answers with no error.

GitHub runs all the tests on every pull request, using the package versions in
`requirements.txt`.

## What the agent got wrong

**It gave a normal-looking total for a day with a missing hour.**
December 3 showed 303,636 MWh instead of 317,931. There was a warning, but the
number looked fine. Test 3 caught it. The total is now blank, and the skill has
a rule about it.

**It wrote its own rules when this repo already had some.**
The two sets disagreed about repeated hours and how to name the source.
Comparing them showed the conflict, and the agent's version was dropped.

**It said the data file was missing.**
The file was in this repo the whole time. The agent had searched the computer
before checking GitHub.

## What I'd remember

A warning is not enough if the number next to it still looks right.
