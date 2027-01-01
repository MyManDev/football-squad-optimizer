/**
 * The site's pages and how their code loads: each page is its own chunk, loaded as its route is
 * first drawn, except the member page and LIVE, whose code starts as the address arrives.
 */

import { lazy, use, useEffect } from "react";
import { useLocation } from "react-router";

import { CHIP_FINDER_ADDRESS, formerRulesAddress, isLLMOptAddress } from "../lib/leagueAddresses";

export const FrontDoorPage = lazy(() =>
  import("../features/frontDoor/FrontDoorPage").then((m) => ({ default: m.FrontDoorPage })),
);
export const LeagueEntryPage = lazy(() =>
  import("../features/league/pages/LeagueEntryPage").then((m) => ({ default: m.LeagueEntryPage })),
);
export const LeagueMembersPage = lazy(() =>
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

export function LeagueMemberPage() {
  const module = use(loadLeagueMemberPage());
  return <module.LeagueMemberPage />;
}

type LivePageModule = typeof import("../features/league/pages/LivePage");
let livePage: Promise<LivePageModule> | null = null;

/** LIVE's code, its own chunk, loaded once and read with `use` as the member page's is. */
function loadLivePage(): Promise<LivePageModule> {
  if (livePage === null) {
    const loading = import("../features/league/pages/LivePage");
    livePage = loading;
    void loading.then((module) => {
      Object.assign(loading, { status: "fulfilled", value: module });
    });
  }
  return livePage;
}

export function LivePage() {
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
export function RoutePreload() {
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
export const ForwardedLeaguePage = lazy(() =>
  import("../features/league/pages/ForwardedLeaguePage").then((m) => ({
    default: m.ForwardedLeaguePage,
  })),
);
export const ForwardedMemberGate = lazy(() =>
  import("../features/league/pages/ForwardedMemberGate").then((m) => ({
    default: m.ForwardedMemberGate,
  })),
);
export const LeagueMemberVsPage = lazy(() =>
  import("../features/league/pages/LeagueMemberVsPage").then((m) => ({
    default: m.LeagueMemberVsPage,
  })),
);
export const LeagueMemberHistoryPage = lazy(() =>
  import("../features/league/pages/LeagueMemberHistoryPage").then((m) => ({
    default: m.LeagueMemberHistoryPage,
  })),
);
export const XrayPage = lazy(() =>
  import("../features/league/xray/XrayPage").then((m) => ({ default: m.XrayPage })),
);
export const ForwardedXrayPage = lazy(() =>
  import("../features/league/xray/ForwardedXrayPage").then((m) => ({
    default: m.ForwardedXrayPage,
  })),
);
export const PlayersPage = lazy(() =>
  import("../features/league/players/PlayersPage").then((m) => ({ default: m.PlayersPage })),
);
export const ForwardedPlayersPage = lazy(() =>
  import("../features/league/players/ForwardedPlayersPage").then((m) => ({
    default: m.ForwardedPlayersPage,
  })),
);
export const LLMOptPage = lazy(() =>
  import("../features/league/llmopt/LLMOptPage").then((m) => ({ default: m.LLMOptPage })),
);

export const ReminderPage = lazy(() =>
  import("../features/reminder/ReminderPage").then((m) => ({ default: m.ReminderPage })),
);
export const ChipFinderPage = lazy(() =>
  import("../features/league/chips/ChipFinderPage").then((m) => ({ default: m.ChipFinderPage })),
);
export const HalfTimePage = lazy(() =>
  import("../features/league/halfTime/HalfTimePage").then((m) => ({ default: m.HalfTimePage })),
);
export const FixturesPage = lazy(() =>
  import("../features/league/pages/FixtureCalendarPage").then((m) => ({
    default: m.FixtureCalendarPage,
  })),
);
// The games page and each game are a chunk each; a game's bank (the quiz's questions, Kör
// Kaptan's cards, the history questions, the squads of KAÇ PUAN?) is a chunk of its own, asked
// for by the game itself.
export const GamesPage = lazy(() =>
  import("../features/games/GamesPage").then((m) => ({ default: m.GamesPage })),
);
export const PlQuizPage = lazy(() =>
  import("../features/games/plQuiz/PlQuizPage").then((m) => ({ default: m.PlQuizPage })),
);
export const BlindCaptainPage = lazy(() =>
  import("../features/games/blindCaptain/BlindCaptainPage").then((m) => ({
    default: m.BlindCaptainPage,
  })),
);
export const PlHistoryPage = lazy(() =>
  import("../features/games/plHistory/PlHistoryPage").then((m) => ({
    default: m.PlHistoryPage,
  })),
);
export const SquadPointsPage = lazy(() =>
  import("../features/games/squadPoints/SquadPointsPage").then((m) => ({
    default: m.SquadPointsPage,
  })),
);
export const ReportPage = lazy(() =>
  import("../features/report/ReportPage").then((m) => ({ default: m.ReportPage })),
);
export const ContributePage = lazy(() =>
  import("../features/contributions/ContributePage").then((m) => ({ default: m.ContributePage })),
);
export const PrivacyPage = lazy(() =>
  import("../features/privacy/PrivacyPage").then((m) => ({ default: m.PrivacyPage })),
);
// The usage record's admin page (ADR 0016): behind Cloudflare Access, in no navigation.
export const UsageAdminPage = lazy(() =>
  import("../features/usageAdmin/UsageAdminPage").then((m) => ({ default: m.UsageAdminPage })),
);
