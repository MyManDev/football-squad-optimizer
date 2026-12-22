import { describe, expect, it, vi } from "vitest";

import { SEASONS_EXAMPLE } from "../../../fixtures/forwarder";
import { createForwarderClient, FORWARDER_ROOT, type ForwarderClientOptions } from "./client";
import { readEntrySeasons, type FplEntrySeason, type FplSeasonRow } from "./documents";
import { UNLIMITED_BUDGET } from "./requestBudget";

type Transport = NonNullable<ForwarderClientOptions["fetch"]>;

const SEASON = SEASONS_EXAMPLE.seasons[0]!.season!;
const seasonOf = (entry: number): FplEntrySeason => ({ ...SEASON, entry_id: entry });
const ok = (entry: number): FplSeasonRow => ({
  entry,
  status: "ok",
  copy: "hit",
  season: seasonOf(entry),
});

function marked(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "content-type": "application/json; charset=utf-8", "x-squadopt-fpl": "1" },
  });
}

const entriesOf = (url: string) =>
  (/\/seasons\?entries=(.+)$/.exec(url)?.[1] ?? "").split(",").map(Number);

/** The route for several entries, one row each as `row` says. */
const several =
  (row: (entry: number) => FplSeasonRow = ok) =>
  (url: string) =>
    marked(200, { ...SEASONS_EXAMPLE, seasons: entriesOf(url).map(row) });

/** The single route, with a season for every entry. */
const single = (url: string) =>
  marked(200, seasonOf(Number(/\/entry\/(\d+)\/season$/.exec(url)![1])));

/** A client over one answer per kind of season request, and the addresses it asked. */
function reading(answer: { several: (url: string) => Response | Promise<Response> }) {
  const asked: string[] = [];
  const transport = vi.fn<Transport>(async (input) => {
    asked.push(input.replace(FORWARDER_ROOT, ""));
    return input.includes("/seasons?") ? answer.several(input) : single(input);
  });
  return {
    client: createForwarderClient({ fetch: transport, budget: UNLIMITED_BUDGET }),
    asked,
    transport,
  };
}

const range = (first: number, last: number) =>
  Array.from({ length: last - first + 1 }, (_, index) => first + index);

describe("the contract's own example", () => {
  it("reads as it is, for the entries it was asked for in their order", () => {
    expect(readEntrySeasons(SEASONS_EXAMPLE, [5001, 77, 88])).toEqual(SEASONS_EXAMPLE);
    expect(readEntrySeasons(SEASONS_EXAMPLE, [77, 5001, 88])).toBeNull();
    expect(readEntrySeasons(SEASONS_EXAMPLE, [5001, 77])).toBeNull();
  });

  it.each([
    ["another contract", { contract_version: "fpl_entry_seasons_v2" }],
    ["a time that is none", { source_time: "yesterday" }],
    ["a season of another entry", { seasons: [{ ...ok(5001), season: seasonOf(5002) }] }],
    ["a season without a copy word", { seasons: [{ ...ok(5001), copy: null }] }],
    ["no season where it says there is one", { seasons: [{ ...ok(5001), season: null }] }],
    ["a season where it says there is none", { seasons: [{ ...ok(5001), status: "not_found" }] }],
  ])("is refused with %s", (_, change) => {
    const one = { ...SEASONS_EXAMPLE, seasons: [ok(5001)] };
    expect(readEntrySeasons(one, [5001])).toEqual(one);
    expect(readEntrySeasons({ ...one, ...change }, [5001])).toBeNull();
  });
});

describe("seasons asked for in one turn", () => {
  it("go ten to a request, and each caller gets its own entry's answer", async () => {
    const { client, asked } = reading({ several: several() });
    const answers = await Promise.all(range(1, 23).map((entry) => client.entrySeason(entry)));
    expect(asked).toEqual([
      `/seasons?entries=${range(1, 10).join(",")}`,
      `/seasons?entries=${range(11, 20).join(",")}`,
      "/seasons?entries=21,22,23",
    ]);
    expect(answers).toEqual(
      range(1, 23).map((entry) => ({ ok: true, document: seasonOf(entry), copy: "hit" })),
    );
  });

  it("say what the single route would have: no such team, or no answer for it", async () => {
    const { client } = reading({
      several: several((entry) =>
        entry === 1
          ? ok(1)
          : { entry, status: entry === 2 ? "not_found" : "unavailable", copy: null, season: null },
      ),
    });
    expect(await Promise.all([1, 2, 3].map((entry) => client.entrySeason(entry)))).toEqual([
      { ok: true, document: seasonOf(1), copy: "hit" },
      { ok: false, reason: "entry_not_found" },
      { ok: false, reason: "upstream_unavailable" },
    ]);
  });

  it("name an entry once, whoever asks for it, and no entry that is not one", async () => {
    const { client, asked } = reading({ several: several() });
    const answers = await Promise.all([7, 8, 7, 0].map((entry) => client.entrySeason(entry)));
    expect(asked).toEqual(["/seasons?entries=7,8"]);
    expect(answers.map((answer) => answer.ok)).toEqual([true, true, true, false]);
    expect(answers[0]).toEqual(answers[2]);
  });

  it("read an entry alone by its own route, and so one with a deadline or a lane", async () => {
    const { client, asked } = reading({ several: several() });
    await client.entrySeason(1);
    await client.entrySeason(2);
    await Promise.all([
      client.entrySeason(3),
      client.entrySeason(4, { timeoutMs: 1_000 }),
      client.entrySeason(5, { lane: "page" }),
    ]);
    expect([...asked].sort()).toEqual(range(1, 5).map((entry) => `/entry/${entry}/season`));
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
      client.entrySeason(entry, { signal: stops[index]!.signal }),
    );
    await vi.waitFor(() => expect(transport).toHaveBeenCalledTimes(1));
    stops[0]!.abort();
    expect(await reads[0]).toEqual({ ok: false, reason: "aborted" });
    expect(ended!.aborted).toBe(false);
    answer(several()("/seasons?entries=1,2"));
    expect(await reads[1]).toEqual({ ok: true, document: seasonOf(2), copy: "hit" });

    const later = [1, 2].map((entry, index) => {
      stops[index] = new AbortController();
      return client.entrySeason(entry, { signal: stops[index].signal });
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
      client.entrySeason(1),
      client.entrySeason(2, { signal: stop.signal }),
      client.entrySeason(3),
    ];
    stop.abort();
    expect((await Promise.all(reads)).map((read) => read.ok)).toEqual([true, false, true]);
    expect(asked).toEqual(["/seasons?entries=1,3"]);
  });
});

describe("where the route for several is not served", () => {
  it.each([
    ["an older Worker", () => marked(404, { error: "not_found" })],
    ["the site's shell", () => new Response("<!doctype html>", { status: 200 })],
    ["an answer this client does not read", () => marked(200, { contract_version: "other" })],
  ])("%s has the seasons read one by one, then and later", async (_, answer) => {
    const { client, asked } = reading({ several: answer });
    const first = await Promise.all([1, 2].map((entry) => client.entrySeason(entry)));
    expect(first.map((read) => read.ok)).toEqual([true, true]);
    await Promise.all([3, 4].map((entry) => client.entrySeason(entry)));
    expect(asked).toEqual([
      "/seasons?entries=1,2",
      "/entry/1/season",
      "/entry/2/season",
      "/entry/3/season",
      "/entry/4/season",
    ]);
  });

  it("is not what a refusal of FPL says: every caller gets it, and the next turn asks again", async () => {
    let up = false;
    const { client, asked } = reading({
      several: (url) => (up ? several()(url) : marked(503, { error: "upstream_unavailable" })),
    });
    const turn = () => Promise.all([1, 2].map((entry) => client.entrySeason(entry)));
    expect(await turn()).toEqual([
      { ok: false, reason: "upstream_unavailable" },
      { ok: false, reason: "upstream_unavailable" },
    ]);
    up = true;
    expect((await turn()).map((read) => read.ok)).toEqual([true, true]);
    expect(asked).toEqual(["/seasons?entries=1,2", "/seasons?entries=1,2"]);
  });
});
