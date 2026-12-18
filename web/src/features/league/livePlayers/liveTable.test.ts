import { describe, expect, it } from "vitest";

import { benchCoefficient } from "../device/strategies/top100";
import type { DevicePlanDocument, DevicePlanEntry, DevicePlanPlayer } from "../device/types";
import { sellPriceTenths } from "../entryState/prices";
import type { FplPlayer, FplPlayers } from "../forwarder/documents";
import { capturedAvailability, scaledPoints, withLivePlayers } from "./liveTable";

const SCALE = 1000;

function row(points: number, extra: Partial<DevicePlanPlayer> & { id: number }): DevicePlanPlayer {
  const scaled = scaledPoints(points, SCALE);
  const bench = benchCoefficient(scaled);
  return {
    name: `Player ${extra.id}`,
    short_name: `P${extra.id}`,
    team: "Club",
    position: "MID",
    buy_tenths: 60,
    expected_points: points,
    coefficients: [bench, scaled - bench, scaled],
    ...extra,
  };
}

/**
 * Four players: 1 fit, 2 doubtful at three quarters, 3 ruled out, 4 ruled out with no points
 * before the rule. `null` is a table from before the block.
 */
function table(availability: unknown = BLOCK): DevicePlanDocument {
  return {
    contract_version: "league_device_plan_v2",
    season: "2026-27",
    gameweek: 16,
    source_snapshot_id: "fpl-live-x",
    policy_id: "member_planning_policy_v2",
    rules: {
      squad_size: 15,
      starting_size: 11,
      squad_position_limits: { GK: 2, DEF: 5, MID: 5, FWD: 3 },
      starting_position_min: { GK: 1, DEF: 3, MID: 2, FWD: 1 },
      starting_position_max: { GK: 1, DEF: 5, MID: 5, FWD: 3 },
      max_players_per_team: 3,
      max_free_transfers: 5,
      hit_cost_scaled: 4000,
      hit_points_charged: 4,
      expected_points_scale: SCALE,
      top100: {
        weights: [10, 30],
        cohort_size: 100,
        cohort_snapshot_id: "c",
        picks_snapshot_id: "p",
        table_sha256: "a".repeat(64),
        picks_gameweek: 15,
      },
    },
    players: [
      row(5.2, { id: 1, top100_count: 40, top100_scaled: { "10": 0, "30": 0 } }),
      row(3.0, { id: 2 }),
      row(0, { id: 3 }),
      row(0, { id: 4 }),
    ],
    ...(availability === null ? {} : { availability }),
  } as DevicePlanDocument;
}

const BLOCK = {
  contract_version: "captured_availability_rule_v1",
  gameweek: 16,
  multiplier_floor: 0,
  players: {
    "2": { multiplier: 0.75, expected_points: 4.0 },
    "3": { multiplier: 0, expected_points: 6.1 },
    "4": { multiplier: 0 },
  },
};

const ENTRY: DevicePlanEntry = {
  held: [1, 2],
  bank_tenths: 5,
  free_transfers: 1,
  sell_tenths: { "1": 60, "2": 60 },
  purchase_tenths: { "1": 55, "2": 60 },
};

function fpl(code: number, change: Partial<FplPlayer> = {}): FplPlayer {
  return {
    id: code,
    code,
    status: "a",
    chance_of_playing_next_round: null,
    news: "",
    news_added: null,
    now_cost: 60,
    cost_change_event: 0,
    ...change,
  };
}

/** FPL's word exactly as the capture read it: 2 doubtful, 3 and 4 injured. */
function asCaptured(): FplPlayer[] {
  return [
    fpl(1),
    fpl(2, { status: "d", chance_of_playing_next_round: 75 }),
    fpl(3, { status: "i", chance_of_playing_next_round: 0 }),
    fpl(4, { status: "i", chance_of_playing_next_round: 0 }),
  ];
}

function live(players: FplPlayer[]): FplPlayers {
  return { contract_version: "fpl_players_v1", source_time: "2026-12-18T12:00:00Z", players };
}

describe("the server's scaling of a point value", () => {
  it("rounds the shortest decimal half up, as Decimal(repr(x)) does, not the float", () => {
    // 2.675 is 2.67499999... as a float; the server's Decimal reads '2.675'.
    expect(scaledPoints(2.675, 100)).toBe(268);
    expect(scaledPoints(0.0005, SCALE)).toBe(1);
    expect(scaledPoints(0.00049, SCALE)).toBe(0);
    expect(scaledPoints(1.2297215073816103, SCALE)).toBe(1230);
    expect(scaledPoints(3.0912586480106636, SCALE)).toBe(3091);
    expect(scaledPoints(0, SCALE)).toBe(0);
    expect(scaledPoints(-2.5, 1)).toBe(-3);
    expect(scaledPoints(1e-7, SCALE)).toBe(0);
    expect(scaledPoints(12, SCALE)).toBe(12000);
  });
});

describe("the capture's availability block", () => {
  it("is read only whole and for the table's own week", () => {
    expect(capturedAvailability(table())).not.toBeNull();
    expect(capturedAvailability(table(null))).toBeNull();
    expect(capturedAvailability(table({ ...BLOCK, gameweek: 15 }))).toBeNull();
    expect(capturedAvailability(table({ ...BLOCK, contract_version: "x" }))).toBeNull();
    expect(
      capturedAvailability(table({ ...BLOCK, players: { "2": { multiplier: 1 } } })),
    ).toBeNull();
    expect(
      capturedAvailability(
        table({ ...BLOCK, players: { "2": { multiplier: 0.5, expected_points: -1 } } }),
      ),
    ).toBeNull();
  });
});

describe("the table with FPL's newest word on each player", () => {
  it("is the very same table and block without a word, or with the capture's own", () => {
    const document = table();
    for (const word of [null, live(asCaptured())]) {
      const latest = withLivePlayers(document, ENTRY, word);
      expect(latest.document).toBe(document);
      expect(latest.entry).toBe(ENTRY);
      expect(latest.changes).toEqual({ points: [], prices: [] });
    }
  });

  it("scales a doubt cleared back to his points before the rule, and re-derives his integers", () => {
    const players = asCaptured();
    players[1] = fpl(2);
    const latest = withLivePlayers(table(), ENTRY, live(players));
    const cleared = latest.document.players.find((player) => player.id === 2)!;
    expect(cleared.expected_points).toBe(4.0);
    expect(cleared.coefficients).toEqual([400, 3600, 4000]);
    expect(latest.changes.points).toEqual([2]);
    // Nobody else moved.
    expect(latest.document.players.filter((player) => player.id !== 2)).toEqual(
      table().players.filter((player) => player.id !== 2),
    );
  });

  it("takes a fit player's points away when FPL rules him out, weighted points included", () => {
    const players = asCaptured();
    players[0] = fpl(1, { status: "i", chance_of_playing_next_round: 0, news: "Knee injury" });
    const out = withLivePlayers(table(), ENTRY, live(players)).document.players[0]!;
    expect(out.expected_points).toBe(0);
    expect(out.coefficients).toEqual([0, 0, 0]);
    expect(out.top100_scaled).toEqual({ "10": 0, "30": 0 });

    players[0] = fpl(1, { status: "d", chance_of_playing_next_round: 50 });
    const doubt = withLivePlayers(table(), ENTRY, live(players)).document.players[0]!;
    expect(doubt.expected_points).toBe(2.6);
    expect(doubt.coefficients).toEqual([260, 2340, 2600]);
    // weighted_projection: points times (1 + weight / 100 * count / cohort).
    expect(doubt.top100_scaled).toEqual({
      "10": scaledPoints(2.6 * (1 + 0.1 * 0.4), SCALE),
      "30": scaledPoints(2.6 * (1 + 0.3 * 0.4), SCALE),
    });
  });

  it("brings a ruled-out player back from his points before the rule, where the capture had them", () => {
    const players = asCaptured();
    players[2] = fpl(3);
    players[3] = fpl(4);
    const document = table();
    const latest = withLivePlayers(document, ENTRY, live(players));
    expect(latest.document.players[2]!.expected_points).toBe(6.1);
    expect(latest.document.players[2]!.coefficients).toEqual([610, 5490, 6100]);
    // No points before the rule (the opening week): nothing to raise.
    expect(latest.document.players[3]).toBe(document.players[3]);
    expect(latest.changes.points).toEqual([3]);
  });

  it("changes no points on a table without the block, but still takes a newer price", () => {
    const players = asCaptured();
    players[1] = fpl(2, { now_cost: 62 });
    players[2] = fpl(3);
    const document = table(null);
    const latest = withLivePlayers(document, ENTRY, live(players));
    expect(latest.changes).toEqual({ points: [], prices: [2] });
    expect(latest.document.players[1]!.buy_tenths).toBe(62);
    expect(latest.document.players[1]!.expected_points).toBe(3.0);
    expect(latest.document.players[2]).toBe(document.players[2]);
  });

  it("sells a held player at the game's rule on what was paid at his newer price", () => {
    const players = asCaptured();
    players[0] = fpl(1, { now_cost: 63 });
    players[1] = fpl(2, { status: "d", chance_of_playing_next_round: 75, now_cost: 58 });
    const latest = withLivePlayers(table(), ENTRY, live(players));
    expect(latest.entry.sell_tenths).toEqual({
      "1": sellPriceTenths(63, 55),
      "2": sellPriceTenths(58, 60),
    });
    expect(latest.entry.sell_tenths["1"]).toBe(59);
    expect(latest.entry.sell_tenths["2"]).toBe(58);
    expect(latest.entry.bank_tenths).toBe(ENTRY.bank_tenths);
    expect(ENTRY.sell_tenths).toEqual({ "1": 60, "2": 60 });

    // Without what was paid, the published sale prices stand.
    const plain: DevicePlanEntry = {
      held: ENTRY.held,
      bank_tenths: ENTRY.bank_tenths,
      free_transfers: ENTRY.free_transfers,
      sell_tenths: ENTRY.sell_tenths,
    };
    expect(withLivePlayers(table(), plain, live(players)).entry).toBe(plain);
  });
});
