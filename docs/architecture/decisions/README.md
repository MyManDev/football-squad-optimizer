# Architecture decision records

Each record states one decision, the context and measurements it rested on, the options it
rejected and its consequences. A record is never renumbered or renamed: other documents cite
the files by path, and `tests/architecture/test_measurements_index.py` reads ADR 0003 by its
path. A later decision amends or supersedes an earlier one in a new record, which says so in
its header.

| ADR | Title | Date | Status | Amended by |
| --- | --- | --- | --- | --- |
| [0001](0001-modular-monolith.md) | One layered package, enforced by a linter | 2026-08-18 | Accepted | None |
| [0002](0002-contract-versioning.md) | Where contract versions and fingerprints live | 2026-08-18 | Accepted | None |
| [0003](0003-measurement-artifacts.md) | What a measurement artifact is, and where it lives | 2026-08-18 | Accepted | None |
| [0004](0004-cloudflare-pages-deployment.md) | Publish tested static artifacts with Cloudflare Pages | 2026-08-20 | Accepted | None |
| [0005](0005-persistence-boundaries.md) | Separate transactional metadata from analytical artifacts | 2026-08-20 | Accepted | None |
| [0006](0006-backend-hosting.md) | Host the advice backend beside Pages, not inside it | 2026-08-27 | Accepted | Amended in place on 2026-08-27, after the platform owner's review |
| [0007](0007-enterprise-transition.md) | Move the operational scripts into the installed package, in one change | 2026-09-10 | Accepted | None |
| [0008](0008-structure-investment.md) | Spend the structure budget on repetition and boundaries, not on renames | 2026-09-15 | Accepted | [0011](0011-storage-ports-and-platform-split.md) supersedes the deferral of M6, the `platform` split |
| [0009](0009-advice-backend-hosting-options.md) | Where the advice backend runs, five options compared for the owner's decision | 2026-09-25 | Proposed | None |
| [0010](0010-clean-architecture-rings-and-repository-layout.md) | Clean-architecture rings and the repository layout | 2026-10-13 | Accepted (owner, 2026-10-13) | [0011](0011-storage-ports-and-platform-split.md) amends two triggers of the deferred moves and answers open questions 1, 2 and 4 |
| [0011](0011-storage-ports-and-platform-split.md) | Storage ports, a named data vocabulary and the platform split by deployment unit | 2026-10-13 | Accepted (owner, 2026-10-13) | None |
| [0012](0012-fpl-forwarder.md) | The FPL forwarder, a separate Worker at /api/v1/fpl/* | 2026-11-01 | Accepted (İbo, 2026-11-01) | None |
| [0013](0013-deadline-reminders.md) | Deadline reminders by Web Push, with no accounts | 2026-11-07 | Accepted (owner, 2026-11-07) | None |
| [0014](0014-usage-measurement.md) | A usage record with no personal data, in Analytics Engine | 2026-11-09 | Proposed | [0015](0015-behaviour-measurement.md) adds version 2 events beside it; [0016](0016-usage-admin-views.md) adds a report route behind Cloudflare Access |
| [0015](0015-behaviour-measurement.md) | Clicks, scroll, speed, errors and arrivals in the usage record, still with no personal data | 2026-11-16 | Accepted (owner, 2026-11-16) | None |
| [0016](0016-usage-admin-views.md) | The usage record read inside the site, behind Cloudflare Access | 2026-11-16 | Accepted (owner, 2026-11-16) | None |
| [0017](0017-llmopt-own-key.md) | LLMOPT with the member's own model key, which the site never receives | 2026-11-17 | Accepted (owner, 2026-11-17) | None |
| [0018](0018-llmopt-run-budget.md) | One durable job and work budget per LLMOPT run | 2026-11-18 | Proposed | None |
| [0019](0019-llmopt-priority-budget.md) | Priority layers within one preference job | 2026-11-19 | Proposed | None |
| [0020](0020-llmopt-device-alternatives.md) | One-week device equivalence and Pareto transfer decisions | 2026-11-19 | Proposed | None |
| [0021](0021-llmopt-plan-context.md) | Content identities and bounded conversations about computed plans | 2026-11-19 | Proposed | None |
| [0022](0022-llmopt-transfer-packages.md) | Bounded transfer packages and three-week paths | 2026-11-19 | Accepted (owner, 2026-11-19) | None |
| [0023](0023-llmopt-verified-rule-repairs.md) | Offer a rule edit only after computing a feasible plan | 2026-11-20 | Proposed | None |
| [0024](0024-llmopt-release-control.md) | Select the planning workflow with one server setting | 2026-11-20 | Proposed | None |
| [0025](0025-expected-window-phase-work.md) | Admit expected-window search against measured remaining work | 2026-11-20 | Proposed | None |
| [0026](0026-one-week-state-rule.md) | One week-state rule for every web consumer | 2026-11-26 | Proposed | None |
| [0027](0027-forecast-level-repair.md) | The served forecast carries the defensive contribution term and returns removed appearances | 2026-12-05 | Proposed | None |

ADR 0004's own revisit condition led to ADR 0006, which keeps the static site and adds the
backend beside it. ADR 0010 builds on ADRs 0001 and 0008 and leaves their decisions standing.
ADR 0011 decides the remedies ADR 0010 deferred, and is the record ADR 0010 said the `platform`
split needs. ADR 0012 takes up the same-origin Worker ADR 0004 left as an option, with
the Pages site still static, and records the terms note the forwarder ships under.

## Decided without an ADR yet

These decisions are in force and recorded elsewhere. Each is a candidate for a retrospective
record.

| Decision | Date | Where it is recorded |
| --- | --- | --- |
| `develop` merges through a GitHub merge queue; the required checks also run on the `merge_group` event | 2026-09-26 | Pull request #867, `.github/workflows/ci.yml`, [branching](../branching.md) and the [deployment runbook](../../deployment_runbook.md) |
| Device-first computation and listed multi-league support: the member's browser solves the plan, and the leagues come from `config/leagues.json` | 2026-10-05 | Issues #978 and #981, the [device-plan contract](../../contracts/league_device_plan_v1.md) |

Product and operations decisions that are not architectural, such as the weekly operating
schedule and the strategy names, are kept in [docs/decisions.md](../../decisions.md).

## Adding a record

Take the next free number, name the file `NNNN-short-title.md`, and start it with the same
header fields as the records above: status, date, decider and related records. A record is
**proposed** until the decider accepts it. Add its row to this table in the same pull request.
