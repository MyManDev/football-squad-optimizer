// The rules alone: what a subscription must carry, which week a run reminds of, what the
// notification says. The request's examples are held to the committed contract schema.

import assert from "node:assert/strict";
import { describe, it } from "node:test";

import { contractFile, problems } from "../../fpl-proxy/test/schema.mjs";
import {
  REMIND_BEFORE_MS,
  RefusedError,
  deadlinesFrom,
  endpointFrom,
  message,
  payloadFor,
  subscriptionFrom,
  subscriptionGone,
  targetPath,
  windowGameweek,
} from "../src/rules.js";
import { GW11_DEADLINE, NOW_MS, fixturesJson, subscriber } from "./support.mjs";

const refuses = (fn, reason) =>
  assert.throws(fn, (error) => error instanceof RefusedError && error.reason === reason, reason);

describe("a subscription request", () => {
  it("is read when it carries the contract, an https endpoint, both keys, a language and the ids", async () => {
    const { body } = await subscriber();
    assert.deepEqual(subscriptionFrom(body), {
      endpoint: body.endpoint,
      p256dh: body.keys.p256dh,
      auth: body.keys.auth,
      language: "tr",
      league_id: 352490,
      entry_id: 35249001,
      chip_gameweek: null,
      chip_name: null,
      squad_news: null,
    });
    // A team on its own: league 0.
    assert.equal(subscriptionFrom({ ...body, league_id: 0 }).league_id, 0);
    const played = subscriptionFrom({ ...body, chip: { gameweek: 17, name: "3xc" } });
    assert.deepEqual([played.chip_gameweek, played.chip_name], [17, "3xc"]);
    // Squad news is asked for by `true` and stopped by `false`; anything else keeps it as it is.
    assert.equal(subscriptionFrom({ ...body, squad_news: true }).squad_news, true);
    assert.equal(subscriptionFrom({ ...body, squad_news: false }).squad_news, false);
    for (const value of ["true", 1, null]) {
      assert.equal(subscriptionFrom({ ...body, squad_news: value }).squad_news, null);
    }
  });

  it("names the first thing wrong with a request", async () => {
    const { body } = await subscriber();
    refuses(() => subscriptionFrom(null), "body_not_object");
    refuses(() => subscriptionFrom({ ...body, contract_version: "push_subscription_v2" }), "wrong_contract");
    refuses(() => subscriptionFrom({ ...body, endpoint: "not a url" }), "endpoint_not_url");
    refuses(() => subscriptionFrom({ ...body, endpoint: "http://push.example.net/x" }), "endpoint_refused");
    refuses(() => subscriptionFrom({ ...body, keys: undefined }), "keys_missing");
    refuses(() => subscriptionFrom({ ...body, keys: { ...body.keys, p256dh: "short" } }), "p256dh_refused");
    refuses(() => subscriptionFrom({ ...body, keys: { ...body.keys, auth: "has+plus/and=padding" } }), "auth_refused");
    refuses(() => subscriptionFrom({ ...body, language: "de" }), "language_refused");
    refuses(() => subscriptionFrom({ ...body, league_id: -1 }), "league_id_refused");
    refuses(() => subscriptionFrom({ ...body, entry_id: 1.5 }), "entry_id_refused");
    refuses(() => subscriptionFrom({ ...body, entry_id: 0 }), "entry_id_refused");
    for (const chip of ["3xc", { gameweek: 17 }, { gameweek: 17, name: "toString" }, { gameweek: 39, name: "3xc" }]) {
      refuses(() => subscriptionFrom({ ...body, chip }), "chip_refused");
    }
  });

  it("matches the committed contract: its examples pass the schema, a stripped one does not", async () => {
    const schema = await contractFile("push_subscription_v1.schema.json");
    const examples = await contractFile("push_subscription_v1.examples.json");
    assert.ok(Object.keys(examples).length >= 2);
    for (const [name, example] of Object.entries(examples)) {
      assert.deepEqual(problems(schema, example), [], name);
      assert.doesNotThrow(() => subscriptionFrom(example), name);
    }
    const { keys, ...withoutKeys } = examples.league_member;
    assert.notDeepEqual(problems(schema, withoutKeys), []);
    assert.notDeepEqual(problems(schema, { ...examples.league_member, extra: 1 }), []);
  });

  it("reads the endpoint a removal names", () => {
    assert.equal(endpointFrom({ endpoint: "https://push.example.net/x" }), "https://push.example.net/x");
    refuses(() => endpointFrom({}), "endpoint_missing");
    refuses(() => endpointFrom({ endpoint: "ftp://x" }), "endpoint_refused");
  });
});

describe("which week a run reminds of", () => {
  const deadlines = deadlinesFrom(fixturesJson());

  it("reads the deadlines in time order from the site's fixture list", () => {
    assert.deepEqual(
      deadlines.map((d) => d.gameweek),
      [10, 11, 12],
    );
    assert.equal(deadlines[1].deadlineMs, Date.parse(GW11_DEADLINE));
    refuses(() => deadlinesFrom({ contract_version: "fixtures_v2" }), "fixtures_not_v1");
    refuses(() => deadlinesFrom({ ...fixturesJson(), payload: { gameweeks: [{ gameweek: 1 }] } }), "fixtures_unreadable");
  });

  it("is the week whose deadline is ahead and within three hours, else none", () => {
    const deadline = Date.parse(GW11_DEADLINE);
    assert.equal(windowGameweek(deadlines, deadline - REMIND_BEFORE_MS - 1), null);
    assert.equal(windowGameweek(deadlines, deadline - REMIND_BEFORE_MS)?.gameweek, 11);
    assert.equal(windowGameweek(deadlines, deadline - 60_000)?.gameweek, 11);
    assert.equal(windowGameweek(deadlines, deadline), null);
    // Between deadlines, nothing; a past deadline never counts.
    assert.equal(windowGameweek(deadlines, NOW_MS - 86_400_000), null);
  });
});

describe("the notification", () => {
  it("says the week and the three hours in the subscriber's language, and opens their page", async () => {
    assert.deepEqual(message(11, "tr"), { title: "GW11: son 3 saat", body: "Planın hazır." });
    assert.deepEqual(message(11, "en"), { title: "GW11: 3 hours left", body: "Your plan is ready." });
    const { body } = await subscriber();
    const member = subscriptionFrom(body);
    assert.equal(targetPath(member), "/league/352490/members/35249001");
    assert.equal(targetPath({ ...member, league_id: 0 }), "/entry/35249001");
    assert.deepEqual(payloadFor(11, member), {
      title: "GW11: son 3 saat",
      body: "Planın hazır.",
      url: "https://squadopt.mymandev.com/league/352490/members/35249001",
      gameweek: 11,
    });
  });

  it("names the chip the member's calendar plays, in that gameweek alone", async () => {
    assert.equal(message(17, "tr", "bboost").body, "Bu hafta Bench Boost oyna. Planın hazır.");
    assert.equal(message(17, "en", "3xc").body, "Play your Triple Captain this week. Your plan is ready.");
    const { body } = await subscriber();
    const member = subscriptionFrom({ ...body, chip: { gameweek: 17, name: "wildcard" } });
    assert.equal(payloadFor(17, member).body, "Bu hafta Wildcard oyna. Planın hazır.");
    // The member has not looked since: last week's chip is not this week's.
    assert.equal(payloadFor(18, member).body, "Planın hazır.");
  });

  it("knows which push service answers mean the subscription is gone", () => {
    assert.equal(subscriptionGone(404), true);
    assert.equal(subscriptionGone(410), true);
    assert.equal(subscriptionGone(429), false);
    assert.equal(subscriptionGone(500), false);
  });
});

describe("the squad news", async () => {
  const news = await import("../src/news.js");
  const player = (fields = {}) => ({
    id: 7,
    code: 223094,
    status: "i",
    chance_of_playing_next_round: 0,
    news: "Concussion - Expected back 29 Dec",
    ...fields,
  });
  const named = { name: "Coyle", club: "Hull City" };

  it("says each status in the subscriber's language, with the club and the news line's detail", () => {
    assert.deepEqual(news.newsMessage(player(), named, "tr"), {
      title: "Coyle sakat",
      body: "Hull City · Dönüş: 29 Aralık",
    });
    assert.deepEqual(news.newsMessage(player(), named, "en"), {
      title: "Coyle injured",
      body: "Hull City · Concussion - Expected back 29 Dec",
    });
    const doubt = player({ status: "d", chance_of_playing_next_round: 75, news: "Illness - 75% chance of playing" });
    assert.equal(news.newsMessage(doubt, named, "tr").body, "Hull City · FPL oynama yüzdesi: %75");
    assert.equal(news.newsMessage(doubt, named, "en").body, "Hull City · FPL Playing Percentage: 75%");
    const ban = player({ status: "s", news: "Suspended until 30 Dec" });
    assert.deepEqual(news.newsMessage(ban, named, "tr"), {
      title: "Coyle cezalı",
      body: "Hull City · 30 Aralık'a kadar",
    });
    const september = player({ status: "s", news: "Suspended until 02 Sep" });
    assert.equal(news.newsMessage(september, named, "tr").body, "Hull City · 2 Eylül'e kadar");
    const unknown = player({ news: "Thigh injury - Unknown return date" });
    assert.equal(news.newsMessage(unknown, named, "tr").body, "Hull City · Dönüş tarihi belli değil");
    // A doubt whose chance FPL left empty takes the line's percentage, under the one label.
    const unset = player({ status: "d", chance_of_playing_next_round: null, news: "Knock - 50% chance of playing" });
    assert.equal(news.newsMessage(unset, named, "tr").body, "Hull City · FPL oynama yüzdesi: %50");
    assert.equal(news.newsMessage(unset, named, "en").body, "Hull City · FPL Playing Percentage: 50%");
    const odd = player({ status: "i", chance_of_playing_next_round: 0, news: "Knee injury - 0% chance of playing" });
    assert.equal(news.newsMessage(odd, named, "en").body, "Hull City · Knee injury - FPL Playing Percentage: 0%");
    const cleared = player({ status: "a", chance_of_playing_next_round: null, news: "" });
    assert.deepEqual(news.newsMessage(cleared, named, "tr"), { title: "Coyle oynayabilir", body: "Hull City" });
    const left = player({ status: "u", news: "Has joined Al Hilal permanently" });
    assert.deepEqual(news.newsMessage(left, named, "tr"), { title: "Coyle kadro dışı", body: "Hull City" });
  });

  it("marks a change as the notification would read it, and the first look as no news", () => {
    const now = news.newsMark(player(), "tr");
    assert.equal(news.isNews(undefined, now), false);
    assert.equal(news.isNews(now, now), false);
    // A return date moved: FPL rewrote the line and kept its status, chance and time.
    assert.equal(news.isNews(now, news.newsMark(player({ news: "Concussion - Expected back 02 Jan" }), "tr")), true);
    // A line rewritten so that it reads the same in Turkish is no news; in English it is.
    const same = player({ news: "Head injury - Expected back 29 Dec" });
    assert.equal(news.isNews(now, news.newsMark(same, "tr")), false);
    assert.equal(news.isNews(news.newsMark(player(), "en"), news.newsMark(same, "en")), true);
    const doubt = (chance) => player({ status: "d", chance_of_playing_next_round: chance, news: "Knock" });
    assert.equal(news.isNews(news.newsMark(doubt(75), "tr"), news.newsMark(doubt(50), "tr")), true);
    const fit = player({ status: "a", chance_of_playing_next_round: null, news: "" });
    assert.equal(news.isNews(now, news.newsMark(fit, "tr")), true);
    // A member's change of language starts the record again; it is not news of the player.
    assert.equal(news.isNews(news.newsMark(player(), "tr"), news.newsMark(player(), "en")), false);
    // A fit player whose blank line FPL stamps again is no news.
    assert.equal(news.isNews(news.newsMark(fit, "tr"), news.newsMark({ ...fit, news: "" }, "tr")), false);
  });

  it("opens the member's page, one notification per player, and reads squads of the standing week", () => {
    const subscription = { language: "tr", league_id: 352490, entry_id: 35249001 };
    assert.deepEqual(news.newsPayloadFor(subscription, player(), named), {
      title: "Coyle sakat",
      body: "Hull City · Dönüş: 29 Aralık",
      url: "https://squadopt.mymandev.com/league/352490/members/35249001",
      tag: "squad-news-223094",
    });
    const deadlines = [
      { gameweek: 16, deadlineMs: Date.parse("2026-12-19T13:30:00Z") },
      { gameweek: 17, deadlineMs: Date.parse("2026-12-26T11:00:00Z") },
    ];
    assert.equal(news.standingGameweek(deadlines, Date.parse("2026-12-23T12:00:00Z")), 16);
    assert.equal(news.standingGameweek(deadlines, Date.parse("2026-12-26T11:00:00Z")), 17);
    assert.equal(news.standingGameweek(deadlines, Date.parse("2026-12-01T00:00:00Z")), null);
    assert.equal(
      news.squadsUrl(16, [1, 2]),
      "https://squadopt.mymandev.com/api/v1/fpl/squads?gw=16&entries=1,2",
    );
  });

  it("reads the forwarder's players with their copy's time, the site's names and the answered squads", () => {
    const read = news.playersFrom({
      contract_version: "fpl_players_v1",
      source_time: "2026-12-23T12:01:49.266Z",
      players: [{ id: 7, code: 223094, status: "i", chance_of_playing_next_round: 0, news: "x", news_added: null, now_cost: 50, cost_change_event: 0 }],
    });
    assert.equal(read.sourceTime, "2026-12-23T12:01:49.266Z");
    assert.deepEqual(read.players.get(7), { id: 7, code: 223094, status: "i", chance_of_playing_next_round: 0, news: "x" });
    assert.equal(news.playersFrom({ contract_version: "fpl_players_v2", source_time: "2026-12-23T12:00:00Z", players: [] }), null);
    assert.equal(news.playersFrom({ contract_version: "fpl_players_v1", players: [] }), null);
    assert.equal(news.playersFrom({ contract_version: "fpl_players_v1", source_time: "2026-12-23T12:00:00Z", players: [{ id: 7 }] }), null);
    assert.equal(
      news.tablePathFrom({ payload: { leagues: [{ device_plan: "device/fpl-live-x/device-plan.json" }] } }),
      "device/fpl-live-x/device-plan.json",
    );
    assert.equal(news.tablePathFrom({ payload: { leagues: [{ device_plan: "../x" }] } }), null);
    const table = news.namesFromTable({ payload: { players: [{ id: 223094, element_id: 7, name: "Liam Coyle", short_name: "Coyle", team: "Hull City" }, { id: 5 }] } });
    assert.deepEqual([...table], [[223094, { name: "Coyle", club: "Hull City" }]]);
    const catalog = news.namesFromCatalog({ contract_version: "player_catalog_v1", players: [{ id: 223094, name: "Liam Coyle", short_name: "Coyle", team: "Hull City", team_id: 11 }] });
    assert.deepEqual([...catalog], [[223094, { name: "Coyle", club: "Hull City" }]]);
    assert.equal(news.namesFromCatalog({ payload: { players: [] } }), null);
    const squads = news.squadsFrom({
      contract_version: "fpl_week_squads_v1",
      squads: [
        { entry: 1, status: "ok", picks: { picks: [{ element: 7 }, { element: 8 }] } },
        { entry: 2, status: "not_found", picks: null },
      ],
    });
    assert.deepEqual([...squads], [[1, [7, 8]]]);
  });
});
