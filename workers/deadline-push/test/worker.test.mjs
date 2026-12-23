// The Worker over a fake world: the two routes, and a scheduled run that reminds each
// subscriber once of the week whose deadline is three hours away, drops a gone subscription,
// and sends nothing between deadlines.

import assert from "node:assert/strict";
import { describe, it } from "node:test";

import entryPoint from "../src/index.js";
import { KEY_CONTRACT, MARKER_HEADER, MARKER_VALUE, REMIND_BEFORE_MS, SCHEDULE_URL } from "../src/rules.js";
import { memoryStore } from "../src/store.js";
import { createWorker, routeFor } from "../src/worker.js";
import {
  GW11_DEADLINE,
  NOW_MS,
  SITE,
  decryptMessage,
  fakeFetch,
  fakeForwarder,
  fixturesJson,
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
  const NAMES = {
    contract_version: "player_figures_v1",
    payload: {
      players: [
        { id: 223094, name: "Liam Coyle", short_name: "Coyle", team: "Hull City" },
        { id: 1001, name: "Ola Okafor", short_name: "Okafor", team: "Ipswich Town" },
      ],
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

  async function newsWorld() {
    const clock = testClock(START);
    const store = memoryStore();
    const upstream = fakeFetch({ fixtures: FIXTURES, players: NAMES });
    const state = { players: [COYLE, row(8, 1001)] };
    const fpl = fakeForwarder({
      players: () => ({ contract_version: "fpl_players_v1", source_time: "2026-12-23T12:01:00Z", players: state.players }),
      squads: { 35249001: [7, 8] },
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
    const run = () => worker.scheduled({ cron: "*/15 * * * *" }, env, { waitUntil() {} });
    return { clock, store, upstream, fpl, state, lines, put, run };
  }

  it("reads nothing more while no subscription asks for squad news", async () => {
    const world = await newsWorld();
    await world.put((await subscriber("plain")).body);
    await world.run();
    assert.deepEqual(world.upstream.calls, [SCHEDULE_URL]);
    assert.deepEqual(world.fpl.calls, []);
    assert.equal(world.lines.some((line) => line.event === "told_news"), false);
  });

  it("starts the record silently, then tells each change of a squad's player once", async () => {
    const world = await newsWorld();
    const asks = await subscriber("asks");
    const plain = await subscriber("plain", { entry_id: 35249001 });
    await world.put({ ...asks.body, squad_news: true });
    await world.put(plain.body);
    await world.run();
    // The first look starts the record: Coyle's injury was already known, so nothing is sent.
    assert.equal(world.upstream.pushes.length, 0);
    assert.deepEqual(world.fpl.calls, ["/api/v1/fpl/players", "/api/v1/fpl/squads?gw=16&entries=35249001"]);
    assert.deepEqual(world.lines.at(-1), { event: "told_news", subscribers: 1, sent: 0, gone: 0, failed: 0, held: 0 });

    world.clock.advance(15 * 60_000);
    world.state.players = [
      COYLE,
      row(8, 1001, {
        status: "d",
        chance_of_playing_next_round: 75,
        news: "Illness - 75% chance of playing",
        news_added: "2026-12-23T12:30:06Z",
      }),
    ];
    await world.run();
    assert.equal(world.upstream.pushes.length, 1);
    const sent = world.upstream.pushes[0];
    assert.equal(sent.url, asks.body.endpoint);
    assert.equal(sent.headers.ttl, String(12 * 3600));
    assert.deepEqual(JSON.parse((await decryptMessage(sent.body, asks)).text), {
      title: "Okafor şüpheli",
      body: "Ipswich Town · FPL oynama yüzdesi: %75",
      url: `${SITE}/league/352490/members/35249001`,
      tag: "squad-news-1001",
    });

    // Nothing new: nothing sent. An older copy from another data centre: nothing sent either,
    // and what was told stands.
    world.clock.advance(15 * 60_000);
    await world.run();
    world.state.players = [COYLE, row(8, 1001, { status: "a", news_added: "2026-12-22T08:00:00Z" })];
    await world.run();
    assert.equal(world.upstream.pushes.length, 1);
    const id = [...world.store.rows.values()].find((each) => each.endpoint === asks.body.endpoint).id;
    assert.match(world.store.toldRows.get(id).get(1001), /^d\|75\|/);
    // No log line carries an endpoint.
    assert.equal(JSON.stringify(world.lines).includes("push.example.net"), false);
  });

  it("forgets the squad's record when the member switches the news off", async () => {
    const world = await newsWorld();
    const asks = await subscriber("asks");
    await world.put({ ...asks.body, squad_news: true });
    await world.run();
    assert.equal(world.store.toldRows.size, 1);
    await world.put(asks.body);
    assert.equal(world.store.toldRows.size, 0);
    await world.run();
    assert.equal(world.fpl.calls.length, 2);
  });

  it("drops a subscription the push service says is gone", async () => {
    const world = await newsWorld();
    const asks = await subscriber("asks");
    await world.put({ ...asks.body, squad_news: true });
    await world.run();
    // Coyle is cleared to play: news, sent to a push service that says the subscription is gone.
    world.state.players = [
      { ...COYLE, status: "a", chance_of_playing_next_round: null, news: "", news_added: "2026-12-24T08:00:00Z" },
      row(8, 1001),
    ];
    const fetchGone = fakeFetch({ fixtures: FIXTURES, players: NAMES, pushStatus: 410 });
    const worker = createWorker({
      fetch: fetchGone.fetchImpl,
      forwarder: world.fpl.forwarder,
      now: world.clock.now,
      store: world.store,
      log: () => {},
    });
    const vapid = await vapidPair();
    const env = { VAPID_PUBLIC_KEY: vapid.publicKey, VAPID_PRIVATE_KEY: vapid.privateKey, VAPID_SUBJECT: SITE };
    await worker.scheduled({}, env, { waitUntil() {} });
    assert.equal(fetchGone.pushes.length, 1);
    assert.equal(world.store.rows.size, 0);
    assert.equal(world.store.toldRows.size, 0);
  });
});

describe("the entry point", () => {
  it("exports the two handlers the runtime reads", () => {
    assert.equal(typeof entryPoint.fetch, "function");
    assert.equal(typeof entryPoint.scheduled, "function");
    assert.deepEqual(Object.keys(entryPoint).sort(), ["fetch", "scheduled"]);
  });
});
