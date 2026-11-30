# Backend HTTP Boundary

The versioned HTTP surface above the application/runtime contracts. The transport-neutral
contract landed first; `squadopt.api` implements published-view reads and optional on-demand
advice routes. The default ASGI app serves the published views; advice needs injected stores,
submission services and a worker composition before it can compute anything.

Companion contracts:

- [`backend_api_v1`](../contracts/backend_api_v1.schema.json) defines normalized commands and
  service, run, and error responses.
- [`ui_view_v1`](../contracts/ui_view_v1.schema.json) remains the published season/gameweek
  view contract. League-member advice uses `provisional_league_ui_v1` documents and the
  separate advice-job resource.
- [`backend_jobs_v1`](../contracts/backend_jobs_v1.schema.json) defines the queued advice
  lifecycle; it is separate from the terminal operator-run response described below.
- [platform and runtime boundary](platform_runtime.md) defines execution and provenance.
- [ADR 0005](decisions/0005-persistence-boundaries.md) defines the future storage split.

## Dependency direction

```text
React / API client
        |
        v
HTTP adapter (`squadopt.api` / FastAPI)
        |
        v
platform runtime and query adapters
        |
        v
application public use cases and ui_view_v1
        |
        v
research engine
```

HTTP handlers may compose public `squadopt.platform` services. Platform code may consume public
`squadopt.application` commands and views. Neither layer may import private functions from
`scripts/` or reproduce prediction, optimization, planning, live-ledger, or evaluation logic.

FastAPI, Uvicorn, authentication, database drivers, queues, caches, and cloud SDKs remain
outside `application` and the research engine. FastAPI, Uvicorn, and the runtime JSON Schema
validator are in the optional `api` installation extra, so research-only users do not install
a web stack. Transport models continue to use the framework-neutral platform contracts rather
than a duplicate set of Pydantic response classes.

## Running the default published-view adapter

Install the optional dependencies and start the ASGI app from the repository root:

```console
python -m pip install -e ".[api]"
python -m uvicorn squadopt.api:app --host 127.0.0.1 --port 8000
```

`create_app(data_root=...)` is the deployment configuration seam. Its default is
`web/public/data`; the path is server-owned and can never be supplied by an HTTP request. The
file-backed adapter maps fixed routes to fixed relative filenames, resolves each target below
the configured root, rejects non-finite JSON, and validates the exact route-specific
`ui_view_v1` payload before returning it. Read responses use `Cache-Control: no-cache`.

The Cloudflare Pages deployment remains a static React deployment and does not run this Python
process. [ADR 0006](decisions/0006-backend-hosting.md) records the separate API/worker hosting
decision and durable shared-store requirements. That decision is not evidence that a deployment
is running. `create_app(allowed_origins=...)` implements explicit CORS allowlisting; an empty
tuple enables no cross-origin access and a wildcard is rejected.

## Composing the advice backend

`squadopt.api:app` is the module-level default: it serves published views and answers 503 on
every advice route, because `create_app()` defaults `advice_store` and `advice_submit` to
`None`. That default is deliberate and stays — an api built without a store must not present
an empty cache as a computed absence.

The deployment's app is the other half. `squadopt.platform.backend_runtime` is the composition
root: it reads the server's own environment, opens **one** store, and builds the queue, the
cache, the read store, the submission service and the capture context that the api and the
worker share. `squadopt.api.runtime` hands those to `create_app`. The split follows the layer
contract rather than taste — `api` sits above `platform`, so platform may not import the
FastAPI wiring, and whatever calls `create_app` has to live in `api`.

```console
uvicorn --factory squadopt.api.runtime:build_app --host 0.0.0.0 --port 8000
```

Configuration is entirely server-side; a request names a league, a member, a strategy and a
window, never a path.

| Variable | Required | Meaning |
| --- | --- | --- |
| `SQUADOPT_BACKEND_STORE_ROOT` | yes | the one shared ReadWrite mount; `jobs/` and `cache/` are derived from it |
| `SQUADOPT_BACKEND_SITE_DATA_ROOT` | yes | what ops publishes; the league tree the read side answers `connected` from |
| `SQUADOPT_BACKEND_SNAPSHOT_ROOT` | yes | captures; the most recent one is the current context |
| `SQUADOPT_BACKEND_HANDOFF_ROOT` | yes | projection handoffs, addressed by the capture's own season and gameweek |
| `SQUADOPT_BACKEND_ALLOWED_ORIGINS` | no | comma-separated CORS allowlist; a wildcard is refused |
| `SQUADOPT_BACKEND_SEASON` | no | override; otherwise inferred from the capture |
| `SQUADOPT_BACKEND_ARTIFACT_ROOT` | no | the repository's `artifacts/` directory; where the week's Top 100 export (`phase_b/`) and rotation table (`rotation/`) are found. Unset, neither switch is offered |
| `SQUADOPT_BACKEND_CLUB_NEWS_SOURCE` | no | the club-news fixture file or capture directory the rotation table was coded from; the manager's word needs this and the artifact root |
| `SQUADOPT_REPOSITORY_COMMIT` | in a container | part of every answer's identity; falls back to `git rev-parse` locally |

The backend answers only from a capture that has a **projection handoff** — the same handoff
the decision path reads. The opening gameweek's archive-panel route is deliberately not offered
here: a projection whose identity nobody can name has no business entering a cache key. No
capture, no handoff, or an unreadable one means no context, and no context means `/ready`
reports `capture_context: false` rather than the service answering from whatever it can find.

## What a queued job is for, and who computes it

`AdviceJob` carries three identities and every one is a one-way SHA-256 digest — `job_id`
names the record, `request_fingerprint` names the normalized request, `cache_key` names the
answer's address. Keeping them apart is what stops a cache serving one member another
member's plan, but it leaves a claimed job unable to say which member or strategy it was
asked about. A digest does not invert.

So the request travels *beside* the job. `AdviceSubmitService` writes one
`advice_job_spec_v1` record at the answer's own address before the job is enqueued — before,
never after, because a worker may claim the instant the record lands. The worker reads it
back by `job.cache_key`. Nothing about `backend_jobs_v1`, its schema, or the public job view
changes.

The spec also records the context the request was **accepted under**, which is what lets the
worker tell two situations apart:

- the capture it names is still the one this process answers from — compute;
- the deployment has moved to a newer capture — refuse with `CONTEXT_UNAVAILABLE`. Computing
  from today's inputs and filing the answer under yesterday's key would be silent corruption,
  and the member is better told to ask again.

A rival that the strategy ignores is dropped from the spec exactly as `advice_cache_key`
drops it before hashing. Requests that reach one address describe one question, or a
write-once store is right to refuse them.

`compute` returns the served document, and `generated_at_utc` is the **capture's** instant,
not the clock's. These bytes live at a content-addressed key whose immutability is checked on
every write, so a wall-clock field would make an honest recomputation — after a recovered
claim, say — indistinguishable from a determinism defect.
A recovered claim recomputes unless its answer is already cached; a first attempt always
computes and compares.

### The loop

```console
python -m squadopt.platform.advice_worker
```

Deployment configuration, the startup store probe, a local two-process run and the rollback
step are in the [advice backend runbook](../backend_runbook.md).

One computation at a time per worker: CP-SAT runs a single search worker by design and a
replica scales by replication (ADR 0006). An empty queue waits rather than spins. SIGTERM and
SIGINT are honoured *after* the job in hand finishes, so a container stop costs nobody their
solve. Abandoned claims are walked back periodically through the contract's own
`running -> queued` edge, which increments `attempt`. A retried attempt whose answer is
already in the cache (an earlier attempt finished it and lost only the job record) completes
from the cache at any attempt, without computing; otherwise, past `--max-attempts` (default 3)
the job is failed with `TOO_MANY_ATTEMPTS` rather than crash-looping. The claim's lease is 300
seconds against a measured 3.0–29.6 s *single* solve, and one member's plan is several
solves, so the claim is kept alive while the computation runs: `run_advice_worker_once`
refreshes it through `queue.heartbeat` on a background thread every `heartbeat_seconds`,
and the loop's default is a third of the lease.

Refusals the compute side reaches deliberately carry their own code (`CONTEXT_UNAVAILABLE`,
`REQUEST_UNREADABLE`, `TOO_MANY_ATTEMPTS`); an unexpected exception is still `ADVICE_FAILED`
with a sanitized message. Neither shape puts a traceback, a local path or a secret on a
public endpoint.

## Version and media type

Versioned routes live below `/api/v1`. JSON responses use `application/json`; UTF-8 is assumed.
The API version and a document's contract version are different:

- route version `v1` controls HTTP compatibility;
- `backend_api_v1` controls command/run/error document fields;
- `ui_view_v1` controls the published read payloads; no page reads them.

Breaking a document shape requires a new contract. Breaking route semantics requires a new
route version. Adding an optional endpoint without changing existing documents does neither.
One change of route semantics stays on `v1` as a recorded exception: the advice GETs' `204`
when nothing is stored ([the reasons](#implemented-advice-commands-and-jobs)).

## Read side

The published-view read side serves the same `ViewEnvelope` documents
that `python -m scripts.build_site` writes today; it does not wrap them in a second API envelope.

| Method and route | `ui_view_v1` payload | Meaning |
| --- | --- | --- |
| `GET /health` | `ApiServiceInfo`, not a view | Process is able to answer HTTP; no solver or external dependency call |
| `GET /api/v1/info` | `ApiServiceInfo`, not a view | Service and API contract identity |
| `GET /api/v1/seasons` | `SiteIndex` | Available seasons, gameweeks, and latest published decision |
| `GET /api/v1/seasons/{season}/status` | `StatusView` | Current operational status and recent run events |
| `GET /api/v1/seasons/{season}/league` | `LeagueView` | League comparison for the captured season |
| `GET /api/v1/seasons/{season}/ledger` | `LedgerView` | Recorded decisions and settled outcomes |
| `GET /api/v1/seasons/{season}/gameweeks/{gameweek}/recommendation` | `RecommendationView` | One frozen recommendation |
| `GET /api/v1/seasons/{season}/gameweeks/{gameweek}/pool` | `PoolView` | The projected player pool behind that recommendation |

The query adapter reads validated application views or their checked artifacts. It never sends
raw ledger files, snapshot payloads, arbitrary filesystem content, pandas records, NaN, or
provider credentials. A missing season/gameweek/view is `404`, not an empty success document.

Static JSON and HTTP must validate against the same `ui_view_v1` schema.

## Implemented advice commands and jobs

| Method and route | Meaning |
| --- | --- |
| `GET /api/v1/leagues/{league_id}` | Published league connection state |
| `GET /api/v1/leagues/{league_id}/capabilities` | `league_capabilities_v1`: strategies, windows, available switch inputs and each member's held chips |
| `GET /api/v1/leagues/{league_id}/entries/{entry_id}/advice` | Cache lookup for strategy, window, optional rival and switches: the cached answer (`200`), or `204` with no body when nothing is stored; never starts a solve |
| `POST /api/v1/leagues/{league_id}/entries/{entry_id}/advice` | Cached answer (`200`) or accepted job (`202`) |
| `GET /api/v1/advice-jobs/{job_id}` | `advice_job_view_v1`: queued, running, completed or failed, with the job's place in line, the documents it has solved and the workers busy ([the job view](#the-job-view)) |
| `GET /ready` | Injected readiness checks, or static data-root readiness in the default app |
| `GET /metrics` | Advice metrics when configured; otherwise `404` |

Advice routes return `503 ADVICE_BACKEND_DISABLED` when their required injected service is
absent. A missing current capture context is a readiness failure; a valid context with no
cached answer is a cache miss. These are different states.

A cache miss is an answer, not a refusal: both advice GETs, this one and
`GET /api/v1/public/leagues/{league_id}/entries/{entry_id}/advice`, answer it with `204` and
an empty body, and so does the public GET for a team whose inputs no POST has prepared yet.
A browser logs a `404` as a failed load, and the member pages read the store each time a
selection opens. Any other route that meets the same state, such as a POST that cannot
prepare a public team's inputs, still answers `404 NOT_COMPUTED`. The website reads `204`
and `404 NOT_COMPUTED` alike as not computed, so it works with a backend from before the
change.

Before that change both GETs answered a miss with `404 NOT_COMPUTED`, so the rule in
[Version and media type](#version-and-media-type) would put the `204` on a new route
version. It stays on `v1` as a deliberate exception. The website is the only browser client
of these GETs: a browser reads them only from an origin in `SQUADOPT_BACKEND_ALLOWED_ORIGINS`,
which names the website's origins. The website is released before the backend and reads
both answers alike. The two checks that tell a miss from a failure accept both answers too:
`scripts/release/vm_football_release.py`, which every release runs at its own commit (the
host's release service reads it from the release tag, and a release from the PC copies it over
for each step), and the live smoke (`web/e2e/live-smoke.spec.ts`). A copy of the website from before
the change, still open in a browser, reads the `204` as an answer it cannot read. The read
it makes as a selection opens ignores that, as it ignores any failed read; a read after a
finished job meets the `204` only when that job's answer cannot be found.

### The job view

`GET /api/v1/advice-jobs/{job_id}` answers `advice_job_view_v1`
(`AdviceSubmitService.public_job_view`). It names the fields it serves rather than serving the
stored `backend_jobs_v1` record, which carries the client's idempotency key and the worker's
failure text, and which does not change.

| Field | Value |
| --- | --- |
| `contract_version` | `advice_job_view_v1` |
| `job_id`, `status`, `created_at_utc`, `updated_at_utc`, `attempt` | As the job record has them; `status` is `queued`, `running`, `completed` or `failed` |
| `error_code` | A failed job's code (listed below); otherwise `null` |
| `queue_position` | Optional. While `queued`, how many queued jobs will be claimed before this one (0 when it is next); `null` in every other state, and while queued when the service could not read the queue |
| `progress` | Optional. While `running`, `{"done": d, "total": t}`: the documents this attempt has solved out of those it has to; `null` in every other state, while running until the attempt has recorded its first count, and on a poll that could not read the count |
| `workers` | Optional. `{"busy": b, "total": t}`: the workers alive now and how many of them hold a job; `null` when the service cannot read them |

The three optional fields came with #978 and did not change the version. A page that reads only
`job_id`, `status` and `error_code` reads what it did, and a page that knows the fields
(`adviceClient.ts`, `readJob`) treats each one as possibly absent, since an older service sends
none of them. This service always sends the three keys, `null` where a field does not apply.

- **The place in line** is counted on the claim order: oldest arrival first, the job id breaking
  ties (`queue_contracts.claim_order`, the key the queue's scan sorts by and `claim` takes the
  first queued job from). A waiting job's place only goes down, except by one when a worker dies
  and recovery puts its job back where it arrived, ahead of the jobs that came after it.
- **The count** is of documents, never of time, and no percentage is served. `total` is the
  asked document plus the documents it is priced or compared against that the cache does not
  hold when the attempt starts (`advice_menu.documents_to_solve`): one for most requests; two
  for a window or a rival week under a Top 100 setting, and for a rival window; three for a
  rival window under a setting. It is at least 1 and fixed for the attempt, and `done` only goes
  up. A solve is not divided further. The worker records the count in `jobs/<job_id>.progress`
  with the attempt it belongs to, under the queue's lock and after the same ownership check as
  the claim's heartbeat. Recovery removes it when it walks the job back, so the next attempt
  counts from 0, and the terminal cleanup removes it when the job finishes. A document another
  job puts in the cache after the count started is read rather than solved, so a job can finish
  short of its total; a finished job serves no count.
- **The workers** are counted from the heartbeat documents by the `/ready` rule (rewritten in the
  last 120 s). A worker is busy while its document names a job: from the start of its compute
  to the end of the round.

`queue_position` and `workers` come from the look `/ready` holds for 5 s
(`READINESS_RECHECK_SECONDS`), because the queue scan holds the queue's lock and every waiting
member polls; they can be up to 5 s older than `status`. `progress` is read on each poll.

The POST body contains `strategy`, `window`, optional `rival_entry_id`, and the two optional
switches of the member menu: `top100_weight` (one of 0, 5, 10, 20, 30, 40, 50; default 0) and
`managers_word` (boolean; default false), plus `chip` (null or `wildcard`, `freehit`,
`bboost`, `3xc`; default null). The GET takes the same fields as query parameters.
Unknown body keys are refused. A switch left off is left out of the request fingerprint, the
job spec and the cache key, so a plain request has the identities it had before the switches
existed. A switch turned on adds its value and the identity of the per-capture input it is
computed from to the cache key: the export's `table_sha256`, source captures and
`TOP100_PRICE_BASIS` for a setting; the rotation table's `table_sha256`, the source label and
`MANAGERS_WORD_RULE_VERSION` for the word. The job spec records the same mapping, and the
worker refuses a job whose recorded input is no longer the one it holds
(`SWITCH_INPUTS_CHANGED`) instead of filing one export's answer at another's address.

A chosen chip requires `saf-puan`, window 1, no rival, Top 100 at 0 and the word off.
Its name and `CHIP_CHOICE_BASIS` enter the switch identity; it needs no extra artifact.
Capabilities' `chips.held_by_entry` reads the current capture: a missing member key
means unknown history, while an empty list means no held chip. This read caches the capture's picks and rules per identity and never projects them.
An unreadable capture returns `NOT_READY`; unknown member history stays absent. `CHIP_HISTORY_UNKNOWN` or
`CHIP_NOT_HELD` refuses before queueing, and the worker validates the captured history
again. The existing chip solve stays unchanged; a solve failure remains `PLAN_NOT_FOUND`
with diagnostics confined to the operator log.

The combinations are the batch menu's: `saf-puan` at windows 1, 3 and 5; a rival strategy
(`ortak-koru`, `fark-yarat`) at 1, 3 and 5 with a rival; a Top 100 setting on any of them; the
manager's word on `saf-puan` window 1 only, alone or with a setting. The worker answers all of
them through `application/advice_menu.py::advise_menu_entry`, which calls the producers the
batch calls, and a plain request is `advise_entry` byte for byte. The switch inputs are found
under `SQUADOPT_BACKEND_ARTIFACT_ROOT` by the weekly run's own file names
(`platform/advice_switches.py`): the newest generated Top 100 export of the week that passes
`load_top100_counts` for the capture, and the rotation table named after the capture. A
capture without one refuses the switch with `TOP100_INPUTS_UNAVAILABLE` or
`MANAGERS_WORD_UNAVAILABLE` before any job exists.

An explicit
`Idempotency-Key` is supported; the advice submission service also handles its absence.
Reusing an explicit key with a different request conflicts. One API process serializes that key
check with the enqueue, so it holds for two requests sent at the same moment; two API processes
over one store do not share that lock, and at the same moment each can accept the key for a
different request. Equivalent open work is deduplicated,
and configured request buckets can reject excess submissions. The in-memory limiter is per API
process; replicas do not share it automatically.

`run_advice_worker_once` claims a job, calls an injected compute function, writes the immutable
cache entry and records completion or failure. The production compute function lives in
`squadopt.platform.advice_worker`: it reads the job's spec back, checks the capture it names
against the current capture context, and calls the public application advice service with the
captured picks, projection and rules. The worker loop (`advice_worker.py`), the capture-context
provider (`backend_runtime.CaptureContextProvider` over `capture_context.py`) and the one-store
composition (`backend_runtime.py`) are in the repository; what is not is a running deployment
of them, and the default `app = create_app()` deliberately does not assemble those services.

The API accepts window values 1, 3 and 5 at the transport boundary, and the capabilities route
says which of them each strategy computes. Strategy registration differs from executable
support; only wired constraints can produce a plan. The current public advice envelope
contains expected-point trade-offs, not member-facing probability claims.

The frontend's pages read the published static files. The member advice client optionally
uses `VITE_ADVICE_API_ORIGIN` and can fall back to the published static answer. The member page
renders returned advice and retains compute controls when published advice is absent.

Which selections may request a computation is decided in one place, the selection resolver in
`web/src/features/league/advice/adviceSelection.ts`, in one of two modes:

- **No origin configured (the static site).** `canComputeAdvice` mirrors `advise_entry`'s own
  refusals: pure points at any window, or a member strategy (`ortak-koru`, `fark-yarat`) at
  window 1 with a rival named, and only for a combination the published index lists with both
  switches off. The page makes no request to any service.
- **An origin configured.** The page reads `GET /api/v1/leagues/{league_id}/capabilities` once
  and the resolver adds a `computable` facet to the same selection: a strategy, window, rival,
  Top 100 setting or manager's word the capabilities allow can be chosen and computed even
  where the published tree has no file for it. A published file is still shown at once with no
  request. The request names a switch only when it is on (`top100_weight`, `managers_word`),
  so a plain request is byte for byte what it was. A chosen chip stays published-only. The
  contract names no windows per switch, so the web applies the service's two rules itself: a
  setting wherever the plan may be asked, the word on the one-week pure-points plan only.

Capabilities that fail to load, fail validation, or name another league, season, gameweek or
`capture_snapshot_id` than the squad on screen are no capabilities: the page keeps to the
published tree and says nothing about a mismatch, and on another capture the compute button is
disabled. To see a mismatch, compare `capture_snapshot_id` in the capabilities document with
`source_snapshot_id` in a member's squad document. `/ready` cannot show it: its
`league_tree_matches_capture` compares season and gameweek only. The client sends an
`Idempotency-Key` per click, keeps the job id in `sessionStorage` so a reload resumes the wait,
waits 3, 6 and 10 minutes for windows 1, 3 and 5, and turns the error codes below into
sentences; a code it does not know gets a general sentence, and the service's `message` is never
shown. The legacy play modes are displayed from the published tree only and are not aliases for
the member strategies.

Advice responses must match the selected league, member, mode, window and displayed season/week.
A refreshed squad invalidates earlier jobs and results. Request rejections are not turned into
successful static computations. Enabling an origin still requires a deployment of the worker
and capture-context assembly described above.

## Planned operator HTTP commands

The routes below describe the operator-command design; they are not implemented HTTP routes
in the current `create_app`. The corresponding application/runtime operations remain callable
through their existing entry points. The remainder of this section describes the planned
operator request and terminal-run contracts, not the implemented advice-job resource above.

| Method and route | Operation |
| --- | --- |
| `POST /api/v1/seasons/{season}/gameweeks/{gameweek}/decide` | `gameweek.decide` |
| `POST /api/v1/seasons/{season}/gameweeks/{gameweek}/settle` | `gameweek.settle` |
| `POST /api/v1/seasons/{season}/tick` | `season.tick` |
| `GET /api/v1/runs/{run_id}` | retrieve the terminal `ApiRunResponse` |

Every write requires an `Idempotency-Key` header. The HTTP adapter combines that header, route
parameters, and the JSON body into an `ApiCommandRequest`. This normalized object is what gets
fingerprinted and registered; clients do not post it wholesale as a request body.

The JSON bodies contain only client choices:

- decide: optional `snapshot_id`, `projection_artifact_id`, and `chip`, plus explicit
  `mode` (`live` or `replay`);
- settle: optional `snapshot_id`;
- tick: `dry_run` only.

The server injects workspace roots, ledger roots, repository commit, promoted component
versions, clock, capture adapter, and credentials. No request accepts `snapshot_root`,
`ledger_root`, `archive_root`, a local projection path, a bucket URL, or any other server path.
An in-season projection is selected by registered artifact identity and checksum, never by an
arbitrary path supplied over HTTP.

The API calls the same `DecideRequest`, `SettleRequest`, `TickRequest`, and `RuntimeRunner` path
as the CLI after resolving those server-owned dependencies. HTTP handlers do not import or call
the solver directly.

## Request identity and concurrency

`ApiCommandRequest.request_fingerprint` covers the contract version, operation, route identity,
and every client choice. It excludes `Idempotency-Key`:

- same key + same fingerprint returns the original run/result;
- same key + different fingerprint returns `409 STATE_CONFLICT`;
- different key + same fingerprint is a distinct attempt and may receive another `run_id`;
- replay mode requires an explicit immutable `snapshot_id`.

The first synchronous implementation may execute in the HTTP process. Before more than one
writer exists, write operations need a `(season, gameweek)` lock. A second conflicting command
returns `409`; it does not race the ledger. PostgreSQL advisory locks or a queue are later
adapter choices, not part of `backend_api_v1`.

## Run response

A started command returns `ApiRunResponse`. It carries both identities that operators need:

- `run_id` identifies this attempt;
- `request_fingerprint` identifies the normalized client request;
- `reproducibility_fingerprint` identifies code, configuration, inputs, component versions,
  and deterministic seed;
- `output_artifact_ids` binds the response to registered lineage.

The response is terminal in v1: `completed` or `failed`. A future queue needs a separately
versioned job resource for `queued` and `running`; those states are not added speculatively.
A completed response may contain a small JSON-native result. Readable recommendations remain
`ui_view_v1`, and large results remain artifacts rather than being embedded in HTTP.

## Error contract

Errors are safe public values, never raw exception representations. `ApiError` contains a stable
uppercase `code`, a human-readable `message`, optional `run_id`, and JSON-native `details`.
It must not contain a traceback, local path, SQL text, secret, raw provider response, or solver
debug dump.

| HTTP | Stable code | Use |
| ---: | --- | --- |
| 400 | `BAD_REQUEST` | Malformed JSON, header, or route value |
| 401 | `UNAUTHORIZED` | Reserved until authentication exists |
| 404 | `NOT_FOUND` | Requested season, gameweek, run, or artifact is absent |
| 409 | `STATE_CONFLICT` | Idempotency mismatch, duplicate mutation, or active lock |
| 422 | `VALIDATION_FAILED` | Structurally valid request rejected by an application contract |
| 500 | `INTERNAL_ERROR` | Unexpected failure; public message is sanitized |

The advice routes add their own codes:

| HTTP | Stable code | Use |
| ---: | --- | --- |
| 404 | `LEAGUE_NOT_CONNECTED`, `UNKNOWN_ENTRY`, `UNKNOWN_STRATEGY`, `NOT_COMPUTED` | The league, member or strategy is not served here, or a route other than the advice GET met an address with nothing cached (the GET answers that with `204` and no body) |
| 409 | `IDEMPOTENCY_CONFLICT` | One `Idempotency-Key` reused for a different request |
| 409 | `REQUEST_CONFLICT` | The address already records a different request; a defect, logged |
| 413 | `PAYLOAD_TOO_LARGE` | The POST body is over 4096 bytes (`ADVICE_BODY_MAX_BYTES`); it is refused before it is parsed |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | The POST's `Content-Type` is not `application/json` (parameters such as `charset` are allowed). A cross-site form's `text/plain` POST needs no preflight, so this is what keeps it from filing a job |
| 422 | `VALIDATION_FAILED` | Malformed body, query or `Idempotency-Key`; a malformed key spends no rate-limit token. The body's `strategy` must match the query's pattern, `^[a-z][a-z0-9._-]{0,63}$` |
| 422 | `UNSUPPORTED_ADVICE_REQUEST` | A strategy, window, rival, chip or switch combination the menu does not offer, or a kept player the member does not hold in the capture, an avoided player outside the capture's roster, or named players for a member whose captured squad cannot be read. GET and POST refuse these alike, before a token is spent |
| 422 | `DEADLINE_PASSED` | The resolved capture's gameweek has closed. New work is refused before the spec or job is written; cached answers and existing open-job replays remain available. `error.details.public_reason` carries English and Turkish sentences |
| 422 | `TOP100_INPUTS_UNAVAILABLE` | A Top 100 setting was asked for and the current capture has no usable export |
| 422 | `MANAGERS_WORD_UNAVAILABLE` | The manager's word was asked for and the current capture has no coded club news |
| 422 | `CHIP_HISTORY_UNKNOWN` | The capture cannot establish which chips the member holds |
| 422 | `CHIP_NOT_HELD` | The member cannot play the requested chip this gameweek |
| 429 | `RATE_LIMITED` | Request budget exhausted; `Retry-After` carries the limiter's window in seconds. Only a request that needs work is charged: a POST the cache already answers spends no token. The client address's bucket (IPv4 by address, IPv6 by /64) is charged on every miss; the (capture, entry) bucket only when a new job is admitted, never for joining an open job or for an `OPEN_JOB_LIMITED` refusal |
| 429 | `OPEN_JOB_LIMITED` | This client address (an IPv6 client by its /64) already owns the allowed open jobs; wait for one to finish. `error.details.public_reason` carries English and Turkish sentences, with no estimated wait |
| 503 | `NOT_READY` | No capture context, the published league tree is for another week than the capture (the message names both), the store probe is failing, or the queue lock stayed busy (then with `Retry-After`) |
| 503 | `QUEUE_UNAVAILABLE` | A queue write was refused; nothing was accepted, with `Retry-After` |
| 503 | `QUEUE_INTEGRITY_ERROR` | A stored job record cannot be trusted |
| 503 | `ADVICE_BACKEND_DISABLED` | The app was built without the advice services |

`Retry-After` is listed in `Access-Control-Expose-Headers` for the allowed origins, so a
page on another origin can read how long a 429 or a 503 asked it to wait.

`SQUADOPT_BACKEND_MAX_OPEN_JOBS_PER_CLIENT` defaults to four queued plus running jobs
per client address **per API process**. The current deployment uses one API process;
the six compute workers never admit jobs, and `containerapp.yaml` pins one replica.
Multiple API processes each have their own cap: two processes can admit eight jobs
from one address at the default setting, even with a shared store.
Ownership lives only in this API process's memory and is forgotten on restart; no
client address is written to a job, spec, log or metric. Completed, failed and missing
owned jobs release their slots at the next admission, reading only owned job IDs.
Failed preparation or publication removes the reservation immediately. Cache hits, idempotency replays and dedup
do not consume slots or meet this cap. The request-rate limiter charges the client address's
bucket on every cache miss, before deduplication or a cap refusal; the member's (capture,
entry) bucket is shared by every client, so it is charged only when a new job is admitted.
Idle buckets are dropped once their window has passed. A household sharing one address, or a member quickly
changing selections, can meet the cap; server-side cancellation is not provided.
`advice_open_job_refused_total` starts at zero in the API role and counts these refusals.
`advice_deadline_refused_total` also starts at zero in the API role; `scripts/backend_status.py` prints it as `Deadline refusals (API)` so refusals behind the page's deadline notice remain visible to the operator.

A failed job carries one of these codes in the public job view: `TOO_MANY_ATTEMPTS`,
`REQUEST_UNREADABLE` (the spec is missing or malformed), `CONTEXT_UNAVAILABLE`,
`ENTRY_NOT_IN_CAPTURE` (the member or the rival is listed but the capture holds no squad for
them), `TOP100_INPUTS_UNAVAILABLE`, `MANAGERS_WORD_UNAVAILABLE`, `SWITCH_INPUTS_CHANGED`,
`CHIP_HISTORY_UNKNOWN`, `CHIP_NOT_HELD`, `MANAGERS_WORD_NOT_SOLVED`, `PLAN_NOT_FOUND`, `DETERMINISM_DEFECT`, or `ADVICE_FAILED` for
anything else.

| Job error code | Use |
| --- | --- |
| `PLAN_NOT_FOUND` | The planner found no plan for this selection from this capture. A member-level outcome, not a fault. The job record carries this code and one plain sentence; the planner's own text (deterministic time, gaps, player ids) goes to the worker's log as the `detail` of `advice_job_refused` and is never served |
| `MANAGERS_WORD_NOT_SOLVED` | The word was asked for together with a Top 100 setting, the capture has the club news, and this one member's plan under both could not be produced. A member-level outcome, distinct from `MANAGERS_WORD_UNAVAILABLE` (no input at all, refused before a job exists); the same request without the word still answers |

An error before a run starts uses `ApiErrorResponse`. A failure after a run starts uses a failed
`ApiRunResponse`, and the nested error must carry the same `run_id`. A solver reporting no
feasible solution is not automatically an infrastructure `500`; the application adapter maps
it according to the domain result it actually received.

## Deliberately absent from v1

- no user or authentication domain;
- no PostgreSQL, ORM, or migration runtime, and no Redis: the queue, the cache and the worker
  are the file-backed ones on the shared store of ADR 0006, and the only job status is the
  `backend_jobs_v1` advice-job resource above;
- no arbitrary optimization/research endpoint;
- no upload endpoint for raw snapshots or model artifacts;
- no browser call directly to the upstream FPL API;
- no CORS wildcard or public command endpoint by default.

These features require their own contracts, tests, and operational decisions. They are not
implicit consequences of adding FastAPI.

## Read-only implementation guarantees

The FastAPI implementation demonstrates:

1. API dependencies are optional and do not enter the core dependency set.
2. `/health` and `/api/v1/info` return schema-valid `ApiServiceInfo` without touching the solver.
3. At least one read route returns the exact schema-valid `ui_view_v1` document produced by the
   application read side.
4. Import boundaries prevent HTTP code from reaching optimization, prediction, planning,
   scenarios, or private scripts directly.
5. Test clients exercise success, missing-resource, invalid-route, and sanitized-error paths.
