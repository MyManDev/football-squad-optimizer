# Three-week device plans with the budget rows on the 4-times worker profile

The reading passes: both free-transfer classes pass, each with 45 of 45 runs. On a worker
whose data-free kernel runs about 4 times slower than at the full rate, every plain
three-week plan of the 15 members proved all four stages, gave its reference answer and
finished with both timers under 60 seconds.

The pass has little room at one squad. The slowest run (member 4 at its own free
transfers, seed 17) took 58.95 seconds, 1.05 seconds under the line; the next slowest took
46.50. At seed 0 the slowest run took 37.9 seconds. The product's requests set no seed, and
the solver's default is 0.

This is the desktop half of the evidence. No phone was timed, and the squads are one
league's in one week. Nothing is admitted by it: `admission.ts`, `PUBLISH_DEVICE_HORIZON`,
the member page and the service stay as they are.

## What was measured

The reading follows its [declaration](device_window_admission_w3_prereg.md), which was
pushed before any run. The population is the GW15 decision capture of 2026-27 and all 15
members of the ordinary league, each at its own free transfers (the FT1 to FT5 class) and
at none (FT0): 30 cells, each at seeds 0, 17 and 29, 90 runs. The one arm is the product's
legacy one-shot solve per stage on the model with the budget rows
([record](device_budget_rows.md)). Runs went one at a time in Playwright's Chromium
dedicated worker on the owner's PC, pinned to logical processors 0, 2, 6 and 10, under a
CPU cap calibrated on the kernel. Each scored request is its worker's first solve. A run
passes when its four stages are optimal, its answer equals its cell's reference, and both
the page timer and the outer timer are under 60 seconds.

## Verdicts

| Class | Runs | Passes | Recorded failures | Repeated | Verdict |
| --- | ---: | ---: | ---: | ---: | --- |
| FT0 | 45 | 45 | 0 | 1 | pass |
| FT1 to FT5 | 45 | 45 | 0 | 0 | pass |

| Class | Page timer, median / largest (s) | Outer timer, median / largest (s) | Both under 30 s | Both under 60 s |
| --- | --- | --- | ---: | ---: |
| FT0 | 10.8 / 41.6 | 11.9 / 42.3 | 41 of 45 | 45 of 45 |
| FT1 to FT5 | 20.7 / 58.2 | 21.0 / 59.0 | 38 of 45 | 45 of 45 |

With 15 squads in a class and none failing, a pass bounds the share of squads like these
that would fail at about 18 percent (one-sided 95 percent, treating the squads as
independent draws), which is wide.

## Where the time goes

Outer timer of the attempt that settled each run, in seconds:

| Member | FT0, seeds 0 / 17 / 29 | Own free transfers, seeds 0 / 17 / 29 | FT0 largest | Own largest |
| ---: | --- | --- | ---: | ---: |
| 1 | 7.5 / 6.7 / 7.2 | 11.7 / 8.7 / 8.1 | 7.5 | 11.7 |
| 2 | 7.5 / 6.8 / 6.9 | 24.8 / 21.2 / 22.4 | 7.5 | 24.8 |
| 3 | 23.1 / 23.0 / 21.8 | 17.6 / 21.6 / 22.9 | 23.1 | 22.9 |
| 4 | 37.8 / 37.1 / 42.3 | 35.3 / 59.0 / 40.9 | 42.3 | 59.0 |
| 5 | 5.4 / 5.6 / 5.5 | 23.8 / 22.9 / 21.0 | 5.6 | 23.8 |
| 6 | 10.5 / 10.1 / 10.9 | 12.1 / 15.8 / 13.5 | 10.9 | 15.8 |
| 7 | 17.2 / 18.7 / 14.3 | 15.9 / 20.9 / 16.4 | 18.7 | 20.9 |
| 8 | 15.4 / 21.1 / 25.9 | 27.6 / 22.1 / 24.8 | 25.9 | 27.6 |
| 9 | 18.5 / 24.3 / 15.7 | 17.6 / 26.0 / 19.6 | 24.3 | 26.0 |
| 10 | 10.5 / 13.4 / 10.5 | 11.7 / 9.8 / 11.5 | 13.4 | 11.7 |
| 11 | 24.1 / 24.1 / 32.4 | 23.9 / 31.7 / 25.7 | 32.4 | 31.7 |
| 12 | 11.4 / 11.9 / 11.6 | 37.9 / 45.4 / 46.5 | 11.9 | 46.5 |
| 13 | 14.0 / 13.4 / 14.6 | 19.4 / 22.8 / 29.4 | 14.6 | 29.4 |
| 14 | 6.8 / 9.8 / 8.0 | 12.1 / 12.5 / 11.6 | 9.8 | 12.5 |
| 15 | 9.3 / 9.2 / 8.9 | 13.3 / 15.2 / 16.4 | 9.3 | 16.4 |

Stage times over each class's 45 settled runs, median and largest in seconds:

| Class | Primary | Captain | Starter | Squad |
| --- | --- | --- | --- | --- |
| FT0 | 1.8 / 10.2 | 2.5 / 20.2 | 3.6 / 11.2 | 2.4 / 12.4 |
| FT1 to FT5 | 3.0 / 13.1 | 3.6 / 39.1 | 5.9 / 13.1 | 4.2 / 18.9 |

The captain stage sets member 4's times. It took 39.1 of the slowest run's 58.2 seconds in
the worker, and 17.8 and 21.3 seconds in the same cell at seeds 0 and 29. Member 12's slow
runs spread over the starter and squad stages instead.

The largest outer timer at each free-transfer count the members hold is 27.6 seconds at 1,
26.0 at 2, 29.4 at 3, 20.9 at 4 and 59.0 at 5.

## The worker profile

| Pair | Rate | Kernel slowdown |
| --- | ---: | ---: |
| Opening | 63 | 4.871 |
| Opening | 77 | 3.922 |
| Opening | 75 | 4.013 |
| Opening, confirming | 75 | 3.995 |
| Closing | 75 | 4.025 |
| Closing, confirming | 75 | 3.964 |

The search accepted rate 75 (both pairs within 3.95 to 4.05), and the closing check held
(both within 3.90 to 4.10). The full-rate kernel time is 1193.75 ms.

The probe after each of the 91 attempts read a median slowdown of 3.997. Of these, 76 lie
within 3.90 to 4.10, 13 above it (4.35 to 6.48) and two below it: one at 3.803, whose
timers were scaled up as declared and still pass, and one at 3.480, which made its attempt
light. A probe above the band changes nothing for a pass: the run held the line on a
profile at least as heavy as the band asks for.

Two assumptions behind the declaration's chance of ending without a pass did not hold. The
probes' relative standard deviation was 11.7 percent over all attempts, against the 1 to 2
percent assumed; the 76 inside the band spread by 0.4 percent, so the width comes from 15
attempts. The slowdown at rate 63 was 4.871, against the 3.946 assumed. Neither enters a
verdict.

## Step 0

Step 0 ran untimed on 15 December from 06:23:53Z to 06:36:55Z at commit 6cf9ccbd0. All 60
device references are optimal. The rows and the plain model gave the same four integers and
the same plan in all 30 cells, every plan is unique, every member's answer is the same at
free-transfer counts 1 to 5, and the unchanged service planner gave the same answer in all
30 cells. Both classes were determined.

## Conduct

- One sitting, on 16 December from 00:00:17Z to 02:29:54Z, at the commit of step 0. It
  ended by its own rules with nothing owed, and the browser served step 0's worker files.
- No stop, no void attempt, no attempt at 60 seconds, and no sleep or resume event.
- One repeat: run 58 (member 15 at FT0, seed 17) was light, with a probe slowdown of 3.480.
  Both its attempts were under 10 seconds, and the repeat passed.
- While the attempts ran, the performance-core processors outside the timed set were at
  most 4.9 percent busy (median 1.9). The checks before each start were noisier: 86 of 183
  read above 10 percent, so 48 of the 97 starts waited, up to 5.7 minutes each and about 97
  minutes in total.
- SHA-256 of the logs: step 0
  `1d9fd4d4fa031333a5b673a872bef19440864eda018ff0d4e09815ed5734c47b`, timing
  `b1c2f975fca9e0a5b643f1ec09862c4f4560fee64ba898051dde677cf300550f`.
- The [record](device_window_admission_w3.json) is the record builder's output with one
  field added afterwards: `repository_commit`, the commit of step 0, of the sitting and of
  the builder, under the name the repository's record check reads.

## What follows

The declaration asks for four steps before any visitor's three-week plan is solved on the
device, in this order: a report-only run on at least one real phone, a further reading on
other squads (which the phone's declaration may include), the rows wired into the member
page's horizon request, and then `admission.ts` and `PUBLISH_DEVICE_HORIZON` in separate
one-line pull requests. The last two need the owner's yes. The captain stage of member 4
is the place to look if the phone run needs more room. Five-week plans were not read here
and stay on the service.
