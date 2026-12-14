# Member service window speed declaration

The comparison covers the three- and five-week ordinary maximum-points service request. The full player pool is the control. The only candidate in this comparison is the service implementation of the previously proved dominance reduction. This declaration precedes the candidate run.

## Inputs and execution

Use the current 2026-27 handoffs for the ordinary league 352490 captures of GW9 (`fpl-live-20261030T070058Z-8b2a93c0babe`), GW10 (`fpl-live-20261106T083154Z-8b1a248398c6`) and GW12 (`fpl-live-20261127T103417Z-2907c387f11f`). Read the first five league members in ascending entry order in each capture. Publish only member ordinals. The five include the reference team in the GW9 timing. Use its own captured bank, purchase prices, free transfers and prior-week picks for each member.

Run every capture, member and horizon with seeds 0, 17 and 29. This yields 90 paired service requests. Run the same instrumented solve entry point with the same budgets, warm captured horizon, solver versions, single-worker configuration and single logical CPU on both arms. The production service binds native HiGHS for its primary, checks its witness against the integer CP-SAT model and retains its usual CP-SAT fallback and tie-break. Record which path executes. Separately time the two original-style unbound CP-SAT reference requests at seed zero. They are outside the service speed comparison.

## Decision

The reduction passes only if the median end-to-end solve wall time across the 90 service requests is at most half the corresponding control median and **all 90** preserve the exact ordinary plan. Equality requires the same integer primary objective, original full-pool deterministic tie-break rank sums, fifteen, transfers in and out in each week, XI, ordered bench, captain and vice. Compare the hit points, chip, bank transitions and free transfers too. Require a proved primary optimum on each request and retain the proof and completion of the deterministic tie-break. Record every unproved case and every difference. An unproved result or a different plan prevents admission of the speed-up.

The general reduction must abstain where its eligibility assumptions do not hold. Record such cases and leave them in the comparison. Record a failing candidate without serving it. Only a pass admits the separate phone-profile measurement against the existing 60-second line. Browser admission stays unchanged.
