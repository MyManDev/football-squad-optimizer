# Price prior on the league's inherited squads, GW15 to GW24

## Registration

This is the third and final candidate. Its population is league 352490, season
2026-27, gameweeks 15 through 24 inclusive. The published fixture calendar on
6 December 2026 gave the GW15 deadline as **2026-12-12 13:30:00 UTC**. The
window and decision rule are fixed before that deadline. The publication receipt
will identify the first successful push of this declaration and its executable
runner. [Fixture calendar](https://squadopt.mymandev.com/data/fixtures.json)

## Candidate and control

Use exactly the price prior registered at commit
`ad3150ef0f69d11cce59b85e126d2c0e0c17f775`. In each position across the full
pre-deadline market, order the finite positive control forecasts, and assign
those ordered values to players in ascending order of their positive, known
prices. A tied price receives the mean of its occupied slots. Set each eligible
player's forecast to 0.75 times the served value plus 0.25 times the assigned
value. Keep every other forecast unchanged. No parameter is fitted.
[Original declaration](https://github.com/MyManDev/football-squad-optimizer/pull/1609)

For each member-week, use the pre-deadline capture named by the published
`advice_snapshot_id`, its baseline and its retained handoff. The control goes
through the live projection path with the version and availability actually
served at that capture. Verify the baseline's fifteen against captured picks,
returning to the inherited squad after a Free Hit. Both arms hold those fifteen
and independently choose the eleven, the ordered bench, the captain and vice
with solver seed 0. Require proved objectives and tie-breaks. Neither arm makes
a transfer or plays a chip. Both hits are zero. Apply the same official scorer
to both plans, including card participation, automatic substitutions and captain
succession. Later choices by the member do not enter the comparison.

The earlier development study changed the eleven on 10 of 147 forecast-drafted
squads. The descriptive reading changed 52 of 150 member elevens. The registered
prospective question is how this fixed rule performs on as-yet unplayed weeks
with real inherited squads. [Earlier reading](https://github.com/MyManDev/football-squad-optimizer/pull/1610)

## Cohort and stored inputs

Count every member on the completed standings page(s) for league 352490 in the
applicable advice capture. Use the roster for each decision week, including
departed members for weeks when they belonged to the league. Every eligible
member-week counts once. Preserve dated publications and their member histories
alongside the corresponding decision captures, baselines and handoffs so earlier
members can still be found from their published references. Supply the complete
set of dated publications when a later tree omits a member or a decision capture.
The reader checks each supplied weekly member list as well as the standings in
the named captures. An incomplete collection cannot establish a smaller population.

Prefer the settled history's advice reference. For a member who later leaves,
the last published pre-deadline advice reference also identifies the decision.
Conflicting settled decisions, missing members or missing required evidence block
the entire reading. Members' realized team scores are unnecessary. For official
player outcomes, use the latest published settled outcome capture for each week.
If an earlier week has no remaining settled history, the stored terminal capture
can supply its checked outcomes. Each set of player observations must certify
that its own gameweek is settled.

## Single reading and decision

Read the result **once after GW24 is officially settled**. For each member-week
subtract the control's realized net points from the candidate's. Take the mean
of all paired differences. For the central 90% interval, draw ten **whole
gameweeks** with replacement, carrying all member pairs in each chosen week.
Divide each draw's sum of differences by its own member-week count. Use 10,000
draws, seed 20261206, and the 5th and 95th percentiles. Ten weeks provide only
ten distinct groups to resample. A single unusual week can move either endpoint
materially. Additional draws reduce simulation error without adding independent
weeks of evidence.

**Pass only if the mean is at least 0.10 points per member-week and the lower
endpoint is strictly positive.** A pass goes to Brief 09 step 5 for a versioned
change, an ADR, tests and local end-to-end publication checks. A failure closes
the line. There is no fourth candidate.

## Execution

Run the [measurement script](../../scripts/measure_prospective_real_squad_price.py)
locally on the reviewer's stored copies. The GW4-13 qualification replay reproduced
7,912 control and 7,956 candidate points over 150 member-weeks. The eleven
changed 52 times and at least one role changed 73 times. These scores are solely
the previously inspected qualification data.
That earlier archive permits an original advice record where the legacy baseline
was not retained. The prospective reading requires the actual member baseline.

```sh
python -m scripts.measure_prospective_real_squad_price replay --data DATA --tree GW14_LEAGUE_TREE
python -m scripts.measure_prospective_real_squad_price final --data DATA --tree SETTLED_LEAGUE_TREE --tree EARLIER_LEAGUE_TREE
```

Repeat `--tree` for additional dated league trees as needed. The final command
requires the complete ten-week population, validates every week before solving
the first pair, and creates `docs/research/prospective_real_squad_price.json`
once. No interim reading is taken. The weekly run and the site do not run this
experiment.

## Publication receipt

GitHub recorded the first successful push of the declaration, runner and tests at
**2026-12-06 10:38:06 UTC** as repository activity `53387059985`, a branch
creation at commit `6656ab1d6d1f18f963ad3c282b7076e91fca6414`.
This precedes the GW15 deadline of **2026-12-12 13:30:00 UTC** by 6 days,
2 hours, 51 minutes and 54 seconds. The registered window is **GW15-24**.
The original declaration's SHA-256 over its Git blob is
`dbc27be00d6181982e9bb4d13e7463ca195719ffaf2a01ee68da07a889f192f6`.
[Frozen declaration and runner](https://github.com/MyManDev/football-squad-optimizer/commit/6656ab1d6d1f18f963ad3c282b7076e91fca6414)
