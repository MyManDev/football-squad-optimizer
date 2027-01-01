import type { Language } from "../../i18n/messages";

/**
 * The front door's copy, in both languages. The words on the doors themselves (Fantasy
 * Premier League, Optimizer, Games) are names and read the same in both, so the page holds
 * them; the games' names are the games page's own (`games/gamesCopy.ts`).
 */
/** Each door's full name, as it is read out: a name, the same in both languages. */
export const OPTIMIZER_NAME = "Fantasy Premier League Optimizer";
export const GAMES_NAME = "Fantasy Premier League Games";

export interface FrontDoorCopy {
  /** The page's heading, read out where the page draws only its two doors. */
  title: string;
  optimizerLine: string;
  /** The word on the optimizer door's button. */
  optimizerGo: string;
  gamesLine: string;
  /** The word on the games door's button. */
  gamesGo: string;
  /** The one word on the badge where the two doors meet. */
  pick: string;
}

const en: FrontDoorCopy = {
  title: "Where do you want to start?",
  optimizerLine: "Enter your league, see this week's squad.",
  optimizerGo: "Start",
  gamesLine: "No league number needed. Play right away.",
  gamesGo: "Play",
  pick: "Pick",
};

const tr: FrontDoorCopy = {
  title: "Nereden başlamak istersin?",
  optimizerLine: "Ligini yaz, bu haftanın kadrosunu gör.",
  optimizerGo: "Başla",
  gamesLine: "Lig numarası gerekmez. Hemen oyna.",
  gamesGo: "Oyna",
  pick: "Seç",
};

export const FRONT_DOOR_COPY: Record<Language, FrontDoorCopy> = { en, tr };
