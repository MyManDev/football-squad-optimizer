# Reading the crowd transfer development record

Companion to [crowd_transfer_development.md](crowd_transfer_development.md), the readout of
[crowd_transfer_development.json](crowd_transfer_development.json), which the development
mode of `scripts.measure_crowd_transfer` wrote under the protocol
[crowd_transfer_prereg.md](crowd_transfer_prereg.md). The readout is generated from the
record and changes only by regeneration; this note is written by hand.

## What the rule's outcome means here

The development folds' crowd fields carry no timestamp, so the reading is exploratory and
decides nothing. The record keeps the season rule's outcome on these folds under the key
`registered_reading`, because the development mode shares the prospective mode's code; on
these folds it is the rule applied to exploratory data, not a registered reading, and it
decides nothing.

## Settings

Intervals come from the repository's season-aware moving-block bootstrap with label
`crowd_transfer_v1`, blocks of 4 folds, 2,000 draws and 90% confidence, at seeds 0, 1 and 2.
Every solve ran on one search worker at solver seed 0 under the work-limit ladder of 5, 20,
80 and 320 units, with 8 decision processes in parallel.

## Agreement with the two-by-two run

The component and form-window planners' squads and both crowd squads score the same points
as in the clock-bounded two-by-two run (#1648) on all 147 folds. That agreement was checked
fold by fold, not guaranteed. One search worker at a fixed seed proves the same optimum
wherever both runs proved it, but the planner reports the primary objective's status, so a
tie-break among squads of equal objective that the clock cut short still reports an optimum,
and two such runs could keep different squads of the same objective.
