/**
 * The member step in front of a forwarded league's own pages (its League page, its own
 * address and Lig Röntgeni), as a published league has it. Where the forwarded league gate
 * stood the league's tree above the page, "Sen kimsin?" asks who the visitor is before the
 * page is drawn, at the same address, and a visitor who came from the league number is then
 * sent to their own page. While the tree is on its way the step waits. A league with no tree
 * (the directory names no capture's table) has no member page to send anyone to, so
 * `withoutTree` is drawn instead.
 *
 * The step lists the first 2,000 names of a league at most. A league whose table goes on past
 * its first page therefore keeps its open table (`openTable`) for a visitor who did not come
 * to say who they are: there a visitor further down finds their own row, and is asked on
 * their own page, as before. The league number, "Ligini bul" and Değiştir still bring the step
 * first, and the step links the open table.
 */

import { useContext, type ReactNode } from "react";
import { useLocation, useSearchParams } from "react-router";

import { EmptyState } from "../../../design/components/EmptyState";
import { useLanguage } from "../../../i18n/context";
import { arrivedToPick } from "../../../lib/leagueAddresses";
import { LeagueContext } from "../LeagueContext";
import { MemberGate } from "../pages/MemberGate";
import { useForwardedLeague } from "./ForwardedLeagueContext";
import { newestDeviceTable } from "./reads";
import { useCaptureTable, useDirectory, useForwardedStandings } from "./useForwardedReads";

/**
 * Whether the forwarded league's table goes on past its first page, from the gate's own read
 * of page 1 under the same key; false outside a forwarded league.
 */
function useLongTable(): boolean {
  const league = useForwardedLeague();
  const first = useForwardedStandings(league?.leagueId ?? null, 1, league?.scoring ?? "classic");
  return first.data?.has_next === true;
}

export function ForwardedLeagueStep({
  children,
  withoutTree,
  openTable,
}: {
  children: ReactNode;
  /** What the address draws when the league has no tree: no member can be named there. */
  withoutTree: ReactNode;
  /**
   * What the address draws without the step for a league whose table goes on past its first
   * page, unless the visitor came to say who they are. None: the step stands for every league.
   */
  openTable?: ReactNode;
}) {
  const { messages } = useLanguage();
  const tree = useContext(LeagueContext);
  const { state } = useLocation();
  const longTable = useLongTable();
  // The gate's own two reads, under the same keys: asked here only to tell a tree still on
  // its way from one the directory does not name.
  const directory = useDirectory();
  const tableRef = directory.data ? newestDeviceTable(directory.data) : null;
  const table = useCaptureTable(tableRef);
  if (tree !== null) {
    if (openTable !== undefined && longTable && !arrivedToPick(state)) return <>{openTable}</>;
    return <MemberGate>{children}</MemberGate>;
  }
  if (directory.isPending || (tableRef !== null && table.isPending)) {
    return <EmptyState title={messages.common.loading} />;
  }
  return <>{withoutTree}</>;
}

/**
 * A forwarded league's League page once the member step is taken. A classic league whose
 * table fits on one page opens the League page a published league has (`children`): the
 * podium, the chips each team has left, the race and the weekly scoreboard, read from the
 * league's own tree. A longer table, or a head-to-head one, keeps the forwarded table
 * (`table`), read a page at a time, with the week's pairings for a head-to-head league.
 */
export function ForwardedLeagueHome({
  children,
  table,
}: {
  children: ReactNode;
  table: ReactNode;
}) {
  const league = useForwardedLeague();
  const [search] = useSearchParams();
  const longTable = useLongTable();
  const first = useForwardedStandings(league?.leagueId ?? null, 1, league?.scoring ?? "classic");
  const onePage =
    league?.scoring === "classic" && first.data !== undefined && !longTable && !search.has("page");
  return <>{onePage ? children : table}</>;
}
