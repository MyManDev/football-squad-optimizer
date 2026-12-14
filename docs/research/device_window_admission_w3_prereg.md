# Three-week device plans with the budget rows on the 4-times worker profile: declaration

This declaration fixes an admission reading for the plain three-week device plan (most
points, no chip, at most one transfer a week) solved with the budget rows. It precedes
every run it scores. It admits nothing by itself: `admission.ts`, `PUBLISH_DEVICE_HORIZON`,
the member page and the service stay as they are. The reading passes when both
free-transfer classes pass; [What a pass allows](#what-a-pass-allows) lists what must
still follow before any visitor's three-week plan is solved on the device.

The rules below are implemented, before any run, by the reading's driver
(`tests/unit/device_horizon_admission.py`) and its record builder
(`tests/unit/device_horizon_admission_record.py`), with unit tests on synthetic logs. The
driver chooses each sitting's work with the record builder's rules, so no rule is applied
in one form while the runs are made and in another when they are scored. The text, the
code and the build are fixed at step 0 (see [Fixed at step 0](#fixed-at-step-0)).

## Why this reading

The budget-row reading ([record](device_budget_rows.md)) found that the rows change no
answer and show no effect on three-week times on a desktop core: the median of the rows'
time over the plain model's time was 0.852, with all 60 three-week runs proved. This
reading times the same configuration on the 4-times worker profile against the 60-second
line of the device admission rule, on squads no earlier reading used. The line is the one
`web/src/features/league/device/admission.ts` (line 3) and its evidence
(`benchmark/evidence/pool-reduction-20261128.json`, lines 93 and 96) apply: every attempt
optimal, with both durations strictly below 60 seconds. It is not the device's ceiling:
`solve/ceiling.ts` (line 19) stops any request at 120 seconds as a safety stop, and
admission asks that a window's solves finish in half of that.

Stage starts are not part of this configuration: the stage-start reading
([record](device_window_start.md)) showed no effect over three weeks.

## The 4-times worker profile

The admission evidence times the device under Chrome's 4x CPU throttling (CDP4, the same
file, line 99). That throttling leaves a dedicated worker's time unchanged (0.997 to 0.998
times its unthrottled time; the same file, line 103, `observed_worker_factors`), so this
reading runs instead on a Windows Job Object CPU cap on the driver's own browser
processes, calibrated so that the data-free kernel runs 3.90 to 4.10 times slower than at
the full rate. The band, 4 times plus or minus 0.1, is this declaration's own choice. It
is the kernel's slowdown, not the solves': how much a solve slows under the same cap is
not measured here.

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
- A **sitting** is a `--plan timing` invocation of the driver that opens its log (writes
  the log's protocol row). Sittings are numbered from 0. An invocation refused before
  its log opens is not a sitting.
- The **blocks** 0, 1 and 2 are seeds 0, 17 and 29.
- The **four integers** are the scaled primary objective and the captain, starter and
  squad rank sums.
- An attempt is **complete** when its reply is an answer and its four stage records
  (primary, captain, starter, squad) are all `Optimal`; a step 0 reference or class-check
  solve is complete on the same terms.
- The **page timer** is the sample's `elapsed_seconds`: the page's clock from posting the
  request to the worker's reply. The **outer timer** is `outer_elapsed_seconds`: the
  controller's clock around the page call, read before any context restart. A missing
  timer counts as at or above 60 seconds. The worker's own `worker_seconds` is
  descriptive only.
- The **line row** is the row the controller writes when its own clock, started just
  after the outer timer, reaches 60 seconds during a scored request; it means the outer
  timer has reached 60 seconds. The driver adds to it the load from the attempt's start
  to the line and a System-log check.
- The **kernel** is the data-free loop of `benchmark/kernel.ts`: 1,200,000,000
  iterations timed after 50,000,000 untimed ones.
- A **calibration pair** is the kernel's median of five repeats at the full rate (10000),
  then its median of five repeats under the cap at the rate being tried, in a new stage
  worker; its slowdown is the second median over the first. The kernel's checksum must be
  the same in every repeat of a pair, or the sitting ends.
- A sitting's **full-rate kernel time** is the median of the full-rate repeats of the two
  pairs that accepted its opening calibration. The record recomputes it from those pairs'
  logged repeats; a sitting whose logged value differs leaves both classes not
  determined.
- An attempt's **probe slowdown** is its kernel time, measured once under the cap right
  after the scored request in the same worker (in a new one if the request was stopped),
  over its sitting's full-rate kernel time.
- An attempt is **light** when its probe slowdown is below 3.80 or missing.
- An attempt's **judged timers** are its page and outer timers as measured, except that
  an attempt whose probe slowdown lies from 3.80 to below 3.90 is judged on both timers
  multiplied by 3.90 over its probe slowdown. This is the declaration's own convention for
  a probe just below the band, a proportional adjustment to the band's lower edge; it is
  not a claim about how solves scale with the cap. It only ever raises timers, and it
  changes a verdict only when the larger measured timer lies from 60 times 3.80 over 3.90
  (about 58.46 seconds) to below 60 seconds.
- An attempt is **scaled** when both its measured timers are below 60 seconds and a
  judged timer is not. Like a light attempt, it is repeated once (see
  [Decision rule](#decision-rule)).
- The machine is **quiet** when the coordinator's `pcore-load.ps1` line shows
  `pcore_busy_pct` at most 10, the quiet line of the budget-row reading
  (`device_budget_rows_prereg.md`, line 145; `QUIET_PCORE_PCT` in
  `tests/unit/device_horizon_stages.py`, line 51). An attempt or a calibration pair is
  **load-void** when the mean busy percent of the performance-core processors outside the
  timed set was above 10 while it ran. For an attempt with a line row, only the mean from
  the attempt's start to its line row counts.
- An attempt or a calibration pair is **asleep** when the System log holds a sleep or
  resume event (Kernel-Power 42 or 107, Power-Troubleshooter 1) logged from its start
  until its row was written. For an attempt with a line row, only an event stamped before
  its line row's check ended counts, whichever of the attempt's checks found it.

## Configuration under test

One arm: the product's legacy one-shot solve per stage on the model with the budget rows
(`budget: "transport"`), with the same LP text, the same exact options and the same four
stages (primary, then the captain, starter and squad rank sums with the earlier optima
fixed). This is arm T of the budget-row reading, built from the sources of the commit that
runs step 0; no model, option or solver change follows. The rows are answer-neutral by
proof and by the earlier reading.

## Fixed at step 0

Every protocol row records the SHA-256 of these files as committed: the controller
(`benchmark/controller.mjs`), its watchdog (`benchmark/watchdog.mjs`), the driver, the
record builder, the stage driver (`tests/unit/device_horizon_stages.py`) and its record
helpers (`tests/unit/device_horizon_stages_record.py`), the CPU-job and benchmark helpers
(`tests/unit/device_horizon_benchmark.py`), and the load script; and the SHA-256 of every
file of the worker build and of the Node bundle. The driver refuses an invocation whose
hashes differ from step 0's. The record builder refuses logs whose hashes differ from
each other or from its own files, and writes its own hashes into the record.

Step 0 and every invocation after it run from one commit, in a checkout with no
uncommitted change: the driver refuses an invocation in a changed checkout or at another
commit than step 0's, and the record builder refuses logs whose commits differ. The
commit fixes what the hashes do not name, the service planner and the solver package
(`src/squadopt`) among them.

Neither this text nor those files change after step 0. A fault that needs a change ends
the reading: the classes are judged on the logs as they stand, so a recorded failure that
stands still fails its class, and every unsettled run is not determined. The fault is
reported in full; a new reading needs its own declaration.

## Step 0, untimed

Before any timed run, on the efficiency cores (the driver and its Node and service
processes run there; the log records the driver's processor affinity), at one commit
recorded in the log:

1. **Device references.** Every cell in Node with the rows and with the plain model, seed
   0, a 900-second cap per request: the status of each stage, the four integers and the
   plan. The cap is the earlier readings' (`device_window_start_prereg.md`, line 66;
   `device_budget_rows_prereg.md`, line 111; `REFERENCE_CAP_SECONDS` in
   `tests/unit/device_horizon_stages.py`, line 44).
2. **Uniqueness.** For each plain reference that is complete, a no-good cut on the plan's
   squad, starter, captain, buy and sell columns with the four integers fixed, at a
   300-second cap, the budget-row reading's (`device_budget_rows_prereg.md`, line 116;
   `UNIQUENESS_CAP_SECONDS`, line 45). The verdict is UNIQUE (no second plan),
   NOT_UNIQUE (a second plan that holds every row), UNKNOWN (not settled within the cap)
   or INVALID_WITNESS (the solver returned a plan that does not differ or does not hold
   the rows).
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
within 900 seconds or item 3's results differ across the counts; no part of a class is
then read on its own. FT0 has no class-check condition.

If step 0 stops the reading or leaves either class not determined, no timed sitting
runs: no timed result could make the reading pass, and it ends not determined. The driver
refuses a timed sitting in either case.

Step 0 reads the stop file as a timed sitting does: it does not start while the file
exists, and it reads the file between tasks. A stop or an exception writes a stop row at
once, and no further task starts. No end of step 0 depends on its rows: the operator
writes the stop file during step 0 only for a cause outside them (a fault that needs a
change, or the PC needed elsewhere), and any stop ends the reading. Step 0 runs once. If
it ends from outside (its log has neither a stop row nor its last row), it runs once more
from the start, with the same text, code and build. A stop, or a second early end, ends
the reading not determined, reported in full, and the record is built from the logs as
they stand. Every stop and class condition that any step 0 log found binds: a task an
earlier log finished counts as it ended there, and what that log never reached counts
for nothing. Step 0 times are process times under shared load and are not evidence.

## Calibration

The owner's PC, one run at a time, Playwright's Chromium dedicated worker pinned to
logical processors 0, 2, 6 and 10 (one thread on each of four performance cores), inside
the driver's own Windows Job Object with a hard CPU cap. No other work is pinned to those
processors, and no timed run of this reading overlaps a timed run of another.

The calibrations run in the reading's own stage worker, by the driver, under the load
rule: before every calibration pair the machine must be quiet, and a pair that is
load-void or asleep is run again, three tries at most; after three such tries the sitting
ends.

- **The first opening.** The first sitting searches from rate 63, six rates at most; 63
  is only where the search starts. A rate is accepted when its pair and then a
  confirming pair both have a slowdown within 3.95 to 4.05 times, the middle half of the
  band. After a pair outside 3.95 to 4.05 (the first or the confirming one), the next
  rate is the rate times that pair's slowdown over 4, rounded, and moved by at least one
  in the direction the slowdown asks for. The accepted rate is frozen for the whole
  reading. If no rate is accepted, the sitting ends before its first run, and a later
  sitting searches again from 63.
- **The check of the frozen rate.** Every other calibration (each later sitting's
  opening, every closing, and the closing-only invocation) measures the frozen rate only,
  with no search: a pair and a confirming pair. It holds when both slowdowns lie within
  3.90 to 4.10 times. A first pair outside the band fails it at once, with no confirming
  pair.
- **A check cut short** by a stop, an exception or an outside end is judged on its
  logged pairs: a logged pair outside the band that was neither load-void nor asleep
  fails it, as the finished check would have failed. A check with no such pair decides
  nothing and waits for the next check.
- **The closing.** A sitting that ran any attempt ends with the check. A sitting that
  stopped first is closed by the next check of the frozen rate that decides: the next
  sitting's opening, or the closing-only invocation (see
  [Stops and resume](#stops-and-resume)).

A sitting's attempts count only if its opening accepted the rate and its closing check
held. If the closing check fails, the sitting is void: its attempts are set aside, except
the recorded failures that stand (see [Decision rule](#decision-rule)), and its runs are
owed once more. A sitting that is never closed leaves its runs not determined, except its
standing failures.

The search is narrower than the check because the check of the frozen rate carries most
of the risk that a class ends not determined: with the frozen profile at a band edge,
half of all pairs fall outside the band, so one check fails three times in four whatever
the probe's noise. With the slowdown roughly proportional to one over the rate, the
slowdowns of neighbouring rates near 4 times differ by about 0.064, so the 0.10 from 3.95
to 4.05 always holds one rate's. The margin between the light floor and the band, and the
centred search, are meant to keep probe noise from making correct runs light or scaled or
failing the checks; the record reports the spreads of the probes and of the pairs, which
show whether they did. If every solve were fast and one probe's relative standard
deviation were 1, 1.5 or 2 percent (assumed: the capped probe's spread is not yet
measured), the reading would end without a pass in under 0.1, about 0.8 and about 6.4
percent of readings. These figures come from the record builder's own search, check and
verdict functions over 40,000 simulated readings per spread, from fixed seeds
(`tests/unit/device_horizon_admission_notpass.py`), with the full-rate time taken as
exact and the slowdown taken as proportional to one over the rate and assumed to be
3.946 at rate 63. Over assumed slowdowns at rate 63 from 3.90 to 4.10 in steps of 0.01
(5,000 readings each at a spread of 1 percent, 10,000 at 1.5 and 2 percent), the largest
share is 0.1 percent at 1 percent (at 4.08), 1.25 percent at 1.5 percent (at 3.93) and
7.2 percent at 2 percent (at 3.93).

## Timed runs

Per run: a new stage worker; the scored request is its first solve, with a cap of 120
seconds for the whole request (the device's production ceiling, `solve/ceiling.ts`; page
stop at 135, outer watchdog at 150); then, under the same cap, the kernel once for the
probe. There is no warm-up solve. Both timers exclude page open, worker start and wasm
load, as the product's ceiling does (its clock starts after the solver has loaded). The
controller writes the line row if its clock reaches 60 seconds before the reply.

Each run departs from the stage-start and budget-row readings
(`device_window_start_prereg.md`, lines 95-98 and 156-158; `device_budget_rows_prereg.md`,
lines 128-131 and 177-179) in four places. There is no warm-up solve, because a visitor's
request is the worker's first solve. The probe comes after the request, so that it reads
the cap the request ran under. The kernel runs four times as many timed iterations
(1,200,000,000 against 300,000,000), to cut the probe's spread, which is not yet
measured. An absolute light floor, with repeats and the scaling of judged timers,
replaces the flag on a probe above 1.15 times the session's median, because the verdict
is an absolute line.

The order is fixed and printed by `--plan order` of the driver: blocks 0, 1 and 2 for
seeds 0, 17 and 29; in each block members 1 to 15, each member's two cells in a row, FT0
first where the member's ordinal plus the block's number is even and Own first where it
is odd. Member 1 runs Own first at seed 0.

**Machine load rule.** Before each run the `pcore-load.ps1` line is stored and the run
starts only when the machine is quiet (a minute between checks, an hour at most; after an
hour the sitting stops). The mean busy percent of the performance-core processors outside
the timed set, of the timed set and of the efficiency cores is recorded for every
attempt, every line row (from the attempt's start to the line) and every calibration
pair.

**Sleep.** Step 0, every sitting and the closing-only invocation ask Windows to keep the
system out of sleep while they work (`SetThreadExecutionState` with `ES_CONTINUOUS |
ES_SYSTEM_REQUIRED`, reset when the invocation ends); no power setting is changed, and
the protocol row records the call. A lid or a power button can still put the PC to
sleep, so after each attempt, each line row and each calibration pair the driver reads
the System log, read-only, for the events in [Definitions](#definitions), and stores what
it found in the row. A System log that cannot be read (a timeout, an error or output
that does not parse) voids nothing: the driver writes the row with the failure and, once
the attempt or pair has finished, ends the invocation with an exception.

**Work in a sitting.** After its opening, a sitting works through what all the logs of
the reading still owe, recomputed after every attempt: runs never attempted, in the
declared order; then repeats owed to void runs (load-void, asleep, ended from outside, or
set aside by a void sitting), in run order; then repeats owed to light or scaled runs,
in run order; then the closing check.

## Stops and resume

- No stop depends on any outcome. The operator stops a sitting only by writing a reason
  into `.codex-tmp/device-admission-w3/STOP`, which the driver reads before each run and
  before each calibration begins, never between a calibration's pairs. Every invocation
  refuses to start while that file exists.
- The load rule's hour limit ends the sitting cleanly.
- Every stop writes a stop row with its time and cause, a browser that fails to start
  included. An exception writes a stop row with the exception and then ends the process.
  Pressing Ctrl-C during a run is such an exception, so the operator uses the stop file.
- Before each scored request the driver sets the cap, reads it back and takes the load
  baseline; it writes the `run_started` row once the request has been sent, so a request
  that never left the driver is no attempt. A started attempt with no report, and its
  repeat, are judged by rules 3 and 4 of the [Decision rule](#decision-rule) and its
  repeat rule.
- A later sitting names every earlier timing log of this declaration with
  `--resume-from`, in sitting order, and passes the frozen rate with `--rate` once a
  sitting has accepted one; the driver refuses a sitting that leaves out a log, or whose
  logs ran under another text of this declaration or read another population. Its opening
  is the check of the frozen rate, which also closes the sitting before it if that one
  was not closed; if the check fails, that sitting is void and the new sitting ends.
- After any stop, the reading goes on with the next sitting until no run is owed or
  waits for a closing, or four sittings have run. Runs still owed after the fourth are not
  determined.
- After the fourth sitting, if a run still waits for a closing, one closing-only
  invocation (`--plan close`) runs the check of the frozen rate alone. It closes the
  sittings before it as a later opening would, runs no attempt and does not count toward
  the four.
- The record is built only when the reading has ended under these rules or has been
  abandoned. The reading is abandoned only for a cause outside its outcomes: a fault that
  needs a change, or the PC needed elsewhere. The record of an abandoned reading says so
  and gives the cause and the time it was decided, next to the time of the last logged
  row (the record builder's `--ended-early` and `--decided-at`), and the classes are
  judged on the logs as they stand.
- Once any timed run has been reported, the reading is not repeated under this
  declaration; a new reading needs its own declaration, which reports this one in full.

**The logs.** Every log of the reading is a `.jsonl` file in
`.codex-tmp/device-admission-w3/` of the checkout that runs step 0, and every invocation
runs from that checkout; the protocol row records the directory's absolute path. The
directory holds only the reading's logs and the stop file. Every invocation reads every
file there, whatever its name, and refuses to start while any other entry is there,
except a rowless file: one that is empty, or that has no line break, holds strict UTF-8
text beginning with `{` and is not a whole row. A file whose first row is whole is a log.
A rowless file is what an outside end leaves if it comes as an invocation writes its
log's first row. It is not a sitting; the record lists it with its size and SHA-256. A
log may be cut short only in its last line: a log with a line that is not a row before
its end is refused. The record builder refuses the entries the driver refuses, and
refuses unless it is given every timing log in the directory, in sitting order, and the
closing-only log if one ran; it refuses more than four timing logs, a log that ran on
another step 0 log, and logs that differ in the declaration's SHA-256, in the commit, in
the log directory or in any hash fixed at step 0. It reports step 0's commit and the
declaration's SHA-256.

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

An identity failure in a timed run is a defect of arm T, reported in full, and keeps T
out of any later admission reading, as in the stage-start reading
(`device_window_start_prereg.md`, lines 137-138) and the budget-row reading
(`device_budget_rows_prereg.md`, lines 162-163). So is a step 0 stop for a cell whose two
references are complete and differ, which the budget-row reading called a defect of the
rows (`device_budget_rows_prereg.md`, lines 119-120); barring T for it is this
declaration's own rule. An INVALID_WITNESS, or a service contradiction of a device
reference, which both device models share, stops the reading and is reported in full as
a defect of the check or of both device models.

## Decision rule

Each attempt is judged by these rules in order:

1. In a sitting whose opening did not accept the rate, or that ran other worker files:
   set aside. In a void sitting: set aside, except a recorded failure that stands
   (below). A run whose attempts one such sitting set aside is owed once more; attempts
   set aside by a second such sitting leave it not determined.
2. Complete, with identity failed: a recorded failure. A sleep or load cannot turn one
   proved answer into another, so this rule comes before the sleep and load rules.
3. With a line row: void when asleep before its line row's check ended, or load-void up
   to the line (see [Definitions](#definitions)); otherwise a recorded failure, reported
   or not, whatever follows the line row.
4. Started and not reported, with no line row: a recorded failure when a stop row
   follows it; otherwise void, an outside end.
5. Asleep: void.
6. Load-void: void.
7. Not complete, or either measured timer at or above 60 seconds (or missing): a
   recorded failure.
8. No device reference for its cell: not determined.
9. Scaled: scaled.
10. Light: light.
11. Otherwise: a pass.

A recorded failure under rules 2 to 7, a scaled repeat and a second outside end of the
same run (below) **stand** whatever happens to their sitting (a failed closing, a stop, no
closing yet), except a reported attempt that failed under rule 3 or 7 while its probe
slowdown was above 4.10: it ran on a profile heavier than the band, so a void sitting
sets it aside like a pass. A failure under rule 2, and a failure of an attempt with no
report, always stand. In a sitting not yet closed, every other attempt waits for the
closing; a failure that stands settles its run even while the run's earlier attempt
waits. Because rule 7 comes before rules 9 and 10, an attempt whose probe is below the
band is a failure, never repeated, when it is not complete or a measured timer is at or
above 60 seconds.

A run's first attempt that is not set aside settles it, unless that attempt is void,
light or scaled. A void, light or scaled first attempt is repeated once, and the repeat
is judged by the same rules: it settles the run, unless it is void or light, which leaves
the run not determined. A scaled repeat, and a second outside end of the same run, are
recorded failures that stand whatever happens to their sitting. A repeat is the run's
attempt after a void, light or scaled first attempt that no earlier void sitting set
aside; its own sitting's set-aside does not undo it.

Rule 4 departs from the stage-start and budget-row readings, where a run that did not
report was a recorded failure (`device_window_start_prereg.md`, lines 107-108;
`device_budget_rows_prereg.md`, lines 140-141): a power cut or the end of a session is
not the solve's failure. Rule 3 keeps the departure narrow: once the controller's own
clock has reached 60 seconds, the attempt is judged there, reported or not, and only
being asleep before its line row's check ended, or load-void up to the line, voids it.

Per class (FT0: 15 cells, 45 runs; FT1 to FT5: 15 cells, 45 runs):

- **Fail**: any run of the class is a recorded failure, unless a sitting's full-rate time
  disagrees (see [Definitions](#definitions)).
- **Pass**: every one of its 45 runs is a pass, step 0 did not leave the class not
  determined, and the population matched the declared one.
- **Not determined**: anything else. The record reports every run left owed or waiting
  for a closing as not determined, with the reason.

There is no margin and no interval: one recorded failure fails the class. **The reading
passes when both classes pass**, because `admission.ts` admits whole windows. A fail or a
not-determined class keeps three-week plans on the service.

Reported beside the verdicts, deciding nothing: per class and per cell, the median and
the largest of each timer as measured over the runs a pass or a failure settled; the
stage split of every attempt; per class, how many of those runs have both timers strictly
below 30, 60 and 120 seconds; every attempt's probe slowdown, judged timers, load figures,
sleep check and line row; every calibration pair with its repeats; per sitting, the
spread of the capped repeats of its opening and closing pairs (median, least, largest and
relative standard deviation) and the spread of its attempts' probe slowdowns; the largest
timer of the FT1 to FT5 class at each count the members hold; and step 0's class-check
times by count.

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

A pass is the desktop half of the evidence for three-week plans on this population; the
other half is a run on a real phone. Before any visitor's three-week plan is solved on the
device:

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
machine. Those times are Own cells only: FT0 times on these squads are not yet known, as
the budget-row reading timed no FT0 cell. If many runs reach the 120-second cap it can
take about 3.5 hours, and machine load adds its waits.
