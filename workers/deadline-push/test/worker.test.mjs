// The Worker over a fake world: the two routes, and a scheduled run that reminds each
// subscriber once of the week whose deadline is three hours away, drops a gone subscription,
// and sends nothing between deadlines.

import assert from "node:assert/strict";
import { describe, it } from "node:test";

import entryPoint from "../src/index.js";
import { KEY_CONTRACT, MARKER_HEADER, MARKER_VALUE, REMIND_BEFORE_MS, SCHEDULE_URL } from "../src/rules.js";
import { d1Store, memoryStore } from "../src/store.js";
import { createWorker, routeFor } from "../src/worker.js";
import {
  GW11_DEADLINE,
  NOW_MS,
  SITE,
  decryptMessage,
  fakeFetch,
  fakeForwarder,
  fixturesJson,
  sqliteD1,
  subscriber,
  testClock,
  vapidPair,
} from "./support.mjs";

async function harness({ start = NOW_MS, ...world } = {}) {
  const clock = testClock(start);
  const store = memoryStore();
  const upstream = fakeFetch(world);
  const lines = [];
  const vapid = await vapidPair();
  const env = {
    VAPID_PUBLIC_KEY: vapid.publicKey,
    VAPID_PRIVATE_KEY: vapid.privateKey,
    VAPID_SUBJECT: "https://squadopt.mymandev.com",
  };
  const worker = createWorker({
    fetch: upstream.fetchImpl,
    now: clock.now,
    store,
    log: (event, fields) => lines.push({ event, ...fields }),
  });
  const send = async (method, path, body) => {
    const response = await worker.fetch(
      new Request(`${SITE}${path}`, {
        method,
        headers: body === undefined ? {} : { "content-type": "application/json" },
        body: body === undefined ? undefined : JSON.stringify(body),
      }),
      env,
    );
    const text = await response.text();
    return { response, body: text === "" ? null : JSON.parse(text) };
  };
  return { clock, store, upstream, lines, worker, env, vapid, send };
}

describe("the routes", () => {
  it("names its two paths and nothing else under the prefix", () => {
    assert.equal(routeFor("/api/v1/push/key"), "key");
    assert.equal(routeFor("/api/v1/push/subscriptions"), "subscriptions");
    assert.equal(routeFor("/api/v1/push/"), null);
    assert.equal(routeFor("/api/v1/push/smoke"), null);
    assert.equal(routeFor("/api/v1/fpl/standings/1"), null);
  });

  it("answers the key as a marked JSON document, and GET only", async () => {
    const { send, vapid } = await harness();
    const { response, body } = await send("GET", "/api/v1/push/key");
    assert.equal(response.status, 200);
    assert.equal(response.headers.get(MARKER_HEADER), MARKER_VALUE);
    assert.equal(response.headers.get("cache-control"), "no-store");
    assert.deepEqual(body, { contract_version: KEY_CONTRACT, public_key: vapid.publicKey });
    assert.equal((await send("POST", "/api/v1/push/key")).response.status, 405);
  });

  it("gives a path under the prefix that is neither route its JSON 404", async () => {
    const { send } = await harness();
    const { response, body } = await send("GET", "/api/v1/push/smoke");
    assert.equal(response.status, 404);
    assert.equal(response.headers.get(MARKER_HEADER), MARKER_VALUE);
    assert.deepEqual(body, { error: "no_such_route" });
  });

  it("keeps a subscription on PUT, once per endpoint, and drops it on DELETE", async () => {
    const { send, store, lines } = await harness();
    const who = await subscriber();
    assert.equal((await send("PUT", "/api/v1/push/subscriptions", who.body)).response.status, 204);
    assert.equal(await store.count(), 1);
    // The same endpoint again with a new language replaces the row rather than adding one.
    assert.equal((await send("PUT", "/api/v1/push/subscriptions", { ...who.body, language: "en" })).response.status, 204);
    assert.equal(await store.count(), 1);
    assert.equal([...store.rows.values()][0].language, "en");
    assert.deepEqual(lines.map((line) => line.event), ["subscribed", "subscribed"]);
    assert.equal(lines[0].league, true);
    assert.equal((await send("DELETE", "/api/v1/push/subscriptions", { endpoint: who.body.endpoint })).response.status, 204);
    assert.equal(await store.count(), 0);
    // Removing what is not there is still a 204: the browser's state is what matters.
    assert.equal((await send("DELETE", "/api/v1/push/subscriptions", { endpoint: who.body.endpoint })).response.status, 204);
  });

  it("refuses a request it cannot read, naming the reason, and keeps nothing of it", async () => {
    const { send, store, worker, env } = await harness();
    const who = await subscriber();
    const refused = await send("PUT", "/api/v1/push/subscriptions", { ...who.body, language: "fr" });
    assert.equal(refused.response.status, 400);
    assert.deepEqual(refused.body, { error: "language_refused" });
    const notJson = await worker.fetch(
      new Request(`${SITE}/api/v1/push/subscriptions`, { method: "PUT", body: "{" }),
      env,
    );
    assert.equal(notJson.status, 400);
    assert.deepEqual(await notJson.json(), { error: "body_not_json" });
    const tooLarge = await worker.fetch(
      new Request(`${SITE}/api/v1/push/subscriptions`, { method: "PUT", body: "x".repeat(5000) }),
      env,
    );
    assert.deepEqual(await tooLarge.json(), { error: "body_too_large" });
    assert.equal((await send("PATCH", "/api/v1/push/subscriptions", {})).response.status, 405);
    assert.equal(await store.count(), 0);
  });

  it("answers 503 when the store fails, and logs the failure without the request", async () => {
    const upstream = fakeFetch();
    const lines = [];
    const worker = createWorker({
      fetch: upstream.fetchImpl,
      store: { upsert: async () => { throw new Error("D1 is away"); } },
      log: (event, fields) => lines.push({ event, ...fields }),
    });
    const who = await subscriber();
    const response = await worker.fetch(
      new Request(`${SITE}/api/v1/push/subscriptions`, { method: "PUT", body: JSON.stringify(who.body) }),
      {},
    );
    assert.equal(response.status, 503);
    assert.deepEqual(lines, [{ event: "store_failed", error: "Error: D1 is away" }]);
  });
});

describe("a scheduled run", () => {
  it("reminds each subscriber once of the week three hours away, in their language, and not again", async () => {
    const { send, worker, env, upstream, store, lines, clock } = await harness();
    const tr = await subscriber("tr");
    const en = await subscriber("en", { language: "en", league_id: 0, entry_id: 542322 });
    await send("PUT", "/api/v1/push/subscriptions", tr.body);
    await send("PUT", "/api/v1/push/subscriptions", en.body);
    // Ten minutes outside the window: the fixture list is read, nothing is sent.
    await worker.scheduled({ cron: "*/15 * * * *" }, env, { waitUntil() {} });
    assert.deepEqual(upstream.calls, [SCHEDULE_URL]);
    assert.deepEqual(lines.at(-1), { event: "reminded", gameweek: null, sent: 0, gone: 0, failed: 0 });

    clock.advance(10 * 60_000 + 1);
    await worker.scheduled({ cron: "*/15 * * * *" }, env, { waitUntil() {} });
    assert.equal(upstream.pushes.length, 2);
    assert.deepEqual(lines.at(-1), { event: "reminded", gameweek: 11, sent: 2, gone: 0, failed: 0 });
    const byUrl = Object.fromEntries(upstream.pushes.map((push) => [push.url, push]));
    const first = byUrl[tr.body.endpoint];
    assert.equal(first.headers["content-encoding"], "aes128gcm");
    assert.equal(first.headers.ttl, String(3 * 3600));
    assert.match(first.headers.authorization, /^vapid t=[^,]+, k=/);
    assert.deepEqual(JSON.parse((await decryptMessage(first.body, tr)).text), {
      title: "GW11: son 3 saat",
      body: "Planın hazır.",
      url: `${SITE}/league/352490/members/35249001`,
      gameweek: 11,
    });
    assert.deepEqual(JSON.parse((await decryptMessage(byUrl[en.body.endpoint].body, en)).text), {
      title: "GW11: 3 hours left",
      body: "Your plan is ready.",
      url: `${SITE}/entry/542322`,
      gameweek: 11,
    });
    for (const row of store.rows.values()) assert.equal(row.last_sent_gameweek, 11);

    // A quarter hour later, still inside the window: nobody is reminded twice.
    clock.advance(15 * 60_000);
    await worker.scheduled({ cron: "*/15 * * * *" }, env, { waitUntil() {} });
    assert.equal(upstream.pushes.length, 2);
    assert.deepEqual(lines.at(-1), { event: "reminded", gameweek: 11, sent: 0, gone: 0, failed: 0 });
    // No log line carries an endpoint.
    assert.equal(JSON.stringify(lines).includes("push.example.net"), false);
  });

  it("reminds as many as one run has room for, and the rest the next run, each once", async () => {
    const { send, worker, env, upstream, lines, clock } = await harness();
    const members = [];
    for (let index = 0; index < 30; index += 1) {
      const member = await subscriber(`many-${index}`);
      await send("PUT", "/api/v1/push/subscriptions", member.body);
      members.push(member);
    }
    clock.advance(10 * 60_000 + 1);
    await worker.scheduled({ cron: "*/15 * * * *" }, env, { waitUntil() {} });
    // The fixture list, the due rows, and a push and a mark for each: 21 fit in the 45.
    assert.deepEqual(lines.at(-1), { event: "reminded", gameweek: 11, sent: 21, gone: 0, failed: 0 });
    clock.advance(15 * 60_000);
    await worker.scheduled({ cron: "*/15 * * * *" }, env, { waitUntil() {} });
    assert.deepEqual(lines.at(-1), { event: "reminded", gameweek: 11, sent: 9, gone: 0, failed: 0 });
    const told = new Map();
    for (const push of upstream.pushes) told.set(push.url, (told.get(push.url) ?? 0) + 1);
    assert.deepEqual(
      members.map((member) => told.get(member.body.endpoint) ?? 0),
      members.map(() => 1),
    );
  });

  it("stops while it has room for a subscription that is gone, and drops the rest later", async () => {
    const { send, worker, env, store, lines, clock } = await harness({ pushStatus: 410 });
    for (let index = 0; index < 20; index += 1) {
      await send("PUT", "/api/v1/push/subscriptions", (await subscriber(`gone-${index}`)).body);
    }
    clock.advance(10 * 60_000 + 1);
    await worker.scheduled({ cron: "*/15 * * * *" }, env, { waitUntil() {} });
    // A gone one spends a push and two deletes: 14 fit, the other 6 wait.
    assert.deepEqual(lines.at(-1), { event: "reminded", gameweek: 11, sent: 0, gone: 14, failed: 0, deferred: 6 });
    assert.equal(store.rows.size, 6);
    clock.advance(15 * 60_000);
    await worker.scheduled({ cron: "*/15 * * * *" }, env, { waitUntil() {} });
    assert.equal(store.rows.size, 0);
  });

  it("says the chip the page sent last, and none once the page sends none", async () => {
    const { send, worker, env, upstream, clock } = await harness();
    const [plays, waits] = [await subscriber("plays"), await subscriber("waits")];
    const chip = { gameweek: 11, name: "freehit" };
    await send("PUT", "/api/v1/push/subscriptions", plays.body);
    await send("PUT", "/api/v1/push/subscriptions", { ...plays.body, chip });
    await send("PUT", "/api/v1/push/subscriptions", { ...waits.body, chip });
    await send("PUT", "/api/v1/push/subscriptions", waits.body);
    clock.advance(10 * 60_000 + 1);
    await worker.scheduled({ cron: "*/15 * * * *" }, env, { waitUntil() {} });
    const said = async ({ body }, who) => {
      const push = upstream.pushes.find((each) => each.url === body.endpoint);
      return JSON.parse((await decryptMessage(push.body, who)).text).body;
    };
    assert.equal(await said(plays, plays), "Bu hafta Free Hit oyna. Planın hazır.");
    assert.equal(await said(waits, waits), "Planın hazır.");
  });

  it("drops a subscription the push service says is gone, and keeps one it refused for now", async () => {
    const { send, worker, env, store, lines, clock } = await harness({
      start: Date.parse(GW11_DEADLINE) - REMIND_BEFORE_MS + 1,
      pushStatus: (request) => (request.url.endsWith("/gone") ? 410 : request.url.endsWith("/busy") ? 429 : 201),
    });
    for (const suffix of ["ok", "gone", "busy"]) {
      await send("PUT", "/api/v1/push/subscriptions", (await subscriber(suffix)).body);
    }
    await worker.scheduled({ cron: "*/15 * * * *" }, env, { waitUntil() {} });
    assert.deepEqual(lines.at(-1), { event: "reminded", gameweek: 11, sent: 1, gone: 1, failed: 1 });
    assert.equal(await store.count(), 2);
    assert.deepEqual(lines.filter((line) => line.event === "push_refused"), [{ event: "push_refused", status: 429 }]);
    // The refused one is tried again next run; the sent one is not.
    clock.advance(15 * 60_000);
    await worker.scheduled({ cron: "*/15 * * * *" }, env, { waitUntil() {} });
    assert.deepEqual(lines.at(-1), { event: "reminded", gameweek: 11, sent: 0, gone: 0, failed: 1 });
  });

  it("logs a run the fixture list fails, and sends nothing", async () => {
    const { send, worker, env, upstream, lines } = await harness({ fixturesStatus: 503 });
    await send("PUT", "/api/v1/push/subscriptions", (await subscriber()).body);
    await worker.scheduled({ cron: "*/15 * * * *" }, env, { waitUntil() {} });
    assert.equal(upstream.pushes.length, 0);
    assert.deepEqual(lines.at(-1), { event: "run_failed", error: "RefusedError: fixtures_status_503" });
  });

  it("fails every run, between deadlines too, on a private key the Worker cannot sign with", async () => {
    const { worker, env, upstream, lines } = await harness();
    const run = (privateKey) =>
      worker.scheduled({ cron: "*/15 * * * *" }, { ...env, VAPID_PRIVATE_KEY: privateKey }, { waitUntil() {} });
    await run("bm90LWEta2V5");
    assert.deepEqual(lines.at(-1), { event: "run_failed", error: "Error: VAPID private key is not 32 bytes" });
    await run(undefined);
    assert.deepEqual(lines.at(-1), { event: "run_failed", error: "Error: VAPID private key is missing" });
    // The key is read before the fixture list, so a bad secret shows on any run, far from a deadline.
    assert.deepEqual(upstream.calls, []);
    await run(env.VAPID_PRIVATE_KEY);
    assert.deepEqual(lines.at(-1), { event: "reminded", gameweek: null, sent: 0, gone: 0, failed: 0 });
  });

  it("reads the site's own fixture list and never FPL", async () => {
    const { worker, env, upstream } = await harness();
    await worker.scheduled({ cron: "*/15 * * * *" }, env, { waitUntil() {} });
    assert.deepEqual(upstream.calls, [`${SITE}/data/fixtures.json`]);
    assert.deepEqual(fixturesJson().payload.gameweeks.map((w) => w.gameweek), [10, 11, 12]);
  });
});

describe("the squad news", () => {
  // 23 Dec 12:00Z: GW16's squads stand, and GW17's deadline is days away, so no reminder is due.
  const START = Date.parse("2026-12-23T12:00:00Z");
  const FIXTURES = fixturesJson({ 16: "2026-12-19T13:30:00Z", 17: "2026-12-26T11:00:00Z" });
  const TABLE = "device/fpl-live-20261223T020105Z-2952b753f4e9/device-plan.json";
  const PAGES = {
    "/data/leagues.json": {
      contract_version: "league_directory_v1",
      payload: { leagues: [{ league_id: 352490, path: "leagues/352490", device_plan: TABLE }] },
    },
    [`/data/${TABLE}`]: {
      contract_version: "provisional_league_ui_v1",
      payload: {
        players: [
          { id: 223094, element_id: 7, name: "Liam Coyle", short_name: "Coyle", team: "Hull City" },
          { id: 1001, element_id: 8, name: "Ola Okafor", short_name: "Okafor", team: "Ipswich Town" },
        ],
      },
    },
  };
  const row = (id, code, fields) => ({
    id,
    code,
    status: "a",
    chance_of_playing_next_round: null,
    news: "",
    news_added: null,
    now_cost: 50,
    cost_change_event: 0,
    ...fields,
  });
  const COYLE = row(7, 223094, {
    status: "i",
    chance_of_playing_next_round: 0,
    news: "Concussion - Expected back 29 Dec",
    news_added: "2026-12-23T12:00:06Z",
  });
  const DOUBT = row(8, 1001, {
    status: "d",
    chance_of_playing_next_round: 75,
    news: "Illness - 75% chance of playing",
    news_added: "2026-12-23T12:30:06Z",
  });

  async function newsWorld({ pages = PAGES, pushStatus = 201 } = {}) {
    const clock = testClock(START);
    const store = memoryStore();
    const upstream = fakeFetch({ fixtures: FIXTURES, pages, pushStatus });
    const state = { time: "2026-12-23T12:01:00Z", players: [COYLE, row(8, 1001)] };
    const squads = { 35249001: [7, 8] };
    const fpl = fakeForwarder({
      players: () => ({ contract_version: "fpl_players_v1", source_time: state.time, players: state.players }),
      squads,
    });
    const lines = [];
    const vapid = await vapidPair();
    const env = { VAPID_PUBLIC_KEY: vapid.publicKey, VAPID_PRIVATE_KEY: vapid.privateKey, VAPID_SUBJECT: SITE };
    const worker = createWorker({
      fetch: upstream.fetchImpl,
      forwarder: fpl.forwarder,
      now: clock.now,
      store,
      log: (event, fields) => lines.push({ event, ...fields }),
    });
    const put = (body) =>
      worker.fetch(
        new Request(`${SITE}/api/v1/push/subscriptions`, {
          method: "PUT",
          headers: { "content-type": "application/json" },
          body: JSON.stringify(body),
        }),
        env,
      );
    /** The forwarder's copy from `time`, with these players, read by the next run. */
    const fplAt = (time, players) => {
      state.time = time;
      state.players = players;
    };
    const run = async () => {
      clock.advance(15 * 60_000);
      await worker.scheduled({ cron: "*/15 * * * *" }, env, { waitUntil() {} });
    };
    return { clock, store, upstream, fpl, fplAt, squads, lines, put, run };
  }
  const told = async (world, who) =>
    Promise.all(world.upstream.pushes.map(async (push) => JSON.parse((await decryptMessage(push.body, who)).text)));

  it("reads nothing more while no subscription asks for squad news", async () => {
    const world = await newsWorld();
    await world.put((await subscriber("plain")).body);
    await world.run();
    assert.deepEqual(world.upstream.calls, [SCHEDULE_URL]);
    assert.deepEqual(world.fpl.calls, []);
    assert.equal(world.lines.some((line) => line.event === "told_news"), false);
  });

  it("starts the record silently, then tells each change once, a moved return date too", async () => {
    const world = await newsWorld();
    const asks = await subscriber("asks");
    await world.put({ ...asks.body, squad_news: true });
    await world.put((await subscriber("plain", { entry_id: 35249001 })).body);
    await world.run();
    // Coyle's injury was already known: the first look sends nothing, and reads no names.
    assert.equal(world.upstream.pushes.length, 0);
    assert.deepEqual(world.fpl.calls, ["/api/v1/fpl/players", "/api/v1/fpl/squads?gw=16&entries=35249001"]);
    assert.equal(world.upstream.calls.some((url) => url.endsWith("/data/leagues.json")), false);
    assert.deepEqual(world.lines.at(-1), {
      event: "told_news",
      subscribers: 1,
      sent: 0,
      gone: 0,
      failed: 0,
      held: 0,
      deferred: 0,
    });

    world.fplAt("2026-12-23T12:31:00Z", [COYLE, DOUBT]);
    await world.run();
    // Nothing new on the next run; then FPL moves Coyle's return date and keeps the rest.
    await world.run();
    world.fplAt("2026-12-23T13:01:00Z", [{ ...COYLE, news: "Concussion - Expected back 02 Jan" }, DOUBT]);
    await world.run();
    assert.deepEqual(
      (await told(world, asks)).map(({ title, body, tag }) => ({ title, body, tag })),
      [
        { title: "Okafor şüpheli", body: "Ipswich Town · FPL oynama yüzdesi: %75", tag: "squad-news-1001" },
        { title: "Coyle sakat", body: "Hull City · Dönüş: 2 Ocak", tag: "squad-news-223094" },
      ],
    );
    assert.equal(world.upstream.pushes[0].url, asks.body.endpoint);
    assert.equal(world.upstream.pushes[0].headers.ttl, String(12 * 3600));
    // No log line carries an endpoint.
    assert.equal(JSON.stringify(world.lines).includes("push.example.net"), false);
  });

  it("never reads an older copy of the players as news, so nothing flips back and forth", async () => {
    const world = await newsWorld();
    const asks = await subscriber("asks");
    await world.put({ ...asks.body, squad_news: true });
    await world.run();
    world.fplAt("2026-12-23T12:31:00Z", [COYLE, DOUBT]);
    await world.run();
    // Another data centre's copy, from before the doubt: skipped whole, nothing sent.
    world.fplAt("2026-12-23T12:20:00Z", [COYLE, row(8, 1001)]);
    await world.run();
    assert.equal(world.lines.at(-1).skipped, "older_copy");
    world.fplAt("2026-12-23T12:46:00Z", [COYLE, DOUBT]);
    await world.run();
    assert.deepEqual((await told(world, asks)).map(({ title }) => title), ["Okafor şüpheli"]);
  });

  it("writes what it tells before it sends it, so a push that fails is not sent again", async () => {
    const world = await newsWorld({ pushStatus: 500 });
    const asks = await subscriber("asks");
    await world.put({ ...asks.body, squad_news: true });
    await world.run();
    world.fplAt("2026-12-23T12:31:00Z", [COYLE, DOUBT]);
    await world.run();
    await world.run();
    assert.equal(world.upstream.pushes.length, 1);
    const news = world.lines.filter((line) => line.event === "told_news");
    assert.deepEqual(news.map((line) => line.failed), [0, 1, 0]);
  });

  it("names a player from the site's catalog where the directory names no table", async () => {
    const pages = {
      "/data/players.json": {
        contract_version: "player_catalog_v1",
        players: [{ id: 1001, name: "Ola Okafor", short_name: "Okafor", team: "Ipswich Town", team_id: 12 }],
      },
    };
    const world = await newsWorld({ pages });
    const asks = await subscriber("asks");
    await world.put({ ...asks.body, squad_news: true });
    await world.run();
    world.fplAt("2026-12-23T12:31:00Z", [COYLE, DOUBT]);
    await world.run();
    assert.deepEqual((await told(world, asks)).map(({ title }) => title), ["Okafor şüpheli"]);
  });

  it("starts again silently on a change of language, and keeps the squad's players only", async () => {
    const world = await newsWorld();
    const asks = await subscriber("asks");
    await world.put({ ...asks.body, squad_news: true });
    await world.run();
    await world.put({ ...asks.body, squad_news: true, language: "en" });
    await world.run();
    assert.equal(world.upstream.pushes.length, 0);
    const record = () => [...world.store.toldRows.values()][0];
    assert.deepEqual([...record().values()], ["en|injured|Concussion - Expected back 29 Dec", "en|available|"]);
    // Okafor is sold: the record drops him, and his later news is not the member's.
    world.squads[35249001] = [7];
    await world.run();
    world.fplAt("2026-12-23T13:01:00Z", [COYLE, DOUBT]);
    await world.run();
    assert.deepEqual([...record().keys()], [223094]);
    assert.equal(world.upstream.pushes.length, 0);
  });

  it("keeps the news for a request that does not name it, and forgets it when switched off", async () => {
    const world = await newsWorld();
    const asks = await subscriber("asks");
    await world.put({ ...asks.body, squad_news: true });
    await world.run();
    assert.equal(world.store.toldRows.size, 1);
    // A page that does not know the field, an older one say, turns nothing off.
    await world.put(asks.body);
    assert.equal(world.store.toldRows.size, 1);
    assert.equal([...world.store.rows.values()][0].squad_news, true);
    await world.put({ ...asks.body, squad_news: false });
    assert.equal(world.store.toldRows.size, 0);
    await world.run();
    assert.equal(world.fpl.calls.length, 2);
    // A new subscription that does not name it asks for none.
    await world.put((await subscriber("plain")).body);
    assert.equal([...world.store.rows.values()].filter((row) => row.squad_news).length, 0);
  });

  it("gives every member a turn, many runs over, and tells each change once", async () => {
    const world = await newsWorld();
    const members = [];
    for (let index = 0; index < 31; index += 1) {
      const member = await subscriber(`member-${index}`);
      await world.put({ ...member.body, squad_news: true });
      members.push(member);
    }
    await world.run();
    await world.run();
    world.fplAt("2026-12-23T13:01:00Z", [COYLE, DOUBT]);
    for (let run = 0; run < 6; run += 1) await world.run();
    const told = new Map();
    for (const push of world.upstream.pushes) told.set(push.url, (told.get(push.url) ?? 0) + 1);
    assert.deepEqual(
      members.map((member) => told.get(member.body.endpoint) ?? 0),
      members.map(() => 1),
    );
  });

  it("leaves no way back to an older copy when a run is cut short", async () => {
    const world = await newsWorld();
    const first = await subscriber("first");
    const second = await subscriber("second");
    await world.put({ ...first.body, squad_news: true });
    await world.put({ ...second.body, squad_news: true });
    await world.run();
    // The next run tells the first member, then the database fails before the second.
    const setTold = world.store.setTold;
    let writes = 0;
    world.store.setTold = async (...args) => {
      writes += 1;
      if (writes === 2) throw new Error("database unavailable");
      return setTold.apply(world.store, args);
    };
    world.fplAt("2026-12-23T12:31:00Z", [COYLE, DOUBT]);
    await world.run();
    assert.equal(world.lines.at(-1).event, "run_failed");
    world.store.setTold = setTold;
    // Another data centre's copy from before the doubt is not read; the next fresh one is.
    world.fplAt("2026-12-23T12:20:00Z", [COYLE, row(8, 1001)]);
    await world.run();
    assert.equal(world.lines.at(-1).skipped, "older_copy");
    world.fplAt("2026-12-23T12:46:00Z", [COYLE, DOUBT]);
    await world.run();
    // Each member hears of the doubt once, and nobody hears it cleared.
    assert.deepEqual(
      world.upstream.pushes.map((push) => push.url).sort(),
      [first.body.endpoint, second.body.endpoint].sort(),
    );
  });

  it("drops a subscription the push service says is gone", async () => {
    const world = await newsWorld({ pushStatus: 410 });
    const asks = await subscriber("asks");
    await world.put({ ...asks.body, squad_news: true });
    await world.run();
    world.fplAt("2026-12-24T08:00:00Z", [{ ...COYLE, status: "a", chance_of_playing_next_round: null, news: "" }, row(8, 1001)]);
    await world.run();
    assert.equal(world.upstream.pushes.length, 1);
    assert.equal(world.store.rows.size, 0);
    assert.equal(world.store.toldRows.size, 0);
  });
});

describe("the database store, on SQLite with the migrations", async () => {
  const database = await sqliteD1();
  const skip = database === null ? "this Node has no SQLite" : false;
  const row = (suffix, fields = {}) => ({
    endpoint: `https://push.example.net/send/${suffix}`,
    p256dh: "p256dh-key-of-sixteen",
    auth: "auth-key-of-sixteen",
    language: "tr",
    league_id: 352490,
    entry_id: 35249001,
    chip_gameweek: null,
    chip_name: null,
    squad_news: null,
    ...fields,
  });

  it("asks, keeps and forgets the squad news, and keeps the record only while asked", { skip }, async () => {
    const store = d1Store(database.db);
    const count = (sql) => database.sqlite.prepare(sql).get().n;
    await store.upsert(row("a"), "2026-12-23T10:00:00.000Z");
    assert.equal(count("SELECT COUNT(*) AS n FROM subscriptions WHERE squad_news = 1"), 0);
    await store.upsert(row("a", { squad_news: true }), "2026-12-23T10:01:00.000Z");
    const [{ id }] = await store.newsSubscribers(30, null);
    await store.setTold(id, new Map([[223094, "tr|sakat|Dönüş: 29 Aralık"]]));
    // A request that does not name the news keeps it, and its record.
    await store.upsert(row("a"), "2026-12-23T10:02:00.000Z");
    assert.equal((await store.newsSubscribers(30, null)).length, 1);
    assert.deepEqual([...(await store.told([id])).get(id)], [[223094, "tr|sakat|Dönüş: 29 Aralık"]]);
    await store.upsert(row("a", { squad_news: false }), "2026-12-23T10:03:00.000Z");
    assert.equal(count("SELECT COUNT(*) AS n FROM squad_news_told"), 0);
    // A run's write after the member stopped asking keeps nothing.
    await store.setTold(id, new Map([[223094, "tr|sakat|"]]));
    assert.equal(count("SELECT COUNT(*) AS n FROM squad_news_told"), 0);
    await store.upsert(row("a", { squad_news: true }), "2026-12-23T10:04:00.000Z");
    await store.setTold(id, new Map([[1, "tr|sakat|"]]));
    assert.equal(await store.remove(row("a").endpoint), true);
    assert.equal(count("SELECT COUNT(*) AS n FROM squad_news_told"), 0);
  });

  it("goes round the members from where the last run stopped, and keeps the newest copy's time", { skip }, async () => {
    const store = d1Store(database.db);
    for (const [suffix, time] of [["b", "10:00"], ["c", "10:01"], ["d", "10:02"]]) {
      await store.upsert(row(suffix, { squad_news: true }), `2026-12-24T${time}:00.000Z`);
    }
    const endpoints = async (limit, cursor) =>
      (await store.newsSubscribers(limit, cursor)).map((member) => member.endpoint.slice(-1));
    assert.deepEqual(await endpoints(30, null), ["b", "c", "d"]);
    const [, c] = await store.newsSubscribers(30, null);
    assert.deepEqual(await endpoints(2, { createdAt: c.created_at, id: c.id }), ["d", "b"]);
    assert.deepEqual(await store.newsSource(), { sourceTime: null, cursor: null });
    await store.setNewsSource("2026-12-24T12:31:00.000Z");
    await store.setNewsSource("2026-12-24T12:20:00.000Z");
    await store.setNewsCursor({ createdAt: c.created_at, id: c.id });
    assert.deepEqual(await store.newsSource(), {
      sourceTime: "2026-12-24T12:31:00.000Z",
      cursor: { createdAt: c.created_at, id: c.id },
    });
    // The reminder's own queries run on the migrated table.
    const due = await store.due(17, 20);
    assert.equal(due.length, 3);
    await store.markSent(due[0].id, 17);
    assert.equal((await store.due(17, 20)).length, 2);
    await store.removeById(due[1].id);
    assert.equal(await store.count(), 2);
  });
});

describe("the entry point", () => {
  it("exports the two handlers the runtime reads", () => {
    assert.equal(typeof entryPoint.fetch, "function");
    assert.equal(typeof entryPoint.scheduled, "function");
    assert.deepEqual(Object.keys(entryPoint).sort(), ["fetch", "scheduled"]);
  });
});
