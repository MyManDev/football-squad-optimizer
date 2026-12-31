import type { Language } from "../../../i18n/messages";
import type { HistoryCategory } from "./historyRules";

/**
 * PL TARİHİ's own words, in both languages. The game's name, the way back, a question's
 * words on the page and the result's buttons are the games page's (`gamesCopy.ts`).
 *
 * It lives beside the page that reads it, so it loads with the game's chunk and not with
 * every first visit. The honesty sweep (`i18n/messagesNoProbability.test.ts`) walks it entry
 * by entry, functions called. The questions themselves are not here: they are the bank's
 * (`questions.json`), each written in both languages.
 */
export interface PlHistoryCopy {
  /** The tag on the opening board: the years the questions cover. */
  since: string;
  /** Under the opening board's figure, the bank's size. */
  questionsWord: string;
  lede: string;
  pickCategory: string;
  /** Each category's name, and one line on what it asks about. */
  categories: Record<HistoryCategory, { name: string; line: string }>;
  questionCount: (count: number) => string;
  mixed: string;
  mixedLine: (questions: number) => string;
  /** The result's way back to the categories. */
  changeCategory: string;
  shareText: (category: string, score: number, total: number, rank: string) => string;
}

/** The game's address as it is written in a shared result. */
const SHARED_ADDRESS = "squadopt.mymandev.com/games/pl-history";

const en: PlHistoryCopy = {
  since: "Since 1992",
  questionsWord: "questions",
  lede: "How well do you know Premier League history?",
  pickCategory: "Pick a category",
  categories: {
    players: { name: "Players", line: "Top scorers, records, legends" },
    matches: { name: "Matches", line: "Unforgettable scores, comebacks" },
    champions: { name: "Champions", line: "Title winners, points, relegations" },
    managers: { name: "Managers", line: "Managers and their eras" },
    transfers: { name: "Transfers", line: "Record fees, big signings" },
    clubs: { name: "Clubs", line: "Grounds, nicknames, foundations" },
  },
  questionCount: (count) => `${count} questions`,
  mixed: "Mixed",
  mixedLine: (questions) => `From every category, ${questions} questions`,
  changeCategory: "Change category",
  shareText: (category, score, total, rank) =>
    `PL HISTORY, ${category}: ${score}/${total}, ${rank}. ${SHARED_ADDRESS}`,
};

const tr: PlHistoryCopy = {
  since: "1992'den bugüne",
  questionsWord: "soru",
  lede: "Premier Lig tarihini ne kadar biliyorsun?",
  pickCategory: "Bir kategori seç",
  categories: {
    players: { name: "Eski oyuncular", line: "Gol kralları, rekorlar, efsaneler" },
    matches: { name: "Eski maçlar", line: "Unutulmaz skorlar, geri dönüşler" },
    champions: { name: "Şampiyonlar", line: "Şampiyonlar, puanlar, küme düşenler" },
    managers: { name: "Menajerler", line: "Teknik direktörler ve dönemleri" },
    transfers: { name: "Transferler", line: "Rekor bonservisler, büyük imzalar" },
    clubs: { name: "Kulüpler", line: "Statlar, lakaplar, kuruluşlar" },
  },
  questionCount: (count) => `${count} soru`,
  mixed: "Karışık",
  mixedLine: (questions) => `Her kategoriden, ${questions} soru`,
  changeCategory: "Kategori değiştir",
  shareText: (category, score, total, rank) =>
    `PL TARİHİ, ${category}: ${score}/${total}, ${rank}. ${SHARED_ADDRESS}`,
};

export const PL_HISTORY_COPY: Record<Language, PlHistoryCopy> = { en, tr };
