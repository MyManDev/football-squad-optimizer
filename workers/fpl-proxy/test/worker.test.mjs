// The FPL forwarder's fetch handler, run with node --test against a fake FPL, a fake site, an
// in-memory cache and a clock the test moves. No Cloudflare account and no network.
//
// What a reader of these answers relies on is pinned here: the three routes answer only their
// trimmed documents, every answer is JSON with the marker header, nothing of FPL's own JSON
// leaks, each copy lives as long as ADR 0012 says, and when FPL refuses or fails the last good
// copy comes back with its original source time.

import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import { describe, it } from "node:test";

import entryPoint from "../src/index.js";
import {
  BUNDLE_CONTRACT,
  BUNDLE_PLAYING_TTL_SECONDS,
  CACHE_HEADER,
  EVENTS_TTL_SECONDS,
  LAST_GOOD_EXTRA_SECONDS,
  LIVE_CONTRACT,
  MARKER_HEADER,
  MARKER_VALUE,
  NOT_FOUND_TTL_SECONDS,
  PLAYERS_TTL_SECONDS,
  SCHEDULE_CACHE_KEY,
  SCHEDULE_TTL_SECONDS,
  SCHEDULE_URL,
  STANDINGS_CONTRACT,
  STANDINGS_TTL_SECONDS,
  USER_AGENT,
  cacheKeys,
  untilNextDeadline,
  upstreamPaths,
} from "../src/proxy.js";
import { createWorker } from "../src/worker.js";
import { contractFile, problems } from "./schema.mjs";
import {
  LATE,
  MARKER,
  NOW_MS,
  OPENER,
  SITE,
  bootstrapAnswer,
  bundleWorld,
  deadlineMs,
  entryAnswer,
  fakeFetch,
  fifteen,
  fixturesAnswer,
  fixturesJson,
  h2hMatchesPage,
  h2hStandingsPage,
  historyAnswer,
  fpl,
  liveWorld,
  memoryCache,
  picksAnswer,
  standingsPage,
  status,
  testClock,
} from "./support.mjs";

const REPOSITORY = new URL("../../../", import.meta.url);

/** One Worker over one fake world, with its cache, clock, calls and log lines. */
function harness(answers, { start = NOW_MS } = {}) {
  const clock = testClock(start);
  const cache = memoryCache(clock);
  const upstream = fakeFetch(answers);
  const lines = [];
  const worker = createWorker({
    fetch: upstream.fetchImpl,
    cache,
    now: clock.now,
    log: (event, fields) => lines.push({ event, ...fields }),
  });
  const get = async (path, init = {}) => {
    const response = await worker.fetch(new Request(`${SITE}${path}`, init));
    const text = await response.text();
    return { response, text, body: text === "" ? null : JSON.parse(text) };
  };
  return { clock, cache, upstream, lines, worker, get };
}

function assertJsonAndMarked(response, label) {
  assert.match(response.headers.get("content-type"), /^application\/json\b/, label);
  assert.equal(response.headers.get(MARKER_HEADER), MARKER_VALUE, label);
  assert.equal(response.headers.get("cache-control"), "no-store", label);
}

const standingsWorld = () => ({
  [fpl(upstreamPaths.classicStandings(314, 1))]: standingsPage({ page: 1, hasNext: true }),
  [fpl(upstreamPaths.classicStandings(314, 2))]: standingsPage({ page: 2, rows: 2 }),
});

const fplCalls = (calls) => calls.filter((call) => call.url.startsWith("https://fantasy."));

describe("every answer", () => {
  it("is JSON with the marker header, refusals and errors included", async () => {
    const world = { ...standingsWorld(), ...bundleWorld(), ...liveWorld() };
    const { get } = harness(world);
    const paths = [
      "/api/v1/fpl/standings/314?page=1",
      "/api/v1/fpl/entry/101/bundle?gw=10",
      "/api/v1/fpl/live/9",
      "/api/v1/fpl/nothing-here",
      "/api/v1/fpl/standings/abc?page=1",
      "/api/v1/fpl/standings/314?page=1001",
      "/api/v1/fpl/live/12",
    ];
    for (const path of paths) {
      const { response, body } = await get(path);
      assertJsonAndMarked(response, path);
      assert.equal(typeof body, "object", path);
    }
    const { response, body } = await get("/api/v1/fpl/live/9", { method: "POST" });
    assert.equal(response.status, 405);
    assert.equal(response.headers.get("allow"), "GET");
    assertJsonAndMarked(response, "POST");
    assert.equal(body.error, "method_not_allowed");
  });

  it("refuses a path outside the allowlist, a non-numeric id and page 1001 without asking anyone", async () => {
    const { get, upstream } = harness({});
    for (const path of [
      "/api/v1/fpl/bootstrap-static/",
      "/api/v1/fpl/entry/101/history/",
      "/api/v1/fpl/standings/abc?page=1",
      "/api/v1/fpl/entry/0/bundle?gw=10",
      "/api/v1/fpl/entry/-3/bundle?gw=10",
      "/api/v1/fpl/standings/314?page=1001",
      "/api/v1/fpl/live/0",
    ]) {
      const { response, body } = await get(path);
      assert.equal(response.status, 404, path);
      assert.equal(body.error, "not_found", path);
    }
    assert.equal(upstream.calls.length, 0);
  });

  it("answers an unexpected failure with a JSON 500 that still carries the marker", async () => {
    const worker = createWorker({ fetch: async () => Response.json({}), log: () => {} });
    const response = await worker.fetch({ method: "GET", url: "not a url" });
    assert.equal(response.status, 500);
    assertJsonAndMarked(response, "500");
    assert.deepEqual(await response.json(), { error: "internal" });
  });
});

describe("standings", () => {
  it("reads and caches Turkey page 406 without fetching any intervening page", async () => {
    const url = fpl(upstreamPaths.classicStandings(239, 406));
    const { get, upstream } = harness({ [url]: standingsPage({ league: 239, page: 406, rows: 50 }) });
    const first = await get("/api/v1/fpl/standings/239?page=406");
    assert.equal(first.response.status, 200);
    assert.equal(first.body.page, 406);
    assert.equal(first.body.results.length, 50);
    assert.deepEqual(problems(await contractFile("fpl_league_standings_v1.schema.json"), first.body), []);
    const again = await get("/api/v1/fpl/standings/239?page=406");
    assert.equal(again.response.headers.get(CACHE_HEADER), "hit");
    assert.deepEqual(again.body, first.body);
    assert.deepEqual(upstream.calls.map((call) => call.url), [url]);
  });

  it("answers fpl_league_standings_v1 exactly as the committed examples show", async () => {
    const examples = await contractFile("fpl_league_standings_v1.examples.json");
    const schema = await contractFile("fpl_league_standings_v1.schema.json");
    const { get } = harness(standingsWorld());
    for (const [name, page] of [
      ["first_page", 1],
      ["last_page", 2],
    ]) {
      const { body, text } = await get(`/api/v1/fpl/standings/314?page=${page}`);
      assert.deepEqual(problems(schema, body), [], name);
      assert.deepEqual(body, examples[name], name);
      assert.ok(!text.includes(MARKER), name);
    }
  });

  it("answers fpl_league_standings_v1, asks FPL once, then serves its copy for 10 minutes", async () => {
    const { get, upstream, cache, clock } = harness(standingsWorld());
    const first = await get("/api/v1/fpl/standings/314?page=1");
    assert.equal(first.response.status, 200);
    assert.equal(first.response.headers.get(CACHE_HEADER), "miss");
    assert.equal(first.body.contract_version, STANDINGS_CONTRACT);
    assert.deepEqual(
      problems(await contractFile("fpl_league_standings_v1.schema.json"), first.body),
      [],
    );
    assert.ok(!first.text.includes(MARKER));

    const keys = cacheKeys({ kind: "standings", league: 314, page: 1 });
    assert.equal(cache.stored.get(keys.fresh).maxAge, STANDINGS_TTL_SECONDS);
    assert.equal(
      cache.stored.get(keys.lastGood).maxAge,
      STANDINGS_TTL_SECONDS + LAST_GOOD_EXTRA_SECONDS,
    );

    clock.advance((STANDINGS_TTL_SECONDS - 1) * 1000);
    const again = await get("/api/v1/fpl/standings/314?page=1");
    assert.equal(again.response.headers.get(CACHE_HEADER), "hit");
    assert.equal(again.text, first.text);
    assert.equal(upstream.calls.length, 1);

    clock.advance(1000);
    await get("/api/v1/fpl/standings/314?page=1");
    assert.equal(upstream.calls.length, 2);
  });

  it("asks FPL with the capture's user agent and with Cloudflare's own cache out of the way", async () => {
    const { get, upstream } = harness(standingsWorld());
    await get("/api/v1/fpl/standings/314?page=2");
    assert.equal(upstream.calls.length, 1);
    const [{ url, init }] = upstream.calls;
    assert.equal(url, fpl("leagues-classic/314/standings/?page_standings=2"));
    assert.equal(new Headers(init.headers).get("user-agent"), USER_AGENT);
    assert.deepEqual(init.cf, { cacheTtl: 0 });
    assert.ok(init.signal instanceof AbortSignal);
  });

  it("names a head-to-head league in its refusal, as the capture asks it", async () => {
    const { get, upstream, cache } = harness({
      [fpl(upstreamPaths.classicStandings(77, 1))]: status(404),
      [fpl(upstreamPaths.headToHeadStandings(77))]: { league: { id: 77 }, standings: {} },
    });
    const { response, body } = await get("/api/v1/fpl/standings/77?page=1");
    assert.equal(response.status, 404);
    assertJsonAndMarked(response, "h2h");
    assert.equal(body.error, "head_to_head_league");
    assert.equal(body.league, 77);
    assert.match(body.detail, /league 77 is a head-to-head league/);
    const keys = cacheKeys({ kind: "standings", league: 77, page: 1 });
    assert.equal(cache.stored.get(keys.fresh).maxAge, NOT_FOUND_TTL_SECONDS);
    assert.equal(cache.stored.has(keys.lastGood), false);
    await get("/api/v1/fpl/standings/77?page=1");
    assert.equal(upstream.calls.length, 2, "the refusal is remembered");
  });

  it("says a league FPL does not have is not found, and a page past the end is that page", async () => {
    const { get, upstream } = harness({
      [fpl(upstreamPaths.classicStandings(78, 1))]: status(404),
      [fpl(upstreamPaths.headToHeadStandings(78))]: status(404),
      [fpl(upstreamPaths.classicStandings(314, 9))]: status(404),
    });
    assert.equal((await get("/api/v1/fpl/standings/78?page=1")).body.error, "league_not_found");
    const past = await get("/api/v1/fpl/standings/314?page=9");
    assert.equal(past.body.error, "page_not_found");
    assert.equal(upstream.calls.length, 3, "a later page asks no head-to-head question");
  });
});

describe("the entry bundle", () => {
  it("answers fpl_entry_bundle_v1 exactly as the committed examples show", async () => {
    const examples = await contractFile("fpl_entry_bundle_v1.examples.json");
    const schema = await contractFile("fpl_entry_bundle_v1.schema.json");
    for (const [name, entry] of [
      ["free_hit_walk_back", OPENER],
      ["late_joiner", LATE],
    ]) {
      const { get } = harness(bundleWorld());
      const { response, body, text } = await get(`/api/v1/fpl/entry/${entry}/bundle?gw=10`);
      assert.equal(response.status, 200, name);
      assert.equal(body.contract_version, BUNDLE_CONTRACT);
      assert.deepEqual(problems(schema, body), [], name);
      assert.deepEqual(body, examples[name], name);
      assert.ok(!text.includes(MARKER), name);
    }
  });

  it("reads the held week, walks back past a Free Hit, and reads the opening fifteen", async () => {
    const { get, upstream } = harness(bundleWorld());
    const { body } = await get(`/api/v1/fpl/entry/${OPENER}/bundle?gw=10`);
    assert.deepEqual(
      body.picks.map((picks) => picks.entry_history.event),
      [1, 8, 9],
    );
    assert.equal(body.current_week.gameweek, 9);
    assert.equal(body.current_week.active_chip, "freehit");
    const picksRead = fplCalls(upstream.calls)
      .map((call) => call.url)
      .filter((url) => url.includes("/picks/"));
    assert.deepEqual(picksRead.sort(), [
      fpl(upstreamPaths.picks(OPENER, 1)),
      fpl(upstreamPaths.picks(OPENER, 8)),
      fpl(upstreamPaths.picks(OPENER, 9)),
    ]);
    for (const call of upstream.calls) {
      assert.ok(!call.url.includes("bootstrap-static"), call.url);
    }
  });

  it("reads no picks before the week an entry joined, and no opening picks for it", async () => {
    const { get, upstream } = harness(bundleWorld());
    const { body } = await get(`/api/v1/fpl/entry/${LATE}/bundle?gw=10`);
    assert.deepEqual(
      body.picks.map((picks) => picks.entry_history.event),
      [9],
    );
    assert.deepEqual(body.current_week.pick_order.slice(0, 4), [201, 202, 203, 204]);
    assert.equal(body.current_week.transfer_cost, 4);
    assert.equal(fplCalls(upstream.calls).filter((call) => call.url.includes("/picks/")).length, 1);
  });

  it("carries the current week's block when an earlier table week is asked", async () => {
    const world = bundleWorld();
    const { get } = harness(world);
    const { body } = await get(`/api/v1/fpl/entry/${OPENER}/bundle?gw=9`);
    assert.deepEqual(
      body.picks.map((picks) => picks.entry_history.event),
      [1, 8],
    );
    assert.equal(body.gameweek, 9);
    assert.equal(body.current_week.gameweek, 9);
  });

  it("refuses a table week after the current one without asking FPL", async () => {
    const { get, upstream } = harness(bundleWorld());
    for (const gw of [11, 1]) {
      const { response, body } = await get(`/api/v1/fpl/entry/${OPENER}/bundle?gw=${gw}`);
      assert.equal(response.status, 404, `gw ${gw}`);
      assert.equal(body.error, "not_found");
    }
    assert.equal(fplCalls(upstream.calls).length, 0);
  });

  it("keeps a bundle until the next deadline once the current week is finished", async () => {
    const { get, cache } = harness(bundleWorld());
    await get(`/api/v1/fpl/entry/${OPENER}/bundle?gw=10`);
    const keys = cacheKeys({ kind: "bundle", entry: OPENER, gameweek: 10 });
    const untilDeadline = (deadlineMs(10) - NOW_MS) / 1000;
    assert.equal(cache.stored.get(keys.fresh).maxAge, untilDeadline);
    assert.equal(cache.stored.get(keys.lastGood).maxAge, untilDeadline + LAST_GOOD_EXTRA_SECONDS);
  });

  it("keeps a bundle 10 minutes while the current week is played, or its fixtures unread", async () => {
    const keys = cacheKeys({ kind: "bundle", entry: OPENER, gameweek: 10 });
    const playing = harness(
      bundleWorld({
        week9Fixtures: [
          [91, 1, 2, true],
          [92, 3, 4, false],
        ],
      }),
    );
    await playing.get(`/api/v1/fpl/entry/${OPENER}/bundle?gw=10`);
    assert.equal(playing.cache.stored.get(keys.fresh).maxAge, 600);

    const world = bundleWorld();
    world[fpl(upstreamPaths.fixtures(9))] = status(503);
    const unread = harness(world);
    const { response } = await unread.get(`/api/v1/fpl/entry/${OPENER}/bundle?gw=10`);
    assert.equal(response.status, 200);
    assert.equal(unread.cache.stored.get(keys.fresh).maxAge, 600);
  });

  it("says an entry FPL does not have is not found and remembers it for 10 minutes", async () => {
    const { get, cache } = harness({
      [SCHEDULE_URL]: fixturesJson(),
      [fpl(upstreamPaths.entry(999))]: status(404),
    });
    const { response, body } = await get("/api/v1/fpl/entry/999/bundle?gw=10");
    assert.equal(response.status, 404);
    assert.equal(body.error, "entry_not_found");
    const keys = cacheKeys({ kind: "bundle", entry: 999, gameweek: 10 });
    assert.equal(cache.stored.get(keys.fresh).maxAge, NOT_FOUND_TTL_SECONDS);
  });

  it("reads the current week from the site's fixture list, once per five minutes", async () => {
    const { get, upstream, cache } = harness(bundleWorld());
    await get(`/api/v1/fpl/entry/${OPENER}/bundle?gw=10`);
    await get(`/api/v1/fpl/entry/${LATE}/bundle?gw=10`);
    assert.equal(upstream.calls.filter((call) => call.url === SCHEDULE_URL).length, 1);
    assert.equal(cache.stored.get(SCHEDULE_CACHE_KEY).maxAge, SCHEDULE_TTL_SECONDS);
    assert.deepEqual(Object.keys(JSON.parse(cache.stored.get(SCHEDULE_CACHE_KEY).text).payload), [
      "season",
      "gameweeks",
    ]);
  });
});

describe("the live week", () => {
  it("isolates opt-in activity and legacy cache copies, including last-good fallback", async () => {
    const world = liveWorld({ fixtures: [[91, 1, 2, false]] });
    world[fpl(upstreamPaths.fixtures(9))][0].started = true;
    for (const row of world[fpl(upstreamPaths.live(9))].elements) {
      row.stats.goals_scored = row.id === 1 ? 1 : 0;
      row.stats.assists = 0;
      row.explain = [
        {
          fixture: 91,
          stats: [
            { identifier: "minutes", value: row.stats.minutes },
            { identifier: "goals_scored", value: row.stats.goals_scored },
          ],
        },
      ];
    }
    const { get, upstream, clock, cache } = harness(world);
    const legacy = await get("/api/v1/fpl/live/9");
    const activity = await get("/api/v1/fpl/live/9?view=activity");
    assert.equal(activity.response.status, 200);
    assert.equal(activity.body.contract_version, "week_activity_v1");
    assert.deepEqual(activity.body.week, legacy.body);
    assert.deepEqual(activity.body.activity.in_play_fixtures, [91]);
    assert.equal(activity.body.activity.appearances[0].goals, 1);
    assert.deepEqual(
      problems(await contractFile("week_activity_v1.schema.json"), activity.body),
      [],
    );
    const keys = cacheKeys({ kind: "live", gameweek: 9, view: "activity" });
    assert.equal(cache.stored.get(keys.fresh).maxAge, 60);
    assert.equal(fplCalls(upstream.calls).length, 4);
    await get("/api/v1/fpl/live/9?view=activity");
    assert.equal(fplCalls(upstream.calls).length, 4);
    clock.advance(61_000);
    upstream.answers[fpl(upstreamPaths.live(9))] = status(503);
    const held = await get("/api/v1/fpl/live/9?view=activity");
    assert.equal(held.response.headers.get(CACHE_HEADER), "last-good");
    assert.deepEqual(held.body, activity.body);
    assert.equal((await get("/api/v1/fpl/live/9")).body.contract_version, "week_live_v1");
  });

  it("keeps scoring available when the upstream lacks activity and refuses a future view", async () => {
    const { get } = harness(liveWorld());
    const { response, body } = await get("/api/v1/fpl/live/9?view=activity");
    assert.equal(response.status, 200);
    assert.equal(body.activity, null);
    assert.equal(body.week.contract_version, "week_live_v1");
    assert.equal((await get("/api/v1/fpl/live/10?view=activity")).response.status, 404);
  });

  it("adds each match's score and minute in the matches view, from the same two reads", async () => {
    const world = liveWorld({
      fixtures: [
        [91, 1, 2, false],
        [92, 3, 4, true],
        [93, 5, 6, false],
      ],
    });
    const [playing, over, later] = world[fpl(upstreamPaths.fixtures(9))];
    Object.assign(playing, {
      started: true,
      finished_provisional: false,
      minutes: 67,
      team_h_score: 2,
      team_a_score: 1,
    });
    Object.assign(over, { started: true, finished_provisional: true, minutes: 90 });
    Object.assign(later, { started: false, finished_provisional: false, minutes: 0 });
    const { get, upstream, cache } = harness(world);
    const activity = await get("/api/v1/fpl/live/9?view=activity");
    const reads = fplCalls(upstream.calls).length;
    const matches = await get("/api/v1/fpl/live/9?view=matches");
    assert.equal(matches.response.status, 200);
    assert.equal(matches.body.contract_version, "week_matches_v1");
    assert.deepEqual(matches.body.week, activity.body.week);
    assert.deepEqual(matches.body.activity, activity.body.activity);
    assert.deepEqual(matches.body.matches, [
      { id: 91, started: true, full_time: false, minute: 67, home_score: 2, away_score: 1 },
      { id: 92, started: true, full_time: true, minute: 90, home_score: 1, away_score: 0 },
      { id: 93, started: false, full_time: false, minute: 0, home_score: null, away_score: null },
    ]);
    assert.deepEqual(
      problems(await contractFile("week_matches_v1.schema.json"), matches.body),
      [],
    );
    assert.ok(!matches.text.includes(MARKER));
    // Its own copies: the activity view's are not read for it, and FPL is asked once more.
    assert.equal(fplCalls(upstream.calls).length, reads + 2);
    const keys = cacheKeys({ kind: "live", gameweek: 9, view: "matches" });
    assert.ok(cache.stored.has(keys.fresh) && cache.stored.has(keys.lastGood));
    await get("/api/v1/fpl/live/9?view=matches");
    assert.equal(fplCalls(upstream.calls).length, reads + 2);
  });

  it("keeps the score and activity when the fixtures cannot be read as matches", async () => {
    const { get } = harness(liveWorld());
    const { response, body } = await get("/api/v1/fpl/live/9?view=matches");
    assert.equal(response.status, 200);
    assert.equal(body.contract_version, "week_matches_v1");
    assert.equal(body.matches, null);
    assert.equal(body.week.contract_version, "week_live_v1");
    assert.equal((await get("/api/v1/fpl/live/10?view=matches")).response.status, 404);
  });

  it("answers week_live_v1 in the trimmed source A form of the committed examples", async () => {
    const schema = await contractFile("week_live_v1.schema.json");
    const examples = await contractFile("week_live_v1.examples.json");
    const { get } = harness(liveWorld());
    const { response, body, text } = await get("/api/v1/fpl/live/9");
    assert.equal(response.status, 200);
    assert.equal(body.contract_version, LIVE_CONTRACT);
    assert.deepEqual(problems(schema, body), []);
    assert.ok(!text.includes(MARKER));

    // The examples' shape, as source A serves it: no member blocks, no position or club.
    const example = examples.finished;
    const keysOf = (value) => Object.keys(value).sort();
    assert.deepEqual(
      keysOf(body),
      keysOf(example).filter((key) => key !== "members"),
    );
    assert.deepEqual(keysOf(body.fixtures[0]), keysOf(example.fixtures[0]));
    assert.deepEqual(
      keysOf(body.elements[0]),
      keysOf(example.elements[0]).filter((key) => key !== "position" && key !== "club"),
    );
    assert.equal(body.season, "2026-27");
    assert.deepEqual(
      body.elements.map((element) => element.element_id),
      [1, 2, 3, 4, 5],
    );
    assert.deepEqual(
      body.elements.map((element) => element.card_shown),
      [true, false, false, true, true],
    );
  });

  it("keeps an unfinished week 60 s and a finished one until the next deadline", async () => {
    const keys = cacheKeys({ kind: "live", gameweek: 9 });
    const playing = harness(
      liveWorld({
        fixtures: [
          [91, 1, 2, true],
          [92, 3, 4, false],
        ],
      }),
    );
    await playing.get("/api/v1/fpl/live/9");
    assert.equal(playing.cache.stored.get(keys.fresh).maxAge, 60);
    playing.clock.advance(59_000);
    assert.equal(
      (await playing.get("/api/v1/fpl/live/9")).response.headers.get(CACHE_HEADER),
      "hit",
    );
    playing.clock.advance(1_000);
    assert.equal(
      (await playing.get("/api/v1/fpl/live/9")).response.headers.get(CACHE_HEADER),
      "miss",
    );

    const done = harness(liveWorld());
    await done.get("/api/v1/fpl/live/9");
    assert.equal(done.cache.stored.get(keys.fresh).maxAge, (deadlineMs(10) - NOW_MS) / 1000);
  });

  it("answers the current week or an earlier one, never a later one", async () => {
    const { get, upstream } = harness(liveWorld());
    for (const gw of [10, 38]) {
      const { response, body } = await get(`/api/v1/fpl/live/${gw}`);
      assert.equal(response.status, 404, `gw ${gw}`);
      assert.equal(body.error, "not_found");
    }
    assert.equal(fplCalls(upstream.calls).length, 0);
  });
});

describe("the players route", () => {
  it("answers fpl_players_v1 exactly as the committed example shows, kept ten minutes", async () => {
    const examples = await contractFile("fpl_players_v1.examples.json");
    const schema = await contractFile("fpl_players_v1.schema.json");
    const { get, cache, clock, upstream } = harness({
      [fpl(upstreamPaths.bootstrap())]: bootstrapAnswer(),
    });
    clock.set(Date.parse(examples.three_players.source_time));
    const first = await get("/api/v1/fpl/players");
    assert.equal(first.response.status, 200);
    assertJsonAndMarked(first.response, "players");
    assert.equal(first.response.headers.get(CACHE_HEADER), "miss");
    assert.deepEqual(problems(schema, first.body), []);
    assert.deepEqual(first.body, examples.three_players);
    assert.ok(!first.text.includes(MARKER));
    assert.equal(cache.stored.get(cacheKeys({ kind: "players" }).fresh).maxAge, PLAYERS_TTL_SECONDS);
    const again = await get("/api/v1/fpl/players");
    assert.equal(again.response.headers.get(CACHE_HEADER), "hit");
    assert.equal(again.text, first.text);
    // One read of the bootstrap, and nothing else asked of FPL or the site.
    assert.deepEqual(
      upstream.calls.map((call) => call.url),
      [fpl(upstreamPaths.bootstrap())],
    );
  });

  it("reads the bootstrap again once its copy is ten minutes old", async () => {
    const { get, clock, upstream } = harness({
      [fpl(upstreamPaths.bootstrap())]: bootstrapAnswer(),
    });
    await get("/api/v1/fpl/players");
    clock.advance(PLAYERS_TTL_SECONDS * 1000 + 1000);
    const later = await get("/api/v1/fpl/players");
    assert.equal(later.response.headers.get(CACHE_HEADER), "miss");
    assert.equal(fplCalls(upstream.calls).length, 2);
  });
});

describe("the last good copy", () => {
  const cases = [
    [
      "/api/v1/fpl/standings/314?page=1",
      { kind: "standings", league: 314, page: 1 },
      fpl(upstreamPaths.classicStandings(314, 1)),
    ],
    [
      `/api/v1/fpl/entry/${OPENER}/bundle?gw=10`,
      { kind: "bundle", entry: OPENER, gameweek: 10 },
      fpl(upstreamPaths.entry(OPENER)),
    ],
    ["/api/v1/fpl/live/9", { kind: "live", gameweek: 9 }, fpl(upstreamPaths.live(9))],
    ["/api/v1/fpl/players", { kind: "players" }, fpl(upstreamPaths.bootstrap())],
  ];

  /** One good answer, then the clock moved one second past its fresh copy, then `failure`. */
  async function failsAfterOneGoodAnswer(path, route, url, failure) {
    const world = {
      ...standingsWorld(),
      ...bundleWorld(),
      ...liveWorld(),
      [fpl(upstreamPaths.bootstrap())]: bootstrapAnswer(),
    };
    const h = harness(world);
    const good = await h.get(path);
    assert.equal(good.response.status, 200);
    const fresh = h.cache.stored.get(cacheKeys(route).fresh);
    h.clock.advance(fresh.maxAge * 1000 + 1000);
    world[url] = failure;
    return { h, good };
  }

  for (const [label, failure] of [
    ["503", status(503, "The game is being updated.")],
    ["429", status(429)],
    ["a network error", () => new TypeError("fetch failed")],
    ["HTML", () => new Response("<!doctype html><title>x</title>", { status: 200 })],
    ["JSON about something else", () => Response.json({ id: 1, league: { id: 1 } })],
  ]) {
    it(`is served with its original source time when FPL answers ${label}`, async () => {
      for (const [path, route, url] of cases) {
        const { h, good } = await failsAfterOneGoodAnswer(path, route, url, failure);
        const stale = await h.get(path);
        assert.equal(stale.response.status, 200, path);
        assert.equal(stale.response.headers.get(CACHE_HEADER), "last-good", path);
        assertJsonAndMarked(stale.response, path);
        assert.equal(stale.text, good.text, path);
        assert.equal(stale.body.source_time, new Date(NOW_MS).toISOString(), path);
        assert.ok(
          h.lines.some((line) => line.event === "upstream_unavailable"),
          path,
        );
        // A log line says what failed, never which league or entry a visitor asked for.
        for (const id of ["314", String(OPENER)]) {
          assert.ok(!JSON.stringify(h.lines).includes(id), `${path} logs ${id}`);
        }
      }
    });
  }

  it("is not there on a first failure, which answers a JSON 503", async () => {
    for (const failure of [status(503), status(429)]) {
      const { get } = harness({ [fpl(upstreamPaths.classicStandings(314, 1))]: failure });
      const { response, body } = await get("/api/v1/fpl/standings/314?page=1");
      assert.equal(response.status, 503);
      assertJsonAndMarked(response, "503");
      assert.equal(body.error, "upstream_unavailable");
      assert.match(body.detail, /HTTP (503|429)/);
    }
  });

  it("covers the site's fixture list failing too", async () => {
    const world = liveWorld();
    const h = harness(world);
    const good = await h.get("/api/v1/fpl/live/9");
    for (const key of h.cache.stored.keys()) {
      if (!key.includes("/last-good/")) h.cache.stored.delete(key);
    }
    world[SCHEDULE_URL] = status(500);
    const stale = await h.get("/api/v1/fpl/live/9");
    assert.equal(stale.response.headers.get(CACHE_HEADER), "last-good");
    assert.equal(stale.text, good.text);
  });

  it("outlives its fresh copy by two days, and then is gone", async () => {
    assert.equal(LAST_GOOD_EXTRA_SECONDS, 172_800);
    const [path, route, url] = cases[0];
    const { h } = await failsAfterOneGoodAnswer(path, route, url, status(503));
    h.clock.advance(LAST_GOOD_EXTRA_SECONDS * 1000);
    const { response } = await h.get(path);
    assert.equal(response.status, 503);
  });
});

describe("the deployment", () => {
  it("is one route under /api/v1/fpl/ on the site's host, with no workers.dev or preview address", async () => {
    const config = await readFile(new URL("../wrangler.toml", import.meta.url), "utf8");
    const patterns = [...config.matchAll(/pattern\s*=\s*"([^"]*)"/g)].map((match) => match[1]);
    assert.deepEqual(patterns, ["squadopt.mymandev.com/api/v1/fpl/*"]);
    assert.match(config, /zone_name\s*=\s*"mymandev\.com"/);
    assert.match(config, /^name = "squadopt-fpl-proxy"$/m);
    assert.match(config, /^main = "src\/index\.js"$/m);
    assert.match(config, /^workers_dev = false$/m);
    assert.match(config, /^preview_urls = false$/m);
    // No KV namespace, no cron and no variables: the Cache API holds every copy.
    assert.doesNotMatch(config, /kv_namespaces|\[triggers\]|crons|\[vars\]/);
    assert.match(config, /^\[observability\.logs\]\ninvocation_logs = false$/m);

    const probe = await readFile(new URL("../../fpl-probe/wrangler.toml", import.meta.url), "utf8");
    const date = (text) => /^compatibility_date = "([0-9-]+)"$/m.exec(text)?.[1];
    assert.equal(date(config), date(probe));
    // The probe's prefix route and this one never take each other's paths.
    assert.ok(!"/api/v1/fpl-probe".startsWith("/api/v1/fpl/"));
    assert.ok(!"/api/v1/fpl/standings/1".startsWith("/api/v1/fpl-probe"));
  });

  it("sends the capture's own user agent", async () => {
    const capture = await readFile(
      new URL("src/squadopt/platform/fpl_capture.py", REPOSITORY),
      "utf8",
    );
    const declared = /^USER_AGENT = "([^"]+)"$/m.exec(capture);
    assert.ok(declared, "fpl_capture.py no longer declares USER_AGENT on one line");
    assert.equal(USER_AGENT, declared[1]);
    const base = /^BASE_URL = "([^"]+)"$/m.exec(capture);
    assert.equal(fpl(""), `${base[1]}/`);
  });

  it("exports nothing from the entry point but the handlers", async () => {
    const module = await import("../src/index.js");
    assert.deepEqual(Object.keys(module), ["default"]);
    assert.equal(typeof entryPoint.fetch, "function");
    assert.equal(entryPoint.scheduled, undefined);
  });
});

describe("the schema reader these tests use", () => {
  it("accepts the committed examples and refuses what jsonschema refuses", async () => {
    const schema = await contractFile("week_live_v1.schema.json");
    const examples = await contractFile("week_live_v1.examples.json");
    for (const example of Object.values(examples)) assert.deepEqual(problems(schema, example), []);
    const damaged = [
      { ...examples.finished, raw_response: "private" },
      { ...examples.finished, contract_version: "live_score_v1" },
      { ...examples.finished, source_time: "2026-10-10T20:00:00+03:00" },
      { ...examples.finished, gameweek: 39 },
      { ...examples.finished, members: [{ ...examples.finished.members[0], active_chip: "x" }] },
      { ...examples.finished, elements: [{ ...examples.finished.elements[0], points: 1.5 }] },
      { ...examples.finished, fixtures: [{ ...examples.finished.fixtures[0], finished: "true" }] },
    ];
    for (const document of damaged) assert.notDeepEqual(problems(schema, document), []);
    const bundle = await contractFile("fpl_entry_bundle_v1.schema.json");
    const bundles = await contractFile("fpl_entry_bundle_v1.examples.json");
    const late = bundles.late_joiner;
    assert.deepEqual(problems(bundle, late), []);
    assert.deepEqual(problems(bundle, { ...late, current_week: null }), []);
    assert.notDeepEqual(problems(bundle, { ...late, current_week: { entry_id: 1 } }), []);
    assert.throws(() => problems({ oneOf: [] }, 1), /does not know the keyword oneOf/);
  });
});

describe("the season and events routes", () => {
  const seasonWorld = () => ({
    [SCHEDULE_URL]: fixturesJson(),
    [fpl(upstreamPaths.fixtures(9))]: fixturesAnswer(9, [[91, 1, 2, true]]),
    [fpl(upstreamPaths.history(5001))]: historyAnswer({
      weeks: [1, 2, 3, 4, 5, 6, 7, 8, 9],
      chips: [{ name: "bboost", event: 3 }],
      transfers: { 4: 2 },
      costs: { 4: 4 },
    }),
    [fpl(upstreamPaths.bootstrap())]: bootstrapAnswer(),
  });

  it("answer fpl_entry_season_v1 and fpl_events_v1 exactly as the committed examples show", async () => {
    const seasons = await contractFile("fpl_entry_season_v1.examples.json");
    const seasonSchema = await contractFile("fpl_entry_season_v1.schema.json");
    const events = await contractFile("fpl_events_v1.examples.json");
    const eventsSchema = await contractFile("fpl_events_v1.schema.json");
    const { get, cache, clock } = harness(seasonWorld());
    clock.set(Date.parse(seasons.nine_weeks.source_time));
    const season = await get("/api/v1/fpl/entry/5001/season");
    assert.equal(season.response.status, 200);
    assert.deepEqual(problems(seasonSchema, season.body), []);
    assert.deepEqual(season.body, seasons.nine_weeks);
    assert.ok(!season.text.includes(MARKER));
    // The current week is finished: the copy lives until the next deadline, as a bundle's does.
    const kept = cache.stored.get(cacheKeys({ kind: "season", entry: 5001 }).fresh);
    assert.equal(kept.maxAge, Math.floor((deadlineMs(10) - clock.now()) / 1000));

    const summary = await get("/api/v1/fpl/events");
    assert.equal(summary.response.status, 200);
    assert.deepEqual(problems(eventsSchema, summary.body), []);
    assert.deepEqual(summary.body, events.mid_season);
    assert.ok(!summary.text.includes(MARKER));
    assert.equal(cache.stored.get(cacheKeys({ kind: "events" }).fresh).maxAge, EVENTS_TTL_SECONDS);
    const again = await get("/api/v1/fpl/events");
    assert.equal(again.response.headers.get(CACHE_HEADER), "hit");
  });

  it("name an entry FPL does not have, and ask nothing else for it", async () => {
    const { get, upstream } = harness({
      [SCHEDULE_URL]: fixturesJson(),
      [fpl(upstreamPaths.history(77))]: status(404),
    });
    const { response, body } = await get("/api/v1/fpl/entry/77/season");
    assert.equal(response.status, 404);
    assert.equal(body.error, "entry_not_found");
    assert.deepEqual(fplCalls(upstream.calls).map((call) => call.url), [
      fpl(upstreamPaths.history(77)),
    ]);
  });
});

describe("the head-to-head routes", () => {
  const cupWorld = () => ({
    [SCHEDULE_URL]: fixturesJson(),
    [fpl(upstreamPaths.headToHeadStandings(4242, 1))]: h2hStandingsPage({ rows: 4 }),
    [fpl(upstreamPaths.headToHeadMatches(4242, 9, 1))]: h2hMatchesPage({ pairs: 2 }),
    [fpl(upstreamPaths.headToHeadStandings(314, 1))]: status(404),
    [fpl(upstreamPaths.classicStandings(314, 1))]: standingsPage({ league: 314 }),
  });

  it("answer fpl_h2h_standings_v1 and fpl_h2h_matches_v1 exactly as the committed examples show", async () => {
    const standings = await contractFile("fpl_h2h_standings_v1.examples.json");
    const standingsSchema = await contractFile("fpl_h2h_standings_v1.schema.json");
    const matches = await contractFile("fpl_h2h_matches_v1.examples.json");
    const matchesSchema = await contractFile("fpl_h2h_matches_v1.schema.json");
    const { get, cache, clock } = harness(cupWorld());
    clock.set(Date.parse(standings.first_page.source_time));
    const table = await get("/api/v1/fpl/h2h/4242/standings?page=1");
    assert.equal(table.response.status, 200);
    assert.deepEqual(problems(standingsSchema, table.body), []);
    assert.deepEqual(table.body, standings.first_page);
    assert.ok(!table.text.includes(MARKER));
    assert.equal(
      cache.stored.get(cacheKeys({ kind: "h2hStandings", league: 4242, page: 1 }).fresh).maxAge,
      STANDINGS_TTL_SECONDS,
    );
    const week = await get("/api/v1/fpl/h2h/4242/matches?gw=9&page=1");
    assert.equal(week.response.status, 200);
    assert.deepEqual(problems(matchesSchema, week.body), []);
    assert.deepEqual(week.body, matches.gameweek_nine);
    assert.ok(!week.text.includes(MARKER));
  });

  it("name a classic league asked for as head-to-head, and refuse a week not yet paired", async () => {
    const { get, upstream } = harness(cupWorld());
    const classic = await get("/api/v1/fpl/h2h/314/standings?page=1");
    assert.equal(classic.response.status, 404);
    assert.equal(classic.body.error, "classic_league");
    assert.deepEqual(fplCalls(upstream.calls).map((call) => call.url), [
      fpl(upstreamPaths.headToHeadStandings(314, 1)),
      fpl(upstreamPaths.classicStandings(314, 1)),
    ]);
    const ahead = await get("/api/v1/fpl/h2h/4242/matches?gw=12&page=1");
    assert.equal(ahead.response.status, 404);
    assert.equal(ahead.body.error, "not_found");
    assert.equal(fplCalls(upstream.calls).length, 2);
  });
});

describe("several seasons in one read", () => {
  const entries = (...ids) => `/api/v1/fpl/seasons?entries=${ids.join(",")}`;
  const history = (id) => fpl(upstreamPaths.history(id));
  const world = (more = {}) => ({
    [SCHEDULE_URL]: fixturesJson(),
    [fpl(upstreamPaths.fixtures(9))]: fixturesAnswer(9, [[91, 1, 2, true]]),
    [history(5001)]: historyAnswer({
      weeks: [1, 2, 3, 4, 5, 6, 7, 8, 9],
      chips: [{ name: "bboost", event: 3 }],
      transfers: { 4: 2 },
      costs: { 4: 4 },
    }),
    [history(77)]: status(404),
    [history(88)]: status(503),
    ...more,
  });

  it("answers fpl_entry_seasons_v1 exactly as the committed example shows", async () => {
    const examples = await contractFile("fpl_entry_seasons_v1.examples.json");
    const schema = await contractFile("fpl_entry_seasons_v1.schema.json");
    const { get, clock } = harness(world());
    clock.set(Date.parse(examples.ok_missing_and_unavailable.source_time));
    const { response, body, text } = await get(entries(5001, 77, 88));
    assert.equal(response.status, 200);
    assertJsonAndMarked(response, "seasons");
    assert.equal(response.headers.get(CACHE_HEADER), "miss");
    assert.deepEqual(problems(schema, body), []);
    assert.deepEqual(body, examples.ok_missing_and_unavailable);
    assert.ok(!text.includes(MARKER));
    // Each season in it is the season route's own document, to the byte.
    const alone = await get("/api/v1/fpl/entry/5001/season");
    assert.equal(alone.response.headers.get(CACHE_HEADER), "hit");
    assert.equal(alone.text, JSON.stringify(body.seasons[0].season));
  });

  it("shares the season route's copies both ways, and keeps none of its own", async () => {
    const { get, cache, upstream } = harness(world({ [history(5002)]: historyAnswer({ weeks: [9] }) }));
    await get("/api/v1/fpl/entry/5001/season");
    const asked = fplCalls(upstream.calls).length;
    const first = await get(entries(5001, 5002));
    assert.deepEqual(
      first.body.seasons.map((row) => [row.entry, row.status, row.copy]),
      [[5001, "ok", "hit"], [5002, "ok", "miss"]],
    );
    assert.equal(first.response.headers.get(CACHE_HEADER), "miss");
    // One history and one fixture list for the new entry; nothing again for the held one.
    assert.equal(fplCalls(upstream.calls).length, asked + 2);
    const again = await get(entries(5002, 5001));
    assert.equal(again.response.headers.get(CACHE_HEADER), "hit");
    assert.deepEqual(again.body.seasons.map((row) => row.copy), ["hit", "hit"]);
    assert.equal(fplCalls(upstream.calls).length, asked + 2);
    const keys = [...cache.stored.keys()].filter((key) => key.includes("/seasons"));
    assert.deepEqual(keys, [], "the answer itself is not kept");
  });

  it("serves the last good copy of an entry FPL fails for, and leaves the others alone", async () => {
    const { get, clock, upstream } = harness(world({ [history(5002)]: historyAnswer({ weeks: [9] }) }));
    await get(entries(5001, 5002));
    clock.set(deadlineMs(10) + 60_000);
    upstream.answers[history(5001)] = status(429);
    upstream.answers[fpl(upstreamPaths.fixtures(10))] = fixturesAnswer(10, [[101, 1, 2, false]]);
    const { body } = await get(entries(5001, 5002));
    assert.deepEqual(
      body.seasons.map((row) => [row.entry, row.status, row.copy]),
      [[5001, "ok", "last-good"], [5002, "ok", "miss"]],
    );
    assert.equal(body.seasons[0].season.weeks.length, 9);
  });

  it("serves what it holds when the site's fixture list cannot be read", async () => {
    const { get, clock, cache, upstream } = harness(
      world({ [history(5002)]: historyAnswer({ weeks: [9] }) }),
    );
    await get(entries(5001, 5002));
    // The fixture list is gone with its copy: fresh copies answer as they are.
    upstream.answers[SCHEDULE_URL] = status(500);
    cache.stored.delete(SCHEDULE_CACHE_KEY);
    const held = await get(entries(5001, 5002));
    assert.deepEqual(held.body.seasons.map((row) => row.copy), ["hit", "hit"]);
    // Once those have run out the last good ones do, and only an entry never read has none.
    clock.set(deadlineMs(10) + 60_000);
    const old = await get(entries(5001, 5002, 5003));
    assert.deepEqual(
      old.body.seasons.map((row) => [row.entry, row.status, row.copy]),
      [
        [5001, "ok", "last-good"],
        [5002, "ok", "last-good"],
        [5003, "unavailable", null],
      ],
    );
  });

  it("answers 503 only when no entry could be read at all", async () => {
    const { get, lines } = harness(world({ [history(89)]: status(503) }));
    const { response, body } = await get(entries(88, 89));
    assert.equal(response.status, 503);
    assert.equal(body.error, "upstream_unavailable");
    assert.equal(response.headers.get("retry-after"), "60");
    // A log line names the route and the failure, never an entry.
    assert.ok(lines.every((line) => !JSON.stringify(line).includes("88")), JSON.stringify(lines));
  });

  it("stays under the Free plan's 50 subrequests for ten entries, cold, failing and held", async () => {
    const ids = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((id) => 6000 + id);
    const count = (answers, held = []) => {
      const clock = testClock(NOW_MS);
      const cache = memoryCache(clock);
      const upstream = fakeFetch(answers);
      let operations = 0;
      const counted = {
        stored: cache.stored,
        match: async (request) => {
          operations += 1;
          return cache.match(request);
        },
        put: async (request, response) => {
          operations += 1;
          return cache.put(request, response);
        },
      };
      const worker = createWorker({
        fetch: (input, init) => {
          operations += 1;
          return upstream.fetchImpl(input, init);
        },
        cache: counted,
        now: clock.now,
        log: () => {},
      });
      return {
        read: async () => {
          operations = 0;
          const response = await worker.fetch(new Request(`${SITE}${entries(...ids)}`));
          return { response, operations };
        },
        held,
      };
    };
    const seasonsOf = (make) => Object.fromEntries(ids.map((id) => [history(id), make(id)]));
    const cold = count(world(seasonsOf(() => historyAnswer({ weeks: [1, 2, 3] }))));
    const first = await cold.read();
    assert.equal(first.response.status, 200);
    assert.ok(first.operations <= 45, `cold: ${first.operations}`);
    const again = await cold.read();
    assert.ok(again.operations <= 45, `held: ${again.operations}`);
    const failing = count(world(seasonsOf(() => status(503))));
    const failed = await failing.read();
    assert.equal(failed.response.status, 503);
    assert.ok(failed.operations <= 45, `failing: ${failed.operations}`);
    const missing = count(world(seasonsOf(() => status(404))));
    const none = await missing.read();
    assert.equal(none.response.status, 200);
    assert.ok(none.operations <= 45, `not found: ${none.operations}`);
  });
});

describe("several entries' squads of one week in one read", () => {
  const squads = (gameweek, ...ids) => `/api/v1/fpl/squads?gw=${gameweek}&entries=${ids.join(",")}`;
  const picks = (id, week) => fpl(upstreamPaths.picks(id, week));
  const entryOf = (id) => fpl(upstreamPaths.entry(id));
  const squadOf = (id, week, base = 500) =>
    picksAnswer(id, week, { named: fifteen(base), captain: base + 3, vice: base + 4 });
  const world = (more = {}) => ({
    [SCHEDULE_URL]: fixturesJson(),
    [fpl(upstreamPaths.fixtures(9))]: fixturesAnswer(9, [[91, 1, 2, true]]),
    [picks(5001, 9)]: picksAnswer(5001, 9, {
      named: fifteen(500),
      captain: 503,
      vice: 504,
      subs: [[502, 512]],
    }),
    // FPL has no entry 77: its picks and the entry itself are 404.
    [picks(77, 9)]: status(404),
    [entryOf(77)]: status(404),
    [picks(88, 9)]: status(503),
    ...more,
  });
  const freshKey = (entry, week) => `${SITE}/api/v1/fpl/.cache/v1/fresh/picks/${entry}/${week}`;

  it("answers fpl_week_squads_v1 exactly as the committed example shows", async () => {
    const examples = await contractFile("fpl_week_squads_v1.examples.json");
    const schema = await contractFile("fpl_week_squads_v1.schema.json");
    const { get, clock } = harness(world());
    clock.set(Date.parse(examples.ok_missing_and_unavailable.source_time));
    const { response, body, text } = await get(squads(9, 5001, 77, 88));
    assert.equal(response.status, 200);
    assertJsonAndMarked(response, "squads");
    assert.equal(response.headers.get(CACHE_HEADER), "miss");
    assert.deepEqual(problems(schema, body), []);
    assert.deepEqual(body, examples.ok_missing_and_unavailable);
    assert.ok(!text.includes(MARKER));
  });

  it("keeps each entry's picks of the week in a copy of its own, and none for the answer", async () => {
    const { get, cache, upstream } = harness(world({ [picks(5002, 9)]: squadOf(5002, 9, 600) }));
    const first = await get(squads(9, 5001, 5002));
    assert.deepEqual(
      first.body.squads.map((row) => [row.entry, row.status, row.copy]),
      [
        [5001, "ok", "miss"],
        [5002, "ok", "miss"],
      ],
    );
    const asked = fplCalls(upstream.calls).length;
    const again = await get(squads(9, 5002, 5001));
    assert.equal(again.response.headers.get(CACHE_HEADER), "hit");
    assert.deepEqual(
      again.body.squads.map((row) => [row.entry, row.copy]),
      [
        [5002, "hit"],
        [5001, "hit"],
      ],
    );
    assert.deepEqual(again.body.squads[1].picks, first.body.squads[0].picks);
    assert.equal(fplCalls(upstream.calls).length, asked, "FPL is not asked again");
    assert.ok(cache.stored.has(freshKey(5001, 9)));
    const kept = [...cache.stored.keys()].filter((key) => key.includes("squads"));
    assert.deepEqual(kept, [], "the answer itself is not kept");
  });

  it("keeps a settled week's picks until the next deadline, and the week being played ten minutes", async () => {
    const { get, cache, upstream } = harness(
      world({
        // Week 9 is still being played: one of its fixtures is not finished.
        [fpl(upstreamPaths.fixtures(9))]: fixturesAnswer(9, [
          [91, 1, 2, true],
          [92, 3, 4, false],
        ]),
        [picks(5001, 8)]: squadOf(5001, 8),
      }),
    );
    await get(squads(8, 5001));
    const fixtureReads = () =>
      upstream.calls.filter((call) => call.url === fpl(upstreamPaths.fixtures(9))).length;
    assert.equal(fixtureReads(), 0, "a week before the one being played needs no fixtures");
    await get(squads(9, 5001));
    assert.equal(fixtureReads(), 1);
    assert.equal(cache.stored.get(freshKey(5001, 9)).maxAge, BUNDLE_PLAYING_TTL_SECONDS);
    assert.equal(
      cache.stored.get(freshKey(5001, 8)).maxAge,
      untilNextDeadline(NOW_MS, deadlineMs(10)),
    );
  });

  it("serves the last good copy of an entry FPL fails for, and leaves the others alone", async () => {
    const { get, clock, upstream } = harness(world({ [picks(5002, 9)]: squadOf(5002, 9, 600) }));
    await get(squads(9, 5001, 5002));
    clock.set(deadlineMs(10) + 60_000);
    upstream.answers[picks(5001, 9)] = status(429);
    const { body } = await get(squads(9, 5001, 5002));
    assert.deepEqual(
      body.squads.map((row) => [row.entry, row.status, row.copy]),
      [
        [5001, "ok", "last-good"],
        [5002, "ok", "miss"],
      ],
    );
    assert.equal(body.squads[0].picks.picks.length, 15);
  });

  it("serves what it holds when the site's fixture list cannot be read", async () => {
    const { get, clock, cache, upstream } = harness(
      world({ [picks(5002, 9)]: squadOf(5002, 9, 600) }),
    );
    await get(squads(9, 5001, 5002));
    upstream.answers[SCHEDULE_URL] = status(500);
    cache.stored.delete(SCHEDULE_CACHE_KEY);
    const held = await get(squads(9, 5001, 5002));
    assert.deepEqual(
      held.body.squads.map((row) => row.copy),
      ["hit", "hit"],
    );
    clock.set(deadlineMs(10) + 60_000);
    const old = await get(squads(9, 5001, 5002, 5003));
    assert.deepEqual(
      old.body.squads.map((row) => [row.entry, row.status, row.copy]),
      [
        [5001, "ok", "last-good"],
        [5002, "ok", "last-good"],
        [5003, "unavailable", null],
      ],
    );
  });

  it("refuses a week that has not started with a word of its own, and keeps nothing for it", async () => {
    const { get, cache, upstream } = harness(world());
    const { response, body } = await get(squads(10, 5001));
    assert.equal(response.status, 404);
    assertJsonAndMarked(response, "a week not started");
    // Not an older Worker's "not_found" for the whole route, which a reader takes as no route.
    assert.equal(body.error, "week_not_started");
    assert.match(body.detail, /from 1 to 9/);
    assert.equal(fplCalls(upstream.calls).length, 0);
    assert.deepEqual(
      [...cache.stored.keys()].filter((key) => key.includes("/picks/")),
      [],
    );
  });

  it("reads the entry on a picks 404, and keeps only an entry FPL has not or that joined later", async () => {
    const { get, cache, clock, upstream } = harness(
      world({
        // Joined in week 10: no picks of week 9, and none to come.
        [picks(6001, 9)]: status(404),
        [entryOf(6001)]: entryAnswer(6001, { started: 10 }),
        // Played week 9, but FPL has not opened the week's picks yet.
        [picks(6002, 9)]: status(404),
        [entryOf(6002)]: entryAnswer(6002, { started: 1 }),
      }),
    );
    const first = await get(squads(9, 77, 6001, 6002));
    assert.deepEqual(
      first.body.squads.map((row) => [row.entry, row.status, row.copy]),
      [
        [77, "not_found", null],
        [6001, "not_found", null],
        [6002, "unavailable", null],
      ],
    );
    assert.equal(cache.stored.get(freshKey(77, 9)).status, 404);
    assert.equal(cache.stored.get(freshKey(6001, 9)).status, 404);
    assert.equal(cache.stored.has(freshKey(6002, 9)), false, "a week FPL has not opened is not kept");
    // Once FPL opens the week, the next read has the squad.
    upstream.answers[picks(6002, 9)] = squadOf(6002, 9, 600);
    clock.advance(1_000);
    const later = await get(squads(9, 6002));
    assert.deepEqual(
      later.body.squads.map((row) => [row.entry, row.status, row.copy]),
      [[6002, "ok", "miss"]],
    );
    // An entry read for a 404 alone: never for an entry whose picks were answered.
    const entryReads = upstream.calls.filter((call) => call.url.includes("/entry/") && !call.url.includes("/event/"));
    assert.deepEqual(
      entryReads.map((call) => call.url).sort(),
      [entryOf(6001), entryOf(6002), entryOf(77)].sort(),
    );
  });

  it("answers 503 only when no entry could be read at all", async () => {
    const { get, lines } = harness(world({ [picks(89, 9)]: status(503) }));
    const { response, body } = await get(squads(9, 88, 89));
    assert.equal(response.status, 503);
    assert.equal(body.error, "upstream_unavailable");
    assert.equal(response.headers.get("retry-after"), "60");
    // A log line names the route and the failure, never an entry.
    assert.ok(lines.every((line) => !JSON.stringify(line).includes("88")), JSON.stringify(lines));
  });

  it("stays under the Free plan's 50 subrequests for ten entries, cold, failing, unknown and held", async () => {
    const ids = [1, 2, 3, 4, 5, 6, 7, 8, 9, 10].map((id) => 6000 + id);
    const count = (answers) => {
      const clock = testClock(NOW_MS);
      const cache = memoryCache(clock);
      const upstream = fakeFetch(answers);
      let operations = 0;
      const counted = {
        stored: cache.stored,
        match: async (request) => {
          operations += 1;
          return cache.match(request);
        },
        put: async (request, response) => {
          operations += 1;
          return cache.put(request, response);
        },
      };
      const worker = createWorker({
        fetch: (input, init) => {
          operations += 1;
          return upstream.fetchImpl(input, init);
        },
        cache: counted,
        now: clock.now,
        log: () => {},
      });
      return async () => {
        operations = 0;
        const response = await worker.fetch(new Request(`${SITE}${squads(9, ...ids)}`));
        return { response, operations };
      };
    };
    const picksOf = (make) => Object.fromEntries(ids.map((id) => [picks(id, 9), make(id)]));
    const cold = count(world(picksOf((id) => squadOf(id, 9))));
    const first = await cold();
    assert.equal(first.response.status, 200);
    assert.equal(first.operations, 44, "cold");
    const again = await cold();
    assert.equal(again.operations, 10, "held");
    const failed = await count(world(picksOf(() => status(503))))();
    assert.equal(failed.response.status, 503);
    assert.ok(failed.operations <= 44, `failing: ${failed.operations}`);
    const unknown = Object.fromEntries(ids.map((id) => [entryOf(id), status(404)]));
    const none = await count(world({ ...picksOf(() => status(404)), ...unknown }))();
    assert.equal(none.response.status, 200);
    assert.ok(none.operations <= 44, `not found: ${none.operations}`);
  });
});
