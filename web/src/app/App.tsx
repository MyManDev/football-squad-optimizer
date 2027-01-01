import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { Suspense } from "react";
import { BrowserRouter, Route, Routes } from "react-router";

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
} from "../features/league/pages/ForwardedLeagueStep";
import { useLanguage } from "../i18n/context";
import { LanguageProvider } from "../i18n/LanguageProvider";
import {
  BLIND_CAPTAIN_ADDRESS,
  CHIP_FINDER_ADDRESS,
  FRONT_DOOR_ADDRESS,
  GAMES_ADDRESS,
  HALF_TIME_ADDRESS,
  HOW_MANY_POINTS_ADDRESS,
  OPTIMIZER_ADDRESS,
  PL_HISTORY_ADDRESS,
  PL_QUIZ_ADDRESS,
  REPORT_ADDRESS,
} from "../lib/leagueAddresses";
import { AdminHeatmap } from "./AdminHeatmap";
import { FormerAnalysisAddress } from "./FormerAnalysisAddress";
import { FormerRulesAddress } from "./FormerRulesAddress";
import { IdentifiedShell } from "./IdentifiedShell";
import { MEMBER_PAGES, memberRoutes } from "./memberRoutes";
import { OwnReminderPage } from "./OwnReminderPage";
import {
  BlindCaptainPage,
  ChipFinderPage,
  ContributePage,
  FixturesPage,
  ForwardedLeaguePage,
  ForwardedPlayersPage,
  ForwardedXrayPage,
  GamesPage,
  HalfTimePage,
  FrontDoorPage,
  LeagueEntryPage,
  LeagueMembersPage,
  PlayersPage,
  PlHistoryPage,
  PlQuizPage,
  PrivacyPage,
  ReportPage,
  RoutePreload,
  SquadPointsPage,
  UsageAdminPage,
  XrayPage,
} from "./pages";
import { RouteErrorBoundary } from "./RouteErrorBoundary";
import { UsageBehaviour } from "./UsageBehaviour";
import { UsagePageOpen } from "./UsagePageOpen";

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
                {/* The first page is the two doors; the league number is the optimizer's. */}
                <Route path={FRONT_DOOR_ADDRESS} element={<FrontDoorPage />} />
                <Route path={OPTIMIZER_ADDRESS} element={<LeagueEntryPage />} />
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
                {MEMBER_PAGES.flatMap(memberRoutes)}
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
                {/* Oyuncular: every player of the game beside the league, in front of and
                    behind the same steps as Lig Röntgeni. */}
                <Route
                  path="/league/:leagueId/players"
                  element={
                    <LeagueGate
                      forwarded={
                        <ForwardedPlayersPage>
                          <PlayersPage />
                        </ForwardedPlayersPage>
                      }
                    >
                      <PlayersPage />
                    </LeagueGate>
                  }
                />
                {/* How notifications are received: the reminder's page under the member's. It
                    reads no league data, so no gate stands in front of it. */}
                <Route
                  path="/league/:leagueId/members/:entryId/reminder"
                  element={<OwnReminderPage />}
                />
                {/* The chip calendar for anyone: a team number, and that team's calendar. */}
                <Route path={CHIP_FINDER_ADDRESS} element={<ChipFinderPage />} />
                {/* The half-time report: no gate and no member step, since the link is given to
                    the league's own group and anybody there may open anybody's. */}
                <Route path={`${HALF_TIME_ADDRESS}/:entryId?`} element={<HalfTimePage />} />
                {[
                  "/league/members/:entryId/llmopt",
                  "/league/:leagueId/members/:entryId/llmopt",
                  "/entry/:entryId/llmopt",
                ].map((former) => (
                  <Route key={former} path={former} element={<FormerRulesAddress />} />
                ))}
                <Route path="/fixtures" element={<FixturesPage />} />
                {/* The games: open to anyone, with no league and no member step. */}
                <Route path={GAMES_ADDRESS} element={<GamesPage />} />
                <Route path={PL_QUIZ_ADDRESS} element={<PlQuizPage />} />
                <Route path={BLIND_CAPTAIN_ADDRESS} element={<BlindCaptainPage />} />
                <Route path={PL_HISTORY_ADDRESS} element={<PlHistoryPage />} />
                <Route path={HOW_MANY_POINTS_ADDRESS} element={<SquadPointsPage />} />
                <Route path="/privacy" element={<PrivacyPage />} />
                <Route path={REPORT_ADDRESS} element={<ReportPage />} />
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
