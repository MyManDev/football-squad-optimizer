import type { Language } from "../../../i18n/messages";
import type { OpponentTier, Position } from "./captainRules";
import type { Verdict } from "./scoring";

/**
 * Kör Kaptan's own words, in both languages. The game's name, the way back and the result's
 * buttons are the games page's (`gamesCopy.ts`).
 *
 * It lives beside the page that reads it, so it loads with the game's chunk and not with
 * every first visit. The honesty sweep (`i18n/messagesNoProbability.test.ts`) walks it entry
 * by entry, functions called. A share of minutes reaches `minutes` already formatted the
 * reader's way, so no entry here carries a sign of its own.
 */
export interface BlindCaptainCopy {
  /** The captain's points so far, at the top right. */
  pointsSoFar: (points: number) => string;
  /** "Card 3 of 5", said where the page draws its segments. */
  cardOf: (number: number, total: number) => string;
  ask: string;
  candidatesLabel: string;
  /** A candidate's letter as assistive technology hears it. */
  candidate: (letter: string) => string;
  positions: Record<Position, string>;
  home: string;
  away: string;
  opponents: Record<OpponentTier, string>;
  lastFour: string;
  minutes: (share: string) => string;
  goalsAssists: (goals: number, assists: number) => string;
  /** Under the candidates until one is picked. */
  foot: string;
  /** The gameweek a card was from, shown with its names. */
  gameweek: (gameweek: number) => string;
  /** A candidate's points that gameweek with the armband on. */
  captainPoints: (points: number) => string;
  bestPick: string;
  yourPick: string;
  next: string;
  seeResult: string;
  /** What is announced once the armband is given. */
  saidBest: (name: string, points: number) => string;
  saidOther: (name: string, points: number, best: string, bestPoints: number) => string;
  /** The round's five segments, each named for assistive technology. */
  steps: Record<Verdict, string>;
  yourPicks: string;
  alwaysBest: string;
  alwaysForm: string;
  loadFailed: string;
}

const en: BlindCaptainCopy = {
  pointsSoFar: (points) => `${points} pts`,
  cardOf: (number, total) => `Card ${number} of ${total}`,
  ask: "No names, only the numbers. Who gets the armband?",
  candidatesLabel: "Candidates",
  candidate: (letter) => `Candidate ${letter}`,
  positions: { DEF: "Defender", MID: "Midfielder", FWD: "Forward" },
  home: "At home",
  away: "Away",
  opponents: {
    top: "Top-third opponent",
    middle: "Mid-table opponent",
    bottom: "Bottom-third opponent",
  },
  lastFour: "Last 4 weeks",
  minutes: (share) => `Minutes ${share}`,
  goalsAssists: (goals, assists) =>
    `${goals} ${goals === 1 ? "goal" : "goals"} · ${assists} ${assists === 1 ? "assist" : "assists"}`,
  foot: "Pick one and the names open: you will see who the best pick was.",
  gameweek: (gameweek) => `Gameweek ${gameweek}`,
  captainPoints: (points) => `${points} pts`,
  bestPick: "Best pick",
  yourPick: "Your captain",
  next: "Next card",
  seeResult: "See result",
  saidBest: (name, points) => `The best pick: ${name}, ${points} points.`,
  saidOther: (name, points, best, bestPoints) =>
    `Your captain ${name}: ${points} points. The best pick was ${best}: ${bestPoints} points.`,
  steps: { best: "the best pick", near: "close", miss: "a miss" },
  yourPicks: "Your picks",
  alwaysBest: "The best pick every time",
  alwaysForm: "The form pick every time",
  loadFailed: "The cards could not be loaded.",
};

const tr: BlindCaptainCopy = {
  pointsSoFar: (points) => `${points} puan`,
  cardOf: (number, total) => `Kart ${number} / ${total}`,
  ask: "İsim yok, sadece veriler. Kaptanlığı kime verirsin?",
  candidatesLabel: "Adaylar",
  candidate: (letter) => `Aday ${letter}`,
  positions: { DEF: "Defans", MID: "Orta saha", FWD: "Forvet" },
  home: "Evinde",
  away: "Deplasmanda",
  opponents: {
    top: "Üst sıra rakip",
    middle: "Orta sıra rakip",
    bottom: "Alt sıra rakip",
  },
  lastFour: "Son 4 hafta",
  minutes: (share) => `Süre ${share}`,
  goalsAssists: (goals, assists) => `${goals} gol · ${assists} asist`,
  foot: "Seçince isimler açılır: en iyi tercih kimdi, görürsün.",
  gameweek: (gameweek) => `${gameweek}. hafta`,
  captainPoints: (points) => `${points} puan`,
  bestPick: "En iyi tercih",
  yourPick: "Senin kaptanın",
  next: "Sonraki kart",
  seeResult: "Sonucu gör",
  saidBest: (name, points) => `En iyi tercih: ${name}, ${points} puan.`,
  saidOther: (name, points, best, bestPoints) =>
    `Senin kaptanın ${name}: ${points} puan. En iyi tercih ${best}: ${bestPoints} puan.`,
  steps: { best: "en iyi tercih", near: "yakın", miss: "ıska" },
  yourPicks: "Senin seçimlerin",
  alwaysBest: "Hep en iyiyi seçseydin",
  alwaysForm: "Hep formda olanı seçseydin",
  loadFailed: "Kartlar yüklenemedi.",
};

export const BLIND_CAPTAIN_COPY: Record<Language, BlindCaptainCopy> = { en, tr };
