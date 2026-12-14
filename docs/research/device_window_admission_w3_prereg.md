# Three-week device plans with the budget rows on the 4-times worker profile: declaration

This declaration fixes an admission reading for the plain three-week device plan (most
points, no chip, at most one transfer a week) solved with the budget rows. It precedes
every run it scores. It admits nothing by itself: `admission.ts`, `PUBLISH_DEVICE_HORIZON`,
the member page and the service stay as they are. The reading passes when both
free-transfer classes pass; that meets the first half of the program's first admission
condition for three-week plans on this population, and the rest is listed under
[What a pass allows](#what-a-pass-allows).

The rules below are implemented, before any run, by the reading's driver
(`tests/unit/device_horizon_admission.py`) and its record builder
(`tests/unit/device_horizon_admission_record.py`), with unit tests on synthetic logs. The
driver chooses each sitting's work with the record builder's rules, so no rule is applied
in one form while the runs are made and in another when they are scored.

## Why this reading

The budget-row reading ([record](device_budget_rows.md)) found that the rows change no
answer and show no effect on three-week times on a desktop core: the median of the rows'
time over the plain model's time was 0.852, with all 60 three-week runs proved. This
reading times the same configuration on the 4-times worker profile against the 60-second
line, on squads no earlier reading used.

Stage starts are not part of this configuration: the stage-start reading
([record](device_window_start.md)) showed no effect over three weeks.

## The 4-times worker profile

The program's plan called this the reading "on CDP4". Chrome's 4x CPU throttling slows a
dedicated worker by only 0.997 to 0.998 times
(`web/src/features/league/device/benchmark/evidence/pool-reduction-20261128.json`, line
103, `observed_worker_factors`), so the reading runs instead on a Windows Job Object CPU
cap on the driver's own browser processes, calibrated so that the data-free kernel runs
3.90 to 4.10 times slower than at the full rate. The band is the kernel's slowdown, not
the solves': how much a solve slows under the same cap is not measured here.

## Population

The GW15 decision capture of 2026-27, `fpl-live-20261207T091556Z-3878282eeb4f`, with its
projection handoff (`data/handoffs/2026-27-gw15.json`, fingerprint
`bc0b9ee32a7e283e1d276b880528f183093d4943254ed67320fdfea25846bc3c`), read through
`tests/unit/device_horizon_captured.py` as the budget-row reading read GW13 and GW14: the
document the weekly publication builds with the device horizon on (679 players, document
SHA-256 `85e6725133622d42e4f69e48bbf4709d2a97a8614ed7e23f479aaa542cd18104`), reduced in
the worker by #1529's proven pool reduction, and every member of the ordinary league, 15
in ascending entry order, named by ordinal (entry ids stay in the process), with their
own held squads, banks and sale prices. The SHA-256 of the 15 members' entry digests
joined in order is `0178c3cd17cae9cbf016b129e6b5595c964e02b6e490dbfd054295b17e02cfda`.

No earlier reading used a GW15 squad. Members 1 to 5 are the managers whose GW13 and
GW14 squads the budget-row reading used; members 6 to 15 enter a reading for the first
time. Their squads carry 0 to 12 players sold below the buy price.

Before any work, step 0 and every sitting check the league's size (15), the handoff
fingerprint, the document SHA-256, the 679 players, the members' free-transfer counts
and the members' digest above, and refuse to start on any difference. Each log records
them.

Each member gives two cells over three weeks:

- **Own**: the member's own free transfers.
- **FT0**: the same squad, bank and sale prices with free transfers set to 0.

Two free-transfer classes are read. FT0 is its own class. FT1 to FT5 form one class for
answers: with at most one transfer a week and at least one free transfer in the first
week, every week of a three-week plan has a free transfer, so no hit is possible, and the
feasible plans, the objective and the rank sums are the same for every count from 1 to 5
(the free-transfer rows of `lp/horizon.ts`). Step 0 checks this on the population (item 3
below). The class is timed only at the members' own counts: 1 (three members), 2 (two),
3 (three), 4 (one) and 5 (six). The model's text differs by count (the first week's
free-transfer row has the count on its right side), so timing at the counts the members
do not hold is assumed, not measured, and the count 4 rests on one squad. No member has
none, so every FT0 cell is constructed and every Own cell belongs to the FT1 to FT5
class: 15 cells in each class.

## Definitions

- A **cell** is one member's squad at one free-transfer count over three weeks: 30 cells.
- A **run** is one cell at one seed: 90 runs, numbered 0 to 89 in the declared order.
- An **attempt** is one scored request for a run. A run has a first attempt and at most
  one repeat, not counting attempts set aside with a void sitting (see
  [Decision rule](#decision-rule)).
- A **sitting** is one `--plan timing` invocation of the driver. Sittings are numbered
  from 0.
- The **blocks** 0, 1 and 2 are seeds 0, 17 and 29.
- The **four integers** are the scaled primary objective and the captain, starter and
  squad rank sums.
- A run is **complete** when its reply is an answer and its four stage records (primary,
  captain, starter, squad) are all `Optimal`.
- The **page timer** is the sample's `elapsed_seconds`: the page's clock from posting the
  request to the worker's reply. The **outer timer** is `outer_elapsed_seconds`: the
  controller's clock around the page call, read before any context restart. A missing
  timer counts as at or above 60 seconds. The worker's own `worker_seconds` is
  descriptive only.
- The **kernel** is the data-free loop of `benchmark/kernel.ts`: 1,200,000,000
  iterations timed after 50,000,000 untimed ones.
- A **calibration pair** is the kernel's median of five repeats at the full rate (10000),
  then its median of five repeats under the cap at the rate being tried, in a new stage
  worker; its slowdown is the second median over the first. The kernel's checksum must be
  the same in every repeat of a pair, or the sitting ends.
- A sitting's **full-rate kernel time** is the median of the full-rate repeats of the two
  pairs that accepted its opening calibration.
- A run's **probe slowdown** is its kernel time, measured once under the cap right after
  the scored request in the same worker (in a new one if the request was stopped), over
  its sitting's full-rate kernel time. An attempt is **light** when its probe slowdown is
  below 3.90 or missing.
- The machine is **quiet** when the coordinator's `pcore-load.ps1` line shows
  `pcore_busy_pct` at most 10. An attempt or a calibration pair is **load-void** when the
  mean busy percent of the performance-core processors outside the timed set was above 10
  while it ran.

## Configuration under test

One arm: the product's legacy one-shot solve per stage on the model with the budget rows
(`budget: "transport"`), with the same LP text, the same exact options and the same four
stages (primary, then the captain, starter and squad rank sums with the earlier optima
fixed). This is arm T of the budget-row reading, built from the sources of the commit that
runs each sitting; no model, option or solver change follows. The rows are answer-neutral
by proof and by the earlier reading.

## Step 0, untimed

Before any timed run, on the efficiency cores (the driver and its Node and service
processes run there; the log records the driver's processor affinity), at one commit
recorded in the log:

1. **Device references.** Every cell in Node with the rows and with the plain model, seed
   0, a 900-second cap per request: the status of each stage, the four integers and the
   plan.
2. **Uniqueness.** For each plain reference that is complete, a no-good cut on the plan's
   squad, starter, captain, buy and sell columns with the four integers fixed, at a
   300-second cap. The verdict is UNIQUE (no second plan), NOT_UNIQUE (a second plan that
   holds every row), UNKNOWN (not settled within the cap) or INVALID_WITNESS (the solver
   returned a plan that does not differ or does not hold the rows).
3. **Free-transfer class.** For every member, the Own cell's squad at free transfers 1 to
   5 in Node with the rows, seed 0, a 900-second cap and the solver's log on: the four
   integers must be the same for every count, and where item 2 found the Own cell UNIQUE,
   so must the plan.
4. **Service references.** The unchanged service planner
   (`tests/unit/device_horizon_reference.py::solve_reference`) for every cell with the
   capture's 2026-27 rules: primary status, whether the tie-break completed, the rank
   sums and move uniqueness.

A Node solve that aborts leaves its solver instance unusable, so the process is replaced
and the task is tried once more; every attempt is logged and the last one is used.

A cell has a **device reference** when both of its references are complete within 900
seconds and agree: the same four integers, and the same plan where item 2 found UNIQUE.

Step 0 **stops the reading**, reported in full, on any of these: a cell whose two
references are complete and differ (a defect of the rows); an INVALID_WITNESS; a device
reference that the service contradicts under the rule in [Identity](#identity).

Step 0 **leaves a class not determined** when a cell of the class has no device
reference, or, for FT1 to FT5 only, when a member's count from item 3 is not complete
within 900 seconds or the counts differ; no part of a class is then read on its own. FT0
has no class-check condition.

If step 0 stops the reading or leaves either class not determined, no timed sitting
runs: no timed result could make the reading pass, and it ends not determined. The driver
refuses a timed sitting in either case.

Step 0 runs once. If it ends before its last row, it runs once more from the start; both
logs are cited in the record and the finished one is read. Step 0 times are process times
under shared load and are not evidence.

## Calibration

The owner's PC, one run at a time, Playwright's Chromium dedicated worker pinned to
logical processors 0, 2, 6 and 10 (one thread on each of four performance cores), inside
the driver's own Windows Job Object with a hard CPU cap. No other work is pinned to those
processors, and no timed run of this reading overlaps a timed run of another.

The calibrations run in the reading's own stage worker, by the driver, under the load
rule: before every calibration pair the machine must be quiet, and a load-void pair is
run again, three tries at most; after three load-void tries the sitting ends.

- **The first opening.** The first sitting searches from rate 63, six rates at most. A
  rate is accepted when its pair and then a confirming pair both have a slowdown within
  3.90 to 4.10 times. After a pair outside the band (the first or the confirming one), the
  next rate is the rate times that pair's slowdown over 4, rounded, and moved by at least
  one in the direction the slowdown asks for. The accepted rate is frozen for the whole
  reading. If no rate is accepted, the sitting ends before its first run, and a later
  sitting searches again from 63.
- **The check of the frozen rate.** Every other calibration (each later sitting's
  opening and every closing) measures the frozen rate only, with no search: a pair and a
  confirming pair. It holds when both slowdowns lie within 3.90 to 4.10 times.
- **The closing.** A sitting that ran any attempt ends with the check. A sitting that
  stopped first is closed by the next check of the frozen rate, which is the next
  sitting's opening.

A sitting's attempts count only if its opening accepted the rate and its closing check
held. If the closing check fails, the sitting is void: its attempts are set aside and its
runs are owed once more. A sitting that is never closed leaves its runs not determined.

## Timed runs

Per run: a new stage worker; the scored request is its first solve, with a cap of 120
seconds for the whole request (the device's production ceiling, `solve/ceiling.ts`; page
stop at 135, outer watchdog at 150); then, under the same cap, the kernel once for the
probe. There is no warm-up solve. Both timers exclude page open,
worker start and wasm load, as the product's ceiling does (its clock starts after the
solver has loaded).

The order is fixed and printed by `--plan order` of the driver: blocks 0, 1 and 2 for
seeds 0, 17 and 29; in each block members 1 to 15, each member's two cells in a row, FT0
first where the member's ordinal plus the block's number is even and Own first where it
is odd. Member 1 runs Own first at seed 0.

**Machine load rule.** Before each run the `pcore-load.ps1` line is stored and the run
starts only when the machine is quiet (a minute between checks, an hour at most; after an
hour the sitting stops). The mean busy percent of the performance-core processors outside
the timed set, of the timed set and of the efficiency cores is recorded for every attempt
and every calibration pair.

**Work in a sitting.** After its opening, a sitting works through what all the logs of
the reading still owe, recomputed after every attempt: runs never attempted, in the
declared order; then repeats owed to load-void runs and to runs void by an outside end or
by a void sitting, in run order; then repeats owed to light runs, in run order; then the
closing check.

## Stops and resume

- No stop depends on any outcome. The operator stops a sitting only by writing a reason
  into `.codex-tmp/device-admission-w3/STOP`, which the driver reads between runs and
  between calibration pairs; the driver refuses to start while that file exists.
- The load rule's hour limit ends the sitting cleanly.
- Every stop writes a stop row with its time and cause. An exception writes a stop row
  with the exception and then ends the process. Pressing Ctrl-C during a run is such an
  exception, so the operator uses the stop file.
- A `run_started` row is written before each scored request. A started run with no report
  is a recorded failure, except when the process ended from outside (no stop row): then
  the attempt is void and the run is owed once more. A second outside end of the same run
  makes it a recorded failure.
- A later sitting names every earlier timing log of this declaration with
  `--resume-from`, in sitting order, and passes the frozen rate with `--rate` once a
  sitting has accepted one; the driver
  refuses a sitting that leaves out a log, or whose logs ran under another text of this
  declaration or read another population. Its opening is the check of the frozen rate,
  which also closes the sitting before it if that one stopped; if the check fails, that
  sitting is void and the new sitting ends.
- Each sitting hashes its worker files after its build and does not start if they
  differ from the first sitting's.
- At most four sittings run. Runs still owed after the fourth are not determined.
- Once any timed run has been reported, the reading is not repeated under this
  declaration; a new reading needs its own declaration, which reports this one in full.

## Identity

A complete attempt holds identity when its four integers equal its cell's device
reference and, where step 0 found UNIQUE, its plan equals the reference plan. Through the
reference, the service comparison of step 0 carries over:

- where the service proved its primary and completed its tie-break, the four integers
  must equal the service's (and the plan, where step 0 found UNIQUE);
- where the service proved its primary and its tie-break is only FEASIBLE, the primary
  objective must be equal and the device's (captain, starter, squad) must be
  lexicographically no larger than the service's;
- where the service did not prove its primary, no service comparison is made, and the
  record says so.

## Decision rule

Each attempt is judged by these rules in order:

1. In a void sitting: set aside. A run whose attempts one void sitting set aside is owed
   once more; attempts set aside by a second void sitting leave it not determined.
2. Started and not reported: void after an outside end, a recorded failure otherwise.
3. Load-void: void.
4. Not complete, either timer at or above 60 seconds (or missing), or identity failed: a
   recorded failure.
5. No device reference for its cell: not determined.
6. Light: light.
7. Otherwise: a pass.

A run's first attempt that is not set aside settles it, unless that attempt is void or
light. A void or light first attempt is repeated once, and the repeat is judged by the
same rules: it settles the run, unless it is void or light too, which leaves the run not
determined; a second outside end is a recorded failure. A light attempt that would fail
is therefore a failure, never repeated.

Per class (FT0: 15 cells, 45 runs; FT1 to FT5: 15 cells, 45 runs):

- **Fail**: any run of the class is a recorded failure.
- **Pass**: every one of its 45 runs is a pass, step 0 left the class open, and the
  population matched the declared one.
- **Not determined**: anything else.

There is no margin and no interval: one recorded failure fails the class. **The reading
passes when both classes pass**, because `admission.ts` admits whole windows. A fail or a
not-determined class keeps three-week plans on the service.

Reported beside the verdicts, deciding nothing: per class and per cell, the median and
the largest of each timer over the runs a pass or a failure settled; the stage split of
every attempt; per class, how many of those runs have both timers strictly below 30, 60
and 120 seconds; every attempt's probe slowdown and load figures; every calibration pair;
the largest timer of the FT1 to FT5 class at each count the members hold; and step 0's
class-check times by count.

## What a pass does not decide

- How a phone runs these solves. The calibration fixes the kernel's slowdown at about 4
  times; neither the solves' slowdown under the same cap nor any real phone is measured
  here.
- Other leagues, weeks and squads. The reading has one league, one capture and its
  three-week horizon, and 15 squads, 5 of them from managers read before; its FT0 states
  are constructed, not observed. With 15 squads in a class and none failing, a pass bounds
  the share of squads like these that would fail at about 18 percent (one-sided 95
  percent, treating the squads as independent draws), which is wide.
- Timing at free-transfer counts the members do not hold (see
  [Population](#population)).

## What a pass allows

A pass meets the first half of the program's first admission condition for three-week
plans on this population. Before any visitor's three-week plan is solved on the device:

1. A report-only run on at least one real phone agrees (a later declaration).
2. A further reading, on another capture or league or in the real-phone declaration,
   covers other squads.
3. The rows are wired into the member page's horizon request, with the owner's yes.
4. `admission.ts` and `PUBLISH_DEVICE_HORIZON` change in separate one-line pull requests,
   each with the owner's yes.

Five-week plans are not read here and stay on the service.

## Expected length

Step 0 on the efficiency cores: about 35 minutes. The timed sitting: the build, an
opening of two pairs (about 1.5 minutes; up to about 9 minutes if the search needs all six
rates), 90 runs and a closing of about 1.5 minutes. In the budget-row reading the rows'
three-week solves took a median of 3.8 seconds and at most 11.8 seconds on a desktop
core; if the solves slow down about as much as the kernel, a run with its load check and
probe takes about 25 to 60 seconds, and the sitting about 45 to 90 minutes on a quiet
machine. If many runs reach the 120-second cap it can take about 3.5 hours, and machine
load adds its waits.
