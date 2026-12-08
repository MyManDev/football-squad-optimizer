# Crowd transfer, development

Protocol: `docs/research/crowd_transfer_prereg.md`.

Exploratory. The development folds' crowd fields carry no timestamp, so this reading decides nothing; the shares are the latest earlier round's. The record keeps the season rule's outcome on these folds under the key `registered_reading`, because the development mode shares the prospective mode's code; on these folds it is the rule applied to exploratory data, not a registered reading, and it decides nothing.

Settings: intervals from the repository's season-aware moving-block bootstrap with label `crowd_transfer_v1`, blocks of 4 folds, 2,000 draws and 90% confidence, at seeds 0, 1 and 2; every solve on one search worker at solver seed 0 under the work-limit ladder of 5, 20, 80 and 320 units, with 8 decision processes in parallel.

## Transfer test, folds 9 to 147

| Contrast | Folds | Mean [90% interval], seed 0 | Seed 1 | Seed 2 |
| --- | ---: | --- | --- | --- |
| crowd_calibrated_minus_calibrated | 139 | +0.54 [-0.58, +1.71] | [-0.58, +1.73] | [-0.52, +1.71] |
| crowd_calibrated_minus_base | 139 | +0.59 [-0.60, +1.98] | [-0.64, +1.99] | [-0.56, +1.97] |
| calibrated_minus_base | 139 | +0.05 [-0.35, +0.55] | [-0.36, +0.55] | [-0.35, +0.55] |
| template_minus_base | 139 | -5.29 [-8.11, -3.28] | [-8.09, -3.09] | [-8.01, -3.10] |

The season reading's rule applied to these folds: `undetermined`.

## Swap, all 147 folds

| Planner | Shares | Crowd minus planner | Eleven | Captain |
| --- | --- | --- | --- | --- |
| base | lagged | -5.15 [-7.81, -2.88] | -4.99 [-7.41, -2.87] | -0.16 [-0.61, +0.26] |
| base | same_week | -2.93 [-5.27, -1.05] | -2.41 [-4.65, -0.68] | -0.51 [-0.97, +0.01] |
| ridge_control | lagged | -0.51 [-3.14, +1.27] | -0.61 [-3.17, +1.13] | +0.10 [-0.41, +0.57] |
| ridge_control | same_week | +1.71 [-0.73, +3.33] | +1.90 [-0.48, +3.38] | -0.19 [-0.67, +0.35] |
| form_window_control | lagged | +1.65 [-1.00, +3.44] | +1.28 [-1.08, +2.85] | +0.37 [-0.19, +0.88] |
| form_window_control | same_week | +3.87 [+1.26, +5.67] | +3.60 [+1.26, +5.08] | +0.27 [-0.34, +0.93] |

## Selection optimism, forecast minus realized

| Column | Folds | Per starter | Captain |
| --- | ---: | ---: | ---: |
| base | 147 | -0.035 | -0.245 |
| calibrated | 139 | -0.089 | -0.186 |
| crowd_calibrated | 139 | -0.033 | +0.080 |
| ridge_control | 147 | +0.246 | -0.008 |
| form_window_control | 147 | +3.280 | +4.529 |

Solves: 716 of 719 proved, unproved: 2021-22-gw06:ridge_control, 2024-25-gw05:base, 2024-25-gw05:calibrated; longest single solve 863.9 s against a guard of 3600 s.

Change in holdings between consecutive rounds against the later round's net transfers, correlation by season: 2021-22 0.950, 2022-23 0.961, 2023-24 0.933, 2024-25 0.952.
