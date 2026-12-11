# Stage starts for the device window plans

Stage starts help the hard five-week plans at one free transfer and show no effect over
three weeks. With a complete start for every stage (arm B), the six hard five-week pairs at
FT1 took a median 0.57 to 0.65 of the persistent API without starts (B0), and B proved 5
of 6 within the 300-second cap against B0's 4. The verdict holds with and without flagged
probes. At FT0 over five weeks the lever also reads "helps" (0.34 to 0.78, 4 proofs against
3), but two pairs carry flagged probes and without them the verdict is "no effect shown",
so that group is not determined. Over three weeks every arm proved all twelve hard runs
and the ratios sit at 0.95 to 1.07: no effect shown. The instrument (B0 over A) is neutral
where it can be read; at FT0 over five weeks a censored pair leaves it unbounded, and B
over A gives the same verdicts as B over B0. No run gave a four-integer answer different
from its reference.

The reading ran in three sittings under its [declaration](device_window_start_prereg.md)
and its two amendments. In the first (8 December, from 09:36Z at d2c01dc69), machine load
from other work voided the cells of runs 42 to 44 and 45 to 47, and the operator stopped
the sitting at about 12:01Z on load alone. The second (from 13:57Z at de602fcbe) reported
runs 48 to 83; its next cell never started, because the owner's own use of the PC kept the
performance cores above 10 percent for the whole hour and the load rule stopped the
driver at 16:28Z. The third (10 December, 13:37Z to 14:16Z at d54345c79) ran runs 84 to
107 and the two owed repeats, with no void cell. All three sittings' browser worker files
match file for file.

## What was measured

A device window plan is four exact solves in turn: the primary (most points), then the
captain, starter and squad rank sums, each with the earlier optima fixed. Arm A is the
product's legacy one-shot `solve`; B0 runs the same LP text and options through HiGHS's
persistent Model API; B is B0 with a complete start for every stage (the hold plan for the
primary, the previous stage's proved solution for each tie-break). The population is the
GW12 replay of the published 674-player table with the five structural shapes of #1528 and
the safe pool reduction of #1529, at 0 and 1 free transfer over three and five weeks. The
hard cells are shapes 4 and 5 at seeds 0, 17 and 29; the controls are shapes 1 to 3 at seed
0. Runs went one at a time in Playwright's Chromium dedicated worker on the owner's PC,
pinned to logical processors 0, 2, 6 and 10, with a 300-second cap for the whole request.
These are desktop times; no phone time is claimed from them.

Per group, on six hard pairs, a pair's time ratio is an interval (a censored run bounds it
on one side). The lever helps when the median upper end is at most 0.80 and B proves no
fewer than B0, and hurts when the median lower end is at least 1.25 or B proves fewer. The
instrument is neutral when both medians lie within 0.90 and 1.10 and the proofs are equal;
otherwise the lever is also read as B over A.

## Verdicts

| Free transfers | Weeks | Proofs within 300 s, A / B0 / B | Starts, B over B0 | Instrument, B0 over A | B over A | Same without flagged probes |
| ---: | ---: | --- | --- | --- | --- | --- |
| 0 | 3 | 6 / 6 / 6 | 1.067 to 1.067, no effect shown | 1.015 to 1.015, neutral | 1.072 to 1.072, no effect shown | yes |
| 1 | 3 | 6 / 6 / 6 | 0.955 to 0.955, no effect shown | 0.986 to 0.986, neutral | 0.949 to 0.949, no effect shown | yes |
| 0 | 5 | 3 / 3 / 4 | 0.342 to 0.780, helps | 0.443 to unbounded, not neutral | 0.322 to 0.769, helps | no |
| 1 | 5 | 4 / 4 / 5 | 0.571 to 0.652, helps | 1.023 to 1.069, neutral | 0.584 to 0.670, helps | yes |

The ratio columns give the medians of the pairs' lower and upper ends.

## Where the time goes

| Free transfers | Weeks | Arm | Median total (s) | Primary | Captain | Starter | Squad |
| ---: | ---: | --- | ---: | --- | --- | --- | --- |
| 0 | 3 | A | 21.92 | 6 proved, 5.37 s | 6 proved, 6.41 s | 6 proved, 3.72 s | 6 proved, 5.56 s |
| 0 | 3 | B0 | 22.07 | 6 proved, 5.54 s | 6 proved, 6.45 s | 6 proved, 3.95 s | 6 proved, 5.77 s |
| 0 | 3 | B | 23.56 | 6 proved, 6.09 s | 6 proved, 4.06 s | 6 proved, 6.74 s | 6 proved, 5.79 s |
| 1 | 3 | A | 25.11 | 6 proved, 6.99 s | 6 proved, 6.38 s | 6 proved, 5.90 s | 6 proved, 6.28 s |
| 1 | 3 | B0 | 24.95 | 6 proved, 7.08 s | 6 proved, 6.39 s | 6 proved, 5.75 s | 6 proved, 6.23 s |
| 1 | 3 | B | 22.64 | 6 proved, 6.97 s | 6 proved, 4.09 s | 6 proved, 5.52 s | 6 proved, 5.88 s |
| 0 | 5 | A | 237.73 | 6 proved, 26.72 s | 6 proved, 30.31 s | 5 proved, 1 stopped, 64.00 s | 3 proved, 2 stopped, 38.81 s |
| 0 | 5 | B0 | 227.64 | 6 proved, 27.49 s | 6 proved, 30.98 s | 5 proved, 1 stopped, 57.47 s | 3 proved, 2 stopped, 30.62 s |
| 0 | 5 | B | 172.23 | 6 proved, 25.96 s | 6 proved, 20.30 s | 6 proved, 50.72 s | 4 proved, 2 stopped, 28.20 s |
| 1 | 5 | A | 215.32 | 6 proved, 22.62 s | 6 proved, 24.26 s | 5 proved, 1 stopped, 55.91 s | 4 proved, 1 stopped, 40.70 s |
| 1 | 5 | B0 | 220.41 | 6 proved, 23.04 s | 6 proved, 27.58 s | 5 proved, 1 stopped, 58.43 s | 4 proved, 1 stopped, 42.61 s |
| 1 | 5 | B | 124.67 | 6 proved, 29.04 s | 6 proved, 18.98 s | 6 proved, 47.93 s | 5 proved, 1 stopped, 23.34 s |

Starts leave the primary unchanged and shorten the tie-break stages, the captain stage
most. Every censored run stopped in the starter or squad stage after its primary was
proved. Even with starts, the hard five-week medians stay at 125 to 172 seconds on a
desktop core.

## Controls

All 36 control runs (shapes 1 to 3) completed in every arm. No control cell took B more
than 1.25 times A plus one second. Starts cut the slower controls the most: shape 3 over
three weeks from about 3 to about 1 second, shapes 2 and 3 over five weeks from about 9 to
11 seconds to about 3 to 4.

## Step 0

Step 0 ran untimed from 08:47Z at commit eef87e32e, before any timed run, in five Node
processes on the performance cores (the machine load rule came later that morning); its
times are not evidence for any verdict. The first launch with eight processes was ended
after three solver aborts; its log is kept with the others, and no reference of the second
launch aborted.

- References (arm A, seed 0, 900-second cap, all 60 cells of free transfers 0 to 5): 55
  proved all four stages. The five refusals are shape 4 over five weeks at free transfers
  0 to 4, stopped in the starter or squad stage.
- Uniqueness of the FT0 and FT1 references: 16 UNIQUE, 2 UNKNOWN at the 300-second cap.
- Instrument: on all 10 checked cells A's and B0's paths gave the same four integers and
  the same counters.
- Free transfers 2 to 5 share the FT1 answer: equal plans in 32 cells, equal four integers
  in 4 (shape 5 over five weeks), unknown in 4 (shape 4 over five weeks, no reference).
- The unchanged service planner gave the device's answer in 16 of 20 FT0 and FT1 cells. In
  2 (FT0 shape 5 over three and over five weeks) its tie-break did not complete; its
  primary equals the device's and the device's rank sums are no larger. In the other 2
  (shape 4 over five weeks at FT0 and FT1) the device had no answer within 900 seconds.

## Conduct

- Probe medians: 331.7 ms in the first sitting, 290.0 and 294.1 ms in the second and third.
  Runs 0, 15, 20, 26, 65, 66 and 103 have flagged probes; the flags decide only the FT0
  five-week group.
- 190 load checks, 150 of them waits. The longest is the hour that ended the second
  sitting.
- During the first sitting's early cells, light commands of this program ran unpinned
  (format, lint and type checks, git, log watchers); later untimed work ran on the
  efficiency cores. Their load is inside each run's recorded load figures, and the void
  rule judged every cell on those figures.
- Of the two hard five-week shape-4 cells that no reference proved, the complete timed runs
  agree with each other in one; the other has fewer than two complete runs.

## What follows

Starts are the lever for the five-week tie-break stages and do nothing for three weeks.
The budget-row reading ([record](device_budget_rows.md)) reads the other lever on real
members. Even with starts, hard five-week plans stay far above the 60-second phone line on
a desktop core. Nothing here changes `admission.ts`, the member page or a flag.
