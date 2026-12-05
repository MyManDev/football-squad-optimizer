# ADR 0027: The served forecast carries the defensive contribution term and returns removed appearances

- **Status:** Proposed. The owner asked for both repairs on 2026-12-05; merging this record is the acceptance.
- **Date:** 2026-12-05.
- **Decider:** The owner.
- **Related:** [DEFCON component declaration](../../defcon_component_prereg.md), [Phase C operational component model](../../phase_c_operational_component.md), [measurement](../../research/forecast_level_repair.md).

## Context

On gameweeks 6 to 13 of 2026-27 the served forecast, `phase_c_control_components_v1` decided
through the captured availability rule, expected 6,286 points for all players and they scored
7,242: 1.152 scored for each one expected, between 1.09 and 1.20 in every week. The shortfall
of 956 points has two parts.

1. **543 points the model was never shown.** The game awards defensive contribution points
   from 2026-27. The component model is fitted on 2021-22 to 2024-25, which awarded none.
2. **413 points removed with nothing put back.** The model states a chance of appearing from
   recent minutes, points and price. It does not see who is injured, so that chance is an
   average over fit and unfit players. The availability rule then scales the flagged players
   down, which is right about them: 717 points before the rule, 194 after it, 243 scored.
   The players it left alone kept a chance that the removed players had averaged down. They
   were stated 2,058 appearances and made 2,374. Before the rule the same model was level on
   these weeks, and it is level on its training seasons.

A feature error and a model error were ruled out: the served handoffs reproduce from their
captures, and the same model on the same features is level where neither cause is present.

## Decision

Both parts are repaired in the served forecast, and each is a rule, not a refit.

**The defensive contribution term.** The weekly builder adds the fixed term of the
[declaration](../../defcon_component_prereg.md) to the component base. The arithmetic is the
declared one, unchanged: a player's award rate from this season's prior fixture appearances
in the capture, a prior of twenty appearances at the position's rate, the base's own
unconditional chance of appearing once per fixture, the award from the captured rules,
goalkeepers zero. The term is added to unconditional points, so the availability step scales
the whole. The builder differs from the declared reading in one way: a week whose matches are
over but which the game has not checked yet is left out of the counts and named, where the
reading refuses. A weekly run cannot refuse a week's advice for that.

**The club appearance return** (`club_appearance_return_v1`,
`squadopt.prediction.appearance_return`). After the availability rule, the appearances it
removed from a club's flagged players are returned to that club's fit players. Goalkeepers
and outfield players are two groups. Within a group every fit player's chance moves by one
shared step on the log-odds scale, found by bisection, so that the group's total is restored;
expected points move with the chance. A player the model stated no chance for gives nothing
and receives nothing. A group whose fit players cannot hold everything keeps what it can.
There is no fitted constant.

**Names.** The builder publishes `phase_c_control_components_defcon_return_2026_v1` (and
`phase-c-component-elite-top100-defcon-return-2026-v1` on the Top-100 base). Both are promoted
in `IN_SEASON_CONTROL_MODEL_VERSIONS`. The return step is tied to these versions, so a handoff
published before this change is decided exactly as it was when it is read again. The declared
reading's candidate names stay unpromoted and are decided without the return, so that reading
can still be taken as declared.

**Fallback.** A base the term is not defined for (the carry-over control, another season)
and a capture whose history cannot give the term are published as the base, under the base's
name, with `defcon_component_status` saying which. The return step then does not apply.

## What this decision sets aside

The declaration says only a passed reading authorizes wiring the term into the served
forecast. That reading (#1000) was never taken. The owner asked for the repair directly on
2026-12-05, after the shortfall was traced to its two causes on weeks the reading would have
scored. This record therefore does not claim the declared gate. The measurement below is
descriptive: its weeks were inspected before the repair was designed.

Alternatives that were measured and not chosen for the return step: scaling every fit
player's chance by one factor (appearance log loss 0.39 against 0.32), a group for each
position line (log loss 0.34, groups too small to hold what was removed), and one group for
a whole club with goalkeepers included.

## Measured effect

[Measured](../../research/forecast_level_repair.md) through the live path on gameweeks 6 to
13, 5,362 player-weeks.

| | Served base | With both repairs |
| --- | ---: | ---: |
| Expected points | 6,286 | 7,305 |
| Scored for each one expected | 1.152 | 0.991 |
| Weekly squared error | 4.2243 | 4.1513 |
| Appearances stated (2,437 made) | 2,131 | 2,355 |
| Appearance log loss | 0.3405 | 0.3214 |

The squared error is lower in each of the eight weeks, by 0.0730 with a 90 percent interval
of 0.0498 to 0.0961 over resampled gameweeks. Each repair alone closes about half of the
level: 1.071 with the term only, 1.068 with the return only.

Not repaired: forwards (1.091) and goalkeepers (1.033) stay under; players with few recent
minutes are still stated fewer appearances than they make; rank agreement with the points
scored moves in the third decimal. The repairs change the level a plan adds up, the cost of
a hit against it and the size of a captain's forecast. They are not evidence of a better
squad.

## Consequences

- Every consumer of the live projection inherits both repairs without a change of its own:
  league publication, the device plan table, the public advice worker, member baselines, the
  forecast record and the 3 and 5 week windows.
- `advice.forecast_stated_limits` names the bare component versions, so the published
  sentence that the model does not forecast defensive contribution points stops for the new
  versions and returns whenever the base is published as itself.
- The scoreboard's bare component row (`--baseline-ledger-root`) needs a decision on the bare
  base. `build_projection_handoff --bare-component` builds it.
- `scripts/measure_forecast_level_repair.py` reads bare bases. From the first week published
  with the repair, the published expected and scored points of the forecast record are the
  running check of the level.
- To publish one week without the repairs, build the bare base with `--bare-component` and
  hand it to the weekly run as a prebuilt handoff. To withdraw them, revert this change.
