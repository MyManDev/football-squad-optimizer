/**
 * The shipped bank, `cards.json`, held to what the game needs of it: every card passes the
 * reader, no id and no card is there twice, a round can spread over five gameweeks, and the
 * games page's two facts about it are true. A new bank is checked by running this file.
 */
/// <reference types="node" />
import { statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import { describe, expect, it } from "vitest";

import { CARD_COUNT, CARD_SEASON } from "./bankInfo";
import { CANDIDATE_COUNT, FORM_WEEKS, OPPONENT_TIERS, POSITIONS, ROUND_SIZE } from "./captainRules";
import { loadCardBank } from "./loadCardBank";
import { formPick, isBest } from "./scoring";

const bank = await loadCardBank();
const candidates = bank.cards.flatMap((card) => card.candidates);

const twice = (values: readonly string[]) => [
  ...new Set(values.filter((value, index) => values.indexOf(value) !== index)),
];

describe("the shipped card bank", () => {
  it("passes the reader and holds more than one round", () => {
    expect(bank.cards.length).toBeGreaterThanOrEqual(ROUND_SIZE * 2);
    expect(bank.from_gameweek).toBeGreaterThan(FORM_WEEKS);
    expect(bank.through_gameweek).toBeGreaterThanOrEqual(bank.from_gameweek);
  });

  it("is what the games page says it is: bankInfo.ts names its season and its size", () => {
    expect({ season: CARD_SEASON, cards: CARD_COUNT }).toEqual({
      season: bank.season,
      cards: bank.cards.length,
    });
  });

  it("is a file of a few hundred cards, well under 200 kB", () => {
    const { size } = statSync(join(dirname(fileURLToPath(import.meta.url)), "cards.json"));
    expect(size).toBeLessThan(200 * 1024);
    expect(bank.cards.length).toBeLessThanOrEqual(400);
  });

  it("uses every id once, and shows no three candidates of a gameweek twice", () => {
    expect(twice(bank.cards.map((card) => card.id))).toEqual([]);
    const shown = bank.cards.map(
      (card) => `${card.gw}: ${[...card.candidates.map((one) => one.name)].sort().join(", ")}`,
    );
    expect(twice(shown)).toEqual([]);
  });

  it("spreads over enough gameweeks for a round to take one card from each", () => {
    const weeks = new Set(bank.cards.map((card) => card.gw));
    expect(weeks.size).toBeGreaterThanOrEqual(ROUND_SIZE);
    for (const week of weeks) {
      expect(week).toBeGreaterThanOrEqual(bank.from_gameweek);
      expect(week).toBeLessThanOrEqual(bank.through_gameweek);
    }
  });

  it("gives every card three candidates of three clubs whose scores are not all level", () => {
    const faults: string[] = [];
    for (const card of bank.cards) {
      const { candidates: three } = card;
      if (three.length !== CANDIDATE_COUNT) faults.push(`${card.id}: ${three.length} candidates`);
      if (new Set(three.map((one) => one.club)).size !== three.length) {
        faults.push(`${card.id}: a club twice`);
      }
      if (new Set(three.map((one) => one.name)).size !== three.length) {
        faults.push(`${card.id}: a name twice`);
      }
      if (new Set(three.map((one) => one.points)).size === 1) faults.push(`${card.id}: level`);
      if (!three.some((_, place) => isBest(card, place))) faults.push(`${card.id}: no best pick`);
    }
    expect(faults).toEqual([]);
  });

  it("writes every candidate in the game's own words, with four gameweeks of form", () => {
    const faults: string[] = [];
    for (const [index, one] of candidates.entries()) {
      const at = `candidate ${index} (${one.name})`;
      if (!POSITIONS.includes(one.pos)) faults.push(`${at}: position`);
      if (!OPPONENT_TIERS.includes(one.opp)) faults.push(`${at}: opponent`);
      if (one.form.length !== FORM_WEEKS) faults.push(`${at}: form`);
      if (one.name.trim() === "" || !/^[A-Z]{3}$/.test(one.club)) faults.push(`${at}: who`);
      if (one.goals < 0 || one.assists < 0) faults.push(`${at}: record`);
    }
    expect(faults).toEqual([]);
  });

  it("states minutes for every candidate or for none", () => {
    const stated = candidates.filter((one) => one.minutes !== undefined).length;
    expect([0, candidates.length]).toContain(stated);
  });

  it("is no giveaway: recent form alone is not the best pick on every card", () => {
    const formWins = bank.cards.filter((card) => isBest(card, formPick(card))).length;
    expect(formWins).toBeGreaterThan(bank.cards.length * 0.2);
    expect(formWins).toBeLessThan(bank.cards.length * 0.8);
  });
});
