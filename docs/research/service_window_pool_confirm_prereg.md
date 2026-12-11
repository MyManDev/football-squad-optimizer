# Independent confirmation of the service window pool

## Population fixed before the run

Use the ordinary maximum-points service request for league 352490 in season 2026-27. For each of the three captures below, sort the captured league standings by numeric entry ID, select ordinals 6 through 10 and publish only ordinals. Each capture contains 15 members. Use each selected member's preceding-week picks, bank, free transfers and sale prices. Cross the five ordinals with horizons 3 and 5 and solver seeds 0, 17 and 29. This fixes 30 requests per capture and 90 distinct pairs of full and reduced solves.

| Gameweek | Captured decision | Published handoff fingerprint |
| ---: | --- | --- |
| 11 | `fpl-live-20261121T030214Z-3d3cac1a09b8` | `97cc7ccad1c649a380fc1164a1f90c6cfa82f299f6cb337d40ed77f6aad05bd9` |
| 13 | `fpl-live-20261201T020056Z-abde764d066b` | `9008b2b064b2c290951fad7ba21506e413a6727701c32d9487926534a4ce6ef1` |
| 14 | `fpl-live-20261205T030227Z-750d418e1ffd` | `94dc5a7124a16e05b6b215b8d2602bea41f786528dc92e17dc7258ffb12c73fd` |

The intersection with the 90 service keys published in #1620 is empty. That reading used gameweeks 9, 10 and 12, ordinals 1 through 5. The key is capture/gameweek, ordinal, horizon and seed. No alternative capture, manager, horizon or seed can replace a refusal. The first reading and its gate remain frozen.

## Execution

Use #1620's single-core timing producer at `4f79912e29e1b1f359054f71b32ccc67bffe0a6f` and #1621's trial implementation at `b65fefa36`. Only the sample selector, paired-arm recording and report change. Use the same machine, logical CPU 4, warm captured horizons, one solver worker, wall budgets and native primary, integer certificate, fallback and deterministic tie-break configuration for both arms. Run sequentially and retain one receipt per arm and key. Measure wall time around the same service solve, including pool selection. Capture loading and construction of the horizon happen before the clock starts. A completed request is never rerun for an improved witness or time. An infrastructure failure before a completed receipt can resume at the missing key and is recorded. A service refusal remains in the matrix and cannot establish equal returned plans.

## Three conditions for a pass

1. All 90 pairs return the same complete plan. Apply #1621's original comparisons to the reported and integer objectives, original full-pool tier sums, every weekly fifteen, transfers in/out, XI, ordered bench, captain/vice, chip, hit cost, bank and free transfers. Check the full ordered weekly records and their hashes as well.
2. On every pair, every primary or tie-break proof held by the control is held by the reduced arm. Use the same native witness, integer bound, status and certification checks as #1621. Count requests for which neither arm proves the tie-break as a descriptive reading.
3. The median reduced wall time across all 90 requests is at most half the median full wall time across the same 90 requests. For an eligible run with an unchanged pool or an abstention, use the full request's wall time in the paired gate and retain both raw times. Report eligible, applied and abstaining counts, and both per-window and pooled medians.

One failed condition ends the line. Report the aggregate counts and each failure's ordinal, week, window, seed, proof status and differing plan fields. A pass admits a separate default-off service change. Verify the public member answer bytes across both arms on all 180 cases from both readings before presenting that change. The phone-profile reading follows that proof and reports comparison against 60 seconds. Browser admission stays as published.

For the separate 180-pair byte check, capture the full validated UTF-8 envelope returned by `squadopt.platform.advice_worker.build_advice_compute` (the exact `bytes` served as `Response.content` by the advice GET and cache-hit POST). Compare the two bodies directly and record SHA-256 and byte lengths without publishing the underlying member data. Include every serialized property, capture generation timestamp, financial value, proof, model and diagnostic field the member receives. Only HTTP transport headers, polling/job messages and timing collected outside that body are excluded.

GitHub recorded creation of the registration branch at 2026-12-07T07:11:54Z for commit `590e14ff2566be1b0dd08fe5909797b5c313fb2f`. [The registration PR](https://github.com/MyManDev/football-squad-optimizer/pull/1624) opened at 2026-12-07T07:12:54Z. Both preceded the first timed request.
