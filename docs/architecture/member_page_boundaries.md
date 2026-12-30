# Member page boundaries

The member page separates publication reads, advice state and presentation without changing
the public route or component contracts.

| Module | Responsibility |
| --- | --- |
| `pages/LeagueGate.tsx` | The first of the two steps in front of every league page: the league number in the address, found in the published directory, then `MemberGate` inside the league's provider. An address without a number is rewritten to the current league (the claim's, else the one chosen) or shows the entry form in place. |
| `pages/MemberGate.tsx` | The second step: "Sen kimsin?". Until the visitor has said who they are in this league, the page asked for is not drawn and `MemberPicker` stands in its place at the same address. It reads the member list through the shared `useLeagueMembers` read and hands the human rows to `useLeagueIdentity` as the roster. In a forwarded league whose table goes on past its first page the rows are a part of it: those of page 1 and of the page the team was opened from (`opened`, from `ForwardedMemberGate`) join the list, and where they do not hold the claimed member no roster is handed over, so the claim stands. When a name is chosen it opens the page asked for, or the visitor's own page when the navigation carried `FIND_YOURSELF`, and asks the shell to focus the page. |
| `pages/MemberPicker.tsx` | The picker as a view: the league's human members by name only (manager and team, sorted by name, never in the standings' order), each a button that enters as that member at once. It holds no identity policy. A later sign-in takes its place. |
| `identity/useLeagueIdentity.ts` | The one identity interface the gates, the shell and the pages read: the current league (the address's, else the claim's, else the chosen one), the member claimed in it, its status, `chooseLeague`, `claimMember` and `change`. With the roster it reconciles the claim: a member the list does not hold is dropped, changed names are written back. A sign-in replaces `memberClaim.ts` and this reconciliation; the callers keep the interface. It is a step in the flow, not access control: the published files stay public. |
| `identity/memberClaim.ts` | The claim for this browser tab: one `{leagueId, entryId, managerName, teamName, leagueName}` in sessionStorage (`squadopt.member`), so a reload in the same tab keeps it and a new visit asks again; module memory when storage is refused. Private to the identity module, as is `identity/useChosenLeague.ts` (the league number, in localStorage); `architecture.test.ts` holds both. |
| `pages/LeagueMemberPage.tsx` | Route and loading/error states. The system team's old address (`members/squadopt`) reads as an invalid entry. Re-exports `LeagueMemberView` and `AdviceIssue` for existing callers. For the latest-week card it reads the league's scoreboard once the squad is read, and the member's suggestion history only once the scoreboard holds a finished week with a net for the member, both through the shared hooks in `queries.ts`; neither read holds the page back. |
| `pages/useLeagueMemberData.ts` | Composes the member page's reads: the own squad, the member list, the advice index, the compute service's capabilities, the advice, the window control, the rival, and, where the publish wrote the member's device inputs, the other members' squads the device's statement is made from, with whether they are still being read and which could not be read. It keys the index, capabilities, advice and window-control reads, decides when each read is enabled, and applies the central `CAPABILITIES_READ` policy to capabilities. The own squad, member list, rival and device-rival reads come from the shared hooks in `queries.ts`. |
| `pages/LeagueMemberView.tsx` | Page composition: the notices, the latest-week card, the decision section, the squad section, the plan's detail sections and the member's tool pages. It places the one fixture rail: a column of its own from 1180 px (and without a shell), beside the squad on a tablet, and a sheet over the page, rendered outside `main`, on a phone. Once the week has closed, the plan's decision and its details are left out under LIVE WEEK. Who the visitor is lives in the shell's sidebar (in the icon rail, one icon that opens the sidebar on Değiştir), not on the page. The published context key still remounts the content when its league/member/season/week/capture changes. |
| `pages/lastWeekResult.ts`, `pages/LastWeekCard.tsx` | The card of the member's latest finished week, above this week's decisions: the gameweek, the member's net from the scoreboard's own row and its difference from the league's mean net as printed, the rank movement from the squad document only when it scored that week, the game's average, and what the published one-week pure-points suggestion scored, net of its hits, only from a week the member's history settled (finished and data-checked). A figure no document states has no line; with no net for the member there is no card. One entrance in the motion tokens' data time, none under reduced motion. |
| `pages/MemberTopBar.tsx`, `pages/PublicationWeekHeading.tsx` | The member bar names the published gameweek. After its last match, the countdown names the following week's deadline. History, VS and LIVE use the same week and deadline in this interval. |
| `pages/LivePage.tsx`, `live/LiveView.tsx` (its parts in `live/liveView/`: the score card, the rows, the rival block, the differences and the motion that keeps the reader's place), `live/liveSources.ts` | LIVE, the member's live week beside one rival at its own address under the member's (and `/entry/<id>/live`), behind the same gates. Its live reads are `useMemberLiveScore`'s, with the forwarder handed through `liveSources`, which keeps each live document for the page and reads bundles under the forwarded gate's key; the member list and the advice index are read under the shared keys. `live/liveBoard.ts` and `live/liveDuel.ts` score both sides from one document, and `live/liveRowText.ts` puts a row in words. |
| `pages/memberSelection.ts` | The one resolver both `useLeagueMemberData.ts` and `useMemberAdviceView.ts` select through: the device's statement from the member's squad, the members and the device-rival squads, beside the published index and the service's capabilities, and the request the device is asked for. The same inputs give the same rival in both, so the rival the page reads is the rival the device solves against. |
| `pages/useMemberAdviceView.ts` | Existing selection resolution, advice client/job lifecycle, reset effect, checked publication and shown-result choice. |
| `pages/MemberAdviceCard.tsx` and its sections in `pages/adviceCard/` | Advice availability, the substitution boards, the gain strip and captain line, costs, rival comparison, the proposed lineup as a list (the squad section's list view) and multiweek sections; `adviceCard/adviceFacts.ts` holds the plain reads of an advice document the sections share. |
| `pages/squadOnPitch.ts`, `pages/MemberSquad.tsx` | Which eleven the pitch draws (the plan's after its transfers, else the squad held), the squad section (`#kadro`: the pitch, the bench, the Saha / Liste toggle) and the held squad as a compact list. |
| `components/MemberPitch.tsx` | The marked pitch (across from 640 px of width, upright below, by container query) and the bench under it. |
| `components/MemberFixtureRail.tsx` | The transfers' and the eleven's next three gameweeks and who meets whom, joined to the fixture calendar by club; the phone sheet registers with the shell. |
| `pages/memberPageTypes.ts` | Types shared by those modules; no runtime dependencies. |
| `data.ts` | Static paths, fetch/deadline handling, response decoding, fixture policy and public loaders. |
| `queries.ts` | `leagueKeys` (`directory`, `members`, `firstPage`, `scoreboard`, `entrySquad`, `adviceIndex`, `suggestionHistory`, `restoredPlanCapabilities`), the one spelling of the league cache keys more than one page reads (the advice document's key, built from the selection, is `entryAdviceKey` in `advice/adviceKeys.ts`); the hooks `useLeagueMembers`, `useCountedMembers` (the teams Lig Röntgeni and Oyuncular count: the league's list, or, where the site does not publish the league, the first page of its table under `firstPage`), `useLeagueScoreboard`, `useEntrySquad` (no read while there is no entry id), `useEntrySquads` (several entries' squads under the same keys, with whether any is still being read and which reads failed) and `useSuggestionHistory` (one member's history, as their history page and the member page's latest-week card read it); and the central read policies. `LEAGUE_READ` disables retries and keeps a successful read fresh for one minute. `CAPABILITIES_READ` derives those values and enables focus refresh when stale, without polling or computing advice. `useRestoredPlanCapabilities` (`llmopt/useRestoredPlanCapabilities.ts`, beside its one reader) checks the current release setting on each restored session before resuming work. `HELD_READ` joins what the app holds and never reads a held document again (the phone bar's LIVE pill). Every league `useQuery`, and every read a `useQueries` maps, spreads one of these three policies. `queries.test.tsx` fails when another league module spells a shared key or sets its own `retry` or `staleTime`, and when a module's count of `useQuery(` and `useQueries(` calls differs from its central-policy spreads. |
| `publicationShape.ts` | Pure envelope/member/squad/index shape checks. |
| `dataErrors.ts` | The same error classes, re-exported from `data.ts` for compatibility. |

The page modules share their CSS modules and translations. Pure render sections consume
the same checked inputs; they do not start requests. Direction D's top bar, boards and
fixture rail read the fixture calendar the route already reads for the deadline (`fixtures`,
the same query), so the page reads no new document for them. The latest-week card reads the
league's scoreboard and the member's suggestion history under the keys `/league` and the
history page read them by.

The index remains the authority for which advice reads are enabled. Request keys still
include selection and publication context, stale retained index errors still close the gate,
and `checkedAdvice` still rejects malformed or mismatched results. Request abort/deadline
handling remains in the existing request/client/job boundaries. The extraction does not add
a fallback fetch or change error classification.

Runtime validators import only the shared errors and types, never the loader that invokes
them. Shared page types use type-only imports. This keeps validation and type definitions
from introducing a runtime cycle back to routing, requests or views.

Two more layers are held the same way (`architecture.test.ts`, rules 5 and 6). A module that
draws nothing (`.ts`) imports no module that draws (`.tsx`) other than as a type. A plain
module that defines no hook imports no module that defines one other than as a type: the
rules, reads and figures a page draws from stay plain functions, usable without React. Where
a module held both a hook and the plain functions it is built on, the hook moved to a module
of its own: `advice/useDeadlineClock.ts`, `advice/useAdviceJob.ts` (its plain half is
`advice/adviceJob.ts`), `livePlayers/useLivePlayers.ts`, `llmopt/usePlanJobs.ts`,
`useLeagueReads.ts` beside `queries.ts`, `forwarded/useForwardedReads.ts` beside
`forwarded/reads.ts`, and `features/fixtures/useFixtures.ts` beside its loader.

The folders of `features/league/` stand in one order, held by
`architecture.leagueLayers.test.ts`: a module imports from its own folder and from the
folders below it, whatever the kind of import, a stylesheet or a worker's file included.
The order is written in that test, with one
line on what each folder holds. There is no upward import and the test holds that at none;
a new folder fails until it has a place.

Existing tests retain their `LeagueMemberPage` / `LeagueMemberView` and data-error imports.
The member, identity, index, advice, request, error, cost, lineup and window suites exercise
those compatibility paths. Rendering and state/validator statements are also compared with
their pre-extraction source; full production build and browser gates remain separate checks.
