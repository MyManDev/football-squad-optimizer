# Stage starts for the device window plans: declaration

This declaration fixes a diagnostic reading of the plain three- and five-week device plan
(most points, no chip, at most one transfer a week). It precedes every run it scores. It
admits nothing: admission, the member page, `PUBLISH_DEVICE_HORIZON` and the 60-second
phone line stay as they are.

## Why, and the new lever

`solveHorizon` makes four exact solves in turn: the primary (most points), then the
captain, starter and squad rank sums, each with the earlier optima fixed as rows. The
earlier readings (the GW12 device readings of #1528 and #1529 and the worker-profile runs
of 7 December, after the service-side rows `member_window_proofs`,
`incumbent_refinement_measurement` and `window_solver_highs_current` of the
[measurements index](../measurements_index.md)) found every
refused hard three- or five-week case refused in a tie-break stage after its primary was
proved. The project rule is that device three- and five-week plans are not proposed again
without a new lever.

The new lever read here is **stage starts**: every horizon stage runs through HiGHS's
persistent Model API with a complete feasible start. The primary starts from the hold plan
(the held fifteen every week, no move, the best eleven and captain by the week's own
coefficients, free transfers accruing). Each tie-break stage starts from the previous
stage's proved solution, which satisfies every row of the next stage. Nothing else
changes: the same LP text, the same exact options, the same rows and the same order of
stages.

The reading's main output is the stage split: where the time of a request goes, stage by
stage, with and without the lever.

## Population

The GW12 replay of the published 674-player table (`fpl-live-20261127T103417Z-2907c387f11f`,
table SHA-256 `cb9a1cd1…`, calendar SHA-256 `aa372eda…`), with the 2026-27 rule metadata of
`fpl-live-20261030T070058Z-8b2a93c0babe` (bootstrap SHA-256 `804af140…`), exactly as
`tests/unit/device_horizon_benchmark.py::live_problem` builds it. The members are the five
structural shapes of `five_shape_members` (banks of 382, 196, 103, 6 and 0 tenths), chosen
in #1528 before any solve. Pools are the safe reduction of #1529.

Groups are (free transfers, weeks): (0, 3), (1, 3), (0, 5) and (1, 5). The hard cells are
shapes 4 and 5 in each group (eight cells), named hard by the earlier readings. The control
cells are shapes 1 to 3 in each group (twelve cells). Free-transfer counts 2 to 5 enter only
step 0.

## Arms

- **A**: HiGHS's legacy one-shot `solve` for every call, as the product makes it: the LP text
  into a fresh instance, the product's exact options (`mip_rel_gap` 0, `mip_abs_gap` 0,
  `output_flag` false) and the remaining request time as `time_limit`.
- **B0**: the persistent Model API of the same wasm. Each call creates a model, reads the same
  LP text, sets the same options, runs and is disposed. No start.
- **B**: B0 with a complete start for each of the four horizon stages, as above. Whether HiGHS
  accepts each start is recorded.

The publication lineup calls that follow the four stages run in the same arm without a
start. Every arm adds one option, the declared `random_seed`. `output_flag` stays false in
every timed run. B0 and B read HiGHS's node count, simplex iterations, dual bound, gap and
run time after each call, and the time and objective of each improving solution through
the improving-solution callback, which fires whatever the log switch says. A has no
counters in timed runs; the instrument check of step 0 ties A's path to B0's.

## Step 0, untimed

Step 0 runs in Node on any CPUs, before the first timed run.

1. **Device references.** Arm A, seed 0, a 900-second safety cap, log on, for every shape,
   both windows and free transfers 0 to 5 (60 runs). A cell's reference is its four
   integers (`objective_scaled` and the captain, starter and squad rank sums) and its plan,
   when all four stages prove within the cap. The logs give each stage's nodes, simplex
   iterations, root dual bound and first incumbent at seed 0.
2. **Uniqueness.** For every free-transfer 0 and 1 reference: the model with the primary and
   the three rank sums fixed at the reference's values, one cut excluding the reference's
   squads, elevens, captains and moves in every week, and a zero objective, capped at 300
   seconds. Infeasible is UNIQUE; a second plan that holds every row exactly and differs is
   NOT_UNIQUE; anything else is UNKNOWN.
3. **Free transfers 2 to 5.** With at least one free transfer and at most one move a week no
   hit is possible, so free transfers 1 to 5 share their plans and their objective. Each
   reference for 2 to 5 must equal the same shape and window's free-transfer-1 reference on
   the four integers, and on the plan only where step 0.2 found UNIQUE. A reference not
   proved within its cap is UNKNOWN and reported. A difference is a defect.
4. **Instrument check.** On the ten three-week cells with free transfers 0 and 1, arm B0 at
   seed 0 must report, stage by stage, the node count and simplex iterations that arm A's
   log reports in step 0.1. Where they differ, B0's counters are not attributed to A and the
   record says so.
5. **Service references.** The unchanged service planner
   (`tests/unit/device_horizon_reference.py::solve_reference`: native HiGHS primary, CP-SAT
   tie-break, the application's budgets) for the five shapes, both windows and free
   transfers 0 and 1, recording the primary status, whether the tie-break completed, move
   uniqueness and the rank sums.

## Timed runs

The owner's PC runs every timed run, one at a time: Playwright's Chromium dedicated worker,
unthrottled (own job at full rate), pinned to logical CPUs 0, 2, 6 and 10 (four physical
cores of the highest efficiency class). Each run gets a new stage worker (a new HiGHS
instance and heap), an unscored warm-up solve (the parity-24 fixture, free transfers 1,
three weeks, arm A), a data-free kernel probe (300 million iterations after 50 million),
and then the scored run. The cap is 300 seconds for the whole request, applied as the
product applies its ceiling; the page stops a worker at 315 seconds and the outer watchdog
at 330.

The order is fixed and printed by `--plan order` of `tests/unit/device_horizon_stages.py`:
three hard blocks, one per seed (0, 17, 29). In each block the groups run in the order
above, shape 4 before shape 5, and the arms in the rotating order (A, B0, B), (B0, B, A),
(B, A, B0), chosen by the cell's position in its block plus the block's number, so each
hard cell meets each order once. A control block at seed 0 follows, its rotation
continuing from the last hard cell. That is 72 hard and 36 control runs. No run is
repeated or dropped; a run that does not report is a recorded failure. No other declared
timing run overlaps these, and the system load is recorded after each run.

The 7 December phone profile is not rerun. Times on a phone-class worker are never claimed
from these runs; a projection, if made, uses only the 4.4 to 5.8 times relation already
recorded and says so.

## Recorded per run

Each call's stage, status and seconds; for B0 and B the counters and improving solutions
above; for B the start's objective and acceptance; the request total; the four integers
and the plan; the probe; the stage at which a refused run stopped.

## Identity

A run is complete when all four stages prove optimal. Each complete run is compared:

- with the device reference of its cell: all four integers equal;
- with the service reference, where the service proved its primary and completed its
  tie-break: `objective_scaled` and the three rank sums equal;
- where the service proved its primary but its tie-break is only FEASIBLE:
  `objective_scaled` equal and the device rank sums lexicographically no larger than the
  service's;
- in a cell with no proved device reference: every complete run in the cell, any arm or
  seed, must agree on the four integers; a cell with one complete run is unreferenced and
  makes no identity claim;
- on the plan (squads, elevens, captains and moves in every week) only where step 0.2 found
  UNIQUE.

An identity failure is a defect of its arm, reported in full, and keeps that arm out of
any later admission reading.

## Decision rule

Per group, on its six hard pairs (two shapes, three seeds). A request's total is its
worker seconds over all calls. A refused or stopped run is censored at its total. For each
pair, the ratio of two arms is an interval: both complete, the ratio itself; numerator
complete and denominator censored, from 0 to numerator over the censored total; numerator
censored and denominator complete, from the censored total over the denominator upward;
both censored, unbounded.

- **The lever (B over B0)** helps in a group when the median of the pairs' upper ends is at
  most 0.80 and B proves at least as many of the six within the cap as B0. It hurts when the
  median of the lower ends is at least 1.25 or B proves fewer. Otherwise no effect is shown.
- **The instrument (B0 over A)** is neutral when the medians of the lower and upper ends lie
  within 0.90 and 1.10 and the proofs are equal. Otherwise its effect is recorded, and the
  lever is also read as B over A with the same rule.
- Proofs within the cap per arm and group (out of six) are reported beside every verdict.
- A run whose probe exceeds 1.15 times the session's median probe is flagged. The verdicts
  are computed with and without flagged runs; where they differ, the group's verdict is not
  determined.
- The stage split (seconds per stage, per arm and group, with the stage each censored run
  stopped in) is reported in full; it carries no verdict of its own.
- Controls carry no verdict. A control cell where B takes more than 1.25 times A plus one
  second is named.

## What follows

The verdicts and the stage split choose the next reading's single lever among: reduced-cost
fixing that preserves optimality in the tie-break stages; one combined tie-break objective
(lexicographic weights without the week constant) or HiGHS's own lexicographic objectives
with zero tolerances, each proved to return the four-stage answer; or a swap-sequence
search with its own proof of lexicographic identity. That reading gets its own
declaration and a confirmation on GW13 and GW14 shapes with real sale prices that this
reading did not use. Nothing here changes `admission.ts`, the member page or a flag.

## Amendment before step 0 ran in full

Added on 8 December 2026 after the first step 0 launch, before any step 0 outcome was
used. Three of its first eight Node references stopped with a solver abort (`Aborted()`)
after their root LP while eight references and two service references ran at once; the
same references run alone did not abort. Step 0 now runs five Node processes, and a
reference that ends in an abort is run once more in a new process. Every attempt is
recorded. The aborted launch's log is kept beside the others. Timed runs are unchanged: a
timed run that aborts is a recorded failure and is not repeated.

## Machine load rule

Added on 8 December 2026 at the coordinating session's rule, before any timed run. The
machine's logical processors 0 to 15 are its eight performance cores, two threads each,
and 16 to 31 its efficiency cores; other programs' work runs on 16 to 31 from today. The
timed runs use logical processors 0, 2, 6 and 10, one thread on each of four performance
cores, so their sibling threads stay idle. The unit of timing is a cell: its three arm
runs, one after another.

- Right before each cell, with the timed runtime idle, the coordinator's load script
  (`pcore-load.ps1`, five one-second samples) runs and its line is stored with the cell's
  rows. The cell starts only when `pcore_busy_pct` is at most 10; otherwise the driver
  waits a minute and measures again, for at most an hour, and stops the reading if the
  cores stay busy.
- During each run the driver records the mean busy percent of the performance-core
  logical processors outside the timed set (other processes' load), of the timed set, and
  of the efficiency cores.
- A cell in which any run saw more than 10 percent mean busy on the performance-core
  logical processors outside the timed set is void. Its rows are kept and marked, and the
  cell runs once more after the last cell. If the repeat is void too, the cell leaves the
  verdicts and the record says so.
- Efficiency-core load has no void rule. It is recorded beside every run, because the chip
  shares one power budget and that load can lower the performance cores' clocks.
- No timed run of this reading overlaps another, and none of this program's untimed work
  runs on the performance cores while a timed cell runs. Step 0 is untimed and may run in
  parallel before the timed runs start.

## Amendment after an operator stop

Added on 8 December 2026 after the timed runs were stopped, before any resumed run.

From about 11:20Z another of the owner's sessions on this machine ran work on every core.
Runs 43 and 44 saw 15 and 27 percent busy on the performance-core processors outside the
timed set, so the cell of runs 42 to 44 is void. That session then moved its processes to
the efficiency cores, but the kernel and malware-scanner time its file reads cause stayed on
the performance cores, where no affinity mask reaches. From 11:28Z the cell of runs 45 to 47
waited for a quiet check; the 22nd check passed at about 11:51Z, and the cell ran and is
void (12.5 and 10.8 percent in its second and third runs). The next cell's first two checks
read 18.7 and 13.6 percent, and the efficiency cores were expected to stay loaded for the
rest of the afternoon by that session and by another program's runs.

At about 12:01Z, at the coordinating session's suggestion, the operator stopped the
reading: the driver, its controller and its browser were ended while the driver waited
between two checks, so no run was in progress. A void cell has one repeat, and repeats run
under the same load could have lost cells for good. The stop was decided on machine load
alone; the operator had seen each run's outcome as it was logged, and no outcome entered
the decision. Runs 0 to 41 are reported in cells that are not void, runs 42 to 47 in void
cells, and runs 48 to 107 have not run.

The reading resumes in a later sitting on a quiet machine, at a time the coordinating
session chooses. The resumed sitting is the same reading:

- It runs the declared order from the first cell not reported in full (runs 48 to 107),
  then the void cells of both sittings, each once, in the declared order (`--resume-from`
  with the stopped sitting's log). A cell that a sitting reported only in part runs again
  in full, and the record keeps its latest full set.
- Arms, seeds, cells, caps, processors, the warm-up, the probe, the load rule with its
  10 percent threshold, the void rule, identity and the decision rule are unchanged. The
  worker is built from the same sources, and the record states whether its files match
  the stopped sitting's build.
- Each sitting writes its own log; the record joins them and names each run's sitting. A
  run's probe is flagged against the median probe of its own sitting.
- If the load rule or another operator stop ends the resumed sitting too, it is recorded
  the same way, and the reading continues only under a further amendment.

The driver gained `--resume-from`, and the record builder takes one `--timing` log per
sitting; neither change touches the timed path.

## Amendment after the load rule stopped the second sitting

Added on 8 December 2026 after the second sitting stopped, before any further run.

The second sitting started at 13:57Z at commit de602fcbe and reported runs 48 to 83, with
no void cell; its worker files match the first sitting's build, file for file. Its next
cell, runs 84 to 86, waited for a quiet check from about 15:20Z: the owner's own use of the
PC kept the performance-core processors above 10 percent at every one of its 60 checks
(11.1 to 34.7 percent), and at 16:28Z the driver stopped under the load rule's hour limit,
as declared. The cell never started, so no outcome could enter the stop. Runs 84 to 107 and
the repeats of the void cells of runs 42 to 44 and 45 to 47 have not run.

The reading resumes in a third sitting on a quiet machine, at a time the coordinating
session chooses, on the terms of the amendment above: it runs the declared order from the
first cell not reported in full (runs 84 to 107), then the void cells still owed a repeat,
each once, in the declared order (`--resume-from` with both earlier sittings' logs).
Everything the amendment above keeps unchanged stays unchanged; the record states whether
the third sitting's worker files match the earlier builds, and a run's probe is flagged
against its own sitting's median. If the load rule or an operator stop ends the third
sitting too, it is recorded the same way, and the reading continues only under a further
amendment.
