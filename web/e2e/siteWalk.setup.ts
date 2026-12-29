import { request, type APIRequestContext } from "@playwright/test";

import type { Publication } from "./liveVisit";
import { PICKS_VARIABLE, type Pick, type Walked, walkedLeagues } from "./siteWalkLeagues";

/**
 * Before any page, one member per walked league, read from the data the site itself reads: the
 * published league's member list, and for any other league the forwarder's first page of
 * standings (a classic league, or a head-to-head one when the forwarder says it is one). A
 * league whose pick fails fails one test and skips its pages, so it costs no time and no
 * reads the others need.
 */

/** Live checks name themselves to the site's edge, which refuses some scripted clients. */
const USER_AGENT = "squadopt-verify/1.0";

interface Answer {
  status: number;
  body: unknown;
}

class PickFailure extends Error {}

async function read(context: APIRequestContext, path: string): Promise<Answer> {
  let status = 0;
  for (let attempt = 0; attempt < 3; attempt += 1) {
    if (attempt > 0) await new Promise((resolve) => setTimeout(resolve, 3_000));
    const answer = await context.get(path);
    status = answer.status();
    // A moment of the game's or the edge's not answering is tried again; a refusal is not.
    if (status === 429 || status >= 500) continue;
    return { status, body: answer.ok() ? await answer.json() : null };
  }
  return { status, body: null };
}

interface Directory {
  payload?: { leagues?: { path?: string }[] };
}

interface Members {
  payload?: {
    league_id?: number;
    league_name?: string | null;
    members?: {
      member_kind?: string;
      entry_id?: number;
      manager_name?: string | null;
      team_name?: string | null;
    }[];
  };
}

interface Standings {
  league?: { name?: string };
  results?: { entry?: number; entry_name?: string; player_name?: string }[];
}

async function publishedMember(context: APIRequestContext): Promise<Publication> {
  const directory = await read(context, "/data/leagues.json");
  const tree = (directory.body as Directory | null)?.payload?.leagues?.[0]?.path;
  if (!tree || !/^leagues\/\d+$/.test(tree))
    throw new PickFailure(`the site's league directory names no league (HTTP ${directory.status})`);
  const list = await read(context, `/data/${tree}/members.json`);
  const payload = (list.body as Members | null)?.payload;
  const member = payload?.members?.find((row) => row.member_kind === "human");
  if (!payload?.league_id || !member?.entry_id)
    throw new PickFailure(`the published member list names no member (HTTP ${list.status})`);
  return {
    leagueId: payload.league_id,
    entryId: member.entry_id,
    leagueName: payload.league_name ?? null,
    managerName: member.manager_name ?? null,
    teamName: member.team_name ?? null,
    weekOpen: false,
  };
}

async function forwardedMember(context: APIRequestContext, leagueId: number): Promise<Publication> {
  let answer = await read(context, `/api/v1/fpl/standings/${leagueId}?page=1`);
  if (answer.status === 404)
    answer = await read(context, `/api/v1/fpl/h2h/${leagueId}/standings?page=1`);
  const standings = answer.body as Standings | null;
  const row = standings?.results?.[0];
  if (!row?.entry)
    throw new PickFailure(`the forwarder's first page names no member (HTTP ${answer.status})`);
  return {
    leagueId,
    entryId: row.entry,
    leagueName: standings?.league?.name ?? null,
    managerName: row.player_name ?? null,
    teamName: row.entry_name ?? null,
    weekOpen: false,
  };
}

async function pick(context: APIRequestContext, league: Walked): Promise<Pick> {
  try {
    const member =
      league.leagueId === null
        ? await publishedMember(context)
        : await forwardedMember(context, league.leagueId);
    return { label: league.label, member, failure: null };
  } catch (error) {
    // Anything else, a network error naming the address included, is said by its kind only.
    const failure =
      error instanceof PickFailure ? error.message : `the read failed (${(error as Error).name})`;
    return { label: league.label, member: null, failure };
  }
}

export default async function setup(): Promise<void> {
  const context = await request.newContext({
    baseURL: process.env.LIVE_BASE_URL,
    userAgent: USER_AGENT,
  });
  try {
    const picks: Pick[] = [];
    for (const league of walkedLeagues(process.env.SITE_WALK_LEAGUES))
      picks.push(await pick(context, league));
    process.env[PICKS_VARIABLE] = JSON.stringify(picks);
  } finally {
    await context.dispose();
  }
}
