# Budget rows for the device window plans: declaration

This declaration fixes a reading of one lever for the plain three- and five-week device
plan (most points, no chip, at most one transfer a week). It precedes every run it scores.
It admits nothing: admission, the member page, `PUBLISH_DEVICE_HORIZON` and the 60-second
phone line stay as they are.

## Why this lever

The stage-start reading ([declaration](device_window_start_prereg.md)) located the work.
Its step 0 and the untimed exploration beside it ran only on the GW12 replay shapes of
that declaration; none of it touched the population below. They found:

- Without the bank rows, the plain model's relaxation equals its optimum (W3, FT0, shape 5:
  163,550,000 from the relaxation and the integer model alike, 0.2 seconds). The whole
  integrality gap is the budget. The relaxation pays for part of a move: a fraction of an
  upgrade funded by a fraction of a sale, or a fraction of a downgrade's cash spent in a
  later week.
- In the tie-break stages that gap becomes room: a stage fixes the primary at its optimum,
  far below the relaxation's bound, and the rank sums then have fractional plans to use.
  The hard stages end after one to eleven nodes; their time is the root (strong branching,
  cut rounds, sub-MIP heuristics), each stage doing 10,000 to 50,000 simplex iterations.
- The three candidates that the stage-start declaration named for the next reading were
  tried first, untimed. Exact reduced-cost fixing from the primary relaxation fixed 32 of
  6,715 columns. HiGHS's own lexicographic objectives with zero tolerances (blending off)
  follow the four-stage chain's path: the same primary simplex iterations (39,322 on W3,
  FT1, shape 4) and a total within the chain's spread (42 seconds against 43 to 48). Exact
  lexicographic weights for one combined tie-break objective reach about 10^12 on three
  weeks and 6 x 10^12 on five, which a double-precision branch and bound does not prove to
  one unit. The swap-sequence search was not built. None of the three is read here.
- Single-buy threshold rows (a buy priced above s needs a sale valued above s or a bank of
  the difference) closed 11 percent of the root gap and did not shorten the chain.

The lever read here is **budget rows**, the rows that `transportBudget` in
`web/src/features/league/device/lp/horizon.ts` adds when `horizonProblem` is asked for the
`"transport"` budget:

1. For every week and position, with the position's breakpoints s (the distinct buy prices
   of its pool players and the captured sale bases of its held players), a binary t above
   B(s) - S(s), where B(s) is the week's buy mass priced above s and S(s) its sale mass
   valued above s (an original lot at its captured basis, any other lot at the frozen
   price); and one row per week: the sum over positions and breakpoints of
   (next breakpoint - s) times t is at most the bank carried into the week.
2. In the first week, whose bank is a constant: for every breakpoint s, the buy mass priced
   above s plus the bank is at most the sale mass valued above s.

**Why no plan is lost.** A week makes at most one move (`moves`, `one_direction` and the
position quotas), a buy k and a sale q of the same position, and the bank row makes it
need p_k - v_q <= b_(w-1) with b_(w-1) >= 0. At such a plan, B(s) - S(s) is 1 exactly for
v_q <= s < p_k and at most 0 elsewhere, so with t at its positive part the weekly sum is
(p_k - v_q)^+ and the row holds; a week without a move has every difference at 0. In the
first week a buy priced above s + bank needs a sale valued at least p_k - bank > s. Every
plan of the plain model therefore extends to the new columns, and the new rows mention no
objective column: the primary optimum, each rank sum and the set of optimal plans are the
plain model's. The unit tests in `benchmark/stages.test.ts` check, on every parity-fixture
member and both windows, that the answer and the plan are unchanged and that the rows hold
at the hold plan and at a plain optimum.

**What the exploration saw** (untimed, GW12 replay shapes, efficiency cores shared with
other programs; process CPU seconds, so contention inflates nothing but the wall clock;
these are the reasons for the choice, never its evidence):

| Cell | Root bound, plain | With the rows | Optimum | Gap closed |
|---|---|---|---|---|
| W3 FT0 shape 5 | 159,027,200 | 157,700,820 | 154,136,000 | 27% |
| W3 FT1 shape 4 | 159,885,871 | 157,867,136 | 155,654,000 | 48% |
| W3 FT1 shape 5 | 165,516,933 | 160,273,000 | 160,273,000 | 100% |
| W3 FT0 shape 4 | 152,042,796 | 151,180,941 | 150,372,000 | 52% |
| W5 FT1 shape 5 | 280,965,954 | 274,562,257 | 274,318,000 | 96% |
| W5 FT0 shape 4 | 266,964,240 | 263,267,834 | 259,595,000 | 50% |

Product path (legacy solve), median CPU seconds over seeds 0, 17 and 29, plain then with
the rows: W3 FT0 shape 4, 29.4 and 16.7; W3 FT0 shape 5, 44.9 and 36.7; W3 FT1 shape 4,
47.1 and 43.1; W3 FT1 shape 5, 40.3 and 2.8. Every run gave the reference's four integers.
On the same path the rows also completed W5 FT0 shape 4 at seed 0 (235 CPU seconds) and
W5 FT0 shape 5 and W5 FT1 shape 5 at seed 17 (96 and 50). With stage starts the rows took W5 FT0 shape 4 and W5 FT1 shape 4, refused at 900 seconds
in every step 0 reference without them, to complete answers in 139 and 145 seconds that
equal the service's primary and its feasible rank sums.

This choice departs from the three candidates that the stage-start declaration listed;
the reason is the first bullet above. The stage-start reading's own verdict is unaffected.

## Population

Real members, with their own squads, banks, free transfers and sale prices: the first
five ordinary-league members, in ascending entry order, of the GW13 decision capture
(`fpl-live-20261201T020056Z-abde764d066b`) and of the GW14 decision capture
(`fpl-live-20261205T030227Z-750d418e1ffd`), each with the week's published device document
and horizon, exactly as `tests/unit/device_horizon_captured.py::captured_problem` builds
them from the main checkout's `data/` (members are named by ordinal; entry ids stay in the
process). Each member is read over three and over five weeks: 20 cells. Pools are the safe
reduction of #1529. No solve has touched these members before this declaration.

## Arms

- **A**: HiGHS's legacy one-shot `solve` for every call on the plain model, as the product
  makes it today: exact options (`mip_rel_gap` 0, `mip_abs_gap` 0, `output_flag` false),
  the remaining request time as `time_limit`.
- **T**: A on the model with the budget rows. Nothing else changes: the same calls, options,
  stages, order and publication lineups.

Every arm adds one option, the declared `random_seed`. A has no counters in timed runs.

## Step 0, untimed

Step 0 runs in Node and in the service planner's own processes on the efficiency cores
(logical processors 16 to 31), so that it may run while another reading's timed cells
use the performance cores, as the machine load rule allows. A reference that ends in a
solver abort is run once more in a new process; every attempt is recorded.

1. **Plain references.** Arm A, seed 0, a 900-second cap, log on, every cell. A cell's
   reference is its four integers (`objective_scaled` and the captain, starter and squad
   rank sums) and its plan when all four stages prove within the cap.
2. **Uniqueness.** For every plain reference, the uniqueness model of the stage-start
   declaration (the four integers fixed, one cut excluding the reference's squads,
   elevens, captains and moves, a zero objective), capped at 300 seconds: UNIQUE,
   NOT_UNIQUE or UNKNOWN.
3. **Lever references.** Arm T, seed 0, a 900-second cap, every cell. Where both are
   complete, T's four integers must equal A's, and its plan must equal A's where step 0.2
   found UNIQUE. A difference is a defect of the rows and is reported in full.
4. **Service references.** The unchanged service planner
   (`tests/unit/device_horizon_reference.py::solve_reference`) for every cell, with the
   capture's 2026-27 rules: primary status, whether the tie-break completed, move
   uniqueness and the rank sums.

## Timed runs

As in the stage-start declaration: the owner's PC, one run at a time, Playwright's
Chromium dedicated worker, unthrottled, pinned to logical processors 0, 2, 6 and 10 (one
thread on each of four performance cores); a new stage worker per run, the unscored
parity-24 warm-up, the data-free kernel probe, then the scored run with a 300-second cap
for the whole request (page stop at 315, outer watchdog at 330). This reading builds its
own worker into its own directories (`--build-name=budget`), so it never rebuilds the
files another reading's worker loads.

The order is fixed and printed by `--plan order` of `tests/unit/device_horizon_budget.py`:
three blocks, one per seed (0, 17, 29); in each block the cells in the order GW13 members
1 to 5 then GW14 members 1 to 5, three weeks before five for each member; each cell's two
arms in a row, A first where the cell's position plus the block's number is even and T
first where it is odd. That is 120 runs. No run is repeated or dropped except under the
load rule; a run that does not report is a recorded failure.

**Machine load rule**, as in the stage-start declaration with a cell of two runs: before
each cell the coordinator's `pcore-load.ps1` line is stored and the cell starts only when
`pcore_busy_pct` is at most 10 (a minute's wait between checks, an hour at most); the
mean busy percent of the performance-core processors outside the timed set, of the timed
set and of the efficiency cores is recorded per run; a cell in which any run saw more than
10 percent outside the timed set is void, kept, marked and run once more after the last
cell, and leaves the verdicts if the repeat is void too. No timed run of this reading
overlaps a timed run of another.

Phone times are never claimed from these runs.

## Identity

A run is complete when all four stages prove optimal. A complete run is compared with its
cell's device reference: the plain reference where step 0.1 proved one; otherwise T's
reference, but only where the service proved its primary and completed its tie-break with
the same four integers. All four integers must be equal, and the plan where step 0.2 found
UNIQUE. In a cell with neither, every complete run in the cell, either arm and any seed,
must agree on the four integers; a cell with one complete run makes no identity claim. An
identity failure of T is a defect of the rows, reported in full, and keeps T out of any
admission reading.

## Decision rule

Per window (three weeks: 10 cells by three seeds, 30 pairs; five weeks: 30 pairs). A
request's total is its worker seconds over all calls; a refused or stopped run is censored
at its total. Each pair's ratio T over A is an interval: both complete, the ratio itself;
T complete and A censored, from 0 to T's total over A's; T censored and A complete, from
T's total over A's upward; both censored, unbounded.

- **The rows help** in a window when the median of the pairs' upper ends is at most 0.80
  and T proves at least as many of the 30 within the cap as A. They **hurt** when the
  median of the lower ends is at least 1.25 or T proves fewer. Otherwise no effect is shown.
- Proofs within the cap per arm and window are reported beside every verdict.
- A run whose probe exceeds 1.15 times the session's median probe is flagged; the verdicts
  are computed with and without flagged runs, and where they differ the window's verdict
  is not determined.
- The stage split (seconds per stage, per arm and window, with the stage each censored run
  stopped in) is reported in full and carries no verdict.
- Descriptive only: the number of cells whose median T total, multiplied by 4.4 and by 5.8
  (the 7 December phone profile's recorded relation of phone to desktop worker time), is
  at most 60 seconds. It is a projection with that relation, labelled as one, and decides
  nothing.

## What follows

If the rows help, the program plan wires them into the member page's horizon request only
with a new admission reading on the worker profile and the owner's yes; the rows change no
answer, so the service needs no change. A combined reading with stage starts follows only
if the stage-start reading finds that starts help. The first-week bank is the only bank
the rows treat as a constant; cells that stay slow point at the later weeks' cash (a
fraction of a downgrade spent a week later), which a further lever would have to address
with its own declaration. Nothing here changes `admission.ts`, the member page or a flag.

## Resuming after a stop

Added on 8 December 2026 after step 0 and before the first timed run. It changes no arm,
seed, cell, cap, processor, rule or threshold. The stage-start reading was stopped by
machine load earlier that day, and this reading runs on the same machine.

If the load rule ends the timed runs (no quiet check within the hour) or the operator stops
them on machine load alone, the stop is recorded with its time, its reason and the runs
reported, void and not run; no outcome enters the decision to stop. The reading then
resumes in a later sitting on a quiet machine:

- It runs the declared order from the first cell not reported in full, then the void cells
  of every sitting, each once, in the declared order (`--resume-from` with the earlier
  sittings' logs). A cell that a sitting reported only in part runs again in full, and the
  record keeps its latest full pair.
- The worker is built from the same sources into the same directories, and the record
  states whether its files match the earlier sitting's build.
- Each sitting writes its own log; the record joins them and names each run's sitting. A
  run's probe is flagged against the median probe of its own sitting.

The driver gained `--resume-from`, and the record builder takes one `--timing` log per
sitting; neither change touches the timed path.

## Amendment after the first sitting ended without a stop event

Added on 11 December 2026 after the first timed sitting ended, before any further run.

The first sitting ran on 10 December from 14:16Z at commit 185a4f723 and reported runs 0 to
115 (58 of 60 cells), with no void cell. The cell of runs 116 and 117 was waiting for a quiet
check (32 checks, the last at 13.0 percent) when the driver's process ended from outside,
without a traceback or a cleanup event, most likely when the session that started it was
ended. The cell never started and no run was in progress, so no outcome could enter the
stop. Runs 116 to 119 have not run.

The reading resumes in a second sitting under the resume section above, as if the stop had
been an operator stop on load: it runs the cells of runs 116 to 119 (`--resume-from` with the
first sitting's log), with every arm, cap, processor, rule and threshold unchanged, and the
record states whether the second sitting's worker files match the first sitting's.
