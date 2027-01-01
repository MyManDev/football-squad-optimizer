/**
 * The sidebar's navigation, worked out from the address and the visitor's identity.
 *
 * The league part of the sidebar opens only after both steps, for the same league: a
 * league number, then the member the visitor said they are in it. Until then the first
 * item is 'Ligini bul': the league-number form (the optimizer's first step, behind the front
 * door) with no league, or the "Sen kimsin?" step of the league entered; 'Bu hafta' and 'Lig' are not there at all. Once both steps are
 * taken, 'Bu hafta' leads the list and DecisionOPT follows it (the owner's order of
 * 2026-12-18), then LIVE while the live week is played, then the league and the member's
 * other pages. 'Bu hafta' always means their own decision page (on a rival's page too). 'Lig'
 * is the league's member list, 'Lig Röntgeni' and 'Oyuncular' are the league's pages beside
 * it, one under the other, and each of the member's tools (the duel and the chips) is a page of
 * its own under their page, and so are VS SQUADOPT and their weekly suggestion history, listed
 * only for a league that keeps the site's suggestions. The rule holds per league, so it stands
 * unchanged with many leagues published. The fixtures and the games need no league, so both
 * are listed for every visitor, after whatever the identity lists.
 *
 * Nothing here reads or writes browser storage; the identity is handed in.
 */
import {
  entryAddress,
  entryLiveAddress,
  FIND_YOURSELF,
  GAMES_ADDRESS,
  isGamesAddress,
  isMemberTool,
  leagueIdInAddress,
  llmoptAddress,
  memberAddress,
  memberHistoryAddress,
  memberLiveAddress,
  memberVsAddress,
  membersAddress,
  memberToolAddress,
  OPTIMIZER_ADDRESS,
  playersAddress,
  xrayAddress,
  type IdentityStep,
  type MemberTool,
} from "../../lib/leagueAddresses";

/** The sidebar item of each of the member's tool pages. */
export const TOOL_NAV = {
  duel: "duel",
  chips: "chips",
} as const satisfies Record<MemberTool, string>;

type ToolNavKey = (typeof TOOL_NAV)[MemberTool];

export type NavKey =
  | "vsSquadopt"
  | "findLeague"
  | "thisWeek"
  | "live"
  | "league"
  | "xray"
  | "players"
  | "llmopt"
  | ToolNavKey
  | "history"
  | "fixtures"
  | "games"
  | "contribute";

export interface NavItem {
  key: NavKey;
  to: string;
  /** What the link asks of the identity step, carried in the router's state. */
  state?: IdentityStep;
  active: boolean;
}

/** A member page the visitor opened, with the plan its address carried. */
export interface MemberContext {
  leagueId: number;
  entryId: string;
  /** The decision page's query string with its leading '?', or "" for none. */
  search: string;
}

/** The claimed member as the sidebar shows them. */
export interface ShellMember {
  entryId: number;
  /** The league's name, or its number in words when the name is not known. */
  league: string;
  name: string;
  /** The team, shown under the manager's name; null when the name already is the team. */
  team: string | null;
}

/** The league the visitor is in and the member they said they are in it, if any. */
export interface ShellIdentity {
  leagueId: number | null;
  member: ShellMember | null;
  /**
   * Whether the league keeps the site's weekly suggestions for its members, which VS
   * SQUADOPT and the weekly history read. A league the site does not publish keeps none, so
   * neither page is listed for it. Unstated, the league keeps them.
   */
  records?: boolean;
}

export const NO_IDENTITY: ShellIdentity = { leagueId: null, member: null };

export interface Place {
  pathname: string;
  search: string;
}

const MEMBER_PAGE = /^\/league\/(\d+)\/members\/(\d+)$/;
const MEMBER_WITHOUT_PLAN = /^\/league\/(\d+)\/members\/(\d+)\/(?:history|live|decisionopt)$/;
const MEMBER_TOOL = /^\/league\/(\d+)\/members\/(\d+)\/([a-z-]+)$/;
const STANDALONE_ENTRY = /^\/entry\/(\d+)(?:\/|$)/;

function path(pathname: string): string {
  return pathname.length > 1 ? pathname.replace(/\/+$/, "") : pathname;
}

/**
 * The plan's query as the sidebar carries it: the GOL replay's switch (`replay`) stays on the
 * page it was typed on, so no link of the site ever leads to the replay.
 */
function planSearch(search: string): string {
  const params = new URLSearchParams(search);
  if (!params.has("replay")) return search;
  params.delete("replay");
  const rest = params.toString();
  return rest === "" ? "" : `?${rest}`;
}

/** The member an address is about. Only a published member's number counts. */
export function memberAt(
  place: Place,
): { leagueId: number; entryId: string; search: string | null } | null {
  const pathname = path(place.pathname);
  const page = MEMBER_PAGE.exec(pathname);
  if (page) {
    return { leagueId: Number(page[1]), entryId: page[2]!, search: planSearch(place.search) };
  }
  // These pages carry no member plan in their address.
  const withoutPlan = MEMBER_WITHOUT_PLAN.exec(pathname);
  if (withoutPlan)
    return { leagueId: Number(withoutPlan[1]), entryId: withoutPlan[2]!, search: null };
  // A tool page carries the plan in its address as the decision page does.
  const tool = MEMBER_TOOL.exec(pathname);
  if (tool && isMemberTool(tool[3])) {
    return { leagueId: Number(tool[1]), entryId: tool[2]!, search: planSearch(place.search) };
  }
  return null;
}

/**
 * The sidebar's items. `lastSeen` is the claimed member's own page as last opened in this
 * visit: 'Bu hafta' and the tool pages keep its plan, only for that member in that league.
 * `liveWeek` is whether the live week is being played now: LIVE is listed only then, and on
 * the LIVE page itself, so the page a visitor is on is never missing from the list.
 */
export function navItems(
  place: Place,
  identity: ShellIdentity,
  lastSeen: MemberContext | null = null,
  liveWeek = true,
): NavItem[] {
  const pathname = path(place.pathname);
  const { leagueId, member } = identity;
  const items: NavItem[] = [];

  if (leagueId === null) {
    const entryId = STANDALONE_ENTRY.exec(pathname)?.[1];
    if (entryId !== undefined) {
      const live = entryLiveAddress(entryId);
      const llmopt = llmoptAddress(0, entryId);
      const week = entryAddress(entryId);
      const chips = memberToolAddress(0, entryId, "chips");
      items.push(
        { key: "thisWeek", to: week, active: pathname === week },
        { key: "llmopt", to: llmopt, active: pathname === llmopt },
        { key: "live", to: live, active: pathname === live },
        { key: TOOL_NAV.chips, to: chips, active: pathname === chips },
      );
    }
    items.push({
      key: "findLeague",
      to: OPTIMIZER_ADDRESS,
      active: pathname === OPTIMIZER_ADDRESS,
    });
  } else if (member === null) {
    items.push({
      key: "findLeague",
      to: membersAddress(leagueId),
      state: FIND_YOURSELF,
      active: leagueIdInAddress(pathname) === leagueId,
    });
  } else {
    const entryId = String(member.entryId);
    const plan =
      lastSeen !== null && lastSeen.leagueId === leagueId && lastSeen.entryId === entryId
        ? lastSeen.search
        : "";
    const own = memberAddress(leagueId, entryId);
    const live = memberLiveAddress(leagueId, entryId);
    const league = membersAddress(leagueId);
    const history = memberHistoryAddress(leagueId, entryId);
    const vs = memberVsAddress(leagueId, entryId);
    const llmopt = llmoptAddress(leagueId, entryId);
    const xray = xrayAddress(leagueId);
    const players = playersAddress(leagueId);
    const tool = (name: MemberTool): NavItem => {
      const page = memberToolAddress(leagueId, entryId, name);
      return { key: TOOL_NAV[name], to: `${page}${plan}`, active: pathname === page };
    };
    const records = identity.records !== false;
    items.push(
      { key: "thisWeek", to: `${own}${plan}`, active: pathname === own },
      { key: "llmopt", to: llmopt, active: pathname === llmopt },
      { key: "live", to: live, active: pathname === live },
      { key: "league", to: league, active: pathname === league },
      ...(records
        ? [
            { key: "vsSquadopt" as const, to: vs, active: pathname === vs },
            { key: "history" as const, to: history, active: pathname === history },
          ]
        : []),
      tool("duel"),
      { key: "xray", to: xray, active: pathname === xray },
      { key: "players", to: players, active: pathname === players },
      tool("chips"),
    );
  }

  items.push({ key: "fixtures", to: "/fixtures", active: pathname === "/fixtures" });
  // A game is a page under the games page, so the item stays marked while one is played.
  items.push({ key: "games", to: GAMES_ADDRESS, active: isGamesAddress(pathname) });
  if (import.meta.env.VITE_ADVICE_API_ORIGIN) {
    items.push({ key: "contribute", to: "/contribute", active: pathname === "/contribute" });
  }
  return liveWeek ? items : items.filter((item) => item.key !== "live" || item.active);
}
