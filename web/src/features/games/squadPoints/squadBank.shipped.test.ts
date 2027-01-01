/**
 * The shipped bank, `squads.json`, held to what the game needs of it: every squad passes the
 * reader, stands in a formation the game knows with one goalkeeper and at most three of a
 * club, has one captain from midfield or attack and a total a guess can reach, no id and no eleven is there
 * twice, every club has a shirt, every gameweek of the bank lists its matches from both clubs'
 * sides. A new bank is checked by running this file.
 */
/// <reference types="node" />
import { readFileSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { KITS } from "./kits";
import { loadSquadBank } from "./loadSquadBank";
import { squadTotal } from "./scoring";
import {
  FORMATIONS,
  GUESS_MAX,
  GUESS_MIN,
  MAX_PER_CLUB,
  POSITIONS,
  ROUND_SIZE,
  SQUAD_SIZE,
} from "./squadRules";

const FILE = join(dirname(fileURLToPath(import.meta.url)), "squads.json");
const bank = await loadSquadBank();
const totals = bank.squads.map(squadTotal);

const twice = (values: readonly string[]) => [
  ...new Set(values.filter((value, index) => values.indexOf(value) !== index)),
];

describe("the shipped squad bank", () => {
  it("passes the reader and holds more than one round", () => {
    expect(bank.squads.length).toBeGreaterThanOrEqual(ROUND_SIZE * 2);
    expect(bank.from_gameweek).toBeGreaterThanOrEqual(2);
    expect(bank.through_gameweek).toBeGreaterThanOrEqual(bank.from_gameweek);
  });

  it("is a file of more than a thousand squads, under 600 kB", () => {
    expect(statSync(FILE).size).toBeLessThan(600 * 1024);
    expect(bank.squads.length).toBeGreaterThanOrEqual(1000);
    expect(bank.squads.length).toBeLessThanOrEqual(1400);
  });

  it("stores nothing of a player but his name, club, position and points, and the fixtures once", () => {
    const document = JSON.parse(readFileSync(FILE, "utf-8")) as {
      squads: Record<string, unknown>[];
    };
    expect(Object.keys(document)).toEqual([
      "season",
      "from_gameweek",
      "through_gameweek",
      "fixtures",
      "squads",
    ]);
    const fields = new Set(document.squads.flatMap((squad) => Object.keys(squad)));
    expect([...fields].sort()).toEqual(["captain", "formation", "gw", "id", "players"]);
    const widths = new Set(
      document.squads.flatMap((squad) => (squad.players as unknown[][]).map((row) => row.length)),
    );
    expect([...widths]).toEqual([4]);
  });

  it("lists every gameweek's matches from both sides: each club once at home or away to another", () => {
    const document = JSON.parse(readFileSync(FILE, "utf-8")) as {
      fixtures: Record<string, Record<string, [string, "H" | "A"][]>>;
    };
    const weeks = Object.keys(document.fixtures).map(Number);
    expect(weeks).toEqual(
      Array.from(
        { length: bank.through_gameweek - bank.from_gameweek + 1 },
        (_, index) => bank.from_gameweek + index,
      ),
    );
    const faults: string[] = [];
    for (const [week, clubs] of Object.entries(document.fixtures)) {
      const matches = Object.values(clubs).flat();
      const home = matches.filter(([, venue]) => venue === "H").length;
      if (home * 2 !== matches.length) faults.push(`${week}: home and away do not pair`);
      for (const [club, rows] of Object.entries(clubs)) {
        if (KITS[club] === undefined) faults.push(`${week}: no shirt for ${club}`);
        for (const [other, venue] of rows) {
          const back = clubs[other]?.some(
            ([met, where]) => met === club && where === (venue === "H" ? "A" : "H"),
          );
          if (back !== true) faults.push(`${week}: ${club} ${venue} ${other}`);
        }
      }
    }
    expect(faults).toEqual([]);
  });

  it("names for every player the match his club played that gameweek", () => {
    const without = bank.squads.flatMap((squad) =>
      squad.players.filter((player) => player.opponents.length === 0).map(() => squad.id),
    );
    expect(without).toEqual([]);
  });

  it("uses every id once, and shows no eleven of a gameweek twice", () => {
    expect(twice(bank.squads.map((squad) => squad.id))).toEqual([]);
    const shown = bank.squads.map(
      (squad) =>
        `${squad.gw}: ${squad.players
          .map((player) => `${player.name} ${player.club}`)
          .sort()
          .join(", ")}`,
    );
    expect(twice(shown)).toEqual([]);
  });

  it("spreads over enough gameweeks for a round to take one squad from each", () => {
    const weeks = new Set(bank.squads.map((squad) => squad.gw));
    expect(weeks.size).toBeGreaterThanOrEqual(ROUND_SIZE);
    for (const week of weeks) {
      expect(week).toBeGreaterThanOrEqual(bank.from_gameweek);
      expect(week).toBeLessThanOrEqual(bank.through_gameweek);
    }
  });

  it("stands every squad as eleven players in a formation the game knows, one in goal", () => {
    const faults: string[] = [];
    for (const squad of bank.squads) {
      const count = (pos: string) => squad.players.filter((player) => player.pos === pos).length;
      if (squad.players.length !== SQUAD_SIZE) faults.push(`${squad.id}: players`);
      if (count("GK") !== 1) faults.push(`${squad.id}: goalkeepers`);
      if (!FORMATIONS.includes(squad.formation)) faults.push(`${squad.id}: formation`);
      if (`${count("DEF")}-${count("MID")}-${count("FWD")}` !== squad.formation) {
        faults.push(`${squad.id}: not in its formation`);
      }
      const places = squad.players.map((player) => POSITIONS.indexOf(player.pos));
      if (places.some((place, at) => at > 0 && place < places[at - 1]!)) {
        faults.push(`${squad.id}: order`);
      }
    }
    expect(faults).toEqual([]);
  });

  it("takes at most three players of a club, each player once, each club with a shirt", () => {
    const faults: string[] = [];
    for (const squad of bank.squads) {
      const clubs = squad.players.map((player) => player.club);
      for (const club of new Set(clubs)) {
        if (clubs.filter((other) => other === club).length > MAX_PER_CLUB) {
          faults.push(`${squad.id}: ${club}`);
        }
        if (KITS[club] === undefined) faults.push(`${squad.id}: no shirt for ${club}`);
      }
      const names = squad.players.map((player) => `${player.name} ${player.club}`);
      if (new Set(names).size !== names.length) faults.push(`${squad.id}: a player twice`);
      if (squad.players.some((player) => player.name.trim() === "")) {
        faults.push(`${squad.id}: a name`);
      }
    }
    expect(faults).toEqual([]);
  });

  it("gives every squad one captain, a midfielder or a forward", () => {
    const faults = bank.squads.filter(
      (squad) =>
        !Number.isInteger(squad.captain) ||
        squad.players[squad.captain] === undefined ||
        !["MID", "FWD"].includes(squad.players[squad.captain]!.pos),
    );
    expect(faults.map((squad) => squad.id)).toEqual([]);
  });

  it("keeps every total inside what a guess can be", () => {
    expect(Math.min(...totals)).toBeGreaterThanOrEqual(GUESS_MIN);
    expect(Math.max(...totals)).toBeLessThanOrEqual(GUESS_MAX);
  });

  it("is worth guessing: the totals read across a wide range and none comes up too often", () => {
    const sorted = [...totals].sort((a, b) => a - b);
    expect(sorted[0]).toBeLessThanOrEqual(35);
    expect(sorted[sorted.length - 1]).toBeGreaterThanOrEqual(90);
    const counts = new Map<number, number>();
    for (const total of totals) counts.set(total, (counts.get(total) ?? 0) + 1);
    expect(Math.max(...counts.values())).toBeLessThanOrEqual(totals.length * 0.04);
    // The middle half of the bank is itself more than ten points wide.
    const quarter = Math.floor(sorted.length / 4);
    expect(sorted[sorted.length - quarter]! - sorted[quarter]!).toBeGreaterThan(10);
  });
});
