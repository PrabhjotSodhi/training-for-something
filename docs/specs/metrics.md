# Metrics

Daily facts, scores and forecasts. Every formula carries a version. Coefficients live in configuration, never in code.

## Rules for every number

1. **Missing is unknown, never zero.** A score needs its minimum inputs, or it shows "not enough data" and names what is missing.
2. **Show the working.** Each score shows its inputs, source device, baseline days and a likely range.
3. **Never make finer data from summaries.** A daily HRV value cannot become beat-to-beat data. An average heart rate cannot become time in zones.
4. **Keep definitions apart.** HRV keeps its statistic type (RMSSD or SDNN) and window. Active energy and total energy stay separate.
5. **A new device starts a new baseline.** Values from two devices are never spliced into one baseline.

## Daily facts

| Fact | Meaning | Missing rule |
|---|---|---|
| Sleep | Hours asleep, on the day you wake up | 0 hours is missing |
| Resting heart rate | The device's daily value | 0 is missing |
| HRV | The day mean of one app's readings, with its type | 0 is missing |
| Steps, active energy, total energy | One source per day (HLD section 7.3) | A partial day says partial |
| Weight, body fat | Latest reading that day | None that day is missing |
| VO2 max | Latest device estimate, with its source | Older than 30 days shows its age |

## Scores

| Score | Method | Needs | Shows |
|---|---|---|---|
| **Readiness** | The beta compares HRV (SDNN), resting heart rate and sleep with your own normal over the previous 42 days. It weights the available inputs in proportion to 0.35, 0.25 and 0.25. A score of 50 means your normal. | At least two inputs, each with a reading today and at least 21 days of varying readings from the same source | Score, likely range, inputs and baseline days |
| **Training load** | Three channels, never added together. Cardio: heart rate TRIMP. Strength: working sets x reps x weight, with RIR or RPE when logged. Perceived: RPE x minutes. | A workout with duration. Heart rate for cardio load. | Each channel against your own recent normal |
| **Recovery time** | Hours until what is left of recent load falls under 0.3 of your usual session. Load fades with a time constant of 28 hours for cardio and 42 hours for strength, never past 96 hours. The constants are TFS's own choice, set so a usual session takes about one to two days, near what [studies of heart recovery](https://doi.org/10.1007/s40279-013-0083-4) and [lifting to failure](https://doi.org/10.1007/s00421-017-3725-7) measured. Cardio and strength are kept apart. | Six weeks of history, and six sessions in them | A percent of the way from the most tired moment since the last full recovery, and the part of the day it ends, such as "Ready Thu morning". A session with no load says "Unknown". |
| **Overnight check** | Last night's sleep, HRV, resting heart rate, breathing rate, blood oxygen and wrist temperature, each beside your own normal band. Wrist temperature is the change from the nights before. | Three readings from one night in the last week | How many are outside normal. It names no cause. |
| **Sleep need** | Your sleep target, or your usual over 42 days, and never under the [7 hours recommended for adults](https://aasm.org/seven-or-more-hours-of-sleep-per-night-a-health-necessity-for-adults/). One fifth of what the last 7 nights fell short is added, up to 9 hours in total. The one fifth is TFS's own choice. | Four of the last 7 nights | Hours for tonight, and the part that is catching up |
| **Personal records** | The heaviest set of your four most trained lifts. The fastest whole run from 5 km to a marathon, and the longest run. A run counts for a distance when it is that long or up to 5% longer. | One set with weight, or one run with distance | The record, its date and its workout |
| **Workout heart rate** | Zones from heart rate reserve. Max heart rate measured, or estimated as 211 minus 0.64 x age and marked estimated. Heart rate recovery at 60 and 120 seconds. | A heart rate stream | Time in each zone, recovery |
| **VO2 max** | Your device's latest VO2 max, placed on the [HUNT study's](https://doi.org/10.1371/journal.pone.0064319) curve for your age and sex. The percentile is worked out from the group's mean and spread, and stays from 5 to 95. | Birth year from 20 years of age, VO2 max. With no sex saved, both curves show. | "Above average", percentile, date and source |

Using recent training load as a fourth readiness input is planned for later.

## Forecasts

In the beta, the coach can propose a forecast range for any goal with `set_forecast`. Once you approve it, the dashboard shows the saved estimate. Until then it shows "No forecast yet".
