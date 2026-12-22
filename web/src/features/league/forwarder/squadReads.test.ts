import { describe, expect, it, vi } from "vitest";

import { xrayBundle } from "../../../testSupport/xrayLeague";
import { createForwarderClient, FORWARDER_ROOT, type ForwarderClientOptions } from "./client";
import { readWeekSquads, type FplSquadRow, type FplWeekSquads } from "./documents";
import { UNLIMITED_BUDGET, type RequestLane } from "./requestBudget";

type Transport = NonNullable<ForwarderClientOptions["fetch"]>;

/** An entry's picks of `week`, as its bundle names them and the squads route serves them. */
const picksOf = (entry: number, week: number) => xrayBundle(entry, week + 1).picks[0]!;
const fifteenOf = (entry: number, week: number) =>
  picksOf(entry, week).picks.map((pick) => pick.element);
const ok =
  (week: number) =>
  (entry: number): FplSquadRow => ({
    entry,
    status: "ok",
    copy: "hit",
    picks: picksOf(entry, week),
  });

const SOURCE_TIME = "2026-08-25T10:00:00Z";

function marked(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "x-squadopt-fpl": "1" },
  });
}

/** The week and the entries a squads address names. */
function askedOf(url: string): { gameweek: number; entries: number[] } {
  const [, gameweek, entries] = /\/squads\?gw=(\d+)&entries=(.+)$/.exec(url)!;
  return { gameweek: Number(gameweek), entries: entries!.split(",").map(Number) };
}

/** The route for several entries of one week, one row each as `row` says. */
const several =
  (row: (entry: number, week: number) => FplSquadRow = (entry, week) => ok(week)(entry)) =>
  (url: string) => {
    const { gameweek, entries } = askedOf(url);
    const document: FplWeekSquads = {
      contract_version: "fpl_week_squads_v1",
      gameweek,
      source_time: SOURCE_TIME,
      squads: entries.map((entry) => row(entry, gameweek)),
    };
    return marked(200, document);
  };

/** The single bundle route, with a bundle for every entry. */
const single = (url: string) => {
  const [, entry, gameweek] = /\/entry\/(\d+)\/bundle\?gw=(\d+)$/.exec(url)!;
  return marked(200, xrayBundle(Number(entry), Number(gameweek)));
};

/** A client over one answer per kind of squad request, and the addresses it asked. */
function reading(answer: { several: (url: string) => Response | Promise<Response> }) {
  const asked: string[] = [];
  const transport = vi.fn<Transport>(async (input) => {
    asked.push(input.replace(FORWARDER_ROOT, ""));
    return input.includes("/squads?") ? answer.several(input) : single(input);
  });
  return {
    client: createForwarderClient({ fetch: transport, budget: UNLIMITED_BUDGET }),
    asked,
    transport,
  };
}

const range = (first: number, last: number) =>
  Array.from({ length: last - first + 1 }, (_, index) => first + index);

describe("the route's answer", () => {
  it("is read for the week and the entries asked for, in their order", async () => {
    const document: unknown = await several()("/squads?gw=2&entries=5,6").json();
    expect(readWeekSquads(document, [5, 6], 2)).toEqual(document);
    expect(readWeekSquads(document, [6, 5], 2)).toBeNull();
    expect(readWeekSquads(document, [5], 2)).toBeNull();
    expect(readWeekSquads(document, [5, 6], 3)).toBeNull();
  });

  it.each([
    ["another contract", { contract_version: "fpl_week_squads_v2" }],
    ["a time that is none", { source_time: "yesterday" }],
    ["picks of another week", { squads: [ok(1)(5)] }],
    ["picks without a copy word", { squads: [{ ...ok(2)(5), copy: null }] }],
    ["no picks where it says there are", { squads: [{ ...ok(2)(5), picks: null }] }],
    ["picks where it says there are none", { squads: [{ ...ok(2)(5), status: "not_found" }] }],
  ])("is refused with %s", (_, change) => {
    const one: FplWeekSquads = {
      contract_version: "fpl_week_squads_v1",
      gameweek: 2,
      source_time: SOURCE_TIME,
      squads: [ok(2)(5)],
    };
    expect(readWeekSquads(one, [5], 2)).toEqual(one);
    expect(readWeekSquads({ ...one, ...change }, [5], 2)).toBeNull();
  });
});

describe("squads asked for in one turn", () => {
  it("go ten to a request for each week, and each caller gets its own entry's fifteen", async () => {
    const { client, asked } = reading({ several: several() });
    const answers = await Promise.all([
      ...range(1, 23).map((entry) => client.weekSquad(entry, 2)),
      ...range(1, 3).map((entry) => client.weekSquad(entry, 1)),
    ]);
    expect(asked).toEqual([
      `/squads?gw=2&entries=${range(1, 10).join(",")}`,
      `/squads?gw=2&entries=${range(11, 20).join(",")}`,
      "/squads?gw=2&entries=21,22,23",
      "/squads?gw=1&entries=1,2,3",
    ]);
    expect(answers).toEqual([
      ...range(1, 23).map((entry) => ({ ok: true, document: fifteenOf(entry, 2), copy: "hit" })),
      ...range(1, 3).map((entry) => ({ ok: true, document: fifteenOf(entry, 1), copy: "hit" })),
    ]);
  });

  it("say what a bundle would have: no squad that week, or no answer for it", async () => {
    const { client } = reading({
      several: several((entry, week) =>
        entry === 1
          ? ok(week)(1)
          : { entry, status: entry === 2 ? "not_found" : "unavailable", copy: null, picks: null },
      ),
    });
    expect(await Promise.all([1, 2, 3].map((entry) => client.weekSquad(entry, 2)))).toEqual([
      { ok: true, document: fifteenOf(1, 2), copy: "hit" },
      { ok: false, reason: "entry_not_found" },
      { ok: false, reason: "upstream_unavailable" },
    ]);
  });

  it("name an entry once, whoever asks for it, and no entry or week that is not one", async () => {
    const { client, asked } = reading({ several: several() });
    const answers = await Promise.all([
      client.weekSquad(7, 2),
      client.weekSquad(8, 2),
      client.weekSquad(7, 2),
      client.weekSquad(0, 2),
      client.weekSquad(7, 0),
      client.weekSquad(7, 39),
    ]);
    expect(asked).toEqual(["/squads?gw=2&entries=7,8"]);
    expect(answers.map((answer) => answer.ok)).toEqual([true, true, true, false, false, false]);
    expect(answers[0]).toEqual(answers[2]);
  });

  it("wait in the page lane when any caller would, and in the bulk lane only when all would", async () => {
    const lanes: RequestLane[] = [];
    const client = createForwarderClient({
      fetch: async (input) => several()(input),
      budget: {
        take: (lane) => {
          lanes.push(lane);
          return null;
        },
      },
    });
    await Promise.all([
      client.weekSquad(1, 2, { lane: "bulk" }),
      client.weekSquad(2, 2, { lane: "page" }),
    ]);
    await Promise.all([
      client.weekSquad(1, 1, { lane: "bulk" }),
      client.weekSquad(2, 1, { lane: "bulk" }),
    ]);
    await client.weekSquad(3, 1);
    expect(lanes).toEqual(["page", "bulk", "page"]);
  });

  it("read an entry with a deadline of its own from its bundle", async () => {
    const { client, asked } = reading({ several: several() });
    expect(await client.weekSquad(4, 2, { timeoutMs: 1_000 })).toEqual({
      ok: true,
      document: fifteenOf(4, 2),
      copy: null,
    });
    expect(asked).toEqual(["/entry/4/bundle?gw=3"]);
  });
});

describe("a caller that stops", () => {
  it("leaves the request to the others, and the last one to stop ends it", async () => {
    let ended: AbortSignal | null | undefined;
    let answer!: (response: Response) => void;
    const transport = vi.fn<Transport>(
      (_, init) =>
        new Promise((resolve) => {
          ended = init.signal;
          answer = resolve;
        }),
    );
    const client = createForwarderClient({ fetch: transport, budget: UNLIMITED_BUDGET });
    const stops = [1, 2].map(() => new AbortController());
    const reads = [1, 2].map((entry, index) =>
      client.weekSquad(entry, 2, { signal: stops[index]!.signal }),
    );
    await vi.waitFor(() => expect(transport).toHaveBeenCalledTimes(1));
    stops[0]!.abort();
    expect(await reads[0]).toEqual({ ok: false, reason: "aborted" });
    expect(ended!.aborted).toBe(false);
    answer(several()("/squads?gw=2&entries=1,2"));
    expect(await reads[1]).toEqual({ ok: true, document: fifteenOf(2, 2), copy: "hit" });

    const later = [1, 2].map((entry, index) => {
      stops[index] = new AbortController();
      return client.weekSquad(entry, 2, { signal: stops[index].signal });
    });
    await vi.waitFor(() => expect(transport).toHaveBeenCalledTimes(2));
    for (const stop of stops) stop.abort();
    expect(await Promise.all(later)).toEqual([
      { ok: false, reason: "aborted" },
      { ok: false, reason: "aborted" },
    ]);
    expect(ended!.aborted).toBe(true);
  });

  it("before the turn ends is not asked for", async () => {
    const { client, asked } = reading({ several: several() });
    const stop = new AbortController();
    const reads = [
      client.weekSquad(1, 2),
      client.weekSquad(2, 2, { signal: stop.signal }),
      client.weekSquad(3, 2),
    ];
    stop.abort();
    expect((await Promise.all(reads)).map((read) => read.ok)).toEqual([true, false, true]);
    expect(asked).toEqual(["/squads?gw=2&entries=1,3"]);
  });
});

describe("where the route for several is not served", () => {
  it.each([
    ["an older Worker", () => marked(404, { error: "not_found" })],
    ["the site's shell", () => new Response("<!doctype html>", { status: 200 })],
    ["an answer this client does not read", () => marked(200, { contract_version: "other" })],
  ])("%s has the squads read from bundles one by one, then and later", async (_, answer) => {
    const { client, asked } = reading({ several: answer });
    const first = await Promise.all([1, 2].map((entry) => client.weekSquad(entry, 2)));
    expect(first).toEqual(
      [1, 2].map((entry) => ({ ok: true, document: fifteenOf(entry, 2), copy: null })),
    );
    await Promise.all([3, 4].map((entry) => client.weekSquad(entry, 1)));
    expect(asked).toEqual([
      "/squads?gw=2&entries=1,2",
      "/entry/1/bundle?gw=3",
      "/entry/2/bundle?gw=3",
      "/entry/3/bundle?gw=2",
      "/entry/4/bundle?gw=2",
    ]);
  });

  it("is not what a week the forwarder has not started says: each caller gets that, and the tab keeps the route", async () => {
    let started = false;
    const { client, asked } = reading({
      several: (url) =>
        started ? several()(url) : marked(404, { error: "week_not_started", detail: "gw" }),
    });
    const turn = () => Promise.all([1, 2].map((entry) => client.weekSquad(entry, 3)));
    expect(await turn()).toEqual([
      { ok: false, reason: "week_not_started" },
      { ok: false, reason: "week_not_started" },
    ]);
    started = true;
    expect((await turn()).map((read) => read.ok)).toEqual([true, true]);
    expect(asked).toEqual(["/squads?gw=3&entries=1,2", "/squads?gw=3&entries=1,2"]);
  });

  it("is not what a refusal of FPL says: every caller gets it, and the next turn asks again", async () => {
    let up = false;
    const { client, asked } = reading({
      several: (url) => (up ? several()(url) : marked(503, { error: "upstream_unavailable" })),
    });
    const turn = () => Promise.all([1, 2].map((entry) => client.weekSquad(entry, 2)));
    expect(await turn()).toEqual([
      { ok: false, reason: "upstream_unavailable" },
      { ok: false, reason: "upstream_unavailable" },
    ]);
    up = true;
    expect((await turn()).map((read) => read.ok)).toEqual([true, true]);
    expect(asked).toEqual(["/squads?gw=2&entries=1,2", "/squads?gw=2&entries=1,2"]);
  });
});
