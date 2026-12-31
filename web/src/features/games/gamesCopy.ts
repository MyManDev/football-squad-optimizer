import type { Language } from "../../i18n/messages";
import type { RankKey } from "./plQuiz/rank";
import type { QuestionCategory } from "./plQuiz/quizRules";

/**
 * The games page's and PL QUIZ's copy, in both languages.
 *
 * It lives beside the pages that read it, so it loads with their chunks and not with every
 * first visit. The honesty sweep (`i18n/messagesNoProbability.test.ts`) walks it entry by
 * entry, functions called. The questions themselves are not here: they are the bank's
 * (`plQuiz/questions.json`), each written in both languages. Kör Kaptan's card on the games
 * page is worded here; the game's own words are `blindCaptain/blindCaptainCopy.ts`. So is
 * PL TARİHİ's card: a round of it is played in the quiz's words, and what is the game's own
 * is `plHistory/plHistoryCopy.ts`. KAÇ PUAN?'s card and name are here too; its own words are
 * `squadPoints/squadPointsCopy.ts`.
 */
export interface GamesCopy {
  title: string;
  lede: string;
  newTag: string;
  quizName: string;
  /** The one sentence on the quiz's card: the season and how many questions the bank holds. */
  quizLine: (season: string, questions: number) => string;
  statQuestions: string;
  statFormats: string;
  statSeconds: string;
  best: string;
  start: string;
  /** Kör Kaptan's name, and the one sentence on its card: the season and the bank's size. */
  captainName: string;
  captainLine: (season: string, cards: number) => string;
  statCards: string;
  statCandidates: string;
  /** Under the figure the armband multiplies a score by. */
  statCaptain: string;
  /** PL TARİHİ's name, and the one sentence on its card: the bank's size and its categories. */
  historyName: string;
  historyLine: (questions: number, categories: number) => string;
  statCategories: string;
  /** Under the figure of how many questions one round asks. */
  statRound: string;
  /** KAÇ PUAN?'s name, and the one sentence on its card: the season and the bank's size. */
  pointsName: string;
  pointsLine: (season: string, squads: number) => string;
  statSquads: string;
  statPlayers: string;
  /** Under the most points one round can bring. */
  statPoints: string;
  soon: string;
  /** What a locked card is, said once for assistive technology where the page draws a lock. */
  locked: string;
  newGame: string;
  comingLine: string;
  /** The link back to the games page, drawn after an arrow. */
  back: string;
  rightCount: (count: number) => string;
  questionWord: string;
  /** "Question 3 of 10", read where the board prints its digits. */
  questionOf: (number: number, total: number) => string;
  secondsLeft: (seconds: number) => string;
  categories: Record<QuestionCategory, string>;
  cluesLabel: string;
  optionsLabel: string;
  next: string;
  seeResult: string;
  /** What is announced once a question is locked. */
  right: string;
  wrong: (answer: string) => string;
  timeUp: (answer: string) => string;
  /** The round's ten segments, named for assistive technology. */
  progress: string;
  stepRight: string;
  stepWrong: string;
  fullTime: string;
  ranks: Record<RankKey, string>;
  playAgain: string;
  share: string;
  copied: string;
  shareText: (score: number, total: number, rank: string) => string;
  loadFailed: string;
  retry: string;
}

/** The quiz's address as it is written in a shared result. */
const SHARED_ADDRESS = "squadopt.mymandev.com/games/pl-quiz";

const en: GamesCopy = {
  title: "Games",
  lede: "A quick round between matches.",
  newTag: "New",
  quizName: "PL QUIZ",
  quizLine: (season, questions) =>
    `${questions} questions from the ${season} season. Each round brings 10.`,
  statQuestions: "questions",
  statFormats: "question types",
  statSeconds: "seconds",
  best: "Your best score",
  start: "Start",
  captainName: "Blind Captain",
  captainLine: (season, cards) =>
    `${cards} cards from real gameweeks of the ${season} season. Each round brings 5.`,
  statCards: "cards",
  statCandidates: "candidates",
  statCaptain: "times the points",
  historyName: "PL HISTORY",
  historyLine: (questions, categories) =>
    `${questions} questions since 1992, in ${categories} categories. Each round brings 10.`,
  statCategories: "categories",
  statRound: "questions a round",
  pointsName: "HOW MANY POINTS?",
  pointsLine: (season, squads) =>
    `${squads} real starting elevens from the ${season} season. Guess what each one scored.`,
  statSquads: "squads",
  statPlayers: "players",
  statPoints: "points",
  soon: "Coming soon",
  locked: "Locked",
  newGame: "New game",
  comingLine: "New games are on the way.",
  back: "Games",
  rightCount: (count) => `${count} correct`,
  questionWord: "Question",
  questionOf: (number, total) => `Question ${number} of ${total}`,
  secondsLeft: (seconds) => `${seconds} seconds left`,
  categories: {
    matches: "Matches",
    goals: "Goals",
    table: "Table",
    players: "Players",
    cards: "Cards",
    clubs: "Clubs",
    fpl: "FPL",
  },
  cluesLabel: "Clues",
  optionsLabel: "Options",
  next: "Next question",
  seeResult: "See result",
  right: "Correct.",
  wrong: (answer) => `Wrong. The answer: ${answer}.`,
  timeUp: (answer) => `Time is up. The answer: ${answer}.`,
  progress: "Progress",
  stepRight: "correct",
  stepWrong: "wrong",
  fullTime: "Full time",
  ranks: {
    triple: "Triple Captain",
    captain: "Captain",
    eleven: "Starting XI",
    bench: "Bench",
  },
  playAgain: "Play again",
  share: "Share",
  copied: "Copied",
  shareText: (score, total, rank) => `PL QUIZ: ${score}/${total}, ${rank}. ${SHARED_ADDRESS}`,
  loadFailed: "The questions could not be loaded.",
  retry: "Try again",
};

const tr: GamesCopy = {
  title: "Oyunlar",
  lede: "Maç arasında bir el at.",
  newTag: "Yeni",
  quizName: "PL QUIZ",
  quizLine: (season, questions) => `${season} sezonundan ${questions} soru. Her elde 10'u gelir.`,
  statQuestions: "soru",
  statFormats: "soru tipi",
  statSeconds: "saniye",
  best: "En iyi skorun",
  start: "Başla",
  captainName: "Kör Kaptan",
  captainLine: (season, cards) =>
    `${season} sezonunun gerçek haftalarından ${cards} kart. Her elde 5'i gelir.`,
  statCards: "kart",
  statCandidates: "aday",
  statCaptain: "kat puan",
  historyName: "PL TARİHİ",
  historyLine: (questions, categories) =>
    `1992'den bugüne ${questions} soru, ${categories} kategori. Her elde 10'u gelir.`,
  statCategories: "kategori",
  statRound: "soru bir elde",
  pointsName: "KAÇ PUAN?",
  pointsLine: (season, squads) =>
    `${season} sezonundan ${squads} gerçek ilk 11. Kaç puan aldığını tahmin et.`,
  statSquads: "kadro",
  statPlayers: "oyuncu",
  statPoints: "puan",
  soon: "Yakında",
  locked: "Kilitli",
  newGame: "Yeni oyun",
  comingLine: "Yeni oyunlar yolda.",
  back: "Oyunlar",
  rightCount: (count) => `${count} doğru`,
  questionWord: "Soru",
  questionOf: (number, total) => `Soru ${number} / ${total}`,
  secondsLeft: (seconds) => `${seconds} saniye kaldı`,
  categories: {
    matches: "Maçlar",
    goals: "Goller",
    table: "Puan durumu",
    players: "Oyuncular",
    cards: "Kartlar",
    clubs: "Kulüpler",
    fpl: "FPL",
  },
  cluesLabel: "İpuçları",
  optionsLabel: "Şıklar",
  next: "Sonraki soru",
  seeResult: "Sonucu gör",
  right: "Doğru.",
  wrong: (answer) => `Yanlış. Doğru cevap: ${answer}.`,
  timeUp: (answer) => `Süre doldu. Doğru cevap: ${answer}.`,
  progress: "İlerleme",
  stepRight: "doğru",
  stepWrong: "yanlış",
  fullTime: "Maç sonu",
  ranks: {
    triple: "Triple Captain",
    captain: "Kaptan",
    eleven: "İlk 11",
    bench: "Yedek kulübesi",
  },
  playAgain: "Tekrar oyna",
  share: "Paylaş",
  copied: "Kopyalandı",
  shareText: (score, total, rank) => `PL QUIZ: ${score}/${total}, ${rank}. ${SHARED_ADDRESS}`,
  loadFailed: "Sorular yüklenemedi.",
  retry: "Tekrar dene",
};

export const GAMES_COPY: Record<Language, GamesCopy> = { en, tr };
