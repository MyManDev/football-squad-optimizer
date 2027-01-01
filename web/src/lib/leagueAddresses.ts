/**
 * The addresses of the league pages, written once. The league number is in every address
 * under /league: the number chooses the league, the rest of the address names the page.
 */

export const LEAGUE_ROOT = "/league";

/** The site's first page: the two doors, the optimizer and the games. */
export const FRONT_DOOR_ADDRESS = "/";

/** The optimizer's first step, where a league number is typed: the first door leads here. */
export const OPTIMIZER_ADDRESS = "/optimizer";

/** The chip calendar's own address, where anyone types their team number. */
export const CHIP_FINDER_ADDRESS = "/cip";

/** The half-time report's own address, which no page links: the league is given it. */
export const HALF_TIME_ADDRESS = "/devre-arasi";

/** The bug report page, linked from the sidebar's foot on every page. */
export const REPORT_ADDRESS = "/report";

/** The games page, open to anyone: it needs no league and no member. */
export const GAMES_ADDRESS = "/games";

/** PL QUIZ, the first game, under the games page. */
export const PL_QUIZ_ADDRESS = `${GAMES_ADDRESS}/pl-quiz`;

/** Kör Kaptan, the second game, beside it. */
export const BLIND_CAPTAIN_ADDRESS = `${GAMES_ADDRESS}/blind-captain`;

/** PL TARİHİ, the third game: the league's history, played by category. */
export const PL_HISTORY_ADDRESS = `${GAMES_ADDRESS}/pl-history`;

/** KAÇ PUAN?, the fourth game: a real starting eleven, and a guess at what it scored. */
export const HOW_MANY_POINTS_ADDRESS = `${GAMES_ADDRESS}/how-many-points`;

/** Whether a path is the games page or one of its games, with or without a closing slash. */
export function isGamesAddress(pathname: string): boolean {
  return /^\/games(?:\/|$)/.test(pathname);
}

/** One member's half, which anybody may open. */
export function halfTimeAddress(entryId: number): string {
  return `${HALF_TIME_ADDRESS}/${entryId}`;
}

/**
 * A league's own address: any league opens its League page from here (`membersAddress`) once
 * the visitor has said who they are. One the site does not publish is read from the FPL
 * forwarder, and keeps its table here only where it has no tree of its own.
 */
export function leagueAddress(leagueId: number): string {
  return `${LEAGUE_ROOT}/${leagueId}`;
}

/** The League page: the league's table, its race and its weekly scoreboard. */
export function membersAddress(leagueId: number): string {
  return `${leagueAddress(leagueId)}/members`;
}

/** Lig Röntgeni: who holds whom in the league, a page every league has under its number. */
export function xrayAddress(leagueId: number): string {
  return `${leagueAddress(leagueId)}/xray`;
}

/** Whether a path is a league's Lig Röntgeni page, with or without a closing slash. */
export function isXrayAddress(pathname: string): boolean {
  return /^\/league\/\d+\/xray\/?$/.test(pathname);
}

/** Oyuncular: every player of the game beside the league, a page every league has. */
export function playersAddress(leagueId: number): string {
  return `${leagueAddress(leagueId)}/players`;
}

/** Whether a path is a league's Oyuncular page, with or without a closing slash. */
export function isPlayersAddress(pathname: string): boolean {
  return /^\/league\/\d+\/players\/?$/.test(pathname);
}

/** A member's decision page; `search` is a query string with its leading '?', or "". */
export function memberAddress(leagueId: number, entryId: number | string, search = ""): string {
  return `${membersAddress(leagueId)}/${entryId}${search}`;
}

/**
 * One FPL team's page on its own, read through the forwarder (#983 step 4): no league
 * number, since the team is not opened from a league.
 */
export function entryAddress(entryId: number | string): string {
  return `/entry/${entryId}`;
}

/** The team's rules and plans, DecisionOPT, under its league or on its own. */
export function llmoptAddress(leagueId: number, entryId: number | string): string {
  const team = leagueId > 0 ? memberAddress(leagueId, entryId) : entryAddress(entryId);
  return `${team}/decisionopt`;
}

export function isLLMOptAddress(pathname: string): boolean {
  return /^\/(?:league(?:\/\d+)?\/members|entry)\/\d+\/decisionopt\/?$/.test(pathname);
}

/**
 * Where the address the rules page had before it was named DecisionOPT leads: the same
 * team's page under the name it has now. Null for any other address.
 */
export function formerRulesAddress(pathname: string): string | null {
  const former = /^(\/(?:league(?:\/\d+)?\/members|entry)\/\d+)\/llmopt\/?$/.exec(pathname);
  return former === null ? null : `${former[1]}/decisionopt`;
}

export function memberHistoryAddress(leagueId: number, entryId: number | string): string {
  return `${memberAddress(leagueId, entryId)}/history`;
}

/** How notifications are received: the reminder's own page under the member's (ADR 0013). */
export function memberReminderAddress(leagueId: number, entryId: number | string): string {
  return `${memberAddress(leagueId, entryId)}/reminder`;
}

/** The member's week-by-week comparison with the system's suggestion: VS SQUADOPT. */
export function memberVsAddress(leagueId: number, entryId: number | string): string {
  return `${memberAddress(leagueId, entryId)}/vs`;
}

/** The member's live week beside one rival: LIVE. */
export function memberLiveAddress(leagueId: number, entryId: number | string): string {
  return `${memberAddress(leagueId, entryId)}/live`;
}

/** One FPL team's live week on its own, with no league and so no rival. */
export function entryLiveAddress(entryId: number | string): string {
  return `${entryAddress(entryId)}/live`;
}

/** A league member's LIVE page, with or without a closing slash. */
const LIVE_ADDRESS = /\/members\/[^/]+\/live\/?$/;

/** Whether a path is a league member's LIVE page, with or without a closing slash. */
export function isLiveAddress(pathname: string): boolean {
  return LIVE_ADDRESS.test(pathname);
}

/** A team's LIVE page: under its league, or on its own for league 0. */
export function liveAddress(leagueId: number, entryId: number | string): string {
  return leagueId > 0 ? memberLiveAddress(leagueId, entryId) : entryLiveAddress(entryId);
}

/**
 * The member's tools, each a page of its own under the member's page that the sidebar
 * links once the visitor has said who they are: the duel, and the chips and free transfers.
 */
export const MEMBER_TOOLS = ["duel", "chips"] as const;

export type MemberTool = (typeof MEMBER_TOOLS)[number];

export function isMemberTool(value: string | undefined): value is MemberTool {
  return (MEMBER_TOOLS as readonly (string | undefined)[]).includes(value);
}

/**
 * Tool pages the member's page no longer has. An address that still names one opens another
 * page of the same member (`retiredMemberToolAddress`).
 */
export const RETIRED_MEMBER_TOOLS: readonly string[] = ["current-squad", "card", "what-if"];

export function isRetiredMemberTool(value: string | undefined): boolean {
  return value !== undefined && RETIRED_MEMBER_TOOLS.includes(value);
}

/**
 * Where an address of a retired tool page leads: the what-if squad's to the member's rules
 * page, which carries no plan in its address; the others to the member's own page, with the
 * plan the address carried. Null for a word that names no retired page.
 */
export function retiredMemberToolAddress(
  leagueId: number,
  entryId: number | string,
  tool: string | undefined,
  search = "",
): string | null {
  if (!isRetiredMemberTool(tool)) return null;
  if (tool === "what-if") return llmoptAddress(leagueId, entryId);
  return leagueId > 0 ? memberAddress(leagueId, entryId, search) : entryAddress(entryId);
}

/**
 * A member's tool page; `search` carries the plan, as on the decision page. A team opened on
 * its own, league 0, has the chips page under its own address; the duel needs a league.
 */
export function memberToolAddress(
  leagueId: number,
  entryId: number | string,
  tool: MemberTool,
  search = "",
): string {
  const team = leagueId > 0 ? memberAddress(leagueId, entryId) : entryAddress(entryId);
  return `${team}/${tool}${search}`;
}

/** The league number an address under /league names, or null where it names none. */
export function leagueIdInAddress(pathname: string): number | null {
  const match = /^\/league\/(\d+)(?:\/|$)/.exec(pathname);
  if (!match) return null;
  const id = Number(match[1]);
  return Number.isSafeInteger(id) && id > 0 ? id : null;
}

/**
 * Where an address from before the league number lived: `/league/members/...` becomes the
 * same page under the given league. `/league` was the weekly scoreboard's page, and the
 * scoreboard now stands on the League page, so it becomes that league's League page. Null for
 * an address that already names a league or is not a league page.
 */
export function legacyLeagueAddress(pathname: string, leagueId: number): string | null {
  if (leagueIdInAddress(pathname) !== null) return null;
  if (pathname === LEAGUE_ROOT || pathname === `${LEAGUE_ROOT}/`) return membersAddress(leagueId);
  const rest = /^\/league\/(members(?:\/.*)?)$/.exec(pathname);
  return rest ? `${leagueAddress(leagueId)}/${rest[1]}` : null;
}

/**
 * What a navigation asks of the "Sen kimsin?" step, carried in the router's state (which
 * a reload keeps). `FIND_YOURSELF`: once the visitor has said who they are, open their own
 * page. `PICK_HERE`: open the address they are on.
 */
export const FIND_YOURSELF = { identity: "find" } as const;
export const PICK_HERE = { identity: "here" } as const;
export type IdentityStep = typeof FIND_YOURSELF | typeof PICK_HERE;

function identityStep(state: unknown): unknown {
  return typeof state === "object" && state !== null
    ? (state as { identity?: unknown }).identity
    : undefined;
}

/** The navigation asked for the visitor's own page once they say who they are. */
export function asksForOwnPage(state: unknown): boolean {
  return identityStep(state) === FIND_YOURSELF.identity;
}

/** The navigation came to the step on purpose, so the step takes focus. */
export function arrivedToPick(state: unknown): boolean {
  const step = identityStep(state);
  return step === FIND_YOURSELF.identity || step === PICK_HERE.identity;
}
