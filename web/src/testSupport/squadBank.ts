/**
 * A small squad bank for the tests of KAÇ PUAN?: seven squads over six gameweeks, so a round
 * drawn from it can take one squad a gameweek and still has one to leave out. The players
 * and clubs are made up and the figures are hand-picked to meet each rule once (a total at
 * the slider's start, one near its low end, one near its high end, a player below nothing,
 * two level at the top, a name too long for its place); the shipped bank is `squads.json`.
 * Its eight clubs play each other in four matches a gameweek, a different pairing each
 * week, the first club of a pair at home.
 */
import { readSquadBank, type Squad, type SquadBank } from "../features/games/squadPoints/squadBank";

type Row = [name: string, club: string, points: number];

const squad = (
  id: string,
  gw: number,
  captain: number,
  forwards: Row[],
  midfielders: Row[],
  defenders: Row[],
  keeper: Row,
) => ({
  id,
  gw,
  formation: `${defenders.length}-${midfielders.length}-${forwards.length}`,
  captain,
  players: [
    ...forwards.map(([name, club, points]) => [name, club, "FWD", points]),
    ...midfielders.map(([name, club, points]) => [name, club, "MID", points]),
    ...defenders.map(([name, club, points]) => [name, club, "DEF", points]),
    [keeper[0], keeper[1], "GK", keeper[2]],
  ],
});

const SQUADS = [
  // 44 points: 39 on the pitch and the captain's 5 again. The captain's 10 is the squad's most.
  squad(
    "t1",
    2,
    2,
    [
      ["Aslan", "AAA", 2],
      ["Polat", "EEE", 6],
    ],
    [
      ["Kaya", "BBB", 5],
      ["Demir", "CCC", 2],
      ["Yıldız", "DDD", 7],
      ["Şahin", "GGG", 3],
      ["Öztürkoğlu-Karadeniz", "HHH", 2],
    ],
    [
      ["Çelik", "FFF", 6],
      ["Aydın", "AAA", 1],
      ["Koç", "BBB", 2],
    ],
    ["Güneş", "CCC", 3],
  ),
  // 64 points: a forward with the armband, 13 doubled.
  squad(
    "t2",
    3,
    0,
    [
      ["Aslan", "AAA", 13],
      ["Polat", "EEE", 2],
    ],
    [
      ["Kaya", "BBB", 3],
      ["Demir", "CCC", 2],
      ["Şahin", "GGG", 8],
      ["Yıldız", "DDD", 2],
    ],
    [
      ["Çelik", "FFF", 6],
      ["Aydın", "AAA", 6],
      ["Koç", "BBB", 1],
      ["Arslan", "HHH", 2],
    ],
    ["Güneş", "CCC", 6],
  ),
  // 21 points, one above the slider's low end: a defender below nothing, another on none.
  squad(
    "t3",
    4,
    3,
    [
      ["Aslan", "AAA", 2],
      ["Polat", "EEE", 2],
      ["Kurt", "DDD", 5],
    ],
    [
      ["Kaya", "BBB", 2],
      ["Şahin", "GGG", 1],
      ["Demir", "CCC", 3],
    ],
    [
      ["Çelik", "FFF", -1],
      ["Aydın", "AAA", 1],
      ["Koç", "BBB", 2],
      ["Arslan", "HHH", 0],
    ],
    ["Güneş", "CCC", 2],
  ),
  // 107 points, near the slider's high end.
  squad(
    "t4",
    5,
    1,
    [["Kurt", "DDD", 9]],
    [
      ["Kaya", "BBB", 12],
      ["Şahin", "GGG", 10],
      ["Yıldız", "DDD", 6],
      ["Demir", "CCC", 8],
    ],
    [
      ["Çelik", "FFF", 12],
      ["Aydın", "AAA", 8],
      ["Koç", "BBB", 6],
      ["Arslan", "HHH", 9],
      ["Doğan", "EEE", 6],
    ],
    ["Güneş", "CCC", 9],
  ),
  // 53 points: the captain's doubled 6 and a midfielder's 12 are level at the top.
  squad(
    "t5",
    6,
    1,
    [
      ["Aslan", "AAA", 6],
      ["Polat", "EEE", 6],
      ["Kurt", "DDD", 2],
    ],
    [
      ["Kaya", "BBB", 12],
      ["Şahin", "GGG", 3],
      ["Yıldız", "DDD", 2],
      ["Demir", "CCC", 5],
    ],
    [
      ["Çelik", "FFF", 2],
      ["Aydın", "AAA", 6],
      ["Koç", "BBB", 1],
    ],
    ["Güneş", "CCC", 2],
  ),
  // 60 points: where the slider stands on a new squad.
  squad(
    "t6",
    7,
    0,
    [["Aslan", "AAA", 5]],
    [
      ["Kaya", "BBB", 3],
      ["Şahin", "GGG", 7],
      ["Yıldız", "DDD", 2],
      ["Demir", "CCC", 2],
      ["Özkan", "HHH", 11],
    ],
    [
      ["Çelik", "FFF", 6],
      ["Aydın", "AAA", 2],
      ["Koç", "BBB", 13],
      ["Arslan", "HHH", 1],
    ],
    ["Güneş", "CCC", 3],
  ),
  // A second squad of gameweek 2: 63 points.
  squad(
    "t7",
    2,
    2,
    [
      ["Kurt", "DDD", 8],
      ["Polat", "EEE", 2],
    ],
    [
      ["Şahin", "GGG", 9],
      ["Yıldız", "DDD", 3],
      ["Özkan", "HHH", 2],
    ],
    [
      ["Çelik", "FFF", 6],
      ["Aydın", "AAA", 6],
      ["Koç", "BBB", 2],
      ["Arslan", "HHH", 1],
      ["Doğan", "EEE", 5],
    ],
    ["Güneş", "CCC", 10],
  ),
];

const CLUBS = ["AAA", "BBB", "CCC", "DDD", "EEE", "FFF", "GGG", "HHH"] as const;

/** Gameweek `gw`'s four matches: each club at home to the one `gw` places on, in turn. */
function week(gw: number): Record<string, [string, "H" | "A"][]> {
  const rows: Record<string, [string, "H" | "A"][]> = {};
  const shift = (gw % 3) + 1;
  const free = new Set<string>(CLUBS);
  for (const home of CLUBS) {
    if (!free.has(home)) continue;
    free.delete(home);
    const start = CLUBS.indexOf(home);
    const away = CLUBS.map((_, step) => CLUBS[(start + shift + step) % CLUBS.length]!).find(
      (club) => free.has(club),
    )!;
    free.delete(away);
    rows[home] = [[away, "H"]];
    rows[away] = [[home, "A"]];
  }
  return rows;
}

/** The bank as the file writes it: a plain document a test may break. */
export function sampleSquadDocument(): Record<string, unknown> & {
  fixtures: Record<string, Record<string, [string, "H" | "A"][]>>;
  squads: (Record<string, unknown> & { players: unknown[][] })[];
} {
  return structuredClone({
    season: "2026-27",
    from_gameweek: 2,
    through_gameweek: 7,
    fixtures: Object.fromEntries([2, 3, 4, 5, 6, 7].map((gw) => [String(gw), week(gw)])),
    squads: SQUADS,
  });
}

/** A fresh copy of the test bank, read the way the game reads the shipped one. */
export function sampleSquadBank(): SquadBank {
  return readSquadBank(sampleSquadDocument());
}

/** One squad of the test bank by its id. */
export function sampleSquad(id: string): Squad {
  return sampleSquadBank().squads.find((entry) => entry.id === id)!;
}

/** What each squad of the test bank scored, the captain's points doubled. */
export const SAMPLE_TOTALS: Readonly<Record<string, number>> = {
  t1: 44,
  t2: 64,
  t3: 21,
  t4: 107,
  t5: 53,
  t6: 60,
  t7: 63,
};
