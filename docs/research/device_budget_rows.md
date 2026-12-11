# Budget rows for the device window plans

The budget rows help the five-week plans and show no effect over three weeks. Over five
weeks, the 30 timed pairs with the rows (T) took a median 0.725 of the plain model's time
(A), and T proved all 30 runs within the 300-second cap against A's 28. Over three weeks
the median is 0.852, above the 0.80 line, with all 60 runs proved: no effect shown. Both
verdicts hold without flagged probes (no run was flagged), no run's answer differed from
its reference, and no cell was void.

The rows change no answer. At step 0, on all 20 cells, A and T proved all four stages
within 900 seconds, with the same four integers and the same plan in every cell. The plain
reference was unique in 19 cells; in the 20th (GW14 member 2 over five weeks) uniqueness
stayed unknown at the 300-second cap. The unchanged service planner gave the same answer in
16 cells; in the other 4 (all over five weeks) its tie-break did not complete, its primary
equals the device's and the device's rank sums are no larger than the service's feasible
ones.

As a projection with the 7 December phone profile's relation of phone to desktop worker
time (4.4 and 5.8), the T median of all 10 three-week cells would be within 60 seconds at
4.4 and 9 at 5.8; over five weeks, 2 at 4.4 and 1 at 5.8. This decides nothing.

## What was measured

The reading follows its [declaration](device_budget_rows_prereg.md) and its resume
amendment. The population is real: the first five ordinary-league members, in ascending
entry order, of the GW13 and GW14 decision captures, with their own squads, banks, free
transfers and sale prices, each over three and five weeks (20 cells). The same five
entries lead both captures. Their free transfers are 1, 2, 3 or 5; no member had none, so
the reading says nothing about free-transfer count 0. Arm A is the product's legacy
one-shot `solve` on the plain model; arm T is A on the model with the budget rows. Runs
went one at a time in Playwright's Chromium dedicated worker on the owner's PC, pinned to
logical processors 0, 2, 6 and 10, with a 300-second cap for the whole request, at seeds 0,
17 and 29: 120 runs. These are desktop times; no phone time is claimed from them.

Per window, on 30 pairs, a pair's time ratio is an interval (a censored run bounds it on
one side). The rows help when the median upper end is at most 0.80 and T proves no fewer
than A, and hurt when the median lower end is at least 1.25 or T proves fewer.

## Verdicts

| Weeks | Proofs within 300 s, A / T | Rows, T over A | Same without flagged probes | Cells with T median within the phone line |
| ---: | --- | --- | --- | --- |
| 3 | 30 / 30 | 0.852 to 0.852, no effect shown | yes | 4.4x: 10, 5.8x: 9 |
| 5 | 28 / 30 | 0.725 to 0.725, helps | yes | 4.4x: 2, 5.8x: 1 |

The ratio column gives the medians of the pairs' lower and upper ends.

## Where the time goes

| Weeks | Arm | Median total (s) | Primary | Captain | Starter | Squad |
| ---: | --- | ---: | --- | --- | --- | --- |
| 3 | A | 6.65 | 30 proved, 1.25 s | 30 proved, 0.85 s | 30 proved, 1.28 s | 30 proved, 0.98 s |
| 3 | T | 3.81 | 30 proved, 0.50 s | 30 proved, 0.92 s | 30 proved, 1.01 s | 30 proved, 0.92 s |
| 5 | A | 27.50 | 30 proved, 5.63 s | 30 proved, 3.59 s | 29 proved, 1 stopped, 9.62 s | 28 proved, 1 stopped, 6.87 s |
| 5 | T | 20.49 | 30 proved, 4.47 s | 30 proved, 4.84 s | 30 proved, 6.56 s | 30 proved, 6.55 s |

| Cell | A totals, seeds 0 / 17 / 29 (s) | T totals (s) | A median | T median |
| --- | --- | --- | ---: | ---: |
| gw13-member1-w3 | 8.9 / 7.9 / 6.8 | 7.5 / 7.4 / 5.9 | 7.88 | 7.37 |
| gw13-member2-w3 | 11.6 / 14.2 / 13.8 | 6.9 / 8.7 / 9.5 | 13.84 | 8.69 |
| gw13-member3-w3 | 1.5 / 1.8 / 1.8 | 2.5 / 2.5 / 2.4 | 1.81 | 2.47 |
| gw13-member4-w3 | 12.2 / 11.3 / 8.0 | 3.1 / 3.0 / 2.8 | 11.29 | 3.03 |
| gw13-member5-w3 | 6.5 / 5.8 / 4.7 | 7.0 / 7.2 / 6.8 | 5.83 | 6.98 |
| gw14-member1-w3 | 2.9 / 2.2 / 2.2 | 1.6 / 1.4 / 1.7 | 2.24 | 1.62 |
| gw14-member2-w3 | 14.8 / 12.8 / 13.5 | 10.5 / 9.5 / 11.8 | 13.54 | 10.46 |
| gw14-member3-w3 | 1.0 / 1.0 / 0.9 | 1.4 / 1.4 / 1.5 | 1.02 | 1.45 |
| gw14-member4-w3 | 17.6 / 16.4 / 18.2 | 7.3 / 5.2 / 4.5 | 17.61 | 5.24 |
| gw14-member5-w3 | 1.3 / 1.5 / 1.6 | 1.9 / 1.7 / 1.8 | 1.49 | 1.79 |
| gw13-member1-w5 | 34.5 / 24.5 / 53.1 | 23.7 / 22.9 / 23.8 | 34.50 | 23.65 |
| gw13-member2-w5 | 146.8 / 187.7 / 96.4 | 38.3 / 32.8 / 69.2 | 146.80 | 38.25 |
| gw13-member3-w5 | 10.0 / 8.4 / 9.8 | 9.6 / 9.0 / 10.6 | 9.83 | 9.64 |
| gw13-member4-w5 | 67.0 / 62.4 / 80.1 | 29.5 / 30.7 / 31.6 | 66.97 | 30.72 |
| gw13-member5-w5 | 14.9 / 16.3 / 15.3 | 16.3 / 16.6 / 16.9 | 15.28 | 16.59 |
| gw14-member1-w5 | 25.9 / 18.6 / 29.1 | 12.4 / 13.6 / 14.9 | 25.87 | 13.62 |
| gw14-member2-w5 | 291.3 / &gt;300 / &gt;300 | 79.2 / 79.1 / 77.4 | &gt;300 | 79.14 |
| gw14-member3-w5 | 13.4 / 13.0 / 12.2 | 13.3 / 17.3 / 14.4 | 12.97 | 14.40 |
| gw14-member4-w5 | 71.4 / 83.8 / 72.0 | 57.8 / 53.1 / 64.1 | 72.00 | 57.79 |
| gw14-member5-w5 | 19.9 / 22.4 / 18.6 | 17.8 / 15.9 / 18.0 | 19.87 | 17.84 |

The rows cut the primary stage most over three weeks and remove both stopped runs over
five weeks. The rows cut the time by half or more where the plain model is slowest: GW13
members 2 and 4 and GW14 member 2 over five weeks, GW13 member 4 and GW14 member 4 over
three weeks. On the fastest cells they add up to about a second and a half.

## Step 0

Step 0 ran untimed from about 10:18Z on 8 December at commit 380a96444, in Node and in the
service planner's processes on the efficiency cores while the stage-start reading's timed
cells used the performance cores. Its times are process times under shared load and are
not evidence for the verdict.

| Cell | Plain A (s) | Rows T (s) | Same four tiers | Same plan | Unique | Service |
| --- | ---: | ---: | --- | --- | --- | --- |
| gw13-member1-w3 | 19.52 | 15.74 | yes | yes | UNIQUE | equal |
| gw13-member1-w5 | 105.08 | 53.76 | yes | yes | UNIQUE | equal |
| gw13-member2-w3 | 25.38 | 16.71 | yes | yes | UNIQUE | equal |
| gw13-member2-w5 | 370.16 | 95.04 | yes | yes | UNIQUE | equal primary, ranks no larger |
| gw13-member3-w3 | 3.53 | 5.89 | yes | yes | UNIQUE | equal |
| gw13-member3-w5 | 28.03 | 23.91 | yes | yes | UNIQUE | equal |
| gw13-member4-w3 | 28.10 | 7.28 | yes | yes | UNIQUE | equal |
| gw13-member4-w5 | 185.61 | 66.80 | yes | yes | UNIQUE | equal |
| gw13-member5-w3 | 14.72 | 15.99 | yes | yes | UNIQUE | equal |
| gw13-member5-w5 | 36.41 | 36.95 | yes | yes | UNIQUE | equal |
| gw14-member1-w3 | 6.73 | 4.03 | yes | yes | UNIQUE | equal |
| gw14-member1-w5 | 60.62 | 31.24 | yes | yes | UNIQUE | equal |
| gw14-member2-w3 | 29.98 | 22.89 | yes | yes | UNIQUE | equal |
| gw14-member2-w5 | 684.02 | 181.21 | yes | yes | UNKNOWN | equal primary, ranks no larger |
| gw14-member3-w3 | 2.56 | 3.49 | yes | yes | UNIQUE | equal |
| gw14-member3-w5 | 32.34 | 30.78 | yes | yes | UNIQUE | equal primary, ranks no larger |
| gw14-member4-w3 | 37.83 | 16.25 | yes | yes | UNIQUE | equal |
| gw14-member4-w5 | 171.29 | 132.64 | yes | yes | UNIQUE | equal primary, ranks no larger |
| gw14-member5-w3 | 3.10 | 4.69 | yes | yes | UNIQUE | equal |
| gw14-member5-w5 | 44.59 | 43.96 | yes | yes | UNIQUE | equal |

## Conduct

- Two sittings. The first ran on 10 December from 14:16Z at 185a4f723 and reported runs 0
  to 115. It ended from outside while the cell of runs 116 and 117 was waiting for quiet,
  before that cell started, so the stop saw no outcome. The second ran on 11 December from
  15:34Z to 15:36Z at 616b6b834, after the resume amendment, and ran the last two cells
  (runs 116 to 119).
- No void cell. 141 load checks, 80 of them waits; the longest wait is the 32 checks of
  the cell that was waiting when the first sitting ended.
- Probe medians: 289.8 ms in the first sitting and 290.6 ms in the second. No run was
  flagged.
- The worker was built from the step 0 sources, and both sittings' browser worker files
  match file for file.

## What follows

The rows help over five weeks, so the program plan may wire them into the member page's
horizon request, only with a new admission reading on the worker profile and the owner's
yes; the rows change no answer, so the service needs no change. The stage-start reading
([record](device_window_start.md)) found that starts help the hard five-week plans at one
free transfer, so a combined reading with the rows may follow under its own declaration.
Over five weeks the slow cells stay slow with the rows (GW14 member 2 at about 79
seconds, member 4 at about 58), which points at the later weeks' cash. Nothing here
changes `admission.ts`, the member page or a flag.
