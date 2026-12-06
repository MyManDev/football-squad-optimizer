# Where the fixed fifteen lose points

Across GW4-13 in league 352490, the advice left 780 points in its eleven and bench and the members left 614. The paired difference was +166 points, or +1.107 per member-week (90% total interval [+46.0, +297.0]).

| Population | Decisions | Observed net | Best net | Bench order | Zero-minute starters | Playing starters | Total loss | Captured status/chance |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- |
| Advice | 150 | 8,244 | 9,024 | 65 | 0 | 715 | 780 | Available |
| Members | 150 | 8,138 | 8,752 | 95 | 0 | 519 | 614 | Available |
| Development | 147 | 9,304 | 9,973 | 53 | 0 | 616 | 669 | Unavailable on archive folds |

The comparison holds the fifteen, captain, vice, hit and chip fixed. First it chooses the best bench order for the original eleven. Next it can replace zero-minute starters while retaining every starter who played minutes. Finally it can replace starters who played. Each increment is the extra net score at that step. The ordering assigns overlaps to the first change that realizes them. Zero minutes can still count as participation for an automatic substitution when the player received a card. The official scorer verifies the maximizing lineup at every step.

As a separate check, each original zero-minute starter can instead exchange places with a reserve, with all other reserves keeping their original slots. The table shows the gain from this change alone and the points it shares with bench reordering. Counting both gains in full would count that overlap twice.

| Population | Fixed-order absence swap gain | Overlap with bench order | Decisions gaining from playing-starter choices | Of which a single scoring swap |
| --- | ---: | ---: | ---: | ---: |
| Advice | 63 | 63 | 116 | 67 |
| Members | 63 | 63 | 90 | 58 |
| Development | 45 | 45 | 103 | 42 |

Of the paired +166 excess loss, +196 points came from choices among players who played and -30 from bench order. Some gains require several scoring slots to change together. Every changed slot and its points are in the decision record.

## Live capture times and losses

Each loss cell gives bench order, zero-minute starters and playing starters, in that order. Each week includes the same fifteen members on both sides.

| GW | Capture UTC | Deadline UTC | Hours before deadline | Advice losses | Member losses | Advice minus member net |
| ---: | --- | --- | ---: | --- | --- | ---: |
| 4 | 2026-09-12T10:00:00.227050Z | 2026-09-12T12:30:00Z | 2.50 | 0 / 0 / 103 | 0 / 0 / 32 | -130 |
| 5 | 2026-09-18T12:25:16.241963Z | 2026-09-18T17:30:00Z | 5.08 | 7 / 0 / 40 | 22 / 0 / 45 | +109 |
| 6 | 2026-10-10T03:57:32.746463Z | 2026-10-10T10:00:00Z | 6.04 | 6 / 0 / 71 | 2 / 0 / 64 | -30 |
| 7 | 2026-10-16T06:01:54.275749Z | 2026-10-17T10:00:00Z | 27.97 | 6 / 0 / 82 | 18 / 0 / 50 | -77 |
| 8 | 2026-10-23T11:16:47.162538Z | 2026-10-23T17:30:00Z | 6.22 | 18 / 0 / 51 | 27 / 0 / 36 | +12 |
| 9 | 2026-10-30T07:00:58.818398Z | 2026-10-31T11:00:00Z | 27.98 | 10 / 0 / 75 | 7 / 0 / 52 | +14 |
| 10 | 2026-11-06T08:31:54.156133Z | 2026-11-06T18:30:00Z | 9.97 | 12 / 0 / 63 | 8 / 0 / 65 | +55 |
| 11 | 2026-11-21T03:02:14.125516Z | 2026-11-21T11:00:00Z | 7.96 | 0 / 0 / 70 | 6 / 0 / 65 | +64 |
| 12 | 2026-11-27T10:34:17.394541Z | 2026-11-27T18:30:00Z | 7.93 | 5 / 0 / 83 | 0 / 0 / 83 | +50 |
| 13 | 2026-12-01T02:00:56.532355Z | 2026-12-01T18:30:00Z | 16.48 | 1 / 0 / 77 | 5 / 0 / 27 | +39 |

The suggested plans led members by +106 net points (+0.707 per member-week). The paired 90% interval for the total is [-257.0, +445.0]. The 10,000 draws resample ten whole weeks with replacement, carrying every member and both scores together. The resampling seed is 20261206.

Rank correlations use ten weekly observations. The table reports the relation between hours before deadline and each loss.

| Loss | Advice | Members | Paired difference |
| --- | ---: | ---: | ---: |
| Total | 0.188 | 0.097 | 0.188 |
| Bench order | 0.183 | 0.201 | 0.055 |
| Zero-minute starters | n/a | n/a | n/a |
| Playing starters | 0.127 | 0.170 | 0.188 |

The paired playing-starter loss has little rank association with capture age over these ten weeks. The largest excess occurs in the week with the shortest lead time. The observed difference points to the ordering of players who played. These ten observations give limited information about the effect of moving a capture.

## Availability of zero-minute starters

A captured flag is a doubtful or unavailable status, or a recorded chance below full. Blank chance with available status counts as unflagged. A missing status and chance remains unknown. Each observation is one starter on one side of a member-week, so a player selected by several members appears several times.

| Side | Capture | Zero-minute starters | Known raw forecast probabilities | Mean raw probability |
| --- | --- | ---: | ---: | ---: |
| Advice | flagged | 10 | 0 | n/a |
| Advice | unflagged | 55 | 52 | 0.904 |
| Members | flagged | 63 | 50 | 0.502 |
| Members | unflagged | 63 | 58 | 0.843 |

Grouping whole decisions keeps interacting absences together. Mixed means that the same eleven contained more than one class of zero-minute starter.

| Side | Zero-minute starter flags | Decisions | Fixed-order absence swap gain | Extra gain after bench reordering |
| --- | --- | ---: | ---: | ---: |
| Advice | flagged | 9 | 7 | 0 |
| Advice | mixed | 1 | 0 | 0 |
| Advice | none | 97 | 0 | 0 |
| Advice | unflagged | 43 | 56 | 0 |
| Members | flagged | 32 | 31 | 0 |
| Members | mixed | 17 | 4 | 0 |
| Members | none | 66 | 0 | 0 |
| Members | unflagged | 35 | 28 | 0 |

## Development folds

| Season | Decisions | Bench order | Zero-minute starters | Playing starters | Total loss | Status/chance |
| --- | ---: | ---: | ---: | ---: | ---: | --- |
| 2021-22 | 37 | 13 | 0 | 152 | 165 | Unavailable |
| 2022-23 | 36 | 8 | 0 | 203 | 211 | Unavailable |
| 2023-24 | 37 | 26 | 0 | 179 | 205 | Unavailable |
| 2024-25 | 37 | 6 | 0 | 82 | 88 | Unavailable |

The [decision record](advice_eleven_loss.json) contains the ordered plans, substitutions, raw capture status and chance, raw forecast appearance probability and its served value for every live zero-minute starter. It also includes every fixed-squad optimum and weekly pair. The original decisions and their independent lineup optimum were cross-checked with [the decomposition](advice_regret_decomposition.md).

## Reproduction

```sh
python -m scripts.measure_advice_eleven_loss --data DATA --tree GW14_LEAGUE_TREE --handoff FROZEN_HANDOFF --development PREPARED_FOLDS --workers 4
```

The four explicitly named development seasons can be prepared from the pinned handoff. The ordered development choices in the record are digest-checked when replayed. With the original archived plans available, pass their directory via `--plans`.
