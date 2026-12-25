import { describe, expect, it } from "vitest";

import { benchCoefficient } from "../device/strategies/top100";
import type { DevicePlanDocument, DevicePlanEntry, DevicePlanPlayer } from "../device/types";
import { sellPriceTenths } from "../entryState/prices";
import type { FplPlayer, FplPlayers } from "../forwarder/documents";
import {
  capturedAvailability,
  returnedPoints,
  saleAt,
  scaledPoints,
  withLivePlayers,
  type CapturedAvailability,
} from "./liveTable";

const SCALE = 1000;
const CAPTURE = "fpl-live-20261218T020114Z-4b1780c16139";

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
 * Club's outfield: 1 ruled out at the capture (stated 5, chance 0.6), 2 and 3 fit and lifted by
 * the return, 4 doubtful at three quarters. Rival's outfield: 5, fit and alone. Each published
 * number is the two steps' own, so the table is the capture's.
 */
const STATED: Record<string, [number, number | null]> = {
  "1": [5, 0.6],
  "2": [3, 0.5],
  "3": [2, 0.4],
  "4": [4, 0.8],
  "5": [6, 0.7],
};
const THEN: Record<string, number> = { "1": 0, "4": 0.75 };

function block(extra: Partial<CapturedAvailability> = {}): CapturedAvailability {
  return {
    contract_version: "captured_availability_rule_v1",
    gameweek: 16,
    multiplier_floor: 0,
    appearance_return: true,
    players: THEN,
    stated: STATED,
    ...extra,
  };
}

/** The block without its stated numbers, as the opening week publishes it. */
function bareBlock(extra: Partial<CapturedAvailability> = {}): CapturedAvailability {
  const without = block(extra);
  delete without.stated;
  return without;
}

function table(availability: unknown = block()): DevicePlanDocument {
  const club = returnedPoints(
    ["1", "2", "3", "4"].map((code) => ({
      stated: STATED[code]![0],
      chance: STATED[code]![1],
      multiplier: THEN[code] ?? 1,
    })),
    true,
  );
  return {
    contract_version: "league_device_plan_v2",
    season: "2026-27",
    gameweek: 16,
    source_snapshot_id: CAPTURE,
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
      row(club[0]!, { id: 1 }),
      row(club[1]!, { id: 2, top100_count: 40, top100_scaled: { "10": 0, "30": 0 } }),
      row(club[2]!, { id: 3 }),
      row(club[3]!, { id: 4 }),
      row(6, { id: 5, team: "Rival" }),
    ],
    ...(availability === null ? {} : { availability }),
  } as DevicePlanDocument;
}

const ENTRY: DevicePlanEntry = {
  held: [2, 5],
  bank_tenths: 5,
  free_transfers: 1,
  sell_tenths: { "2": 60, "5": 60 },
  purchase_tenths: { "2": 55 },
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

/** FPL's word exactly as the capture read it: 1 injured, 4 doubtful. */
function asCaptured(): FplPlayer[] {
  return [
    fpl(1, { status: "i", chance_of_playing_next_round: 0 }),
    fpl(2),
    fpl(3),
    fpl(4, { status: "d", chance_of_playing_next_round: 75 }),
    fpl(5),
  ];
}

function live(players: FplPlayer[], read = "2026-12-18T12:00:00Z"): FplPlayers {
  return { contract_version: "fpl_players_v1", source_time: read, players };
}

const pointsOf = (document: DevicePlanDocument) =>
  document.players.map((player) => player.expected_points);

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

describe("the club appearance return, restated", () => {
  it("gives the fit players what the flagged lose, by one shared step, and leaves the rest", () => {
    const group = [
      { stated: 5, chance: 0.6, multiplier: 0 },
      { stated: 3, chance: 0.5, multiplier: 1 },
      { stated: 2, chance: 0.4, multiplier: 1 },
      { stated: 1, chance: null, multiplier: 1 },
    ];
    const after = returnedPoints(group, true);
    expect(after[0]).toBe(0);
    expect(after[3]).toBe(1);
    // The fit players' chances now sum to theirs plus the 0.6 the flagged player lost.
    const lifted = [after[1]! / 3, after[2]! / 2].map(
      (factor, index) => factor * [0.5, 0.4][index]!,
    );
    expect(lifted[0]! + lifted[1]!).toBeCloseTo(0.5 + 0.4 + 0.6, 12);
    expect(after[1]).toBeGreaterThan(3);
    expect(after[2]).toBeGreaterThan(2);
    // Without the return, the rule alone.
    expect(returnedPoints(group, false)).toEqual([0, 3, 2, 1]);
  });

  it("never gives more than the fit players' room", () => {
    const after = returnedPoints(
      [
        { stated: 5, chance: 0.9, multiplier: 0 },
        { stated: 3, chance: 0.95, multiplier: 1 },
      ],
      true,
    );
    expect(after[1]! / 3).toBeLessThan(1 / 0.95 + 1e-9);
    expect(after[1]).toBeGreaterThan(3);
  });
});

describe("the capture's availability block", () => {
  it("is read only whole and for the table's own week", () => {
    expect(capturedAvailability(table())).not.toBeNull();
    expect(capturedAvailability(table(null))).toBeNull();
    expect(capturedAvailability(table({ ...block(), gameweek: 15 }))).toBeNull();
    expect(capturedAvailability(table({ ...block(), contract_version: "x" }))).toBeNull();
    expect(capturedAvailability(table({ ...block(), players: { "2": 1 } }))).toBeNull();
    expect(capturedAvailability(table({ ...block(), stated: { "2": [-1, 0.5] } }))).toBeNull();
    expect(capturedAvailability(table({ ...block(), stated: { "2": [1, 1.5] } }))).toBeNull();
    expect(capturedAvailability(table({ ...block(), appearance_return: "yes" }))).toBeNull();
    // A return without the stated numbers to undo it is not a block a page can apply.
    expect(capturedAvailability(table(bareBlock()))).toBeNull();
    expect(capturedAvailability(table(bareBlock({ appearance_return: false })))).not.toBeNull();
    // A next match is stated in the same pairs.
    const next = (stated_next_match: unknown) =>
      capturedAvailability(table({ ...block(), stated_next_match }));
    expect(next({ "5": [6, 0.7] })).not.toBeNull();
    expect(next({ "5": [6] })).toBeNull();
    expect(next({ "5": [-1, 0.7] })).toBeNull();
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

  it("ignores a word read before the capture, as a forwarder's last good copy can be", () => {
    const players = asCaptured();
    players[0] = fpl(1);
    players[1] = fpl(2, { now_cost: 70 });
    const document = table();
    const old = withLivePlayers(document, ENTRY, live(players, "2026-12-18T01:59:00Z"));
    expect(old.document).toBe(document);
    expect(old.entry).toBe(ENTRY);
    const newer = withLivePlayers(document, ENTRY, live(players, "2026-12-18T02:01:14Z"));
    expect(newer.document).not.toBe(document);
  });

  it("takes the lift back from the club mates when a ruled-out player is fit again", () => {
    const players = asCaptured();
    players[0] = fpl(1);
    const document = table();
    const latest = withLivePlayers(document, ENTRY, live(players));
    // Nobody in the club is flagged now but 4, still doubtful: the return gives the fit players,
    // 1 among them again, only what 4 loses.
    const expected = returnedPoints(
      [
        { stated: 5, chance: 0.6, multiplier: 1 },
        { stated: 3, chance: 0.5, multiplier: 1 },
        { stated: 2, chance: 0.4, multiplier: 1 },
        { stated: 4, chance: 0.8, multiplier: 0.75 },
      ],
      true,
    );
    expect(pointsOf(latest.document).slice(0, 4)).toEqual(expected);
    expect(latest.document.players[0]!.expected_points).toBeGreaterThan(5);
    expect(latest.document.players[1]!.expected_points).toBeLessThan(
      document.players[1]!.expected_points,
    );
    // The rival club's group stands as published.
    expect(latest.document.players[4]).toBe(document.players[4]);
    expect(latest.changes.points).toEqual([1, 2, 3]);
    // Each changed player's integers are derived from his new points.
    const two = latest.document.players[1]!;
    const scaled = scaledPoints(two.expected_points, SCALE);
    expect(two.coefficients).toEqual([
      benchCoefficient(scaled),
      scaled - benchCoefficient(scaled),
      scaled,
    ]);
    expect(two.top100_scaled).toEqual({
      "10": scaledPoints(two.expected_points * (1 + 0.1 * 0.4), SCALE),
      "30": scaledPoints(two.expected_points * (1 + 0.3 * 0.4), SCALE),
    });
  });

  it("lifts the club mates further when a fit player is ruled out", () => {
    const players = asCaptured();
    players[1] = fpl(2, { status: "s", chance_of_playing_next_round: 0 });
    const latest = withLivePlayers(table(), ENTRY, live(players));
    const expected = returnedPoints(
      [
        { stated: 5, chance: 0.6, multiplier: 0 },
        { stated: 3, chance: 0.5, multiplier: 0 },
        { stated: 2, chance: 0.4, multiplier: 1 },
        { stated: 4, chance: 0.8, multiplier: 0.75 },
      ],
      true,
    );
    expect(pointsOf(latest.document).slice(0, 4)).toEqual(expected);
    expect(latest.document.players[1]!.coefficients).toEqual([0, 0, 0]);
    expect(latest.document.players[2]!.expected_points).toBeGreaterThan(
      table().players[2]!.expected_points,
    );
  });

  it("scales by the rule alone where the table's points have no return", () => {
    const players = asCaptured();
    players[3] = fpl(4);
    const latest = withLivePlayers(
      table(block({ appearance_return: false })),
      ENTRY,
      live(players),
    );
    expect(latest.document.players[3]!.expected_points).toBe(4);
    // The rule alone: the club mates lose the lift the published table gave them.
    expect(latest.document.players[1]!.expected_points).toBe(3);
    expect(latest.changes.points).toEqual([2, 3, 4]);
  });

  it("without stated numbers, scales by the two multipliers and cannot raise a ruled-out player", () => {
    const players = asCaptured();
    players[0] = fpl(1);
    players[3] = fpl(4);
    players[4] = fpl(5, { status: "d", chance_of_playing_next_round: 50 });
    const document = table(bareBlock({ appearance_return: false }));
    const latest = withLivePlayers(document, ENTRY, live(players));
    expect(latest.document.players[0]).toBe(document.players[0]);
    expect(latest.document.players[3]!.expected_points).toBeCloseTo(
      (document.players[3]!.expected_points / 0.75) * 1,
      12,
    );
    expect(latest.document.players[4]!.expected_points).toBe(3);
    expect(latest.changes.points).toEqual([4, 5]);
  });

  it("changes no points on a table without the block, but still takes a newer price", () => {
    const players = asCaptured();
    players[0] = fpl(1);
    players[1] = fpl(2, { now_cost: 62 });
    const document = table(null);
    const latest = withLivePlayers(document, ENTRY, live(players));
    expect(latest.changes).toEqual({ points: [], prices: [2] });
    expect(latest.document.players[1]!.buy_tenths).toBe(62);
    expect(latest.document.players[0]).toBe(document.players[0]);
  });

  it("sells a held player by the game's rule on what was paid, and never above his price", () => {
    const players = asCaptured();
    players[1] = fpl(2, { now_cost: 63 });
    players[4] = fpl(5, { now_cost: 58 });
    const latest = withLivePlayers(table(), ENTRY, live(players));
    expect(latest.entry.sell_tenths).toEqual({ "2": sellPriceTenths(63, 55), "5": 58 });
    expect(latest.entry.sell_tenths["2"]).toBe(59);
    expect(latest.entry.bank_tenths).toBe(ENTRY.bank_tenths);
    expect(ENTRY.sell_tenths).toEqual({ "2": 60, "5": 60 });
    // A rise with nothing known of what was paid leaves the published sale price.
    players[4] = fpl(5, { now_cost: 65 });
    expect(withLivePlayers(table(), ENTRY, live(players)).entry.sell_tenths["5"]).toBe(60);
  });
});

describe("a sale price at a newer price", () => {
  it("is the rule on what was paid, else the published one capped at the price", () => {
    expect(saleAt(63, 55, 60)).toBe(sellPriceTenths(63, 55));
    expect(saleAt(58, undefined, 60)).toBe(58);
    expect(saleAt(65, undefined, 60)).toBe(60);
    expect(saleAt(58, 55.5, 60)).toBe(58);
    expect(saleAt(58, undefined, undefined)).toBeUndefined();
  });
});

describe("a club with no match this week", () => {
  /** Rival is idle: player 5 is worth nothing now, and his next match is stated 6 at 0.7. */
  function idleTable(): DevicePlanDocument {
    const published = table(
      block({ stated: { ...STATED, "5": [0, 0] }, stated_next_match: { "5": [6, 0.7] } }),
    );
    return {
      ...published,
      players: published.players.map((player) =>
        player.id === 5
          ? { ...row(0, { id: 5, team: "Rival" }), next_match_expected_points: 6 }
          : player,
      ),
    };
  }

  it("has its next match taken through the same two steps when a newer word reaches it", () => {
    const document = idleTable();
    const players = asCaptured();
    players[4] = fpl(5, { status: "d", chance_of_playing_next_round: 50 });
    const latest = withLivePlayers(document, ENTRY, live(players));
    const five = latest.document.players[4]!;
    expect(five.next_match_expected_points).toBe(3);
    // This week he is worth nothing either way, so he is not among the week's changes.
    expect(five.expected_points).toBe(0);
    expect(latest.changes).toEqual({ points: [], prices: [] });
    // The capture's own word leaves the very same table.
    expect(withLivePlayers(document, ENTRY, live(asCaptured())).document).toBe(document);
  });
});
