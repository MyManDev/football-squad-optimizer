# Crowd gap two by two: eleven or captain, same-week or lagged ownership

Reading on the component arm under lagged ownership: **c_no_crowd_edge_line_closed**. Measurement only; nothing is promoted and no default changes.

- Protocol: `docs/research/crowd_gap_two_by_two_prereg.md` with its Amendment 1; contract `crowd_gap_two_by_two_v1`.
- Population: 147 folds, seasons 2021-22, 2022-23, 2023-24, 2024-25; scorer `official_autosub_captain_v2`. The locked 2025-26 season was not read.
- Identity precondition against `docs/benchmark_v2.json`: passed, maximum absolute difference 0 in the form-window arm's uncrossed cell and in the crowd's own cell over 147 folds.
- Component handoff: table `b05f10c3fd3a`, digests equal to the component record's: {'manifest_sha256': True, 'roster_sha256': True, 'table_sha256': True}.
- Commit `3a69e8298df0c72b84f99ab5ca6f5b2c67a86ffa`; working tree dirty: False.
- Solver: the first step for both arms and the ownership template was `default_wall_clock`, 10 s of wall clock and no work limit; a component solve not proved there climbed the deterministic limits 5, 20, 80, 320 under a 3600 s wall cap. The folds were built in 12 worker processes.
- Differences are crowd minus system, points a gameweek. Intervals are the 90% season-aware moving-block bootstrap at base seeds 0, 1, 2.

## Component system (primary)

| Cell mean, points a gameweek | Lagged ownership | Same-week ownership |
| --- | ---: | ---: |
| system eleven, system captain | 63.197 | 63.197 |
| system eleven, crowd captain | 63.054 | 62.612 |
| crowd eleven, system captain | 58.224 | 60.714 |
| crowd eleven, crowd captain | 58.048 | 60.272 |

### Lagged ownership

| Estimand | Mean | 90% interval, seed 0 | 90% interval, seed 1 | 90% interval, seed 2 | 2021-22 | 2022-23 | 2023-24 | 2024-25 | Detectable at own spread |
| --- | ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| Total gap | -5.150 | [-7.619, -2.830] | [-7.857, -3.007] | [-7.653, -2.843] | -9.730 | -6.306 | +2.919 | -7.514 | 4.040 |
| Captain effect | -0.160 | [-0.588, +0.259] | [-0.616, +0.296] | [-0.612, +0.265] | -0.689 | +0.125 | +0.135 | -0.203 | 0.696 |
| Eleven effect | -4.990 | [-7.252, -2.833] | [-7.466, -3.060] | [-7.255, -2.874] | -9.041 | -6.431 | +2.784 | -7.311 | 3.840 |
| Interaction | -0.034 | [-0.592, +0.701] | [-0.626, +0.694] | [-0.571, +0.694] | +0.946 | -0.250 | -1.405 | +0.568 | 1.274 |
| Single contrast `captain_on_system_eleven` | -0.143 | [-0.796, +0.408] | [-0.823, +0.429] | [-0.816, +0.402] | -1.162 | +0.250 | +0.838 | -0.486 | 1.011 |
| Single contrast `captain_on_crowd_eleven` | -0.177 | [-0.626, +0.293] | [-0.633, +0.327] | [-0.639, +0.314] | -0.216 | +0.000 | -0.568 | +0.081 | 0.870 |
| Single contrast `eleven_under_system_captain` | -4.973 | [-7.395, -2.687] | [-7.579, -2.932] | [-7.408, -2.803] | -9.514 | -6.306 | +3.486 | -7.595 | 3.962 |
| Single contrast `eleven_under_crowd_captain` | -5.007 | [-7.150, -2.878] | [-7.307, -3.122] | [-7.204, -2.924] | -8.568 | -6.556 | +2.081 | -7.027 | 3.821 |

- Same captain in 49.7% of folds; the crowd's captain is in the system's eleven in 68.0%; shared starters 2.88, shared squad players 3.74.

### Same week ownership

| Estimand | Mean | 90% interval, seed 0 | 90% interval, seed 1 | 90% interval, seed 2 | 2021-22 | 2022-23 | 2023-24 | 2024-25 | Detectable at own spread |
| --- | ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| Total gap | -2.925 | [-5.320, -0.863] | [-5.456, -0.986] | [-5.299, -0.966] | -5.730 | -4.361 | +3.811 | -5.459 | 3.782 |
| Captain effect | -0.514 | [-1.000, +0.021] | [-0.986, +0.068] | [-0.980, +0.044] | -0.676 | -0.222 | +0.176 | -1.324 | 0.841 |
| Eleven effect | -2.412 | [-4.647, -0.591] | [-4.789, -0.718] | [-4.623, -0.632] | -5.054 | -4.139 | +3.635 | -4.135 | 3.536 |
| Interaction | +0.143 | [-0.313, +1.048] | [-0.374, +1.034] | [-0.286, +1.034] | +2.000 | -0.278 | -1.324 | +0.162 | 1.435 |
| Single contrast `captain_on_system_eleven` | -0.585 | [-1.286, +0.000] | [-1.286, +0.014] | [-1.334, +0.014] | -1.676 | -0.083 | +0.838 | -1.405 | 1.071 |
| Single contrast `captain_on_crowd_eleven` | -0.442 | [-0.871, +0.272] | [-0.878, +0.293] | [-0.850, +0.286] | +0.324 | -0.361 | -0.486 | -1.243 | 1.139 |
| Single contrast `eleven_under_system_captain` | -2.483 | [-4.966, -0.564] | [-5.137, -0.720] | [-4.960, -0.626] | -6.054 | -4.000 | +4.297 | -4.216 | 3.698 |
| Single contrast `eleven_under_crowd_captain` | -2.340 | [-4.401, -0.565] | [-4.517, -0.605] | [-4.340, -0.551] | -4.054 | -4.278 | +2.973 | -4.054 | 3.516 |

- Same captain in 51.7% of folds; the crowd's captain is in the system's eleven in 71.4%; shared starters 3.33, shared squad players 4.35.

- Selection optimism, forecast minus realized: -0.035 a starter, -0.245 for the captain.
- Solver: first step {'FEASIBLE': 42, 'OPTIMAL': 105}; proved at {'default_wall_clock': 105, 'deterministic_20': 18, 'deterministic_320': 8, 'deterministic_5': 2, 'deterministic_80': 13}; unproved folds ['2024-25-gw05'].
- Against `docs/phase_c_component_evaluation.json`, uncrossed cell: 5 of 147 folds differ, maximum absolute difference 11.0, mean run minus record +0.034.

## Form-window control system, the `benchmark_v2` system (descriptive)

| Cell mean, points a gameweek | Lagged ownership | Same-week ownership |
| --- | ---: | ---: |
| system eleven, system captain | 56.401 | 56.401 |
| system eleven, crowd captain | 56.857 | 56.626 |
| crowd eleven, system captain | 57.769 | 59.952 |
| crowd eleven, crowd captain | 58.048 | 60.272 |

### Lagged ownership

| Estimand | Mean | 90% interval, seed 0 | 90% interval, seed 1 | 90% interval, seed 2 | 2021-22 | 2022-23 | 2023-24 | 2024-25 | Detectable at own spread |
| --- | ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| Total gap | +1.646 | [-0.939, +3.381] | [-0.884, +3.484] | [-0.872, +3.531] | -4.865 | +4.111 | +6.081 | +1.324 | 4.357 |
| Captain effect | +0.367 | [-0.218, +0.874] | [-0.201, +0.891] | [-0.211, +0.891] | -0.284 | +0.611 | +0.338 | +0.811 | 0.917 |
| Eleven effect | +1.279 | [-1.041, +2.810] | [-1.014, +2.847] | [-0.987, +2.908] | -4.581 | +3.500 | +5.743 | +0.514 | 3.982 |
| Interaction | -0.177 | [-1.116, +0.810] | [-1.102, +0.803] | [-1.076, +0.776] | -0.405 | -0.500 | +0.514 | -0.324 | 1.830 |
| Single contrast `captain_on_system_eleven` | +0.456 | [-0.224, +1.054] | [-0.218, +1.027] | [-0.190, +1.027] | -0.081 | +0.861 | +0.081 | +0.973 | 1.152 |
| Single contrast `captain_on_crowd_eleven` | +0.279 | [-0.531, +1.088] | [-0.578, +1.068] | [-0.537, +1.109] | -0.486 | +0.361 | +0.595 | +0.649 | 1.425 |
| Single contrast `eleven_under_system_captain` | +1.367 | [-0.988, +2.918] | [-1.001, +2.966] | [-0.932, +2.946] | -4.378 | +3.750 | +5.486 | +0.676 | 3.974 |
| Single contrast `eleven_under_crowd_captain` | +1.190 | [-1.143, +2.837] | [-1.143, +2.823] | [-1.157, +2.918] | -4.784 | +3.250 | +6.000 | +0.351 | 4.195 |

- Same captain in 23.1% of folds; the crowd's captain is in the system's eleven in 48.3%; shared starters 2.74, shared squad players 3.46.

### Same week ownership

| Estimand | Mean | 90% interval, seed 0 | 90% interval, seed 1 | 90% interval, seed 2 | 2021-22 | 2022-23 | 2023-24 | 2024-25 | Detectable at own spread |
| --- | ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| Total gap | +3.871 | [+1.122, +5.660] | [+1.197, +5.728] | [+1.176, +5.783] | -0.865 | +6.056 | +6.973 | +3.378 | 4.414 |
| Captain effect | +0.272 | [-0.371, +0.912] | [-0.347, +0.929] | [-0.344, +0.922] | +0.189 | +0.250 | +0.554 | +0.095 | 1.052 |
| Eleven effect | +3.599 | [+1.238, +5.041] | [+1.240, +5.099] | [+1.230, +5.126] | -1.054 | +5.806 | +6.419 | +3.284 | 3.934 |
| Interaction | +0.095 | [-0.707, +1.136] | [-0.714, +1.150] | [-0.640, +1.184] | +0.432 | -0.556 | +0.243 | +0.243 | 1.863 |
| Single contrast `captain_on_system_eleven` | +0.224 | [-0.544, +0.850] | [-0.510, +0.844] | [-0.531, +0.823] | -0.027 | +0.528 | +0.432 | -0.027 | 1.202 |
| Single contrast `captain_on_crowd_eleven` | +0.320 | [-0.490, +1.272] | [-0.456, +1.272] | [-0.422, +1.307] | +0.405 | -0.028 | +0.676 | +0.216 | 1.583 |
| Single contrast `eleven_under_system_captain` | +3.551 | [+1.034, +4.960] | [+1.088, +5.054] | [+1.061, +5.028] | -1.270 | +6.083 | +6.297 | +3.162 | 3.966 |
| Single contrast `eleven_under_crowd_captain` | +3.646 | [+1.293, +5.245] | [+1.299, +5.306] | [+1.313, +5.347] | -0.838 | +5.528 | +6.541 | +3.405 | 4.119 |

- Same captain in 25.2% of folds; the crowd's captain is in the system's eleven in 54.4%; shared starters 3.16, shared squad players 4.08.

- Selection optimism, forecast minus realized: +3.280 a starter, +4.529 for the captain.
- Solver: first step {'OPTIMAL': 147}; proved at {'default_wall_clock': 147}; unproved folds [].

## Timing loss (same-week crowd cell minus lagged crowd cell, descriptive)

| Estimand | Mean | 90% interval, seed 0 | 90% interval, seed 1 | 90% interval, seed 2 | 2021-22 | 2022-23 | 2023-24 | 2024-25 | Detectable at own spread |
| --- | ---: | --- | --- | --- | ---: | ---: | ---: | ---: | ---: |
| Timing loss | +2.224 | [+0.959, +3.429] | [+0.986, +3.504] | [+0.904, +3.470] | +4.000 | +1.944 | +0.892 | +2.054 | 2.012 |

## Readings (component arm, lagged ownership)

- Licence floor 1.5 points; index detectable effect 3.488499 points.
- `a_captain_rule_protocol_licensed`: guard_single_contrast_mean_at_least_floor: False; interval_lower_end_above_zero_at_every_seed: False; mean_at_least_floor: False; negative_in_at_most_one_season: False.
- `b_template_distance_protocol_licensed`: guard_single_contrast_mean_at_least_floor: False; interval_lower_end_above_zero_at_every_seed: False; mean_at_least_floor: False; negative_in_at_most_one_season: False.
- `c_no_crowd_edge_line_closed`: lagged_total_mean_below_floor: True; neither_licence_holds: True.
- Below the index detectable effect, so ranks and does not certify: ['captain'].
- Seed-fragile intervals: [].

The JSON record keeps every fold's sixteen cell scores and its selection optimism, from which every summary above but the descriptive counts is recomputed (`--verify`). The full run's record, with each fold's decision counts and solver steps, had SHA-256 `23fba3961d9e05c60e98a9d92b514e87162c38920cb0bb0b92c17ee384daa414` with LF line endings; its rows reproduced every summary, the descriptive counts included, before they were left out.
