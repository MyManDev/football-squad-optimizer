# Three-week device plans with the budget rows on the phone profile: declaration

This declaration fixes an admission reading for the plain three-week device plan (most
points, no chip, at most one transfer a week) solved with the budget rows. It precedes
every run it scores. It admits nothing by itself: `admission.ts`, `PUBLISH_DEVICE_HORIZON`,
the member page and the service stay as they are. A pass is the first of the program's
conditions for moving three-week plans to the device; the others are listed under
[What a pass allows](#what-a-pass-allows).

## Why this reading

The budget-row reading ([record](device_budget_rows.md)) found that the rows change no
answer and show no effect on three-week times on a desktop core (median 0.852 of the
plain model's time, all 60 runs proved), and it projected, with the 7 December phone
profile's relation of 4.4 to 5.8 times, that every three-week cell's median would sit
within 60 seconds at 4.4 and nine of ten at 5.8. That projection decides nothing. This
reading measures the same configuration on the calibrated phone profile itself, on
squads no earlier reading used, against the 60-second line.

The program's plan called this the reading "on CDP4"; it runs on the calibrated Job
Object profile, the instrument the 7 December reading established after Chrome's 4x
throttling (CDP4) was measured at 0.997 to 0.998 times on a dedicated worker
(`benchmark/evidence/pool-reduction-20261128.json`). That profile is a Windows Job Object
CPU cap on the worker, accepted on 7 December at rate 63 with a kernel slowdown of 3.946
times: the worker profile calibrated to 3.90 to 4.10 times that the program's done
definition names.

Stage starts are not part of this configuration: the stage-start reading
([record](device_window_start.md)) showed no effect over three weeks.

## Population

The GW15 decision capture of 2026-27, `fpl-live-20261207T091556Z-3878282eeb4f`, with its
projection handoff (`data/handoffs/2026-27-gw15.json`, fingerprint
`bc0b9ee32a7e283e1d276b880528f183093d4943254ed67320fdfea25846bc3c`), read through
`tests/unit/device_horizon_captured.py` exactly as the budget-row reading read GW13 and
GW14: the document the weekly publication builds with the device horizon on (679
players, document SHA-256 prefix `85e6725133622d42`), reduced in the worker by #1529's
proven pool reduction, and every member of the ordinary league (15 in ascending entry
order, named by ordinal; entry ids stay in the process) with their own held squads, banks
and sale prices. No earlier reading used a GW15 squad. Members 1 to 5 are the managers
whose GW13 and GW14 squads the budget-row reading used; members 6 to 15 enter a reading
for the first time.

Each member gives two cells over three weeks:

- **Own**: the member's own free transfers.
- **FT0**: the same squad, bank and sale prices with free transfers set to 0.

Two free-transfer classes are read. FT0 is its own class. FT1 to FT5 form one class:
with at most one transfer a week and at least one free transfer in the first week, every
week of a three-week plan has a free transfer, so no hit is possible and the feasible
plans, the objective and the rank sums are the same for every count from 1 to 5 (the
free-transfer rows of `lp/horizon.ts`; on its GW12 shapes the stage-start reading's
step 0 found the same plan in 32 of 40 cells, the same four integers in 4 more and no
reference in the other 4). Step 0 checks the class on
this population (item 3 below). The members' own counts are 1 (three members), 2 (two),
3 (three), 4 (one) and 5 (six); no member has none, so every FT0 cell is constructed and
every Own cell belongs to the FT1 to FT5 class. Their squads carry 0 to 12 players sold
below the buy price.

That is 30 cells. A cell is one run at each of the seeds 0, 17 and 29: 90 timed runs.

## Configuration under test

One arm: the product's legacy one-shot solve per stage on the model with the budget rows
(`budget: "transport"`), with the same LP text, the same exact options and the same four
stages (primary, then the captain, starter and squad rank sums with the earlier optima
fixed). This is arm T of the budget-row reading, built from the sources of the commit that
runs step 0; no model, option or solver change follows. The rows are answer-neutral by
proof and by the earlier reading.

## Step 0, untimed

Before any timed run, on the efficiency cores, at one commit recorded in the log:

1. **Device references.** Every cell in Node with the rows and the plain model, a
   900-second cap per request: status of each stage, the four integers and the plan.
   The two must agree; a difference is a defect of the rows, is reported in full and
   stops the reading.
2. **Uniqueness.** For each referenced cell, a no-good cut on the plan's squad, starter,
   captain, buy and sell columns with the four integers fixed, at a 300-second cap:
   UNIQUE, NOT_UNIQUE or UNKNOWN.
3. **Free-transfer class.** For every member, the Own cell's squad at free transfers 1 to
   5 in Node: the four integers must be the same for every count, and where item 2
   found UNIQUE so must the plan, apart from the free-transfer fields. A difference splits the class, which then cannot pass
   as one, and is reported.
4. **Service references.** The unchanged service planner
   (`tests/unit/device_horizon_reference.py::solve_reference`) for every cell with the
   capture's 2026-27 rules: primary status, whether the tie-break completed, the rank
   sums and move uniqueness.

Step 0 times are process times under shared load and are not evidence.

## Profile and calibration

The owner's PC, one run at a time, Playwright's Chromium dedicated worker pinned to
logical processors 0, 2, 6 and 10 (one thread on each of four performance cores), inside
the driver's own Windows Job Object with a hard CPU cap.

- **Calibration** in the reading's own stage worker, by the driver: the data-free kernel
  of `benchmark/kernel.ts` (1,200,000,000 iterations after a 50,000,000 warm-up, the
  median of 5 repeats), first at the full rate and then under the cap. The first rate
  tried is 63, the rate the 7 December profile accepted; a rate outside the band is
  scaled by the measured slowdown over 4 and tried again, six rates at most. A rate is
  accepted only when the slowdown lies within 3.90 to 4.10 times and a second pair of
  measurements confirms it. The accepted rate is frozen for the sitting; if no rate is
  accepted, the sitting ends before its first run.
- The calibration runs once before the first timed run and once after the last. If the
  closing calibration of the frozen rate falls outside 3.90 to 4.10 times, the sitting's
  runs are void and no class can pass on them.
- Each run records the kernel probe in its fresh worker, under the cap. A run whose probe
  is more than 15 percent faster than its sitting's median probe ran on a lighter profile:
  it cannot count towards a pass, and its cell is run once more after the last cell and
  the owed load repeats, before the closing calibration.

## Timed runs

Per run: a new worker, the unscored parity-24 warm-up, the kernel probe, then the scored
request with a cap of 120 seconds for the whole request (the device's production ceiling;
page stop at 135, outer watchdog at 150). Both timers are recorded, and both exclude page
open and wasm load:

- the **page timer**: the browser's wait from posting the request to the worker's reply;
- the **outer timer**: the controller's clock around the page call.

The order is fixed and printed by `--plan order` of the reading's driver,
`tests/unit/device_horizon_admission.py`, committed in this pull request before step 0: three blocks,
one per seed (0, 17, 29); in each block members 1 to 15, each member's two cells in a
row, FT0 first where the member's ordinal plus the block's number is even and Own first
where it is odd. No run is repeated or dropped except under the load and probe rules; a
run that does not report is a recorded failure.

**Machine load rule**, as in the budget-row declaration with a cell of one run: before
each run the coordinator's `pcore-load.ps1` line is stored and the run starts only when
`pcore_busy_pct` is at most 10 (a minute between checks, an hour at most; after an hour
the driver stops cleanly). The mean busy percent of the performance-core processors
outside the timed set, of the timed set and of the efficiency cores is recorded per run.
A run that saw more than 10 percent outside the timed set is void, kept, marked and run
once more after the last cell; if the repeat is void too, the cell leaves the reading and
its class cannot pass.

**Stops.** An operator stop, the load rule's hour limit or an outside end of the process
ends the sitting between runs; the run in progress, if any, is void. A later sitting
resumes with `--resume-from`, runs the cells left in the declared order and then the owed
repeats, with the frozen rate recalibrated within the band before its first run, and the
record joins the sittings. Each sitting hashes its worker files; a mismatch voids the
later sitting. A stop is recorded with its time and cause.

## Identity

A run is complete when all four stages prove optimal within the cap. A complete run's
four integers must equal its cell's step 0 device reference, and its plan must equal the
reference plan where step 0 found UNIQUE. Where the service completed its tie-break, its
four integers must equal the device reference; where it did not, the device's primary
must equal the service's and its rank sums must be no larger. Any identity failure stops
the reading's pass for that class and is reported in full.

## Decision rule

Per class (FT0: 15 cells, 45 runs; FT1 to FT5: 15 cells, 45 runs):

- **Pass**: every run is complete, holds identity, has both timers strictly below 60
  seconds, and counts (not void, not probe-flagged, or replaced by a counting repeat);
  step 0 found the class whole; both calibrations accepted the frozen rate.
- **Fail**: any counting run is incomplete within the cap, fails identity, or has either
  timer at or above 60 seconds.
- **Not determined**: anything else (a cell left the reading, a calibration failed, the
  class split at step 0).

There is no margin and no interval: one counting run at or above 60 seconds fails the
class. Three-week plans can move to the device only if both classes pass, because
`admission.ts` admits whole windows.

Reported beside the verdicts, deciding nothing: per class and cell, the median and the
largest of each timer; the stage split per run; the number of runs within 30, 41.4 (see
[What a pass does not decide](#what-a-pass-does-not-decide)), 60 and 120 seconds; each
run's probe and load figures; and the ratio of each cell's profile median to its step 0
desktop time.

## What a pass does not decide

The calibration fixes the kernel's slowdown at about 4 times. On 7 December, solves on
this profile took 4.4 to 5.8 times their unthrottled desktop worker time (the same reduced
models, against #1529's desktop runs), and no real phone has yet been measured on the
worker. A 4-times profile therefore sits below the 4.4 and 5.8 relation, and a pass admits
nothing by itself: three-week plans move to the device only after the real-phone check
and the owner's yes (below).

Reported as a description and not as a gate: per class, the number of counting runs whose
two timers are both under 41.4 seconds, that is 60 x 4 / 5.8, the line a run on a 4-times
profile would have to clear to stay under 60 seconds at the relation of 5.8 times. The
number is fixed here, before any run.

## What a pass allows

A pass meets the first half of the program's first admission condition for three-week
plans on this population. Before any visitor's three-week plan is solved on the device:

1. A report-only run on at least one real phone agrees (a later declaration).
2. The rows are wired into the member page's horizon request, with the owner's yes.
3. `admission.ts` and `PUBLISH_DEVICE_HORIZON` change in separate one-line pull requests,
   each with the owner's yes.

A fail keeps three-week plans on the service. Five-week plans are not read here and stay
on the service.

## Expected length

Step 0 on the efficiency cores: about 35 minutes. The timed sitting: two calibrations of
about 5 minutes each and 90 runs. From the budget-row times at 4.4 to 5.8 times, a run
with its warm-up and probe takes about 25 to 50 seconds, so the sitting takes about 1 to
1.5 hours on a quiet machine. If many FT0 runs reach the 120-second cap it can take about
3 hours; machine load adds its waits.
