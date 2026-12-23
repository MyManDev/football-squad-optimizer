/**
 * The shipped league tree, read by the page's own validators.
 *
 * Every other test here reads example documents, so a producer that starts publishing a
 * shape the page refuses stays green everywhere and breaks only in production: a member's
 * index with a rival strategy's three-week file was refused whole, and every control on
 * the live member page went dark. This walks every tree the committed site publishes
 * (`testSupport/shippedTrees.ts`) and holds each index and each advice document to the
 * validators
 * the page applies, and each file the index names to the path the page would read.
 *
 * It also reads `history/` and `scoreboard.json`, which a settled publish writes and
 * nothing else validated.
 *
 * A member the producer could not advise is part of an honest tree, not a broken one: it
 * gets an index that names why and nothing else, and the page shows that reason. Such an
 * index is held to the shape the producer writes for it, and every other index still has
 * to resolve to a plan.
 */

import { existsSync, readFileSync, readdirSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

import { isRefusedMemberIndex, refusedMemberIndex } from "../../testSupport/refusedMember";
import {
  devicePlanTableProblems,
  shippedDevicePlanLines,
} from "../../testSupport/shippedDevicePlanTables";
import { PUBLIC_ROOT, shippedTrees } from "../../testSupport/shippedTrees";
import { resolvePublishedAdvice } from "./advice/adviceSelection";
import { isAdvicePayload } from "./advice/adviceShape";
import { TOP100_WEIGHTS, top100TargetPath } from "./advice/top100";
import { checkedHistory } from "./history/historyData";
import { isDevicePlanEntry } from "./device/types";
import { assertAdviceIndex, assertEnvelope, assertMembers, assertSquad } from "./publicationShape";
import { REQUESTED_HISTORY_INDEX, parseRequestedHistoryIndex } from "./requestedHistoryIndex";
import type {
  EntryAdviceIndex,
  EntrySquad,
  EntryView,
  LeagueMembers,
  LeagueViewEnvelope,
  Scoreboard,
} from "./types";

function walk(directory: string, found: string[] = []): string[] {
  for (const entry of readdirSync(directory, { withFileTypes: true })) {
    const path = join(directory, entry.name);
    if (entry.isDirectory()) walk(path, found);
    else if (entry.name.endsWith(".json")) found.push(path);
  }
  return found;
}

/**
 * One member's published index, held to what the page does with it. An advised member's
 * baseline (pure points, one week) must resolve, and its path is returned for the caller to
 * find on disk. A refused member's index must be the producer's refusal and nothing more:
 * the page never reads a plan for it, the member list says there is none, and no squad is
 * published, so the page says the member is not available and shows the index's reason
 * (a code or sentence the copy knows, as the copy's sentence in the reader's language).
 */
function holdMemberIndex(
  entryId: number,
  document: unknown,
  members: EntryView[],
  squadPublished: boolean,
): { kind: "advised"; path: string } | { kind: "refused" | "device" | "no-strategies" } {
  const index = assertAdviceIndex(assertEnvelope<EntryAdviceIndex>(document), entryId).payload;
  const label = `advice/${entryId}/index.json`;
  const selection = resolvePublishedAdvice(
    new URLSearchParams("mode=saf-puan&window=1"),
    index.league_id,
    entryId,
    index,
  );
  if (index.menu === "device") {
    expect(selection.path, label).toBeNull();
    expect(selection.status, label).not.toBe("ready");
    expect(squadPublished, label).toBe(true);
    expect(members.find((row) => row.entry_id === entryId)?.data_quality, label).not.toBe("empty");
    return { kind: "device" };
  }
  if (isRefusedMemberIndex(index)) {
    expect(selection.status, label).not.toBe("ready");
    expect(selection.path, label).toBeNull();
    const row = members.find((member) => member.entry_id === entryId);
    expect(row?.data_quality, `${label}: the member list row`).toBe("empty");
    expect(squadPublished, `${label}: a squad beside a refusal`).toBe(false);
    return { kind: "refused" };
  }
  if (!Array.isArray(index.strategies) || index.strategies.length === 0) {
    return { kind: "no-strategies" };
  }
  expect(selection.status, label).toBe("ready");
  return { kind: "advised", path: selection.path! };
}

describe("a member the producer could not advise", () => {
  const ENTRY = 2199732;
  const RIVAL = 7252721;
  function refused(): LeagueViewEnvelope<EntryAdviceIndex> {
    return {
      contract_version: "provisional_league_ui_v1",
      generated_at_utc: "2026-09-22T21:45:39Z",
      source_kind: "live",
      payload: refusedMemberIndex({
        leagueId: 352490,
        season: "2026-27",
        gameweek: 6,
        entryId: ENTRY,
        rivalEntryIds: [RIVAL],
        reason: `Entry ${ENTRY} played a Free Hit in gameweek 5; re-capture with --entries.`,
      }),
    };
  }
  function member(entryId: number, dataQuality: EntryView["data_quality"]): EntryView {
    return {
      member_kind: "human",
      entry_id: entryId,
      manager_name: null,
      team_name: null,
      rank: 1,
      gameweek_points: null,
      transfer_cost: null,
      total_points: null,
      movement: "unknown",
      movement_places: null,
      data_quality: dataQuality,
    };
  }
  const list = [member(ENTRY, "empty"), member(RIVAL, "partial")];

  it("is accepted as an honest state of the tree, not failed like a broken index", () => {
    expect(holdMemberIndex(ENTRY, refused(), list, false)).toEqual({ kind: "refused" });
  });

  it("is still held to the rest of the producer's refusal", () => {
    // A squad published beside it, or a member list that reports advice, is not what the
    // producer writes for a member it refused.
    expect(() => holdMemberIndex(ENTRY, refused(), list, true)).toThrow();
    const advised = [member(ENTRY, "partial"), member(RIVAL, "partial")];
    expect(() => holdMemberIndex(ENTRY, refused(), advised, false)).toThrow();
  });

  it("does not excuse an index that is only partly a refusal", () => {
    // A window promised or a strategy left without its reason is no longer the refusal, so
    // the index is held to a resolving baseline like any advised member's, and fails it.
    const promised = refused();
    promised.payload.windows = { ...promised.payload.windows, "saf-puan": [1] };
    expect(() => holdMemberIndex(ENTRY, promised, list, false)).toThrow();
    const reasonless = refused();
    reasonless.payload.unavailable = reasonless.payload.unavailable.slice(1);
    expect(() => holdMemberIndex(ENTRY, reasonless, list, false)).toThrow();
  });

  function device(): LeagueViewEnvelope<EntryAdviceIndex> {
    const document = refused();
    Object.assign(document.payload, {
      menu: "device",
      source_snapshot_id: "capture-a",
      unavailable: [],
      chip_states: { known: false, gameweek: 6, states: {} },
      evidence: { available: false, reason: "on_device" },
      chips: { available: false, reason: "on_device" },
      top100: { available: false, reason: "on_device" },
    });
    return document;
  }

  it("accepts a device menu with a squad and no promised server plan", () => {
    const members = [member(ENTRY, "partial"), member(RIVAL, "partial")];
    expect(holdMemberIndex(ENTRY, device(), members, true)).toEqual({ kind: "device" });
    expect(() => holdMemberIndex(ENTRY, device(), members, false)).toThrow();
    const promised = device();
    promised.payload.windows = { "saf-puan": [1] };
    expect(() => holdMemberIndex(ENTRY, promised, members, true)).toThrow();
    const unknown = device();
    delete unknown.payload.source_snapshot_id;
    expect(() => holdMemberIndex(ENTRY, unknown, members, true)).toThrow();
  });
});

describe.each(shippedTrees())("the shipped league tree $path", ({ root: ROOT }) => {
  const read = (relative: string): unknown =>
    JSON.parse(readFileSync(join(ROOT, relative), "utf-8"));
  const members = assertMembers(assertEnvelope<LeagueMembers>(read("members.json"))).payload;
  const humans = members.members.flatMap((member) =>
    member.member_kind === "human" ? [member.entry_id] : [],
  );

  it("names at least one member", () => {
    expect(humans.length).toBeGreaterThan(0);
  });

  it("publishes an index the page accepts for every member, and the baseline resolves", () => {
    for (const entryId of humans) {
      const relative = `advice/${entryId}/index.json`;
      if (!existsSync(join(ROOT, relative))) continue;
      const held = holdMemberIndex(
        entryId,
        read(relative),
        members.members,
        existsSync(join(ROOT, `entries/${entryId}.json`)),
      );
      if (held.kind === "advised") expect(existsSync(join(ROOT, held.path)), held.path).toBe(true);
    }
  });

  it("publishes a squad the page accepts for every member it advised", () => {
    // The member page reads `entries/{id}.json` through this validator before it draws
    // anything, and a squad it refuses closes the page on "unreadable". A member with no
    // squad must be one the producer refused, whose index says why.
    const refused: string[] = [];
    for (const entryId of humans) {
      const relative = `entries/${entryId}.json`;
      if (!existsSync(join(ROOT, relative))) {
        const index = `advice/${entryId}/index.json`;
        const payload = existsSync(join(ROOT, index))
          ? (read(index) as { payload: EntryAdviceIndex }).payload
          : null;
        if (payload === null || !isRefusedMemberIndex(payload))
          refused.push(`${relative}: missing`);
        continue;
      }
      try {
        const squad = assertSquad(assertEnvelope<EntrySquad>(read(relative)), entryId).payload;
        const index = (read(`advice/${entryId}/index.json`) as { payload: EntryAdviceIndex })
          .payload;
        if (index.menu === "device") {
          expect(isDevicePlanEntry(squad.device_plan), relative).toBe(true);
          expect(squad.source_snapshot_id, relative).toBe(index.source_snapshot_id);
          expect(squad.chips, relative).toEqual(index.chip_states);
          expect(existsSync(join(ROOT, `advice/${entryId}/saf-puan/1.json`))).toBe(false);
        }
      } catch (error) {
        refused.push(`${relative}: ${(error as Error).message}`);
      }
    }
    expect(refused).toEqual([]);
  });

  it("names only files that exist, at the paths the page would read", () => {
    for (const entryId of humans) {
      const relative = `advice/${entryId}/index.json`;
      if (!existsSync(join(ROOT, relative))) continue;
      const index = (read(relative) as { payload: EntryAdviceIndex }).payload;
      for (const row of index.computed ?? []) {
        expect(existsSync(join(ROOT, row.path)), row.path).toBe(true);
      }
      const menu = index.top100;
      if (menu?.available !== true) continue;
      for (const [weight, path] of Object.entries(menu.paths)) {
        expect(path).toBe(
          top100TargetPath(
            entryId,
            { strategy: "saf-puan", window: 1, rivalEntryId: null },
            Number(weight),
            false,
          ),
        );
        expect(existsSync(join(ROOT, path)), path).toBe(true);
      }
      for (const row of menu.documents ?? []) {
        expect(TOP100_WEIGHTS).toContain(row.weight);
        expect(row.path).toBe(
          top100TargetPath(
            entryId,
            { strategy: row.strategy, window: row.window, rivalEntryId: row.rival_entry_id },
            row.weight,
            false,
          ),
        );
        expect(existsSync(join(ROOT, row.path)), row.path).toBe(true);
        // Every setting the index names must be selectable on the page.
        const query = new URLSearchParams({
          mode: row.strategy,
          window: String(row.window),
          top100: String(row.weight),
        });
        if (row.rival_entry_id !== null) query.set("rival", String(row.rival_entry_id));
        const selection = resolvePublishedAdvice(query, index.league_id, entryId, index);
        expect(selection.path, row.path).toBe(row.path);
      }
    }
  });

  it("publishes a history every member's own validator accepts", () => {
    const refused: string[] = [];
    for (const entryId of humans) {
      const relative = `history/${entryId}.json`;
      if (!existsSync(join(ROOT, relative))) continue;
      try {
        checkedHistory(read(relative), entryId);
      } catch (error) {
        refused.push(`${relative}: ${(error as Error).message}`);
      }
    }
    expect(refused).toEqual([]);
  });

  it("would notice a settled week that does not reconcile", () => {
    // A guard that has only ever seen good documents proves nothing about its own
    // sensitivity, and gameweek 5 is the first week to carry realized points through
    // this path. Break one settled week of a real document and require a refusal.
    const entryId = humans.find((id) => existsSync(join(ROOT, `history/${id}.json`)));
    if (entryId === undefined) return;
    const document = read(`history/${entryId}.json`) as {
      payload: { weeks: { reason: string | null; actual: unknown; net_difference: number }[] };
    };
    const settled = document.payload.weeks.find(
      (week) => week.reason === null && week.actual !== null,
    );
    if (settled === undefined) return;
    settled.net_difference += 1;
    expect(() => checkedHistory(document, entryId)).toThrow();
  });

  it("publishes a scoreboard and a history for the same members", () => {
    if (!existsSync(join(ROOT, "scoreboard.json"))) return;
    const view = assertEnvelope<Scoreboard>(read("scoreboard.json")).payload;
    // Every member the scoreboard names has a history page, so a scoreboard ahead of the
    // history directory leaves that page with nothing to read.
    const named = [
      ...new Set(view.gameweeks.flatMap((week) => week.members.map((row) => row.entry_id))),
    ];
    const missing = named.filter((id) => !existsSync(join(ROOT, `history/${id}.json`)));
    expect(missing, "scoreboard names a member with no published history").toEqual([]);
  });

  it("publishes only advice documents the page's runtime shape accepts", () => {
    const refused: string[] = [];
    for (const path of walk(join(ROOT, "advice"))) {
      if (path.endsWith("index.json")) continue;
      const document = JSON.parse(readFileSync(path, "utf-8")) as { payload?: unknown };
      if (!isAdvicePayload(document.payload)) refused.push(path.slice(ROOT.length + 1));
    }
    expect(refused).toEqual([]);
    // Well over a thousand documents; a loaded machine needs more than the default.
  }, 180_000);
});

describe("the shipped device-plan tables", () => {
  // Once a directory line names the capture's table, the page solves from it and falls back
  // to the tree's copy without a word on any refusal. Vacuous until a publish writes one.
  const lines = shippedDevicePlanLines();
  if (lines.length === 0) {
    it.skip("are not checked: no directory line names one", () => {});
    return;
  }
  it.each(lines.map((line) => [String(line.leagueId), String(line.devicePlan), line] as const))(
    "league %s: %s is the table the page reads, and the tree's copy plus its own fields",
    (_, __, line) => {
      expect(devicePlanTableProblems(line)).toEqual([]);
    },
  );
});

describe("the shipped requested-history index", () => {
  // The page asks for a member's requested history only when this index lists the member,
  // so a file it leaves out is never read and a member it names must have one. Vacuous until
  // a publish writes the index; a site without it is read as before.
  const data = join(PUBLIC_ROOT, "data");
  const index = join(data, REQUESTED_HISTORY_INDEX);
  if (!existsSync(index)) {
    it.skip("is not checked: the site publishes no index yet", () => {});
    return;
  }

  /** Every requested history on disk, by its tree's path under `data/`, as the run lists it. */
  function published(): Record<string, number[]> {
    const trees: Record<string, number[]> = {};
    const visit = (path: string) => {
      const folder = join(data, ...path.split("/"), "history", "requested");
      if (!existsSync(folder)) return;
      const entries = readdirSync(folder, { withFileTypes: true })
        .filter((entry) => entry.isFile() && /^[1-9][0-9]*\.json$/.test(entry.name))
        .map((entry) => Number(entry.name.slice(0, -".json".length)))
        .sort((a, b) => a - b);
      if (entries.length > 0) trees[path] = entries;
    };
    for (const first of readdirSync(data, { withFileTypes: true })) {
      if (!first.isDirectory()) continue;
      visit(first.name);
      for (const second of readdirSync(join(data, first.name), { withFileTypes: true })) {
        if (second.isDirectory()) visit(`${first.name}/${second.name}`);
      }
    }
    return trees;
  }

  it("is read by the page and lists exactly the requested histories the site publishes", () => {
    const trees = parseRequestedHistoryIndex(JSON.parse(readFileSync(index, "utf-8")));
    expect(trees, "the page cannot read the index").not.toBeNull();
    const listed = Object.fromEntries(
      [...trees!].map(([path, entries]) => [path, [...entries].sort((a, b) => a - b)]),
    );
    expect(listed).toEqual(published());
  });
});
