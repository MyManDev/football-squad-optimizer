# A price prior for choosing a lineup from a fixed fifteen

## Decision and population

The lineup decomposition on the 150 paired league decisions attributes 715 advice
points and 519 member points to choices among playing starters after optimizing the
bench and the zero-minute starters. The advice gained 30 points relative to members
on bench order. Capture age and the excess playing-starter loss had a weekly rank
correlation of 0.188 over ten weeks. These findings motivate one pre-deadline
signal that can change the order of players within the same position.

For each of the original 147 development decisions in 2021-22 through 2024-25, freeze
the served forecast's original fifteen from the regret record. Use the ordinary
one-week member planner with those fifteen held and no transfers. Optimize the
starting eleven, ordered bench, captain and vice. Give both arms identical constraints,
player IDs, gameweek, solver settings, no chip and zero hit. Score the resulting
lineups with the official substitution, participation and captain succession rules.
The primary reading is the arithmetic mean of candidate minus control net points
across these 147 pairs for each solver seed.

## Single candidate

Apply the captured control's live projection path first. Within each position in
the full decision market, take the players with finite, positive expected points
and a positive price known at the decision. Sort their expected points in ascending
order and assign them in ascending price order. When several players share a
price, give each the mean of the expected points occupying those ranks. The candidate
uses three quarters of the original expected points and one quarter of this
price-implied value. Keep every other player's score and all other forecast fields.
Compute the prior before restricting the planner to the held squad. There is one
weight, fixed here, and no fitted parameter.

Historical price must come from a strictly earlier gameweek in that season.
Exclude a player's first observed price from the prior wherever it came from a
same-week fallback. For live decisions use the timestamped pre-deadline bootstrap.
Preserve the captured availability decision. The experiment uses no ownership
or outcome field in choosing the lineup.

## Paired noise and pass rule

The control-only run completed before this declaration: 441 proved solves of
the 147 frozen fifteens on seeds 0, 17 and 29. Each solve used one worker,
linearization level 2, 5 deterministic units and a 600-second ceiling. The
primary and tie-breaking objectives were proved in every case. Each of the
three seed pairs differed on zero gameweeks. For each pair the mean was
0.000 points and the central 90% interval was [0.000, 0.000]. The measured
envelope is 0.00. The declared minimum mean is **0.10 points per decision**.
The bootstrap seed is 20261206. The control-noise record's SHA-256 over LF text
is `4a1b36205a463836a4f0dbc3b87c6a624f6daff76815c3df0329186e60786d89`. A clean run at
`14fe383249f47a8f8317a7f2f977b921b37a8732` reproduced every control score.

Resample whole (season, gameweek) pairs with replacement within each of the four
seasons, preserving the observed 37, 36, 37 and 37 weeks. Use 10,000 draws and the
5th and 95th percentiles. Every resampled gameweek carries both arms together.
Take the largest absolute endpoint across the three control-versus-control
intervals and round upward to the next hundredth of a point. The minimum mean
is the larger of that number and 0.10 points per decision, one realized point
per ten selections. This estimates solver variation conditional on these squads.
Sampling variation in the candidate's effect is assessed from its own paired intervals.

Pass only if the mean reaches the declared minimum and the lower 90% endpoint is
strictly positive on **each** of the three declared solver seeds. Show every seed,
all fold scores and the four season totals. No pooling seeds or changing weights,
seeds, populations or thresholds after seeing the candidate.

## Descriptive live reading and decision

For league 352490, GW4-13 of 2026-27, hold each of the fifteen members' pre-transfer
fifteens from their captured starting states. Run this descriptive arm on
solver seed 0. Use the original pre-deadline
handoff with its captured availability, both arms with zero transfers, zero hit
and the chip-free ordinary plan. Later chips used by members do not enter the
planner. Report paired live scores by week and in total. These inspected weeks
carry no weight in the gate.

Push this declaration and name its immutable commit in the result before the
first candidate evaluation. A failure closes this price prior and leaves the served
version in place. A pass requires the versioned promotion, decision record, tests
and local end-to-end publication checks in Brief 09.
