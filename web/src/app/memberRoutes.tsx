/**
 * A member's addresses, one row per page: where each is served, and what a league the site does
 * not publish shows in its place.
 */

import type { ReactElement } from "react";
import { Route } from "react-router";

import { LeagueGate } from "../features/league/pages/LeagueGate";
import { OwnPageAddress } from "./OwnPageAddress";
import {
  ForwardedMemberGate,
  LeagueMemberHistoryPage,
  LeagueMemberPage,
  LeagueMemberVsPage,
  LivePage,
  LLMOptPage,
} from "./pages";

/** What a league the site does not publish shows at one of a member's addresses. */
type InPlaceOf =
  /** The same page, behind the member gate that builds the league's tree from FPL's documents. */
  | "the same page"
  /**
   * The member's own page: the address's page reads the suggestions the site recorded, which a
   * league it does not publish has none of.
   */
  | "the member's own page";

export interface MemberPage {
  /** What follows `members/:entryId` in the address. */
  readonly tail: string;
  readonly page: ReactElement;
  readonly unpublished: InPlaceOf;
  /** The page opens for one FPL team on its own as well, at `/entry/:entryId` and the same tail. */
  readonly ownTeam: boolean;
}

/**
 * A member's pages. The member's page and each of their tools are one route, the tool an
 * optional last segment, so moving between them keeps the page mounted and a plan the device
 * computed stays; a fixed segment (the history's, LIVE's) ranks above it, as a fixed segment
 * does over a parameter. Each is served under the league's number and in the old shape without
 * it, which the gate rewrites to the current league; the gate then asks who the visitor is
 * before the page is drawn.
 */
export const MEMBER_PAGES: readonly MemberPage[] = [
  { tail: "/:tool?", page: <LeagueMemberPage />, unpublished: "the same page", ownTeam: true },
  // The weekly suggestion history, and the member against the system's suggestion week by week.
  {
    tail: "/history",
    page: <LeagueMemberHistoryPage />,
    unpublished: "the member's own page",
    ownTeam: false,
  },
  {
    tail: "/vs",
    page: <LeagueMemberVsPage />,
    unpublished: "the member's own page",
    ownTeam: false,
  },
  // LIVE: the member's live week beside one rival; for one team on its own, no rival.
  { tail: "/live", page: <LivePage />, unpublished: "the same page", ownTeam: true },
  { tail: "/decisionopt", page: <LLMOptPage />, unpublished: "the same page", ownTeam: true },
];

/** One of a member's pages: under a league in both shapes, and for one team on its own. */
export function memberRoutes({ tail, page, unpublished, ownTeam }: MemberPage): ReactElement[] {
  const inPlace =
    unpublished === "the same page" ? (
      <ForwardedMemberGate>{page}</ForwardedMemberGate>
    ) : (
      <OwnPageAddress />
    );
  const routes = ["/league/members/:entryId", "/league/:leagueId/members/:entryId"].map((root) => (
    <Route
      key={root + tail}
      path={root + tail}
      element={<LeagueGate forwarded={inPlace}>{page}</LeagueGate>}
    />
  ));
  // One FPL team on its own, from the forwarder's bundle: no league, so no gate and no member
  // step. Its chip calendar is the member page's route, so a plan computed on either page is
  // there on the other.
  if (ownTeam) {
    routes.push(
      <Route
        key={`/entry/:entryId${tail}`}
        path={`/entry/:entryId${tail}`}
        element={<ForwardedMemberGate standalone>{page}</ForwardedMemberGate>}
      />,
    );
  }
  return routes;
}
