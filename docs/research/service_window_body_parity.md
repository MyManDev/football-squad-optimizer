# Complete member response comparison for service windows

All 180 pairs returned the same bytes with the pool switch off and on. The original
weekly decisions matched their registered witnesses in both arms on all 180 pairs.
Each of GW9 through GW14 contributed 30 paired requests. The switch remains off.
The [public record](service_window_body_parity.json) gives both byte lengths and
SHA-256 digests for each ordinal, window and seed.

The [independent confirmation](https://github.com/MyManDev/football-squad-optimizer/pull/1632)
preceded this comparison. The complete service source for this reading is
`c4e1e9413e95a88d52e5735df876f8dec9b7bbdb`.

## Repeating the 180 comparisons

Use the repository's Python environment with the native service dependencies installed. The `--data` argument is the local directory holding the ordinary GW9–14 snapshots and matching handoffs for league 352490. The run reads the registered cohort by ascending entry and does not need a private cohort or a server.

From the checkout containing the published parity report, the following PowerShell command reruns the service comparison. Choose a free logical CPU that the local service can use. A fresh receipt directory gives an independent run. Each week can also be run as a separate invocation; its 30 receipts are disjoint.

```powershell
$service = '../service-parity-source'
git worktree add --detach $service c4e1e9413e95a88d52e5735df876f8dec9b7bbdb
$py = '.venv/Scripts/python.exe'
$script = 'experiments/replay_service_window_body_parity.py'
$manifest = 'docs/research/service_window_body_parity.json'
$data = (Resolve-Path 'data').Path
$receipts = '../service-parity-rerun'
foreach ($week in 9,10,11,12,13,14) {
    & $py $script replay --service-root $service --registered $manifest --data $data --week $week --cpu 4 --receipts $receipts
    if ($LASTEXITCODE) { throw "GW$week replay failed." }
}
& $py $script assemble --registered $manifest --receipts $receipts --out '../service-parity-rerun.json'
```

The two callbacks receive the same capture, handoff, job identity, planning window and seed. The run toggles the default-off constant in the pinned service and observes the target window's returned plan. The pinned timing instrument supplies the existing decision-witness encoding. The witness commitment covers the weeks in order, original tie ranks, reported objective and solver status; a separate check observes reduction application. The body comparison uses the complete bytes returned by `squadopt.platform.advice_worker.build_advice_compute` including its validated envelope and all fields its serializer emits. Each receipt records the equality of those two actual byte sequences, their independent lengths, SHA-256 and witness checks. No identity or time field is removed from the comparison. Off/on sharing a score does not establish a pass. The aggregate requires exactly the registered 180 coordinates, equality on every pair and a matching witness in both arms of every pair.

The published JSON is a sufficient input for `--registered`. To independently regenerate its commitments, use the original local pair receipts along with the published first and second readings.

```powershell
& $py $script prepare --first-record <service-checkout>/docs/research/service_window_pool_result.json --second-record <confirmation-checkout>/docs/research/service_window_pool_confirmation.json --first-baseline <first-baseline-receipts> --first-reduced <first-reduced-receipts> --second-baseline <confirmation-receipts>/baseline --second-reduced <confirmation-receipts>/reduced --out ../service-witnesses.json
```

The recorded source digests identify the two complete public readings. The raw inputs can be regenerated as described by those readings. Preparation verifies all 360 receipt identities and published weekly hashes, original tier sums, reported statuses and reduction evidence. The code pins the digest of the resulting 180 sets of witness commitments with their capture mapping. Assembly writes an explicit failing manifest for a body or witness mismatch and exits nonzero. Missing or invalid receipts also exit nonzero. The UTC field records assembly time. The default remains off.
