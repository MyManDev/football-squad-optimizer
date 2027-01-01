import type { Language } from "../../../i18n/messages";
import type { Verdict } from "./scoring";
import type { Position } from "./squadRules";

/**
 * KAÇ PUAN?'s own words, in both languages. The way back and the result's buttons are the
 * games page's (`gamesCopy.ts`), and so is the game's name as its card prints it.
 *
 * It lives beside the page that reads it, so it loads with the game's chunk and not with
 * every first visit. The honesty sweep (`i18n/messagesNoProbability.test.ts`) walks it entry
 * by entry, functions called. The average miss reaches `averageMiss` already formatted the
 * reader's way.
 */
export interface SquadPointsCopy {
  /** The game's name as a shared result writes it. */
  shareName: string;
  /** The points earned so far, at the top right. */
  pointsSoFar: (points: number) => string;
  /** "Squad 3 of 5", said where the page draws its segments. */
  squadOf: (number: number, total: number) => string;
  /** The gameweek's tag on the pitch, and the same as a plain line. */
  gameweek: (gameweek: number) => string;
  /** The formation as assistive technology hears it, where the pitch prints its digits. */
  formation: (formation: string) => string;
  /** The pitch's name: the eleven players on it. */
  squadLabel: string;
  /** Each row of the pitch, named where the page shows its place. */
  rows: Record<Position, string>;
  /** The captain's letter on his shirt, and the word it stands for. */
  captainLetter: string;
  captain: string;
  /** The club a player's club met, as the pitch prints it under his name: "LIV (A)". */
  versus: (club: string, home: boolean) => string;
  /** The same as assistive technology hears it. */
  versusSaid: (club: string, home: boolean) => string;
  /** A player's points once they are opened, as assistive technology hears them. */
  playerPoints: (points: number) => string;
  ask: (gameweek: number) => string;
  /** Under the guess's digits. */
  unit: string;
  /** The guess as the slider says it. */
  guessValue: (points: number) => string;
  fewer: string;
  more: string;
  lock: string;
  actual: string;
  yours: string;
  missed: (points: number) => string;
  exact: string;
  /** One word for each rung of the score below an exact guess, and for a guess beyond them. */
  rungs: readonly [string, string, string];
  beyond: string;
  /** The points a guess earned, on its pill and as it is said. */
  earnedPill: (points: number) => string;
  /** What is announced once a guess is locked. */
  saidExact: (actual: number, earned: number) => string;
  saidMiss: (actual: number, guess: number, miss: number, earned: number) => string;
  next: string;
  seeResult: string;
  /** The round's five segments, each named for assistive technology. */
  steps: Record<Verdict, string>;
  averageMiss: (points: string) => string;
  /** The result's list of the round's squads. */
  recapLabel: string;
  loadFailed: string;
}

const en: SquadPointsCopy = {
  shareName: "How Many Points?",
  pointsSoFar: (points) => `${points} pts`,
  squadOf: (number, total) => `Squad ${number} of ${total}`,
  gameweek: (gameweek) => `Gameweek ${gameweek}`,
  formation: (formation) => `Formation ${formation}`,
  squadLabel: "Squad",
  rows: { FWD: "Forwards", MID: "Midfielders", DEF: "Defenders", GK: "Goalkeeper" },
  captainLetter: "C",
  captain: "captain",
  versus: (club, home) => `${club} (${home ? "H" : "A"})`,
  versusSaid: (club, home) => `${home ? "at home to" : "away to"} ${club}`,
  playerPoints: (points) => `${points} ${points === 1 ? "point" : "points"}`,
  ask: (gameweek) => `How many points did this squad score in Gameweek ${gameweek}?`,
  unit: "pts",
  guessValue: (points) => `${points} points`,
  fewer: "One point fewer",
  more: "One point more",
  lock: "Guess",
  actual: "Actual",
  yours: "Your guess",
  missed: (points) => `${points} ${points === 1 ? "point" : "points"} off`,
  exact: "Spot on!",
  rungs: ["So close!", "Good guess!", "Close!"],
  beyond: "Way off",
  earnedPill: (points) => `+${points}`,
  saidExact: (actual, earned) => `Spot on! The squad scored ${actual}: ${earned} points earned.`,
  saidMiss: (actual, guess, miss, earned) =>
    `The squad scored ${actual} and you guessed ${guess}: ${miss} off, ${earned} points earned.`,
  next: "Next squad",
  seeResult: "See result",
  steps: { close: "very close", near: "close", far: "far off" },
  averageMiss: (points) => `Off by ${points} points on average`,
  recapLabel: "The squads of this round",
  loadFailed: "The squads could not be loaded.",
};

const tr: SquadPointsCopy = {
  shareName: "Kaç Puan?",
  pointsSoFar: (points) => `${points} puan`,
  squadOf: (number, total) => `Kadro ${number} / ${total}`,
  gameweek: (gameweek) => `${gameweek}. hafta`,
  formation: (formation) => `Diziliş ${formation}`,
  squadLabel: "Kadro",
  rows: { FWD: "Forvetler", MID: "Orta sahalar", DEF: "Defans", GK: "Kaleci" },
  captainLetter: "K",
  captain: "kaptan",
  versus: (club, home) => `${club} (${home ? "E" : "D"})`,
  versusSaid: (club, home) => `rakip ${club}, ${home ? "evinde" : "deplasmanda"}`,
  playerPoints: (points) => `${points} puan`,
  ask: (gameweek) => `Bu kadro ${gameweek}. haftada kaç puan aldı?`,
  unit: "puan",
  guessValue: (points) => `${points} puan`,
  fewer: "Bir puan azalt",
  more: "Bir puan artır",
  lock: "Tahmin et",
  actual: "Gerçek",
  yours: "Tahminin",
  missed: (points) => `${points} puan saptın`,
  exact: "Tam isabet!",
  rungs: ["Çok yakın!", "İyi tahmin!", "Yakın!"],
  beyond: "Uzak kaldın",
  earnedPill: (points) => `+${points}`,
  saidExact: (actual, earned) => `Tam isabet! Kadro ${actual} puan aldı: ${earned} puan kazandın.`,
  saidMiss: (actual, guess, miss, earned) =>
    `Kadro ${actual} puan aldı, tahminin ${guess}: ${miss} puan saptın, ${earned} puan kazandın.`,
  next: "Sonraki kadro",
  seeResult: "Sonucu gör",
  steps: { close: "çok yakın", near: "yakın", far: "uzak" },
  averageMiss: (points) => `Ortalama ${points} puan saptın`,
  recapLabel: "Bu elin kadroları",
  loadFailed: "Kadrolar yüklenemedi.",
};

export const SQUAD_POINTS_COPY: Record<Language, SquadPointsCopy> = { en, tr };
