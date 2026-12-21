import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { lazy, Suspense, use, useEffect } from "react";
import { BrowserRouter, Route, Routes, useLocation } from "react-router";

import { EmptyState } from "../design/components/EmptyState";
import { PageLoading } from "../design/components/PageLoading";
import { OpeningMark } from "../design/shell/OpeningMark";
// Every league address passes the gate, so its code ships with the shell rather than as a
// lazy chunk: a lazy gate suspended on the first render of nearly every visit, and the
// suspense fallback it showed was held for React's throttle (about 300 ms) before the gate
// could mount and ask for the directory. Its graph is loaded on every such visit anyway.
import { LeagueGate } from "../features/league/pages/LeagueGate";
import {
  ForwardedLeagueHome,
  ForwardedLeagueStep,
} from "../features/league/forwarded/ForwardedLeagueStep";
import { useLanguage } from "../i18n/context";
import { LanguageProvider } from "../i18n/LanguageProvider";
import {
  CHIP_FINDER_ADDRESS,
  formerRulesAddress,
  HALF_TIME_ADDRESS,
  isLLMOptAddress,
} from "../lib/leagueAddresses";
import { AdminHeatmap } from "./AdminHeatmap";
import { FormerAnalysisAddress } from "./FormerAnalysisAddress";
import { FormerRulesAddress } from "./FormerRulesAddress";
import { IdentifiedShell } from "./IdentifiedShell";
import { RouteErrorBoundary } from "./RouteErrorBoundary";
import { UsageBehaviour } from "./UsageBehaviour";
import { UsagePageOpen } from "./UsagePageOpen";

const LeagueEntryPage = lazy(() =>
  import("../features/league/pages/LeagueEntryPage").then((m) => ({ default: m.LeagueEntryPage })),
);
const LeagueMembersPage = lazy(() =>
  import("../features/league/pages/LeagueMembersPage").then((m) => ({
    default: m.LeagueMembersPage,
  })),
);
type MemberPageModule = typeof import("../features/league/pages/LeagueMemberPage");
let memberPage: Promise<MemberPageModule> | null = null;

/**
 * The member page's code, loaded once. `RoutePreload` starts it as the address arrives; the
 * page component below reads it with `use`, which returns a settled promise's value at once.
 * `lazy` would suspend on its first render even with the module already here, and the
 * suspense fallback that then shows is held for React's throttle, about 300 ms, before the
 * page is let in: measured as the gap between the directory resolving and the page's first
 * read, on the live site and in the end-to-end preview alike.
 */
function loadLeagueMemberPage(): Promise<MemberPageModule> {
  if (memberPage === null) {
    const loading = import("../features/league/pages/LeagueMemberPage");
    memberPage = loading;
    // The settled state React's `use` reads synchronously (the thenable protocol): a
    // promise with `status: "fulfilled"` and its `value` is returned without suspending.
    void loading.then((module) => {
      Object.assign(loading, { status: "fulfilled", value: module });
    });
  }
  return memberPage;
}

function LeagueMemberPage() {
  const module = use(loadLeagueMemberPage());
  return <module.LeagueMemberPage />;
}

type LivePageModule = typeof import("../features/league/live/LivePage");
let livePage: Promise<LivePageModule> | null = null;

/** LIVE's code, its own chunk, loaded once and read with `use` as the member page's is. */
function loadLivePage(): Promise<LivePageModule> {
  if (livePage === null) {
    const loading = import("../features/league/live/LivePage");
    livePage = loading;
    void loading.then((module) => {
      Object.assign(loading, { status: "fulfilled", value: module });
    });
  }
  return livePage;
}

function LivePage() {
  const module = use(loadLivePage());
  return <module.LivePage />;
}

/**
 * A member page's code starts loading as its address arrives, in the same turn as the gate's,
 * instead of after the gate has read the directory: on a phone that was one round trip of
 * the five the page used to pay before anything of it was drawn. The member list is the
 * step before a member page, so its address starts the same code, and so does the chip
 * calendar's own address, where a team number is typed.
 */
const MEMBER_PAGE_ADDRESS = /^\/league(?:\/\d+)?\/members(?:\/|$)/;
/** A LIVE address starts LIVE's code instead, under a league or for one team on its own. */
const LIVE_ADDRESS = /^\/(?:league(?:\/\d+)?\/members|entry)\/\d+\/live\/?$/;
function RoutePreload() {
  const { pathname } = useLocation();
  useEffect(() => {
    if (LIVE_ADDRESS.test(pathname)) void loadLivePage();
    else if (
      pathname === CHIP_FINDER_ADDRESS ||
      (MEMBER_PAGE_ADDRESS.test(pathname) &&
        !isLLMOptAddress(pathname) &&
        formerRulesAddress(pathname) === null)
    )
      void loadLeagueMemberPage();
  }, [pathname]);
  return null;
}
const ForwardedLeaguePage = lazy(() =>
  import("../features/league/forwarded/ForwardedLeaguePage").then((m) => ({
    default: m.ForwardedLeaguePage,
  })),
);
const ForwardedMemberGate = lazy(() =>
  import("../features/league/forwarded/ForwardedMemberGate").then((m) => ({
    default: m.ForwardedMemberGate,
  })),
);
const LeagueMemberVsPage = lazy(() =>
  import("../features/league/pages/LeagueMemberVsPage").then((m) => ({
    default: m.LeagueMemberVsPage,
  })),
);
const LeagueMemberHistoryPage = lazy(() =>
  import("../features/league/pages/LeagueMemberHistoryPage").then((m) => ({
    default: m.LeagueMemberHistoryPage,
  })),
);
const XrayPage = lazy(() =>
  import("../features/league/xray/XrayPage").then((m) => ({ default: m.XrayPage })),
);
const ForwardedXrayPage = lazy(() =>
  import("../features/league/xray/ForwardedXrayPage").then((m) => ({
    default: m.ForwardedXrayPage,
  })),
);
const LLMOptPage = lazy(() =>
  import("../features/league/llmopt/LLMOptPage").then((m) => ({ default: m.LLMOptPage })),
);

const ReminderPage = lazy(() =>
  import("../features/reminder/ReminderPage").then((m) => ({ default: m.ReminderPage })),
);
const ChipFinderPage = lazy(() =>
  import("../features/league/chips/ChipFinderPage").then((m) => ({ default: m.ChipFinderPage })),
);
const HalfTimePage = lazy(() =>
  import("../features/league/halfTime/HalfTimePage").then((m) => ({ default: m.HalfTimePage })),
);
const FixturesPage = lazy(() =>
  import("../features/league/pages/FixtureCalendarPage").then((m) => ({
    default: m.FixtureCalendarPage,
  })),
);
const ContributePage = lazy(() =>
  import("../features/contributions/ContributePage").then((m) => ({ default: m.ContributePage })),
);
const PrivacyPage = lazy(() =>
  import("../features/privacy/PrivacyPage").then((m) => ({ default: m.PrivacyPage })),
);
// The usage record's admin page (ADR 0016): behind Cloudflare Access, in no navigation.
const UsageAdminPage = lazy(() =>
  import("../features/usageAdmin/UsageAdminPage").then((m) => ({ default: m.UsageAdminPage })),
);

const queryClient = new QueryClient({
  defaultOptions: { queries: { retry: 1, refetchOnWindowFocus: false } },
});

export function App() {
  return (
    <LanguageProvider>
      <LocalizedApp basename={import.meta.env.BASE_URL} />
      <OpeningMark />
    </LanguageProvider>
  );
}

function LocalizedApp({ basename }: { basename: string }) {
  const { messages } = useLanguage();
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter basename={basename}>
        {/* The shell reads the visitor's league and member through the identity module. */}
        <RoutePreload />
        <UsagePageOpen />
        <UsageBehaviour />
        <AdminHeatmap />
        <IdentifiedShell>
          <RouteErrorBoundary>
            <Suspense fallback={<PageLoading label={messages.common.loading} />}>
              <Routes>
                <Route path="/" element={<LeagueEntryPage />} />
                {/* Every league address names its league; the old shape without the
                    number goes through the gate, which rewrites it to the current league.
                    The gate then asks who the visitor is before the page is drawn. A
                    league the site does not publish opens from the FPL forwarder instead
                    (#983 step 4), behind the same member step wherever the league's own tree
                    stands above it; one longer than the step's names keeps its open table
                    for a visitor who did not come to say who they are. */}
                {["/league", "/league/members", "/league/:leagueId/members"].map((root) => (
                  <Route
                    key={root}
                    path={root}
                    element={
                      <LeagueGate
                        forwarded={
                          <ForwardedLeagueStep
                            withoutTree={<ForwardedLeaguePage />}
                            openTable={<ForwardedLeaguePage />}
                          >
                            <ForwardedLeagueHome table={<ForwardedLeaguePage />}>
                              <LeagueMembersPage />
                            </ForwardedLeagueHome>
                          </ForwardedLeagueStep>
                        }
                      >
                        <LeagueMembersPage />
                      </LeagueGate>
                    }
                  />
                ))}
                {/* A league's own address opens its League page once the member step is
                    taken, published or not: a published league's was its League Analysis
                    page, whose weekly scoreboard the League page now holds. An unpublished
                    league without a tree of its own, or longer than the step's names, keeps
                    its table here. */}
                <Route
                  path="/league/:leagueId"
                  element={
                    <LeagueGate
                      forwarded={
                        <ForwardedLeagueStep
                          withoutTree={<ForwardedLeaguePage />}
                          openTable={<ForwardedLeaguePage />}
                        >
                          <FormerAnalysisAddress />
                        </ForwardedLeagueStep>
                      }
                    >
                      <FormerAnalysisAddress />
                    </LeagueGate>
                  }
                />
                {/* A member's page and each of their tools: one route with the tool as an
                    optional last segment, so moving between them keeps the page mounted and
                    a plan the device computed stays. The history's own address ranks above
                    it, as a fixed segment does over a parameter. */}
                {[
                  "/league/members/:entryId/:tool?",
                  "/league/:leagueId/members/:entryId/:tool?",
                ].map((root) => (
                  <Route
                    key={root}
                    path={root}
                    element={
                      <LeagueGate
                        forwarded={
                          <ForwardedMemberGate>
                            <LeagueMemberPage />
                          </ForwardedMemberGate>
                        }
                      >
                        <LeagueMemberPage />
                      </LeagueGate>
                    }
                  />
                ))}
                {[
                  "/league/members/:entryId/history",
                  "/league/:leagueId/members/:entryId/history",
                ].map((root) => (
                  <Route
                    key={root}
                    path={root}
                    element={
                      <LeagueGate
                        forwarded={
                          <ForwardedMemberGate>
                            <LeagueMemberHistoryPage />
                          </ForwardedMemberGate>
                        }
                      >
                        <LeagueMemberHistoryPage />
                      </LeagueGate>
                    }
                  />
                ))}
                {/* The member against the system's suggestion, week by week. */}
                {["/league/members/:entryId/vs", "/league/:leagueId/members/:entryId/vs"].map(
                  (root) => (
                    <Route
                      key={root}
                      path={root}
                      element={
                        <LeagueGate
                          forwarded={
                            <ForwardedMemberGate>
                              <LeagueMemberVsPage />
                            </ForwardedMemberGate>
                          }
                        >
                          <LeagueMemberVsPage />
                        </LeagueGate>
                      }
                    />
                  ),
                )}
                {/* LIVE: the member's live week beside one rival, a fixed segment as the
                    history's is, behind the same gates. */}
                {["/league/members/:entryId/live", "/league/:leagueId/members/:entryId/live"].map(
                  (root) => (
                    <Route
                      key={root}
                      path={root}
                      element={
                        <LeagueGate
                          forwarded={
                            <ForwardedMemberGate>
                              <LivePage />
                            </ForwardedMemberGate>
                          }
                        >
                          <LivePage />
                        </LeagueGate>
                      }
                    />
                  ),
                )}
                {[
                  "/league/members/:entryId/decisionopt",
                  "/league/:leagueId/members/:entryId/decisionopt",
                ].map((root) => (
                  <Route
                    key={root}
                    path={root}
                    element={
                      <LeagueGate
                        forwarded={
                          <ForwardedMemberGate>
                            <LLMOptPage />
                          </ForwardedMemberGate>
                        }
                      >
                        <LLMOptPage />
                      </LeagueGate>
                    }
                  />
                ))}
                {/* Lig Röntgeni: who holds whom, behind the same two steps. A league the
                    site does not publish draws it from the first page of its table. */}
                <Route
                  path="/league/:leagueId/xray"
                  element={
                    <LeagueGate
                      forwarded={
                        <ForwardedXrayPage>
                          <XrayPage />
                        </ForwardedXrayPage>
                      }
                    >
                      <XrayPage />
                    </LeagueGate>
                  }
                />
                {/* How notifications are received: the reminder's page under the member's. It
                    reads no league data, so no gate stands in front of it. */}
                <Route
                  path="/league/:leagueId/members/:entryId/reminder"
                  element={<ReminderPage />}
                />
                {/* The chip calendar for anyone: a team number, and that team's calendar. */}
                <Route path={CHIP_FINDER_ADDRESS} element={<ChipFinderPage />} />
                {/* The half-time report: no gate and no member step, since the link is given to
                    the league's own group and anybody there may open anybody's. */}
                <Route path={`${HALF_TIME_ADDRESS}/:entryId?`} element={<HalfTimePage />} />
                {/* One FPL team on its own, from the forwarder's bundle: no league, so no
                    gate and no member step. Its chip calendar is the same route, so a plan
                    computed on either page is there on the other. */}
                <Route
                  path="/entry/:entryId/:tool?"
                  element={
                    <ForwardedMemberGate standalone>
                      <LeagueMemberPage />
                    </ForwardedMemberGate>
                  }
                />
                {/* One team's live week on its own: no league, so no rival. */}
                <Route
                  path="/entry/:entryId/live"
                  element={
                    <ForwardedMemberGate standalone>
                      <LivePage />
                    </ForwardedMemberGate>
                  }
                />
                <Route
                  path="/entry/:entryId/decisionopt"
                  element={
                    <ForwardedMemberGate standalone>
                      <LLMOptPage />
                    </ForwardedMemberGate>
                  }
                />
                {[
                  "/league/members/:entryId/llmopt",
                  "/league/:leagueId/members/:entryId/llmopt",
                  "/entry/:entryId/llmopt",
                ].map((former) => (
                  <Route key={former} path={former} element={<FormerRulesAddress />} />
                ))}
                <Route path="/fixtures" element={<FixturesPage />} />
                <Route path="/privacy" element={<PrivacyPage />} />
                {import.meta.env.VITE_ADVICE_API_ORIGIN && (
                  <Route path="/contribute" element={<ContributePage />} />
                )}
                <Route path="/admin/usage" element={<UsageAdminPage />} />
                <Route path="*" element={<EmptyState page title={messages.shell.notFound} />} />
              </Routes>
            </Suspense>
          </RouteErrorBoundary>
        </IdentifiedShell>
      </BrowserRouter>
    </QueryClientProvider>
  );
}
