/**
 * A small card bank for Kör Kaptan's tests: seven cards over six gameweeks, so a round drawn
 * from it can take one card a gameweek and still has one to leave out. The players and
 * clubs are made up and the figures are hand-picked to meet each rule once (a tie for the
 * best pick, a near miss, a score below nothing, level form); the shipped bank is
 * `cards.json`.
 */
import type { Candidate, Card, CardBank } from "../features/games/blindCaptain/cardBank";

type Sketch = [
  pos: Candidate["pos"],
  home: boolean,
  opp: Candidate["opp"],
  form: [number, number, number, number],
  minutes: number,
  goals: number,
  assists: number,
  name: string,
  club: string,
  points: number,
];

const candidate = ([
  pos,
  home,
  opp,
  form,
  minutes,
  goals,
  assists,
  name,
  club,
  points,
]: Sketch) => ({
  pos,
  home,
  opp,
  form,
  minutes,
  goals,
  assists,
  name,
  club,
  points,
});

const card = (id: string, gw: number, ...three: [Sketch, Sketch, Sketch]) => ({
  id,
  gw,
  candidates: three.map(candidate),
});

const CARDS = [
  // The best pick is A (26); B is a near miss (24); form alone picks B.
  card(
    "t1",
    5,
    ["FWD", true, "bottom", [2, 13, 6, 2], 96, 9, 2, "Aslan", "AAA", 13],
    ["MID", false, "middle", [10, 3, 12, 8], 88, 5, 6, "Kaya", "BBB", 12],
    ["MID", true, "top", [15, 2, 2, 9], 91, 6, 3, "Demir", "CCC", 2],
  ),
  // A and B are level at the top (12 each); form alone picks C, who scored 2.
  card(
    "t2",
    6,
    ["MID", true, "middle", [5, 5, 5, 5], 100, 1, 1, "Yıldız", "DDD", 6],
    ["FWD", false, "top", [2, 8, 2, 8], 75, 4, 0, "Polat", "EEE", 6],
    ["DEF", true, "bottom", [6, 9, 6, 9], 100, 0, 3, "Çelik", "FFF", 1],
  ),
  // The best pick is B (18); A and C are level on form, so form alone picks A.
  card(
    "t3",
    7,
    ["FWD", false, "bottom", [7, 7, 7, 7], 82, 6, 1, "Aslan", "AAA", 2],
    ["MID", true, "top", [1, 2, 1, 2], 64, 0, 1, "Şahin", "GGG", 9],
    ["MID", false, "middle", [10, 4, 10, 4], 93, 3, 4, "Kaya", "BBB", 5],
  ),
  // A score below nothing: A lost a point (-2 with the armband); the best pick is B (6).
  card(
    "t4",
    8,
    ["DEF", true, "top", [6, 1, 8, 2], 100, 1, 0, "Çelik", "FFF", -1],
    ["FWD", true, "middle", [2, 2, 5, 9], 71, 3, 1, "Polat", "EEE", 3],
    ["MID", false, "bottom", [3, 3, 3, 2], 90, 1, 2, "Yıldız", "DDD", 2],
  ),
  // The best pick is A (16); B is a near miss (14); C did nothing.
  card(
    "t5",
    9,
    ["MID", false, "bottom", [9, 2, 6, 3], 89, 4, 5, "Şahin", "GGG", 8],
    ["FWD", true, "top", [13, 2, 2, 6], 97, 11, 2, "Aslan", "AAA", 7],
    ["MID", true, "middle", [2, 2, 2, 2], 60, 0, 0, "Demir", "CCC", 0],
  ),
  card(
    "t6",
    10,
    ["FWD", false, "middle", [5, 9, 2, 12], 70, 5, 1, "Polat", "EEE", 5],
    ["MID", true, "bottom", [8, 3, 11, 5], 90, 4, 6, "Kaya", "BBB", 10],
    ["DEF", false, "top", [2, 6, 1, 6], 100, 1, 0, "Çelik", "FFF", 6],
  ),
  // A second card of gameweek 5.
  card(
    "t7",
    5,
    ["MID", true, "bottom", [3, 2, 9, 2], 80, 2, 1, "Şahin", "GGG", 3],
    ["MID", false, "top", [5, 5, 2, 7], 100, 1, 1, "Yıldız", "DDD", 2],
    ["FWD", false, "middle", [2, 2, 8, 13], 66, 3, 0, "Polat", "EEE", 15],
  ),
];

/** A fresh copy of the test bank, each candidate with his share of minutes. */
export function sampleCardBank(): CardBank {
  return structuredClone({
    season: "2026-27",
    from_gameweek: 5,
    through_gameweek: 10,
    cards: CARDS,
  });
}

/** The same bank as a capture without minutes writes it: no candidate states them. */
export function sampleCardBankWithoutMinutes(): CardBank {
  const bank = sampleCardBank();
  return {
    ...bank,
    cards: bank.cards.map((entry) => ({
      ...entry,
      candidates: entry.candidates.map(({ minutes: _minutes, ...rest }) => rest),
    })),
  };
}

/** The bank as the file writes it: a plain document a test may break. */
export function sampleCardDocument(): Record<string, unknown> & {
  cards: (Record<string, unknown> & { candidates: Record<string, unknown>[] })[];
} {
  return structuredClone({
    season: "2026-27",
    from_gameweek: 5,
    through_gameweek: 10,
    cards: CARDS,
  });
}

/** One card of the test bank by its id. */
export function sampleCard(id: string): Card {
  return sampleCardBank().cards.find((entry) => entry.id === id)!;
}
