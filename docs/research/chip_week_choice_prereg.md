# Choosing a chip's week by opponent and venue: declaration

Written on 2026-12-17, before the runner existed and before any outcome was read for it. It
fixes one reading: whether a forecast that knows the opponent and the venue of the coming
weeks names better weeks for the chips a squad still holds than the served forecast, which
knows only how many matches each club has. It promotes nothing and moves no default. The
record that fulfils it is `chip_week_choice.json` with its Markdown twin in this folder.

## Why this reading

A chip calendar spreads the chips a member holds over the coming gameweeks, one a week. The
served forecast of a later week is this week's number scaled by the club's match count
(`first_week_control_relative_fixture_scaling_v3` in `src/squadopt/live/horizon.py`), so in
a stretch without a double or a blank every week looks the same and the calendar has no
reason to name one of them. The question is whether the opponent and the venue supply one.

## What the index already says

Read from [the measurements index](../measurements_index.md) and the documents its rows
name, before this declaration was written.

- `schedule_signal_study`: over 4,403 five-week windows the match count passes (+14.7
  realized points a window) and the published difficulty on top of it loses 2.6 points a
  window at the decision level.
- `team_rating_study`: a Dixon-Coles rating fitted to goals orders attackers' points three
  times as well as the published rating (+0.0631 against +0.0213). Its gate fails on the
  consistency of the clean sheet clause.
- `opponent_projection_study`: the same rating as an adjustment of one week's projection
  loses 0.91 realized points a fold when the optimizer chooses a squad from it. Its slope for
  midfielders and forwards fits negative, because the signal carries the club's own scoring,
  which the projection already holds.
- `opponent_strength_signal`: what the control leaves unexplained still moves with the
  opponent, +0.162 on the attacking side and +0.322 on the defensive side.
- `chip_forecast_rule`: the rule behind today's chip timing card, a decaying threshold
  without a reservation, is worth +100.8 net points a season over holding every chip.
- [calendar_chip_tail](calendar_chip_tail.md): a single chip on a fixed squad valued over an
  explicit dated forecast, as examples and without a verdict.

**What is new.** Every reading above compares players inside one week or values the calendar
by match count. None compares the weeks of one player. In that comparison the club's own
strength is the same in every week and cannot enter, which is what broke the adjustment of
`opponent_projection_study`. This reading keeps that separation: the opponent never chooses
a player, an eleven, a captain or a free hit squad. It only values the weeks.

## Population

- Seasons 2021-22, 2022-23, 2023-24 and 2024-25. The archive loaders are called with these
  and with 2020-21, which is history for the base forecast and gives no decision. The locked
  2025-26 season is refused before a file is opened, and the live season 2026-27 is not read.
- Decision gameweeks g = 8 to 35 that hold a fold of the component base. The window is g to
  g+3, four weeks. A five-week window, g to g+4 for g = 8 to 34, is reported and never gated.
- The calendar is the archive's own: which club met which, where and in which gameweek. It
  is the calendar as played, so a postponement is known earlier than it was. Every arm reads
  the same one.

## The forecast and the rating

- **Base.** e_i is the Phase C component base's decision-week projection at g, composed by
  `load_component_chain_inputs` from the frozen handoff that
  `docs/phase_c_component_evaluation.json` names. The run stops if the digests differ. The
  player's club is the one he has at g.
- **Rating.** `fit_dixon_coles` with its default settings on the judged season's own matches
  that kicked off before gameweek g's first match, with both priors at zero. No earlier
  season enters, because that is what the live season can do without the locked one.

## Signals

Both are relative to the club's own average over the season's nineteen other clubs at both
venues, all under the rating of gameweek g.

- Attack, for midfielders and forwards: the club's expected goals in the match divided by
  its average expected goals, minus one. The club's own attack cancels.
- Defence, for goalkeepers and defenders: the club's clean sheet probability in the match
  minus its average.

## Arms

With n(t) the club's matches in week t, D = max(n(g), 1), and M(t) the sum over the week's
matches of max(0.25, 1 + beta * signal):

| Arm | Value of player i in week t | Standing |
| --- | --- | --- |
| B, served | e_i * n(t) / D | comparator |
| O, opponent | e_i in week g, e_i * M(t) / M(g) in a later week | candidate, gated |
| N, neutral | e_i * M(t) / D in every week, week g included | reported |
| V, venue only | as O, with every club's attack and defence set to the clubs' mean | reported |

O is the rule the site would run. The site shows this week's forecast in many places and its
later weeks are already relative to the decision week, so a chip's number for this week has
to be the number the member already sees. For a single player the weeks come in the same
order on both scales, since O and N differ only by the factor M(g) / D. They can differ for
a bench or for two elevens, where several factors meet. A club without a match in week g
projects zero there and stays at zero in every arm, as in the served rule.

The coefficient beta is one number per position. It is the least squares slope through the
origin of (realized points - B) on e_i * (sum of the week's signals) / D, over every player,
fold and week of the four-week windows of the other three seasons. A judged season never
enters its own coefficient. O and N share their coefficients. Arm V has its own four, fitted
the same way.

## Squads and chips

- Eleven squads a fold: the optimum of `optimize_squad` on e_i, and ten optima on
  e_i * exp(0.25 z) with z standard normal, drawn player by player in player order from
  `numpy.random.default_rng([seed, first year of the season, g])` for seeds 1 to 10. The
  solver runs under `measurement_optimization_config()`. An incumbent without a proof is
  kept and counted.
- In every week the eleven is the legal one with the largest base value, its captain is the
  starter with the largest base value, and the bench is the other four. Ties go to the lower
  player id, and between two elevens of equal value to the lower sorted ids.
- The free hit squad of a week is the optimum of `optimize_squad` on the base values of that
  week, under the same budget of 100.0 as the squads.
- Chip values in a week under an arm: **Triple Captain** is the captain's value, **Bench
  Boost** the sum of the four on the bench, **Free Hit** the free hit eleven with its captain
  counted twice minus the own eleven with its captain counted twice.
- The Wildcard is out of the reading. Its benefit runs past one week, so no single week
  holds it.
- **Calendar.** An arm gives the three chips to three different weeks of the window with the
  largest sum. All three are always played. When several assignments lie within 1e-9 of the
  largest sum, the calendar's score is the mean over them. In a window where every club has
  one match a week, the served arm ties everywhere and scores the mean of all twenty-four.
- **Realized.** Realized points of the same players in the same week, zero for a player
  without a row. No automatic substitution and no vice-captain, the same for every arm.

## Readings

Intervals are the repository's season-aware moving-block bootstrap: folds in gameweek order,
blocks of four within a season, 2,000 draws, seed 0, 90%. Windows of neighbouring folds share
weeks, which the blocks carry.

- **G1, is the signal there.** Population: every player and fold with e_i of at least 2 whose
  club has exactly one match in each of the four weeks. Statistic: the slope of realized
  points on O's value, both measured from their own mean over the player's window, pooled as
  the ratio of sums over folds. It passes when the lower end of the pooled interval is above
  zero and the slope is positive in at least three of the four seasons.
- **G2, does it reach the calendar.** Statistic: the realized score of O's calendar minus the
  realized score of B's, averaged over a fold's eleven squads and then over folds. It passes
  when the pooled mean is above zero and the season mean is positive in at least three of the
  four seasons.

**Rule.** If both pass, the site's chip calendar may value weeks with the opponent arm. If
either fails, it may not, and the calendar spreads the chips by match count alone.

G2 cannot be certified by this design, and that is known before the run. The index puts the
smallest detectable difference of a paired squad decision on 147 folds at 3.49 points
(`measurement_instrument`), the windows here overlap, and an effect of one or two points a
window is what the signal could plausibly give. G2 is therefore a check of sign, season by
season, and G1 carries the statistical evidence. The record states G2's interval and its own
detectable effect beside the mean.

## Also reported, never gated

Each chip alone in its arm's best week; the windows in which every club has one match in each
week; arms N and V against B; five-week windows with the coefficients of the four-week fits;
the coefficients of every left-out season and of the four seasons together; and the gain O's
values promised next to the gain that was realized.

## Order of work

1. This declaration is committed.
2. The module, the runner and their tests are committed. Tests use synthetic data only.
3. `--prepare` builds every decision-time input (forecasts, ratings, signals, squads, free
   hit squads) and stores it without an outcome. It prints counts and solver statuses.
4. `--score` reads that file and the outcomes once and writes the record. It refuses a
   changed working tree and an existing record.

A fault found before step 4 is corrected here, under a dated heading, with its reason.
Nothing changes after step 4.

## Changed on 2026-12-17, before any outcome was read

- **The gated opponent arm is the relative rule.** The first version valued every week by its
  opponent, the decision week included, which would give a chip a number for this week that
  differs from the one shown everywhere else. That version stays, as the reported arm N.
- **The floor of a match's multiplier is 0.25 instead of 0.** M(g) is now a divisor and
  cannot be zero for a club that plays.
- Stated in full, without a change of rule: the weeks the coefficients are fitted on, the
  order of two elevens of equal value, and the coefficients the five-week windows use.

## Limits known in advance

- The calendar is the one that was played, not the one published at each deadline.
- A coefficient reads the other three seasons, later ones included. It describes how points
  move with a fixture and is not a walk-forward fit.
- The plan is made once at g and held. A member would plan again each week with newer news.
- The squads are fresh optima, not squads carried through a season, and a free hit has their
  budget.
- A positive reading says that the opponent helps to order the coming weeks. It does not say
  that a chip should be played inside the window, which stays with the rule of
  `chip_forecast_rule`.
