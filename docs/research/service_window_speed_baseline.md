# Member service window timing

The service used native HiGHS in 90 of 90 measurements. It proved 90 primary optima and 71 tie-breaks. Median total wall time was 53.95 seconds.
An exact integer primary objective was available for 90 cases. 0 native traces lacked a presolve reading.

Each capture supplied the first five members by ascending entry identifier in league 352490. The GW9 reference team is member 2. Each window ran with seeds 0, 17 and 29 on a single logical CPU. Timing starts with the captured picks and assembled horizon and ends when the service solve returns the plan.

All three decision captures match the public 2026-27 forecast record. Their version is `phase_c_control_components_v1`. Each handoff also exists under its own SHA-256 in the retained capture store.

An excluded GW9 instrumentation dry run handed complete ordinary entry-history documents to the existing parser, which decodes earlier-season summaries before selecting current-season fields. No earlier-season values were inspected or used in the comparison. Every reported run used an adapter that verifies the file digest and decodes only the current gameweek records and chip array.

The worker binds its native executor on these requests. CP-SAT builds the model, runs the hold probe, checks the native witness and solves the tie-break. The primary falls back to CP-SAT when native certification fails. The two reference rows use the unbound single-thread CP-SAT route from the earlier timing.

## Measurements

| GW | Window | Runs | Median wall (s) | Median build (s) | Median presolve (s) | Median search (s) | Median proof tail (s) | Median unresolved (s) | Median other (s) | Primary proved | Tie proved |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 9 | 3 | 15 | 25.70 | 0.15 | 7.60 | 6.46 | 4.97 | 0.00 | 1.57 | 15 | 14 |
| 9 | 5 | 15 | 95.64 | 0.27 | 11.32 | 23.00 | 26.13 | 0.00 | 2.47 | 15 | 9 |
| 10 | 3 | 15 | 18.39 | 0.13 | 6.27 | 4.97 | 3.84 | 0.00 | 1.40 | 15 | 15 |
| 10 | 5 | 15 | 87.27 | 0.22 | 9.89 | 15.86 | 10.80 | 32.09 | 2.06 | 15 | 7 |
| 12 | 3 | 15 | 25.26 | 0.12 | 6.07 | 4.15 | 11.41 | 0.00 | 1.24 | 15 | 15 |
| 12 | 5 | 15 | 74.28 | 0.20 | 9.21 | 22.17 | 33.10 | 0.00 | 1.88 | 15 | 11 |

Median elapsed seconds by solver call across all 45 requests at each horizon. A call that was unnecessary contributes zero for that request.

| Window | Wall | Hold | Native child | CP certificate | CP primary | Tie-break |
| ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 3 | 24.74 | 0.09 | 6.87 | 0.05 | 0.00 | 15.23 |
| 5 | 79.51 | 0.15 | 22.96 | 0.08 | 0.00 | 54.36 |

Phase medians are independent. Build times the CP model constructor. CP presolve includes validation and initialization up to the search marker, or until return for a presolve-only solution. HiGHS reports its own presolve and solve times. Search extends to the last improved incumbent. Proof tail is the subsequent search on a phase that returned OPTIMAL. Bound tightening also runs during earlier search. The unresolved column covers truncated tails and native searches without an observed incumbent. Other time includes input validation, model translation, child startup and communication, model clones, postsolve and result extraction.

| Route | GW | Member | Weeks | Seed | Wall (s) | Build | Presolve | Search | Proof tail | Unresolved | Other | Primary | Tie |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | --- | --- |
| reference | 9 | 2 | 3 | 0 | 40.38 | 0.18 | 14.89 | 17.16 | 7.26 | 0.00 | 0.89 | OPTIMAL | OPTIMAL |
| reference | 9 | 2 | 5 | 0 | 108.18 | 0.34 | 20.09 | 40.30 | 45.56 | 0.00 | 1.90 | OPTIMAL | OPTIMAL |
| service | 9 | 1 | 3 | 0 | 64.02 | 0.21 | 10.53 | 11.54 | 0.01 | 39.10 | 2.64 | OPTIMAL | FEASIBLE |
| service | 9 | 1 | 3 | 17 | 55.66 | 0.21 | 8.96 | 12.93 | 31.19 | 0.00 | 2.38 | OPTIMAL | OPTIMAL |
| service | 9 | 1 | 3 | 29 | 34.17 | 0.14 | 5.95 | 6.01 | 20.66 | 0.00 | 1.41 | OPTIMAL | OPTIMAL |
| service | 9 | 1 | 5 | 0 | 181.03 | 0.52 | 14.78 | 40.97 | 30.23 | 89.64 | 4.90 | OPTIMAL | FEASIBLE |
| service | 9 | 1 | 5 | 17 | 132.04 | 0.36 | 11.34 | 59.71 | 0.01 | 58.00 | 2.62 | OPTIMAL | FEASIBLE |
| service | 9 | 1 | 5 | 29 | 136.49 | 0.24 | 10.44 | 19.54 | 16.07 | 87.91 | 2.27 | OPTIMAL | FEASIBLE |
| service | 9 | 2 | 3 | 0 | 33.18 | 0.30 | 13.21 | 10.33 | 6.39 | 0.00 | 2.95 | OPTIMAL | OPTIMAL |
| service | 9 | 2 | 3 | 17 | 16.29 | 0.15 | 6.72 | 5.92 | 1.95 | 0.00 | 1.55 | OPTIMAL | OPTIMAL |
| service | 9 | 2 | 3 | 29 | 17.75 | 0.14 | 7.11 | 5.16 | 3.96 | 0.00 | 1.37 | OPTIMAL | OPTIMAL |
| service | 9 | 2 | 5 | 0 | 103.01 | 0.81 | 19.20 | 59.89 | 18.41 | 0.00 | 4.70 | OPTIMAL | OPTIMAL |
| service | 9 | 2 | 5 | 17 | 77.18 | 0.30 | 11.85 | 13.27 | 49.21 | 0.00 | 2.55 | OPTIMAL | OPTIMAL |
| service | 9 | 2 | 5 | 29 | 68.83 | 0.27 | 10.19 | 12.45 | 43.58 | 0.00 | 2.34 | OPTIMAL | OPTIMAL |
| service | 9 | 3 | 3 | 0 | 23.84 | 0.22 | 9.71 | 6.92 | 4.97 | 0.00 | 2.02 | OPTIMAL | OPTIMAL |
| service | 9 | 3 | 3 | 17 | 18.18 | 0.13 | 6.74 | 6.44 | 3.20 | 0.00 | 1.67 | OPTIMAL | OPTIMAL |
| service | 9 | 3 | 3 | 29 | 16.12 | 0.14 | 6.19 | 6.86 | 1.49 | 0.00 | 1.44 | OPTIMAL | OPTIMAL |
| service | 9 | 3 | 5 | 0 | 143.73 | 0.30 | 15.67 | 27.79 | 12.91 | 83.98 | 3.06 | OPTIMAL | FEASIBLE |
| service | 9 | 3 | 5 | 17 | 71.42 | 0.23 | 9.25 | 10.32 | 49.54 | 0.00 | 2.08 | OPTIMAL | OPTIMAL |
| service | 9 | 3 | 5 | 29 | 52.29 | 0.24 | 9.61 | 12.87 | 27.52 | 0.00 | 2.05 | OPTIMAL | OPTIMAL |
| service | 9 | 4 | 3 | 0 | 49.47 | 0.17 | 8.74 | 6.46 | 32.16 | 0.00 | 1.94 | OPTIMAL | OPTIMAL |
| service | 9 | 4 | 3 | 17 | 34.80 | 0.13 | 7.60 | 6.04 | 19.55 | 0.00 | 1.48 | OPTIMAL | OPTIMAL |
| service | 9 | 4 | 3 | 29 | 31.90 | 0.13 | 7.97 | 3.27 | 19.09 | 0.00 | 1.44 | OPTIMAL | OPTIMAL |
| service | 9 | 4 | 5 | 0 | 147.65 | 0.27 | 15.53 | 38.80 | 0.25 | 90.25 | 2.55 | OPTIMAL | FEASIBLE |
| service | 9 | 4 | 5 | 17 | 95.64 | 0.27 | 9.50 | 23.00 | 0.00 | 60.68 | 2.18 | OPTIMAL | FEASIBLE |
| service | 9 | 4 | 5 | 29 | 113.81 | 0.26 | 10.87 | 37.16 | 63.06 | 0.00 | 2.47 | OPTIMAL | OPTIMAL |
| service | 9 | 5 | 3 | 0 | 25.70 | 0.21 | 10.55 | 7.09 | 5.66 | 0.00 | 2.19 | OPTIMAL | OPTIMAL |
| service | 9 | 5 | 3 | 17 | 17.22 | 0.15 | 6.95 | 4.60 | 3.95 | 0.00 | 1.57 | OPTIMAL | OPTIMAL |
| service | 9 | 5 | 3 | 29 | 18.77 | 0.15 | 7.08 | 6.58 | 3.39 | 0.00 | 1.57 | OPTIMAL | OPTIMAL |
| service | 9 | 5 | 5 | 0 | 89.57 | 0.53 | 15.79 | 23.16 | 45.50 | 0.00 | 4.59 | OPTIMAL | OPTIMAL |
| service | 9 | 5 | 5 | 17 | 51.35 | 0.26 | 11.29 | 11.32 | 26.13 | 0.00 | 2.35 | OPTIMAL | OPTIMAL |
| service | 9 | 5 | 5 | 29 | 48.95 | 0.23 | 11.32 | 11.64 | 23.47 | 0.00 | 2.29 | OPTIMAL | OPTIMAL |
| service | 10 | 1 | 3 | 0 | 38.46 | 0.13 | 6.47 | 8.58 | 21.88 | 0.00 | 1.40 | OPTIMAL | OPTIMAL |
| service | 10 | 1 | 3 | 17 | 56.09 | 0.19 | 9.34 | 7.88 | 36.73 | 0.00 | 1.95 | OPTIMAL | OPTIMAL |
| service | 10 | 1 | 3 | 29 | 33.67 | 0.12 | 6.24 | 4.97 | 21.04 | 0.00 | 1.30 | OPTIMAL | OPTIMAL |
| service | 10 | 1 | 5 | 0 | 144.63 | 0.27 | 10.61 | 59.22 | 72.24 | 0.00 | 2.29 | OPTIMAL | OPTIMAL |
| service | 10 | 1 | 5 | 17 | 183.86 | 0.33 | 10.81 | 94.56 | 0.31 | 75.11 | 2.74 | OPTIMAL | FEASIBLE |
| service | 10 | 1 | 5 | 29 | 122.10 | 0.22 | 9.09 | 43.35 | 1.47 | 66.08 | 1.90 | OPTIMAL | FEASIBLE |
| service | 10 | 2 | 3 | 0 | 18.39 | 0.15 | 6.41 | 5.88 | 4.30 | 0.00 | 1.65 | OPTIMAL | OPTIMAL |
| service | 10 | 2 | 3 | 17 | 18.35 | 0.14 | 6.74 | 7.37 | 2.55 | 0.00 | 1.55 | OPTIMAL | OPTIMAL |
| service | 10 | 2 | 3 | 29 | 13.69 | 0.12 | 5.17 | 4.88 | 2.23 | 0.00 | 1.29 | OPTIMAL | OPTIMAL |
| service | 10 | 2 | 5 | 0 | 112.52 | 0.27 | 10.88 | 14.28 | 10.80 | 73.81 | 2.48 | OPTIMAL | FEASIBLE |
| service | 10 | 2 | 5 | 17 | 73.92 | 0.33 | 9.07 | 11.71 | 50.18 | 0.00 | 2.63 | OPTIMAL | OPTIMAL |
| service | 10 | 2 | 5 | 29 | 87.27 | 0.21 | 8.45 | 11.10 | 5.06 | 60.63 | 1.83 | OPTIMAL | FEASIBLE |
| service | 10 | 3 | 3 | 0 | 16.44 | 0.13 | 6.34 | 5.01 | 3.35 | 0.00 | 1.61 | OPTIMAL | OPTIMAL |
| service | 10 | 3 | 3 | 17 | 16.24 | 0.18 | 6.14 | 5.36 | 2.57 | 0.00 | 1.98 | OPTIMAL | OPTIMAL |
| service | 10 | 3 | 3 | 29 | 13.13 | 0.11 | 5.34 | 3.98 | 2.44 | 0.00 | 1.25 | OPTIMAL | OPTIMAL |
| service | 10 | 3 | 5 | 0 | 66.13 | 0.22 | 11.93 | 15.86 | 36.01 | 0.00 | 2.11 | OPTIMAL | OPTIMAL |
| service | 10 | 3 | 5 | 17 | 73.36 | 0.22 | 9.91 | 11.52 | 49.65 | 0.00 | 2.06 | OPTIMAL | OPTIMAL |
| service | 10 | 3 | 5 | 29 | 62.46 | 0.20 | 8.78 | 14.84 | 4.63 | 32.09 | 1.93 | OPTIMAL | FEASIBLE |
| service | 10 | 4 | 3 | 0 | 34.63 | 0.13 | 6.25 | 4.22 | 22.57 | 0.00 | 1.46 | OPTIMAL | OPTIMAL |
| service | 10 | 4 | 3 | 17 | 24.74 | 0.13 | 7.14 | 3.67 | 12.42 | 0.00 | 1.38 | OPTIMAL | OPTIMAL |
| service | 10 | 4 | 3 | 29 | 32.12 | 0.12 | 6.27 | 3.85 | 20.65 | 0.00 | 1.23 | OPTIMAL | OPTIMAL |
| service | 10 | 4 | 5 | 0 | 116.21 | 0.23 | 9.20 | 24.96 | 0.01 | 79.68 | 2.13 | OPTIMAL | FEASIBLE |
| service | 10 | 4 | 5 | 17 | 83.65 | 0.21 | 10.09 | 28.24 | 0.01 | 43.20 | 1.90 | OPTIMAL | FEASIBLE |
| service | 10 | 4 | 5 | 29 | 105.70 | 0.20 | 9.89 | 29.34 | 0.00 | 64.41 | 1.86 | OPTIMAL | FEASIBLE |
| service | 10 | 5 | 3 | 0 | 22.82 | 0.23 | 9.54 | 6.64 | 3.84 | 0.00 | 2.58 | OPTIMAL | OPTIMAL |
| service | 10 | 5 | 3 | 17 | 13.22 | 0.13 | 5.36 | 4.46 | 2.00 | 0.00 | 1.27 | OPTIMAL | OPTIMAL |
| service | 10 | 5 | 3 | 29 | 12.52 | 0.11 | 5.06 | 4.37 | 1.81 | 0.00 | 1.17 | OPTIMAL | OPTIMAL |
| service | 10 | 5 | 5 | 0 | 93.51 | 0.38 | 14.71 | 24.82 | 49.75 | 0.00 | 3.84 | OPTIMAL | OPTIMAL |
| service | 10 | 5 | 5 | 17 | 58.84 | 0.21 | 8.52 | 15.20 | 32.91 | 0.00 | 2.00 | OPTIMAL | OPTIMAL |
| service | 10 | 5 | 5 | 29 | 59.54 | 0.21 | 8.07 | 9.27 | 40.14 | 0.00 | 1.83 | OPTIMAL | OPTIMAL |
| service | 12 | 1 | 3 | 0 | 20.95 | 0.12 | 6.08 | 3.56 | 9.93 | 0.00 | 1.27 | OPTIMAL | OPTIMAL |
| service | 12 | 1 | 3 | 17 | 22.21 | 0.12 | 6.04 | 3.36 | 11.41 | 0.00 | 1.28 | OPTIMAL | OPTIMAL |
| service | 12 | 1 | 3 | 29 | 25.26 | 0.12 | 5.86 | 3.34 | 14.76 | 0.00 | 1.18 | OPTIMAL | OPTIMAL |
| service | 12 | 1 | 5 | 0 | 90.39 | 0.21 | 9.61 | 23.07 | 1.80 | 53.78 | 1.93 | OPTIMAL | FEASIBLE |
| service | 12 | 1 | 5 | 17 | 74.28 | 0.20 | 8.75 | 23.96 | 39.45 | 0.00 | 1.93 | OPTIMAL | OPTIMAL |
| service | 12 | 1 | 5 | 29 | 76.70 | 0.20 | 10.12 | 22.17 | 42.27 | 0.00 | 1.95 | OPTIMAL | OPTIMAL |
| service | 12 | 2 | 3 | 0 | 40.28 | 0.11 | 6.11 | 5.52 | 27.26 | 0.00 | 1.28 | OPTIMAL | OPTIMAL |
| service | 12 | 2 | 3 | 17 | 31.81 | 0.12 | 6.07 | 7.02 | 17.38 | 0.00 | 1.24 | OPTIMAL | OPTIMAL |
| service | 12 | 2 | 3 | 29 | 30.77 | 0.14 | 6.34 | 6.61 | 16.45 | 0.00 | 1.22 | OPTIMAL | OPTIMAL |
| service | 12 | 2 | 5 | 0 | 75.59 | 0.20 | 9.15 | 12.46 | 51.89 | 0.00 | 1.89 | OPTIMAL | OPTIMAL |
| service | 12 | 2 | 5 | 17 | 71.01 | 0.21 | 9.27 | 20.22 | 1.42 | 38.03 | 1.86 | OPTIMAL | FEASIBLE |
| service | 12 | 2 | 5 | 29 | 81.96 | 0.20 | 9.26 | 19.67 | 50.94 | 0.00 | 1.88 | OPTIMAL | OPTIMAL |
| service | 12 | 3 | 3 | 0 | 25.19 | 0.13 | 5.86 | 4.32 | 13.66 | 0.00 | 1.23 | OPTIMAL | OPTIMAL |
| service | 12 | 3 | 3 | 17 | 26.00 | 0.12 | 6.15 | 8.27 | 10.17 | 0.00 | 1.30 | OPTIMAL | OPTIMAL |
| service | 12 | 3 | 3 | 29 | 24.14 | 0.11 | 5.99 | 6.14 | 10.71 | 0.00 | 1.19 | OPTIMAL | OPTIMAL |
| service | 12 | 3 | 5 | 0 | 55.60 | 0.20 | 8.42 | 12.04 | 33.10 | 0.00 | 1.85 | OPTIMAL | OPTIMAL |
| service | 12 | 3 | 5 | 17 | 89.28 | 0.21 | 9.28 | 17.70 | 60.22 | 0.00 | 1.87 | OPTIMAL | OPTIMAL |
| service | 12 | 3 | 5 | 29 | 73.10 | 0.21 | 9.12 | 23.01 | 38.86 | 0.00 | 1.90 | OPTIMAL | OPTIMAL |
| service | 12 | 4 | 3 | 0 | 33.38 | 0.12 | 6.41 | 3.91 | 21.74 | 0.00 | 1.21 | OPTIMAL | OPTIMAL |
| service | 12 | 4 | 3 | 17 | 47.49 | 0.11 | 7.48 | 3.77 | 34.79 | 0.00 | 1.32 | OPTIMAL | OPTIMAL |
| service | 12 | 4 | 3 | 29 | 38.30 | 0.12 | 6.77 | 19.25 | 10.93 | 0.00 | 1.22 | OPTIMAL | OPTIMAL |
| service | 12 | 4 | 5 | 0 | 58.76 | 0.19 | 9.86 | 22.74 | 24.09 | 0.00 | 1.88 | OPTIMAL | OPTIMAL |
| service | 12 | 4 | 5 | 17 | 70.94 | 0.20 | 9.86 | 49.55 | 9.51 | 0.00 | 1.82 | OPTIMAL | OPTIMAL |
| service | 12 | 4 | 5 | 29 | 70.60 | 0.20 | 9.21 | 56.19 | 3.13 | 0.00 | 1.87 | OPTIMAL | OPTIMAL |
| service | 12 | 5 | 3 | 0 | 17.46 | 0.12 | 5.64 | 4.15 | 6.38 | 0.00 | 1.18 | OPTIMAL | OPTIMAL |
| service | 12 | 5 | 3 | 17 | 17.28 | 0.11 | 5.58 | 3.94 | 6.38 | 0.00 | 1.27 | OPTIMAL | OPTIMAL |
| service | 12 | 5 | 3 | 29 | 18.10 | 0.12 | 5.66 | 3.76 | 7.32 | 0.00 | 1.25 | OPTIMAL | OPTIMAL |
| service | 12 | 5 | 5 | 0 | 115.63 | 0.21 | 8.79 | 34.81 | 0.02 | 69.91 | 1.88 | OPTIMAL | FEASIBLE |
| service | 12 | 5 | 5 | 17 | 73.78 | 0.21 | 8.83 | 11.57 | 51.31 | 0.00 | 1.86 | OPTIMAL | OPTIMAL |
| service | 12 | 5 | 5 | 29 | 79.51 | 0.20 | 8.33 | 10.79 | 6.90 | 51.45 | 1.83 | OPTIMAL | FEASIBLE |

Python 3.13.5, OR-Tools 9.15.6755, HiGHS 1.15.1, Windows-11-10.0.26200-SP0, Intel Core i9-13900HX. The solver, native child and BLAS used one logical CPU (4). Large browser suites excluded CPUs 4 and 5. Short validation processes could share the host and the measured CPU. Service source `bd0bb66fcb03f43c03bd7d794bc54b97b6de89ff`. The scripts were added locally before running. Their concatenated SHA-256 is `0cbf1514157de5cbb19b5209e6b4c45116fbaec3548629ec7c7e44cc4dea4699` in main-script-then-native-trace order. The published runner selects the reference by verified league ordinal, adds type checks and requires explicit reduction diagnostics when invoked for a candidate. The archived producer selected the same reference member using its identifier.

The reduced trial registered the first publication of the JSON at `4f79912e29e1b1f359054f71b32ccc67bffe0a6f`, SHA-256 `6a7c076a4f42c3eb1c8704822a4abee2e0be6a88ec7cc2f8906b571b40d872ae` with LF line endings. The current JSON also exposes the measured service revision under the canonical repository_commit key.

After the first 10 service cases, an outer measurement wrapper retained service wall-limit refusals as timed no-plan rows. The producer and both solver budgets were identical across all cases.

The [machine-readable record](service_window_speed_baseline.json) includes each CP and native phase, the primary integer objective, original rank sums and a SHA-256 per weekly decision over sorted-key UTF-8 JSON with compact separators. The [declaration](service_window_speed_prereg.md) fixes the comparison.
