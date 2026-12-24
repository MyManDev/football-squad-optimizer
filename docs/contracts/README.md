# Contracts

The versioned shapes that cross a boundary: the documents the weekly run publishes for the
website, the advice API's requests, answers and jobs, the documents the FPL forwarder answers
with, the run records of the installed CLI, and the notes that define a contract in prose. A contract's version is part of its name
(`ui_view_v1`) and of every document that carries it (`contract_version`).

## Rules

- **A version changes only when the meaning changes**, in a pull request that says so; renaming
  a field or changing what a value means is a version change even when it looks cosmetic
  ([ADR 0002](../architecture/decisions/0002-contract-versioning.md), decision 5). A shared
  version identity is declared once, in `squadopt.contracts` or in the module that owns the
  contract.
- **A generated schema is changed in code, not here.** Twelve of the schemas below are written
  by a Python function, and a unit test requires the committed file to equal that function's
  output, so an edit made only to the file fails the test. Change the function, then regenerate
  the file from it.
- **Nothing here moves.** Tests read these files by path, `npm run gen:types` in `web/` reads
  `ui_view_v1.schema.json` by path, the schema writers default to these paths, the website's
  test support imports `honesty_words.json` directly, and the backend restart
  (`scripts/release/restart_backend.ps1`) refuses, unless `-Force`, when `docs/contracts`
  differs from the live `site-*` release.

No module of the package reads a schema from this folder when it runs. The validators the API
runs are built from the same Python functions. The published site carries its own copies of
the `ui_view_v1`, `live_score_v1`, `fixtures_v1` and `forecast_record_v1` schemas under `data/schema/`, which
`src/squadopt/application/site.py` writes from those functions, and the settled publication
checks a candidate against the copies the accepted site carries.

Rival selections (`ortak-koru` and `fark-yarat`) are read-only history. The advice,
stored request, job and weekly history schemas keep their original shapes so an earlier
answer, request fingerprint, job or recorded plan can still be read. New GET and POST
advice requests for either selection return HTTP 422 with `UNSUPPORTED_ADVICE_REQUEST`.

The archived `llmopt_intent_v1.schema.json` describes replies accepted by the retired chat routes.

## Generated schemas

| File | Written by | Read by | Test that holds the file to the code |
| --- | --- | --- | --- |
| `llmopt_plans_v1.schema.json` | `plan_conversation_schema()` in `src/squadopt/contracts/llmopt_plans.py` | [Computed-plan conversation](llmopt_plans_v1.md) | `tests/unit/test_llmopt_plan_context.py` |
| `llmopt_device_v1.schema.json` | `device_extension_schema()` in `src/squadopt/contracts/llmopt_device.py` | [Private worker and device advice extensions](llmopt_device_v1.md) | `tests/unit/test_llmopt_device_contract.py` |
| `llmopt_priority_program_v1.schema.json` | `priority_program_schema()` in `src/squadopt/contracts/priority_preferences.py` | [Priority program](llmopt_priority_program_v1.md), contained in one preference job | `tests/unit/test_priority_preferences.py`, `tests/unit/test_llmopt_preference_bundle.py` |
| `llmopt_preference_bundle_v1.schema.json` | `preference_bundle_schema()` in `src/squadopt/contracts/preference_bundle.py` | [One preference execution](llmopt_preference_bundle_v1.md), immutable after main admission | `tests/unit/test_llmopt_preference_bundle.py` |
| `llmopt_preference_result_v1.schema.json`, `llmopt_priority_result_v1.schema.json` | Result generators in `src/squadopt/contracts/preference_bundle.py` | Computed components, completed layers and signed total cost | `tests/unit/test_llmopt_preference_bundle.py`, `preferenceExecution.test.ts` |
| `llmopt_run_v1.schema.json` | `run_reference_schema()` in `src/squadopt/contracts/llmopt_run.py` | Advice POST validation and durable admission; [lifecycle](llmopt_run_v1.md) | `tests/unit/test_llmopt_work_budget.py`, `tests/unit/test_api_advice_post.py` |
| `llmopt_run_ledger_v2.schema.json` | `run_ledger_schema()` in `src/squadopt/contracts/llmopt_run.py` | Internal capture retirement, bounded cancellations and anonymous consumer ownership | `tests/unit/test_llmopt_run_retention.py`, `tests/unit/test_llmopt_legacy_join.py` |
| `backend_jobs_v2.schema.json` | `backend_jobs_schema("backend_jobs_v2")` in `src/squadopt/platform/jobs_contract.py` | Run-owned jobs; V1 remains unchanged | `tests/unit/test_llmopt_work_budget.py`, `tests/unit/test_api_advice_post.py` |
| `advice_read_v1.schema.json` | `advice_read_schema()` in `src/squadopt/platform/advice_documents.py` | The advice validator in the same module; the website's runtime counterpart, `web/src/features/league/advice/adviceShape.ts` | `tests/unit/test_api_advice_routes.py` |
| `artifact_record_v1.schema.json` | `artifact_record_schema()` in `src/squadopt/platform/artifacts.py` | The artifact registry of the installed CLI | `tests/unit/test_platform_artifact_registry.py` |
| `backend_api_v1.schema.json` | `backend_api_schema()` in `src/squadopt/platform/api_contract.py` | The HTTP API's request and response documents | `tests/unit/test_backend_api_contract.py` |
| `backend_jobs_v1.schema.json` | `backend_jobs_schema()` in `src/squadopt/platform/jobs_contract.py` | The advice queue's job records | `tests/unit/test_jobs_contract.py` |
| `chip_forecast_v1.schema.json` | `chip_forecast_schema()` in `src/squadopt/application/chip_forecast.py` | A member's chip forecast in the league views; no page reads it | `tests/unit/test_chip_forecast.py` |
| `fixtures_v1.schema.json` | `fixtures_schema()` in `src/squadopt/application/fixtures_view.py` | The fixture list page, `web/src/features/fixtures/types.ts` | `tests/unit/test_application_fixtures_view.py` |
| `forecast_record_v1.schema.json` | `forecast_record_schema()` in `src/squadopt/application/forecast_record.py` | [Forecast record](forecast_record_v1.md): the season's published forecasts beside what the players scored. Read by the forecast tab of Lig Röntgeni, `web/src/features/league/xray/forecastRecord.ts` | `tests/unit/test_application_forecast_record.py`, `tests/unit/test_backfill_forecast_record.py` |
| `league_capabilities_v1.schema.json` | `league_capabilities_schema()` in `src/squadopt/platform/advice_documents.py` | The capabilities validator in the same module; `web/src/features/league/advice/adviceCapabilities.test.ts` | `tests/unit/test_api_advice_switches.py` |
| `league_state_v1.schema.json` | `league_state_schema()` in `src/squadopt/platform/advice_documents.py` | The league state validator in the same module | `tests/unit/test_api_advice_routes.py` |
| `live_score_v1.schema.json` | `live_score_schema()` in `src/squadopt/application/live_score.py` | Published; no page reads it | `tests/unit/test_application_live_score.py` |
| `run_manifest_v1.schema.json` | `run_manifest_schema()` in `src/squadopt/platform/manifest.py` | The run manifests of the installed CLI | `tests/unit/test_platform_run_context.py` |
| `ui_view_v1.schema.json` | `ui_view_schema()` in `src/squadopt/application/contract.py` | The season site's views. Published; no page reads them. `npm run gen:types` generates `web/src/data/schema.ts` from it | `tests/unit/test_application_views.py` |
| `weekly_suggestion_history_v1.schema.json` | `history_schema()` in `src/squadopt/platform/history_documents.py` | The recorded weekly history that `src/squadopt/application/weekly_suggestion_eval.py` produces | `tests/unit/test_recorded_plan_history.py` |

## Hand-written schemas and contract notes

These are written by hand, and the tests beside each one hold its producer or its examples to
it.

| File | Contract | Producer or subject | Tests |
| --- | --- | --- | --- |
| `advice_job_view_v2.schema.json`, [run lifecycle](llmopt_run_v1.md) | Run-owned public job views, including terminal cancellation | `AdviceSubmitService.public_job_view` | `tests/unit/test_api_advice_post.py::test_run_owned_public_job_views_conform_in_every_lifecycle_state` |
| [member_baseline_record_v1.md](member_baseline_record_v1.md) | One independent server baseline per entry and capture, shared by tracked leagues | `src/squadopt/application/advice_record.py`, `src/squadopt/application/league_publication.py` | `tests/unit/test_tracked_baselines.py`, `tests/unit/test_advice_record.py` |
| `league_member_movement_v1.schema.json` | A member's captured rank movement in the league views | `src/squadopt/application/league_views.py` | `tests/unit/test_league_views.py` |
| `member_week_horizon_v1.md`, `member_week_horizon_v1.schema.json` | The optional `series-horizon.json` beside a league's scoreboard; published, no page reads it | `src/squadopt/application/weekly_suggestion_eval.py` | `tests/unit/test_member_week_horizon_contract.py`, `tests/unit/test_weekly_suggestion_eval.py` |
| `scoreboard_comparisons_v1.md`, `scoreboard_comparisons_v1.schema.json` | The `comparisons` extension of each scoreboard gameweek | `src/squadopt/application/scoreboard.py` | `tests/unit/test_build_scoreboard.py`, `tests/unit/test_scoreboard_basis.py` |
| [`push_subscription_v1.md`](push_subscription_v1.md), `push_subscription_v1.schema.json`, `push_subscription_v1.examples.json` | A browser's request to be reminded three hours before each deadline, and where it asks, told of its squad's news: its Push API subscription, language and page (ADR 0013) | `workers/deadline-push/src/rules.js` reads it; `web/src/features/reminder/deadlineReminder.ts` sends it | `workers/deadline-push/test/rules.test.mjs`, `web/src/features/reminder/deadlineReminder.test.ts` |
| [`advice_job_view_v1.md`](advice_job_view_v1.md), `advice_job_view_v1.examples.json` | An advice job as the page reads it while a member waits, with its place in line, its progress and the workers (#978) | `AdviceSubmitService.public_job_view` in `src/squadopt/platform/advice_submit.py` | `tests/unit/test_api_advice_post.py` |
| [`week_live_v1.md`](week_live_v1.md), `week_live_v1.schema.json`, `week_live_v1.examples.json` | A member's gameweek live inputs and their display calculation (#1008) | The committed examples; `scripts/export_official_scoring_vectors.py` writes its synthetic weeks in this shape; the FPL forwarder's live route serves it without member blocks (#980) | `tests/unit/test_week_live_contract.py`, `workers/fpl-proxy/test/worker.test.mjs` |
| [`week_matches_v1.md`](week_matches_v1.md), `week_matches_v1.schema.json`, `week_matches_v1.examples.json` | The live week's activity view with each fixture's score, minute and state, for the LIVE page's rows | `workers/fpl-proxy/src/proxy.js` (`liveMatchesDocument`), which its node tests hold to the schema | `tests/unit/test_week_matches_contract.py`, `workers/fpl-proxy/test/activity.test.mjs`, `workers/fpl-proxy/test/worker.test.mjs` |
| [`fpl_league_standings_v1.md`](fpl_league_standings_v1.md), `fpl_league_standings_v1.schema.json`, `fpl_league_standings_v1.examples.json` | One page of a classic league as the FPL forwarder serves it (#980) | `workers/fpl-proxy/src/proxy.js` (`standingsDocument`), which its node tests hold to the examples | `workers/fpl-proxy/test/worker.test.mjs`, `tests/unit/test_fpl_forwarder_contracts.py` |
| [`fpl_entry_bundle_v1.md`](fpl_entry_bundle_v1.md), `fpl_entry_bundle_v1.schema.json`, `fpl_entry_bundle_v1.examples.json` | One entry's documents for the device, and its current week, as the FPL forwarder serves them (#980) | `workers/fpl-proxy/src/worker.js` and `proxy.js`, which its node tests hold to the examples | `workers/fpl-proxy/test/worker.test.mjs`, `tests/unit/test_fpl_forwarder_contracts.py` |
| [`fpl_entry_season_v1.md`](fpl_entry_season_v1.md), `fpl_entry_season_v1.schema.json`, `fpl_entry_season_v1.examples.json` | One entry's season to date (weekly points, totals, ranks, transfers, bank, chips) as the FPL forwarder serves it, for a league the site does not publish | `workers/fpl-proxy/src/proxy.js` (`seasonDocument`), which its node tests hold to the example | `workers/fpl-proxy/test/worker.test.mjs`, `tests/unit/test_fpl_forwarder_contracts.py` |
| [`fpl_entry_seasons_v1.md`](fpl_entry_seasons_v1.md), `fpl_entry_seasons_v1.schema.json`, `fpl_entry_seasons_v1.examples.json` | Up to ten entries' seasons in one answer, so a league's board reads its members a few requests at a time | `workers/fpl-proxy/src/worker.js` (`seasons`) and `proxy.js` (`seasonsDocument`), which its node tests hold to the example | `workers/fpl-proxy/test/worker.test.mjs`, `tests/unit/test_fpl_forwarder_contracts.py` |
| [`fpl_week_squads_v1.md`](fpl_week_squads_v1.md), `fpl_week_squads_v1.schema.json`, `fpl_week_squads_v1.examples.json` | Up to ten entries' squads of one started week in one answer, so Lig Röntgeni reads a league's squads a few requests at a time | `workers/fpl-proxy/src/worker.js` (`squads`) and `proxy.js` (`squadsDocument`, `picksPart`), which its node tests hold to the example | `workers/fpl-proxy/test/worker.test.mjs`, `tests/unit/test_fpl_forwarder_contracts.py` |
| [`fpl_events_v1.md`](fpl_events_v1.md), `fpl_events_v1.schema.json`, `fpl_events_v1.examples.json` | Each gameweek's state and the game's average and highest score, read from the bootstrap | `workers/fpl-proxy/src/proxy.js` (`eventsDocument`), which its node tests hold to the example | `workers/fpl-proxy/test/worker.test.mjs`, `tests/unit/test_fpl_forwarder_contracts.py` |
| [`fpl_players_v1.md`](fpl_players_v1.md), `fpl_players_v1.schema.json`, `fpl_players_v1.examples.json` | Every player's status, stated chance of playing, news line and price, read from the bootstrap on the visitor's request, so a page shows what changed since the weekly run | `workers/fpl-proxy/src/proxy.js` (`playersDocument`), which its node tests hold to the example | `workers/fpl-proxy/test/proxy.test.mjs`, `workers/fpl-proxy/test/worker.test.mjs`, `tests/unit/test_fpl_forwarder_contracts.py` |
| [`fpl_h2h_standings_v1.md`](fpl_h2h_standings_v1.md), `fpl_h2h_standings_v1.schema.json`, `fpl_h2h_standings_v1.examples.json` | One page of a head-to-head league's table (record, head-to-head points, points for) as the forwarder serves it | `workers/fpl-proxy/src/proxy.js` (`h2hStandingsDocument`), which its node tests hold to the example | `workers/fpl-proxy/test/worker.test.mjs`, `tests/unit/test_fpl_forwarder_contracts.py` |
| [`fpl_h2h_matches_v1.md`](fpl_h2h_matches_v1.md), `fpl_h2h_matches_v1.schema.json`, `fpl_h2h_matches_v1.examples.json` | One gameweek's pairings of a head-to-head league, both sides' points and the winner, as the forwarder serves them | `workers/fpl-proxy/src/proxy.js` (`h2hMatchesDocument`), which its node tests hold to the example | `workers/fpl-proxy/test/worker.test.mjs`, `tests/unit/test_fpl_forwarder_contracts.py` |
| `league_device_plan_v1.md` | What a member's own browser needs to solve the one-week plan | `src/squadopt/application/device_plan.py`; solved by `web/src/features/league/device/`; `scripts/add_device_plan_inputs.py` and `scripts/export_device_plan_fixture.py` | `tests/unit/test_device_plan.py`, `tests/unit/test_device_plan_fixture.py`, `tests/unit/test_add_device_plan_inputs.py` |
| [`player_figures_v1.md`](player_figures_v1.md), `player_figures_v1.schema.json` | The game's own season points and ownership share for each player of a capture, beside its device-plan table | `src/squadopt/application/player_figures.py`; read by `web/src/features/league/xray/playerFigures.ts` | `tests/unit/test_player_figures.py`, `web/src/features/league/xray/playerFigures.test.ts` |
| `league_publication_identity_v1.md` | The record that binds a league's members and retained history as one publication | `src/squadopt/contracts/league_publication_identity.py` | `tests/unit/test_league_publication_identity.py` |
| [`half_time_report_v1.md`](half_time_report_v1.md) | A league's half-time report: each member's first half in a few figures, and the league's awards | `src/squadopt/application/half_time_report.py`, built by `scripts/build_half_time_report.py`; read by `web/src/features/league/halfTime/` | `tests/unit/test_half_time_report.py`, `web/src/features/league/halfTime/report.test.ts` |
| [`requested_advice_export_v1.md`](requested_advice_export_v1.md) | Completed pre-deadline server answers and their separate weekly product history | `scripts/export_requested_history.py`, `scripts/build_requested_history.py`; `src/squadopt/platform/requested_suggestion_history.py` | `tests/unit/test_requested_history_export.py`, `tests/unit/test_requested_suggestion_history.py` |
| `football_point_accounting_v1.md` | Raw football point accounting for explicitly supplied moments (#1070) | `src/squadopt/contracts/football_point_accounting.py` | `tests/unit/test_football_point_accounting.py`, `tests/unit/test_football_point_accounting_native.py` |

## Word lists

| File | What it holds | Read by |
| --- | --- | --- |
| `honesty_words.json` | The plain-string honesty stems shared by the website and the package | `scripts/generate_honesty_stems.py`, which writes `src/squadopt/contracts/honesty_stems.py`; `web/src/testSupport/honesty.ts`; `tests/unit/test_honesty_words.py` |
| `quote_withheld_corpus.json` | A test corpus for the honesty words | `tests/unit/test_honesty_words.py`; `web/src/testSupport/honesty.test.ts` |
