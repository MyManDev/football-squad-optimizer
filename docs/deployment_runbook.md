# Static site deployment runbook

Cloudflare Pages publishes only the static `web/dist` artifact produced by the successful
`web (node 22)` CI job. The deployment workflow downloads those already-tested bytes and never
rebuilds them. It does **not** host the FastAPI application in `src/squadopt/api`; the backend
runs beside Pages, not inside it. Today it runs on the owner's Windows PC behind the
`squadopt-api` Cloudflare Tunnel ([backend_free_hosting.md](backend_free_hosting.md)). The
hosted topology [ADR 0006](architecture/decisions/0006-backend-hosting.md) chose and the
`deploy/compose.yaml` startup describe a host that is not in use. The backend has its own
runbook, [backend_runbook.md](backend_runbook.md).

The current site fits the Cloudflare Pages Free plan. Static asset requests are free and
unlimited; the operating budget assumes 500 deployments per month, 20,000 files per site, and
25 MiB per file. Recheck the official [Pages overview][pages], [Pages limits][pages-limits],
and [Functions pricing][functions-pricing] before adding server-side code.

## The address members open

The Pages project serves two hostnames. **`https://squadopt.mymandev.com` is the canonical
one**: it is the address given to members, the only one reachable from their networks, and the
origin their browsers send. The project's `*.pages.dev` subdomain remains the deployment alias
— CI smokes it, identity verification resolves it from the API, and it works fine from GitHub
Actions — but it is not a link to hand to anyone.

`pages.dev` is filtered on the hostname from the owner's network. Measured on 2026-09-09: TCP
to `squadopt.pages.dev:443` completes in about 29 ms and the peer then resets the connection
before any TLS record, identically on the apex, on a per-deployment alias, and on an unrelated
`*.pages.dev` site. `developers.cloudflare.com` answers 200 over the same path, and still
answers 200 when curl is forced to send that request to the address `squadopt.pages.dev`
resolves to — while sending SNI `squadopt.pages.dev` to the address that just answered gets the
reset. So it is the name, not Cloudflare, the IP, or the deployment.
`docs/handover_2026-08-23.md` recorded the same unreachability from a second network on
2026-08-23. The custom domain passes the full smoke gate (below) and serves the current data.

## Immediate credential rule

Any API token pasted into chat, a ticket, a command-line argument, or a log is compromised.
Revoke it without testing it. Create a replacement only after the trusted workflow and GitHub
Environment are ready, and enter it directly into GitHub; never send it to another person or
tool in plaintext.

## One-time setup

1. Create a **Direct Upload** Pages project. The project is named `football-squad-optimizer`
   (its `*.pages.dev` alias is `squadopt.pages.dev` — the project name and the hostname
   differ), and `main` must be the production branch:

   ```console
   npx wrangler@4.123.0 login
   npx wrangler@4.123.0 pages project create football-squad-optimizer --production-branch main
   ```

   Cloudflare does not connect to the repository or build the application. Direct Upload
   projects cannot later be converted to Git integration; that is intentional here.

2. In GitHub, create an Environment named `cloudflare-pages`. Configure its deployment branch
   rule to allow only the selected branch `develop`. Do not allow arbitrary branches or tags;
   both trusted preview and production jobs execute from the default branch.

3. In Cloudflare, create a token scoped to the selected account with only **Account →
   Cloudflare Pages → Edit**. Do not grant Zone, Workers, or unrelated account permissions.
   The FPL probe's Workers token is a separate token in a separate environment,
   `cloudflare-workers` ([FPL forwarder probe](fpl_forwarder_probe.md)); never widen this one.

4. Add the account ID and replacement token as **Environment secrets**, then add the project
   name as a repository Actions variable. Each `gh secret set` command prompts securely; do not
   append the value to the command:

   ```console
   gh secret set CLOUDFLARE_ACCOUNT_ID --env cloudflare-pages
   gh secret set CLOUDFLARE_API_TOKEN --env cloudflare-pages
   gh variable set CLOUDFLARE_PAGES_PROJECT --body football-squad-optimizer
   ```

5. Merge the deployment workflow before adding secrets. Confirm a same-repository PR against
   `develop` that changes `web/**` receives a `pr-N` preview and that a Python/docs-only PR is
   reported ineligible without entering the credentialed deployment job.

Before every upload, the trusted workflow reads the Pages project through the API and refuses
to continue unless it is a Direct Upload project whose configured production branch is exactly
`main`. This catches a Git-connected or wrong-branch project before it can create extra or
misclassified deployments.

The Pages project API supplies the actual `*.pages.dev` subdomain. Do not derive it from the
project name: Cloudflare may add a uniqueness suffix. A PR numbered 123 receives `pr-123.` in
front of that returned subdomain. The workflow validates and records both aliases. There is no
automatic `develop` deployment and a merge to `main` does not publish by itself.

## Preview flow

After successful CI, the trusted workflow reads the PR file list. It deploys only when all of
these conditions hold:

- the PR is still open against `develop`;
- its head is in this repository, not a fork;
- the successful run belongs to the current PR head SHA;
- a changed path, including a rename source, is under `web/**`.

The job downloads CI's `site` artifact into a temporary directory. It never checks out the PR
branch or runs code from the artifact. Trusted default-branch tooling rejects executable Pages
content, symlinks, malformed required assets, and Cloudflare file limits before upload.

## Production release — manual, tagged, no cron

Every production publication uses a new annotated tag on the exact `main` revision whose CI
artifact will be transported. Use phase-qualified tags; never move or reuse one:

```text
site-2026-27-gw01-decision
site-2026-27-gw01-settled
site-2026-27-gw01-fix1
```

After the relevant site-data revision is merged to `main` and its push CI is green:

```console
git switch main
git pull --ff-only
git tag -a site-2026-27-gw01-decision -m "Publish GW01 decision view"
git push origin site-2026-27-gw01-decision
gh workflow run deploy-pages.yml --ref develop -f release_tag=site-2026-27-gw01-decision
```

The workflow refuses lightweight/missing tags, tags outside `main` history, missing/failed CI,
expired/multiple site artifacts, and dispatches from any ref other than the default branch.
After upload it reads the returned deployment ID from Cloudflare and verifies the environment,
branch, commit SHA, success state, and ownership of the expected alias. It then smokes the
canonical production alias and records the exact tag, peeled SHA, CI run, deployment URL, and
result. Wait for the deployment workflow to finish successfully; a manual dispatch is not
complete merely because the upload step started or an older canonical page still answers.

There are two normal publications per gameweek from GW2 onward:

1. **Decision:** after the capture/decision and human checks, regenerate
   `web/public/data`, merge the release revision to `main`, tag it `...-decision`, dispatch, and
   require green smoke before the deadline.
2. **Settled:** after outcomes are settled, regenerate the public data and season summary,
   merge to `main`, tag it `...-settled`, dispatch, and require green smoke.

`python -m scripts.build_settled_site` produces the GW5 scratch candidate, and it checks the
candidate before writing it. A finding in any check refuses the whole candidate, names the
finding, and leaves nothing on disk:

- every rebuilt season document and `data/fixtures.json` against the schema the accepted tree
  froze for its `contract_version` (`data/schema/`);
- the frozen root index against the candidate: every file it names exists, every gameweek view
  is named, and its weeks and latest view are the ones the candidate's season ledger holds;
- `data/fixtures.json` against the outcome capture it must come from;
- the league tree release check (`scripts.check_league_tree`) on the candidate's `data`. It
  also runs on the accepted tree, and a finding the accepted tree already has is counted and
  printed rather than refused: it sits in advice members read before the deadline, which this
  publish cannot change.

The command prints each check it passed. Report that output, the complete changed-file list and
the independent scoreboard cells before/after in #632 before a site-data PR: that report asks
for an approval, which no command can give. The producer preserves
accepted member advice bytes and never re-solves them. If an accepted advice document was
changed after its immutable record was written, even to add a payload reporting field, its hash
can differ and publication refuses with "Recorded comparison does not match accepted advice".
The compared digest is the canonical payload, not the envelope's clock or formatting.
That refusal is the evidence guard working, not a silent overwrite or a producer defect.
Stop and reconcile which accepted bytes and records belong together; do not bypass the guard.
The GW5 outcome refresh also updates `data/fixtures.json` from the same completed capture;
accepted advice and entry files remain byte-identical. Generate the complete contribution
roster with `scripts.build_player_catalog` from that capture before the site-data PR. That one
stays a step: it writes `data/players.json` into the site-data tree after the candidate exists,
and adding that path to the publisher's approved list is a boundary change for the owner to
approve. The page's own validators (`shippedTree.test.ts` and the other shipped-tree guards)
need no run by hand here either: the site PR's CI runs them on every tree the committed site
lists (`web/src/testSupport/shippedTrees.ts`; the member-page guard draws one tree and fails
on a site that lists more), failing rather than skipping when it lists none, and the deploy
workflow refuses a tag without a successful `main` push CI, which runs
them again.

No cron is used: a person is already operating the deadline, and only that person knows the
decision has been accepted. GW1 on 2026-08-21 is a documented one-off exception: its approved
run sheet publishes the decision view after the deadline. The pre-deadline order above becomes
canonical at GW2.

### Which days those two land on

The agreed rhythm is **twice a week, settled on Tuesday and decision on Friday**. Tuesday
because the week's own results are the thing a member comes back for and they are not final
until the last fixture is checked; Friday because that is where the next deadline usually sits.

**The two publications have roles, not weekdays, and the deadline decides.** Tuesday and Friday
are where those roles land for most of the season, not a rule that outranks the calendar. Of the
38 deadlines this season, 25 fall on Saturday, 6 on Friday, 3 on Wednesday, 2 on Tuesday and 2
on Sunday, so a Friday decision run is in time for 33 of them. **Five are midweek and need their
own day:** GW13 (Wed 2 Dec), GW18 (Tue 29 Dec), GW20 (Tue 5 Jan), GW25 (Wed 10 Feb) and GW28
(Wed 3 Mar). For each of those, the preceding Friday is 126.5 hours before the deadline, so a
fixed Friday run would decide the week on a capture more than five days stale — before team
news, before injuries, before price changes. Move the decision run to the day before the
deadline for those five and keep the capture lead time from `docs/weekly_runbook.md`.

The owner runs the Tuesday settle and the Friday publish through GW20, whose deadline is
2027-01-05T18:00:00Z, including the midweek GW13, GW18 and GW20 decision runs. A delegated
stage requires the owner's approval for that run. After GW20 the weekly run moves off
the owner's PC, tracked in #1010. This operator decision was recorded in #1005.

**The Tuesday run may publish nothing, and that is a pass, not a failure.** A gameweek counts as
settled when the source says both `finished` and `data_checked`, or, since #1567, when every
match of it is finished in the fixture list and the members' weeks are scored from their picks
(`application/scoreboard.py`). The scoreboard then says `finished` while `data_checked` is
still false, and `verify_live.py --settled` takes `finished`. A Tuesday that arrives before
either publishes "not settled yet" rather than a wrong number. The settled publisher refuses an outcome capture in which the
week is not both. Confirm the week is checked before taking that capture or settling from it:

```bash
curl -s https://fantasy.premierleague.com/api/bootstrap-static/ \
  | python -c "import json,sys; [print(e['id'], e['finished'], e['data_checked']) for e in json.load(sys.stdin)['events']]"
```

**A run inside a fixture gap is not automatically safe.** Nothing in `weekly_operations` refuses
a gameweek whose deadline is weeks away: `--expected-at` inspects a finished run's status and
guards nothing, and `league`, `site` and `scoreboard` are unconditional stages. Between GW5
(18 Sep) and GW6 (10 Oct) there are 22 days, and six of the eight Tuesday/Friday slots in that
span fall inside the gap. Run the loop there and it will publish a GW6 plan more than a
fortnight early, from a capture that cannot know the team news, with nothing on the page saying
so. Inside a gap, publish the settled view once and then stop until the next deadline is inside
the lead-time window.

## Release in one command

The release recipe is in `scripts/release/`. Run it from the main checkout, not a
linked worktree. With Git and GitHub CLI available (Git Bash on Windows), preview
it first. The [weekly runbook](weekly_runbook.md#from-a-recorded-preview-to-a-release)
describes `--record-advice`, `--publish-suffix` and unchanged resume options before
this release stage:

```sh
sh scripts/release/ship.sh --dry-run 618 site-2026-27-gw05-fix8 \
  release/gw05-fix8 2026-09-18T17:00:00Z 'Publish the accepted decision tree.'
```

Replace the example's site PR, unused tag, release branch, content timestamp and
summary with the accepted publication. Read the exact value of
the publication's `generated_at_utc`: on a site with the league directory, the one in
`data/leagues.json` (written last, after every league; each league's `members.json` is
stamped after its own solves and may be older, never newer), and on a site from before
the directory, the one in `data/league/members.json`, in that accepted candidate tree. Verification
requires equality: the same tag can be re-dispatched, an older rollback refuses,
and a fix release requires its own accepted stamp. A matching stamp identifies
the publication claimed by that document; it is not a whole-tree byte comparison.
A settled release also requires its gameweek as the sixth argument (for GW5, append `5`).
The dry run prints every step and performs
no network requests or writes. Remove `--dry-run` only when operating the release.
The site pull request merges into develop through the branch's merge queue
(`enqueuePullRequest` in the GitHub API; `gh pr merge` on develop lands in the same queue),
which runs the merge-group checks before the merge; the recipe waits for that merge and
does not perform it. It then creates a two-parent release whose tree
equals develop, waits for the release PR to be clean and merges it with a merge
commit. It then waits for successful main push CI at the exact SHA with one
unexpired site artifact, creates the annotated tag, dispatches the trusted workflow
and checks the live site. Existing remote tags refuse. Choose a fresh release
branch: the recipe removes an existing local worktree and branch with that name.

## The release window is closed to develop

`deploy.sh` requires `origin/main`'s tree to equal `origin/develop`'s. `ship.sh` cuts the
release from the develop it read when it started, so **nothing may merge into develop from the
moment `ship.sh` starts until the tag is pushed.** One unrelated pull request landing in that
window makes the trees differ and `deploy.sh` refuses with `main tree != develop tree`, at a
point where main already carries the release tree and no tag exists yet. Neither script recovers
from that: running `deploy.sh` again meets the same check, and running `ship.sh` again fails its
own two-parent check because main already contains develop. The way out is another release merge
under a fresh branch and a fresh tag.

The window is not short. The waits are 60 minutes for the site pull request, 45 for the release
pull request and 40 for main CI. A main CI run that fails has its failed jobs re-run once, with a fresh 40
minutes; a second failure refuses. Before starting, stop the develop queue and let anything already
merging finish. Say so to anyone else merging that day.

**The point of no return is the line `release PR #N merged`.** Before it, stopping `ship.sh`
costs nothing: the worktree and the branch are local and nothing has been pushed to main. After
it, `ship.sh` must never be run again for that release, and this is the trap: if develop has not
moved, a rerun stops with `commit failed`, a message that does not mention the half-done release;
if develop **has** moved, the rerun succeeds and ships a different tree than the one the site
pull request reviewed, with no gate anywhere catching it. Recover with the second stage alone:

```
sh scripts/release/deploy.sh <tag> <accepted-generated-at-ISO> [settled-gameweek] [expected-data-root]
```

`deploy.sh` waits 45 seconds after the successful workflow, then runs its read-only gate.
That gate requires `verify_live.py` to print `ALL GOOD` (retrying once after a minute),
then runs the live browser smoke and full page tour when local browser tooling is available.
Missing Node, locked web dependencies or a launchable Chromium produces one skip line;
HTTP/content verification remains required. An available browser that finds a site failure
still fails the release step. `ship.sh` passes the accepted stamp, settled week and release worktree's data root
to this same gate. If passing a data root without a settled week, pass an empty third
argument: `deploy.sh <tag> <stamp> '' <expected-data-root>`. The weekly caller still passes
the same five required `ship.sh` arguments (site PR, tag, release branch, accepted stamp,
summary), with the settled gameweek as its optional sixth argument. Its recovery message
points to this runbook.

To repeat only the HTTP/content verification after recovery, without another deployment:

```sh
python scripts/release/verify_live.py <accepted-generated-at-ISO> [--settled <gameweek>] [--expected-data-root <path>]
```

The recovery `deploy.sh` command above already runs this verifier and the browser gate.

**Deployment succeeded, browser gate failed.** The site is already live. Do not rerun
`deploy.sh`, which refuses the existing tag, and do not re-dispatch a successful deployment:
another upload spends another Cloudflare deployment. Repeat only the read-only checks:

```sh
python scripts/release/verify_live.py <accepted-generated-at-ISO> [--settled <gameweek>] --expected-data-root <release-worktree>/web/public/data
cd web && LIVE_SMOKE_COMPUTE= LIVE_BASE_URL=https://squadopt.mymandev.com npx --no-install playwright test --config playwright.live.config.ts
```

Retry HTTP verification once after a minute if the edge is still updating, then run the
browser checks when provisioned. Once the checks pass, the owner moves the backend using
the [manual backend release steps](../deploy/weekly-schedule/README.md#a-release).
The browser gate ignores backend read statuses and transport failures because this move
has not happened yet; it still rejects site failures and attempted service writes.
`deploy.sh` watches the
earliest dispatch run created since a minute before its own dispatch (the minute is slack for
clock skew), so an older release's finished run is not picked while this machine's clock is
within a minute of GitHub's. It refuses a successful run whose production job does not name
this tag. A failed run is reported as failed whatever tag it names: the production job takes
its name from the tag the source check resolves, and a failed source check resolves none, so
the name cannot tell this release's own failure from another run's. If another dispatch was
made shortly before this one, check with `gh run list --workflow deploy-pages.yml` that the
failed run is this release's before dispatching again.

If the tag has been pushed but its deployment did not succeed, recovery can require a
re-dispatch, which needs neither script. This is not recovery for an already-live site
whose browser check failed. Once the recovered deployment finishes, run the read-only gate:

```
gh workflow run deploy-pages.yml --ref develop -f release_tag=<tag>
python scripts/release/verify_live.py <accepted-generated-at-ISO> [--settled <gameweek>] [--expected-data-root <path>]
cd web && LIVE_SMOKE_COMPUTE= LIVE_BASE_URL=https://squadopt.mymandev.com npx --no-install playwright test --config playwright.live.config.ts
```

After re-dispatch, run the HTTP check only once the deployment finishes; if it fails while
the edge updates, retry it once after a minute. Run the browser command only after HTTP
verification passes. These read-only checks do not deploy again.

Each dispatch that reaches the upload spends one of the day's ten Cloudflare deployments,
whatever happens after it, so a run that uploads and then fails its smoke check has still spent
one. Previews spend from the same day and stop at eight; on a busy day the previews can be gone
before 06:00 UTC, leaving two production slots. Check what the day has spent before dispatching.

`deploy.sh <tag> <accepted-generated-at-ISO> [settled-gameweek] [expected-data-root]` is the second stage.
`verify_live.py <accepted-generated-at-ISO> [--settled <gameweek>] [--expected-data-root <path>]`
retains the smoke checks (the routes, the documents, the two absent ones and every asset the shell reaches) and the content checks, and a settled release names the gameweek it settles so the verifier asserts it.

None of these scripts merges into develop. Develop merges through the GitHub merge queue, which
is not the release-to-main path, and the queue's squash commit takes the pull request's own
title and body, so the body is cleaned by hand before the pull request enters the queue: save
the body to a file, run `python scripts/release/clean_body.py <file>` (it rewrites the file in
place, dropping attribution lines and replacing long dashes), push it back with
`gh pr edit <n> --body-file <file>`, and once the checks are clean enqueue the pull request
with the GraphQL `enqueuePullRequest` mutation.

The release scripts are operator commands, not scheduled jobs; inspect their output and stop
on any refusal. GitHub CLI is found on PATH, with the usual Windows installation as
a fallback. No machine-specific repository or scratch path is required.
The scripts prefer the checkout's `.venv/Scripts/python.exe` or `.venv/bin/python`,
then Python on PATH, and verify that the interpreter starts before waiting or
changing anything. Missing GitHub CLI refuses immediately. The three release waits
are bounded to 60 minutes for the site PR, 45 for the release PR and 40 for main CI.

After the public release verifies, the owner runs these from PowerShell in the clean
main checkout on `develop`. **First check the backend is answering**, with a single local
`GET http://127.0.0.1:8000/ready` or `python scripts/backend_status.py`: the restart helper
reads the launcher registry and the loopback metrics before its own error handling begins, so
against a backend that is not running it stops on a raw exception and prints none of its
recovery guidance. It can only replace a running backend, never start one. If it is down,
start it by hand from the released code, as [a stopped backend](#a-stopped-backend-starts-from-the-release)
below describes, then carry on. The processes belong to the logon session and nothing restarts
them, so a logoff or a reboot between the publish and this step leaves nothing to restart.
Run it from a plain Windows PowerShell window, never from an agent application's shell or
terminal: a backend started inside an application's process tree dies when that application
updates or closes, as on 2026-10-04 when a Store update of the Codex app ended the api and
the workers started from its sandbox. The helper and the launcher refuse to start a backend
when an agent application (`claude.exe`, the Codex app's `ChatGPT.exe` and `codex.exe`, its
sandbox service) is among their ancestors, or a variable those agents set for their shells
is present (`scripts/backend_parentage.ps1`); the dry run is not refused. Replace `<same-ISO>` with the
accepted candidate timestamp used for `ship.sh`. First preview the restart:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\release\restart_backend.ps1 -AcceptedGeneratedAt <same-ISO> -DryRun
```

Only for the intended restart, run the same command without `-DryRun`:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\release\restart_backend.ps1 -AcceptedGeneratedAt <same-ISO>
```

The script first names the live release: the newest `site-*` tag whose production deploy
succeeded, read with GitHub CLI from the `production <tag>` job of the newest successful
`deploy-pages.yml` dispatch, or the tag given with `-ReleaseTag <tag>`, which needs no GitHub
CLI. It fetches that tag and refuses when the fetched `origin/develop` differs from the tag's
commit in `src`, `scripts` or `docs/contracts`, and lists the files; after the pull it checks
the pulled HEAD the same way, before stopping anything. Those paths are the code the backend
imports, the launcher that starts it and the contracts it answers in, so a develop that has
moved past the release there would run code no release reviewed. Changes anywhere else, such
as `web/`, do not refuse. The main checkout stays on `develop`, so the answer to that refusal
is to wait for the next release and restart after it, or to pass `-Force`, which runs
develop's code anyway and prints `FORCED`. `-Force` is one switch: it also permits open work.
This check needs no running backend and comes before the registry is read, so the dry run
prints the release and its verdict even when the backend is down. A release whose production
job ended red although the site serves it (fix16's smoke failed on the takeover race #971
fixed) is not the one the script finds; name it with `-ReleaseTag`.

The script then verifies the public site, requires the public capture to match the fetched
`origin/develop` publication, refuses open work unless `-Force`, and pulls with
`--ff-only` before stopping the recorded backend.
It keeps the recorded port and worker count, requires `/ready` and its published-week
check, and verifies the new **launcher-recorded** commit against the pulled checkout.
The pre-pull local capture is information only; the pulled tree must match before any
process is stopped. It imports both backend entry points from the pulled source before
stopping. The launcher resolves its commit independently of any inherited override.
It does not claim an API-reported commit and never touches the tunnel. Dry-run performs
the read-only checks and prints inputs and `-Stop -WhatIf` targets without pulling or
changing processes. It does run `git fetch origin develop` and fetch the release tag, to
check the current candidate publication and code, and prints that only Git refs were
updated; the working tree and backend files stay unchanged. Real execution fetches as well. The helper requires
the launcher's creation-time-checked process walk and `-Stop -WhatIf` support. A failed
start or readiness check exits nonzero with a backend up/down state, the exact start
command retaining the recorded port and worker count, the log directory and the last
readiness body. A failed stop prints the stop command before the start command; a
ready backend on a different revision is reported as `BACKEND UP, WRONG REVISION`
with both hashes. Inspect those before another attempt: a timed-out launcher may still be
starting, and a failed stop may have left recorded processes alive. After a successful
stop or failed-start cleanup the PID registry may be gone; use the printed start command
instead of rerunning the restart helper, which cannot recover the old count without it.
For an operator-approved rollback, use that start command with
`-SourceRoot "<existing-worktree-of-the-previous-commit>\src"`, then verify readiness and
the recorded commit. Do not move tags or change the published tree as part of this step.
The helper supports the default backend configuration. A backend launched with custom
snapshot, handoff, artifact, club-news, origin, rate-limit or worker-metrics options must
be restarted by hand with those same options; the registry does not record them.
The first production use is the owner's operation, not part of development verification.

The complete operator order is: accept the recorded weekly tree, release the site,
drain the backend queue, preview then run the restart command above from clean
`develop`, and run the [manual browser check](#post-deployment-smoke). Both `ship.sh`
and the restart helper run `verify_live.py`; to run it again by hand, use
`python scripts/release/verify_live.py <accepted-generated-at-ISO> --settled <gameweek>`. A zero queue depth
permits a restart; `-Force` is an explicit operator exception, not the normal command.
`/ready` alone does not prove capture-ID or code-commit equality: its published-tree
check is season/gameweek. `ship.sh` publishes the site only and does not restart the
backend or tunnel.

### A stopped backend starts from the release

The restart helper cannot start a stopped backend, and develop may carry code no release has
reviewed. Take the tag of the live release: the one `ship.sh` or `deploy.sh` printed, or the
`Release <tag>` line the restart dry run prints before it stops on the missing backend. Then
compare develop with it from the clean main checkout:

```powershell
git fetch origin develop "refs/tags/<tag>:refs/tags/<tag>"
git diff --stat <tag> origin/develop -- src scripts docs/contracts web/public/data
```

Those paths are the code the backend imports, the launcher that starts it, the contracts it
answers in and the published tree it reads. If the diff prints nothing, start from develop. If
it lists files, do not start from develop: start from a release worktree instead.

#### Starting from develop

Move the main checkout to exactly the develop the diff compared, then compare the files on disk
with the tag. `git pull` is not used here: it fetches again and can bring a newer develop than
the one compared. This diff must print nothing too. It can list files only when the checkout
holds changes of its own, and then the release worktree is the way.

```powershell
git merge --ff-only origin/develop
git diff --stat <tag> -- src scripts docs/contracts web/public/data
```

Then start the backend:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_backend_local.ps1 -Workers <n>
```

As it starts, the launcher prints a `code` line naming the source it runs and that source's
commit, and records that commit. Here it must name the main checkout's `src`. The commit is
develop's, not the tag's, because the tag sits on main's release merge, whose tree is
develop's. Put the commit from the `code` line in place of `<commit>` below; the diff must
print nothing. Then check that the `/ready` line reads `HTTP 200`:

```powershell
git diff --stat <tag> <commit> -- src scripts docs/contracts web/public/data
```

#### Starting from a release worktree

Start the release's own launcher on the release's code and published tree, from a worktree
outside the main checkout, and keep the main checkout's store, captures and handoffs:

```powershell
git worktree add <release-worktree> <tag>
powershell -ExecutionPolicy Bypass -File <release-worktree>\scripts\run_backend_local.ps1 -RepoRoot <main-checkout> -SourceRoot <release-worktree>\src -SiteDataRoot <release-worktree>\web\public\data -Workers <n>
```

Its `code` line must name `<release-worktree>\src` at the tag's own commit, the one
`git rev-parse "<tag>^{commit}"` prints.

#### Back to the main checkout after the next release

The restart helper refuses a backend started from a release worktree, because its recorded
source root is not the main checkout's `src`, and nothing in a release moves the main checkout:
`ship.sh` builds each release in a worktree of its own. The main checkout still holds the
develop it had when the backend went down, so starting the backend there as it stands would
run that old code on that old published tree, not the next release's. After the next release,
with the backend queue drained (`run_backend_local.ps1 -Status` shows it), take the new
release's tag as `<tag>` and compare again from the main checkout:

```powershell
git fetch origin develop "refs/tags/<tag>:refs/tags/<tag>"
git diff --stat <tag> origin/develop -- src scripts docs/contracts web/public/data
```

If it lists files, develop has moved past this release as well: stop the backend with the
`-Stop` command below, start it from a new worktree of the new tag as above, and then remove the
old worktree. If it prints nothing, move the main checkout and compare again, as when starting
from develop. Nothing has been stopped yet, so if the merge refuses or this diff lists files,
the backend is still running and a new worktree of the new tag is the way:

```powershell
git merge --ff-only origin/develop
git diff --stat <tag> -- src scripts docs/contracts web/public/data
```

Only when the merge succeeded and that diff printed nothing, stop the worktree's backend and
start it from the main checkout. `-Stop` run from the main checkout finds the worktree's
processes, because the worktree start used the main checkout's store:

```powershell
powershell -ExecutionPolicy Bypass -File scripts\run_backend_local.ps1 -Stop
powershell -ExecutionPolicy Bypass -File scripts\run_backend_local.ps1 -Workers <n>
```

Check the start as when starting from develop: the `code` line names the main checkout's `src`,
the `/ready` line reads `HTTP 200`, and this diff, with the `code` line's commit in place of
`<commit>`, prints nothing:

```powershell
git diff --stat <tag> <commit> -- src scripts docs/contracts web/public/data
```

Then remove the worktree, which nothing runs from any more:

```powershell
git worktree remove <release-worktree>
```

## The release record

One record per release, written by the operator after the live checks pass and kept with
the run's receipts. Four blocks, each a fact the scripts printed, and three timings that
are never added together because they measure different things:

```text
Release
  tag:                site-<season>-gw<NN>-<kind>      (the annotated tag; `git show <tag>`)
  main commit:        <sha>                            (`git rev-parse <tag>^{commit}`)
  site PR:            #<n>, merged <instant>           (the queue's merge)
  accepted stamp:     <generated_at_utc>               (from leagues.json, or the legacy members.json; verified equal)
Backend
  launcher commit:    <sha>                            (printed by restart_backend.ps1)
  restarted at:       <instant>
Capture
  active capture:     <fpl-live id>                    (the one every human entry names)
  bundle marker:      <sha256 of <id>.bundle.json>     (the fingerprint the service reports)
  news capture:       <club-news id or none>
Evidence
  live checks:        verify_live.py passed at <instant>
  queue wait:         advice_job_wait_seconds          (time in the queue, from /metrics)
  solve:              advice_solve_seconds             (time in the solver, from /metrics)
  warm-up:            advice_worker_warmed elapsed     (from the worker's log line)
```

A field the scripts did not print is left as "not recorded", never estimated.

## Daily circuit breaker

The workflow queries all deployments for this Pages project in the current UTC day and
serializes budget-check-plus-upload in one repository-wide FIFO queue.

- Previews stop with a warning once the project has eight deployments that day.
- Production is permitted through deployment ten and then fails visibly.
- Failed and cancelled Cloudflare records count. Every eligible successful CI run uploads;
  previews are not deduplicated by head SHA because the tested merge base may have changed.
  Production always uploads so a manual dispatch reasserts the canonical project alias.

The two reserved slots permit a production attempt and one retry. This is an emergency stop;
`web/**` filtering and deliberate production dispatch are the real volume controls. Dashboard
and local Wrangler uploads do not share GitHub's queue. Before a manual upload, confirm no Pages
deployment job is running or queued and inspect the Cloudflare daily count.

## Post-deployment smoke

`deploy.sh` runs its verification gate after deployment: the HTTP/content verifier first,
then `cd web && LIVE_SMOKE_COMPUTE= LIVE_BASE_URL=https://squadopt.mymandev.com npx --no-install playwright test --config playwright.live.config.ts`.
Browser tooling is optional; HTTP/content verification always gates the release. Release
commands never install packages. Missing browser tooling produces one skip line after HTTP
checks pass. The owner can opt into the [host browser setup](../deploy/weekly-schedule/README.md#release-a-run-d1).
`sh scripts/release/deploy.sh --preflight` checks Python and probes the optional browser
without fetching or deploying; `ship.sh` calls that mode before waiting for the site PR.
The live configuration refuses CI, retries a failed visit once, and has a five-minute total budget.
The existing smoke retains its desktop/phone profiles. The tour visits 15 pages on 1280px
desktop and 360px phone, in Turkish and English. Run only the tour for a rehearsal by adding
`live-tour.spec.ts` to the browser command. Record its elapsed time and summary in the release
receipts. Backend read statuses, transport failures and missing new API routes are diagnostic
because the site's gate runs before the backend moves. The release command explicitly clears
`LIVE_SMOKE_COMPUTE`. Optional `LIVE_SMOKE_COMPUTE=1` is a separate manual backend check after
that move, using a browser GET and never submitting a solve.

Both browser suites fulfill usage beacons with 204 inside the browser and block writes on
every origin and path. Service workers are blocked so they cannot bypass the request fence.
A page visited by the tour or the walk after a deploy has no `navigator.sendBeacon` at all:
a page that closes sends its last usage readings that way, and no route sees a beacon at
that moment, so the record would count the visit.
The injected Cloudflare `POST /cdn-cgi/rum` is counted separately as blocked analytics; its
transport is omitted from page-health checks because exercising it would write a record.
It is never forwarded. Any other attempted write fails the check. LLMOPT stops at its empty
key step, and the contribution form is only visited. Both suites record redacted request
journeys without traces, screenshots, DOM snapshots or comparison identities. The decision
and standalone entry regressions repaired in the live publication are ordinary checks in all
four profiles. Their former symptoms are never filtered from page health.

Both suites test their write fences with loopback servers before visiting the live site;
these local checks do not count as live visits. Record each suite's summaries, including
live visits, local beacon answers, blocked analytics and attempted service writes.
In PowerShell, run from `web`: `$env:LIVE_SMOKE_COMPUTE=''; $env:LIVE_BASE_URL='https://squadopt.mymandev.com'; npx --no-install playwright test --config playwright.live.config.ts`.
For the backend mode, set `$env:LIVE_SMOKE_COMPUTE='1'` before that command.

The trusted smoke test makes **seven** fixed checks, the absent asset and the asset walk, and they are not all "must return 200". The list
lives in `SMOKE_CHECKS` in `web/scripts/smoke-deployment.mjs` and is the authority; this
paragraph is a reading of it, not a second copy to keep in step.

Four are routes that must return HTTP 200 carrying the SPA document: `/`, `/league`,
`/league/members/0`, `/fixtures`. The nested member path is there deliberately, because a
path-scoped not-found rule would break a nested client-side route first and nothing else on the
list would notice.

Two are published documents that must return 200, parse as JSON, and carry the short-lived
revalidation policy: `/data/index.json` and the league's `members.json`. The site's league
directory, `/data/leagues.json`, says which league trees it publishes (`data/leagues/<league
id>/`); the smoke and the verifier read it first and check every listed tree, each by its
numbered member page (`/league/<id>/members/0`), its members document and its absent entry
0. A site from before the directory answers 404 there and publishes the one tree under
`/data/league/`, which is then checked in the same way.

**The seventh is the opposite check, and reading it as a 200 inverts it.**
The tree's `entries/0.json` must be **absent**. Entry 0 does not exist, so a deployment that
answers anything but a not-found there has lost the rule that an absent document answers 404
rather than the application shell. A green smoke is four route 200s, two JSON 200s and two 404s (entry 0 and the absent asset), then every asset the shell reaches answered as itself.

**Assets.** `/assets/smoke-absent-<random>.js`, a name no build produces and new on every
run (so a run against a deployment from before this rule poisons nothing anyone asks for
again), must answer 404 without the shell and with no long cache lifetime. `web/public/assets/404.html` makes it so, the way
`data/404.html` does for documents. Before it, Pages answered a missing asset name with the
shell, 200, under the `/assets/*` rule's year-long `immutable` header, and the edge that served
it kept that HTML for the name: when a later deploy built a chunk of that name, members
reaching that edge got HTML for the chunk and browsers kept the broken copy for a year. Then
the smoke reads the shell, follows every asset it names (the entry, its stylesheets, every
lazy page, the device solver's worker and wasm, the fonts) and requires each to answer as
itself, never as the shell. A walk that meets a missing asset reads the shell again and walks
again within the same retry budget: for a moment after a deploy the alias can still answer the
previous release's shell, whose entry the new deployment no longer holds (fix16's production
smoke failed on exactly that, `index-DWoiDReR.js`, while the site itself was consistent).

So **never request a not-yet-deployed asset name on the live domain** (a local build predicts
the names CI will publish): each such request poisons that name at the edge that answered.
The deployment's own smoke runs from GitHub's network and sees GitHub's edge;
`scripts/release/verify_live.py` repeats the asset walk from the operator's machine, which is
the edge members in Turkey reach. If it reports an asset served as the HTML shell, purge that
URL in Cloudflare (Caching, Purge by URL) before members are told, and do not reuse the name.

Transient edge and propagation failures are retried for roughly one minute, the league
directory read included.

Production runs it twice: once against the `pages.dev` alias, then against
`https://squadopt.mymandev.com`. Both must pass. The second run is what makes a publication
that never reached the address members open fail instead of reporting green; it is not
retried differently, because the same one-minute budget covers alias propagation on either
hostname. Preview deployments run the alias check only — custom domains serve the production
branch, so a `pr-N` preview never appears on the canonical host.

Run the same check from any machine with Node 22 when diagnosing a deployment. Note that
`pages.dev` will fail from a filtered network; use the canonical host there:

```console
cd web
npm run smoke:deployment -- https://deployment.example
```

## The walk of other leagues after a deploy

The release's tour reads the published league only, and leaves every `/api/v1/` read out of its
gate. A visitor from any other league reads the game through the forwarder, so
`.github/workflows/site-walk.yml` walks such leagues after each production deploy (a successful
dispatched `Deploy Pages` run on the default branch, 90 seconds after it ends) and once a day at
05:40Z: `web/e2e/site-walk.spec.ts` under `web/playwright.walk.config.ts`, in Turkish on a 1280px
desktop and in English on a 360px phone. It walks the first published league and two of the
game's own public leagues, a club league and a country league; the repository secret
`SITE_WALK_LEAGUES` (ids separated by commas) replaces those two. Before any page,
`web/e2e/siteWalk.setup.ts` reads one member of each league from the data the site reads (the
published member list, or the forwarder's first page of standings); a league whose member cannot
be read fails one check and skips its pages. For each league the walk opens its first page with
no claim (the "who are you" step, or the table of a league past one page), then every page of the
tour that belongs to a league, the X-ray and the players page, with the tour's write fence, four
seconds apart, so that the zone's 50 reads in 10 seconds are not reached. A forwarder answer that
fails and is not one of its typed refusals or a 429 fails the page there; the week counts as
closed when the page marks it so (`data-closed-week`); a page that passes on its second look
does not fail.

Its log is public, so no title or line names a member or a league: addresses lose their ids, each
id of `SITE_WALK_LEAGUES` is masked, and the issue step keeps only the failing pages' titles,
their kinds of check and their reasons, with any long number replaced. A walk that finds a
failing page opens one `site-walk` issue, assigned to `BACKEND_ALERT_ASSIGNEE` when that names a
login, and fails that run; a later walk whose failing pages or kinds of check differ comments and
fails again, one that finds the same stays silent, and one that finds none closes it. Run it by
hand from `web`, or dispatch the workflow, which changes no issue unless `dry_run` is off:

```console
LIVE_BASE_URL=https://squadopt.mymandev.com npx playwright test --config playwright.walk.config.ts
```

## Exact-artifact manual fallback

Use this only if the trusted deployment workflow is unavailable. Start from the immutable site
tag and find the successful `main` push CI run with the same SHA. Never choose merely the latest
run and never run a local build.

```console
git rev-list -n 1 site-2026-27-gw01-decision
gh run list --workflow CI --branch main --commit <tag-sha> --event push --status success
gh run download <run-id> --name site --dir site-<run-id>
npx wrangler@4.123.0 pages deploy site-<run-id> --project-name <project> --branch main --commit-hash <tag-sha> --commit-message release:site-2026-27-gw01-decision --commit-dirty=false
```

Use a new, empty `site-<run-id>` directory so retained bytes cannot mix with another run. First
confirm the GitHub deployment queue is empty and Cloudflare remains below the hard daily cap.
Run the smoke command immediately against the production alias printed by Wrangler.

## Back up irreplaceable data

From the source checkout, run `powershell -ExecutionPolicy Bypass -File scripts\backup_data.ps1 -Destination '<existing-backup-directory>' -DryRun`, then remove `-DryRun` to copy snapshots, ledger, handoffs, advice records and entries, plus two optional trees when they exist: the private Benchmark V2 captures (`benchmark_v2_captures`) and the member baseline records (`member_baselines`, written by the first recorded weekly run after #1206 and the only source of a second league's history weeks). Choose a second physical drive outside every repository worktree; synced folders such as OneDrive can carry reparse-point attributes and are deliberately refused; the five required source trees must exist, and reparse points are refused. The script never reads runtime/raw or changes the source, never deletes old backups, and preserves conflicts as stamped files named by that run's manifest. A new conflict exits nonzero and lists the finding; an existing variant with the same hash is reused. Paths with any dot-prefixed component are transient by repository convention and are excluded, including from older manifests. Each run reports the excluded source count and a bounded sample, plus the count ignored from an older manifest. Source files missing since the last manifest raise a nonzero alarm with a bounded sample and total count; new files still copy additively, but no new manifest is written. Restore the lost files or explicitly run `-AcceptMissing` to acknowledge the listed loss and write a new manifest; it never deletes old backup files or manifests. `-AcceptMissing` is never part of the scheduled task: a person types it only after inspecting the loss list. Run the same command with `-Verify` to compare both sides with the latest manifest; a missing, changed or unrecorded source file fails. To restore, stop writers first, copy each manifest entry's `destination_path` from the backup to its `path` under the restored checkout's `data`, then run `-Verify -Manifest <that-manifest-name>`; the name must be a `manifest-*.json` file within the backup directory. After restoring an older recovery point, a plain backup can report newer files as missing against the latest manifest: inspect that list, then use `-AcceptMissing` if the older state is intentional. Do not blindly copy a stale canonical file over its newer conflict variant. The first real backup and restore have **never been exercised** here: only temporary fixtures were used. The scheduled task must run as the owner with Git on PATH. The scheduled action appends output to a log outside the repository and preserves the exit code; Task Scheduler alone retains only the last result. Scheduling is the owner's action; after replacing all three path placeholders, this PowerShell line registers a daily action (it does not run the backup now):

```powershell
Register-ScheduledTask -TaskName 'SquadOptDataBackup' -Action (New-ScheduledTaskAction -Execute 'powershell.exe' -Argument '-NoProfile -Command "& powershell.exe -NoProfile -ExecutionPolicy Bypass -File ''<repo>\scripts\backup_data.ps1'' -Destination ''<backup>'' *>> ''<outside-repository-log>''; exit $LASTEXITCODE"') -Trigger (New-ScheduledTaskTrigger -Daily -At '03:00')
```

## Rollback

The production workflow refuses a tag whose commit is behind or unrelated to the live
commit. Roll back through Cloudflare's dashboard, or publish a new `fixN` tag on a commit
ahead of live. After a dashboard rollback, the project serves that older deployment and
the next workflow release is compared with its commit. This rollback procedure has never
been exercised.

In Cloudflare, open **Workers & Pages → project → Deployments** and select the previous
known-good production deployment by its site tag and commit SHA. Roll it back, run the full
smoke gate (`npm run smoke:deployment -- https://squadopt.mymandev.com`), and record that tag
as the live version. Do not move a tag, reset `main`, or
rebuild old source.

If content was wrong, correct or revert it through `develop` and `main`, then publish a new
`...-fixN` tag. If only transport failed and the CI artifact is still retained, redeploy that
exact artifact.

[functions-pricing]: https://developers.cloudflare.com/pages/functions/pricing/
[pages]: https://developers.cloudflare.com/pages/
[pages-limits]: https://developers.cloudflare.com/pages/platform/limits/
