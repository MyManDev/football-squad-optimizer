/**
 * A small question bank for PL QUIZ's tests: exactly one round's worth, two questions of each
 * format, so a round drawn from it shows every format. The questions are hand-made and are
 * about the game's rules, not about a season; the shipped bank is `questions.json`.
 */
import type { Question, QuestionBank } from "../features/games/plQuiz/questionBank";

const QUESTIONS: Question[] = [
  {
    id: "t01",
    format: "choice",
    category: "fpl",
    answer: 2,
    keep_order: true,
    tr: {
      question: "Bir FPL kadrosunda kaç oyuncu olur?",
      clues: [],
      options: ["11", "13", "15", "17"],
    },
    en: {
      question: "How many players are in an FPL squad?",
      clues: [],
      options: ["11", "13", "15", "17"],
    },
  },
  {
    id: "t02",
    format: "choice",
    category: "matches",
    answer: 1,
    keep_order: false,
    tr: {
      question: "Bir futbol maçında hakem maçı hangi aletle başlatır?",
      clues: [],
      options: ["Bayrak", "Düdük", "Zil", "Davul"],
    },
    en: {
      question: "What does the referee start a football match with?",
      clues: [],
      options: ["Flag", "Whistle", "Bell", "Drum"],
    },
  },
  {
    id: "t03",
    format: "true_false",
    category: "matches",
    answer: 0,
    keep_order: false,
    tr: {
      question: "Bir futbol takımı sahaya 11 oyuncuyla çıkar.",
      clues: [],
      options: ["Doğru", "Yanlış"],
    },
    en: {
      question: "A football team takes the field with 11 players.",
      clues: [],
      options: ["True", "False"],
    },
  },
  {
    id: "t04",
    format: "true_false",
    category: "cards",
    answer: 1,
    keep_order: false,
    tr: {
      question: "Sarı kart gören oyuncu oyundan atılır.",
      clues: [],
      options: ["Doğru", "Yanlış"],
    },
    en: {
      question: "A player shown a yellow card is sent off.",
      clues: [],
      options: ["True", "False"],
    },
  },
  {
    id: "t05",
    format: "versus",
    category: "goals",
    answer: 1,
    keep_order: false,
    tr: {
      question: "Hangisi daha çok: sahadaki oyuncu sayısı mı, bir devrenin dakikası mı?",
      clues: [],
      options: ["22 oyuncu", "45 dakika"],
    },
    en: {
      question: "Which is more: the players on the pitch or the minutes in a half?",
      clues: [],
      options: ["22 players", "45 minutes"],
    },
  },
  {
    id: "t06",
    format: "versus",
    category: "table",
    answer: 0,
    keep_order: false,
    tr: {
      question: "Hangisi daha çok puan getirir?",
      clues: [],
      options: ["Bir galibiyet", "İki beraberlik"],
    },
    en: {
      question: "Which brings more points?",
      clues: [],
      options: ["One win", "Two draws"],
    },
  },
  {
    id: "t07",
    format: "who",
    category: "players",
    answer: 0,
    keep_order: false,
    tr: {
      question: "Bu oyuncu hangi mevkide oynar?",
      clues: ["Eldiven giyer", "Topu eliyle tutabilir", "Kaleyi korur"],
      options: ["Kaleci", "Defans", "Orta saha", "Forvet"],
    },
    en: {
      question: "Which position does this player play in?",
      clues: ["Wears gloves", "May hold the ball", "Guards the goal"],
      options: ["Goalkeeper", "Defender", "Midfielder", "Forward"],
    },
  },
  {
    id: "t08",
    format: "who",
    category: "clubs",
    answer: 3,
    keep_order: false,
    tr: {
      question: "Sahadaki bu kişi kim?",
      clues: ["Düdük çalar", "Kart gösterir", "Hiçbir takımda oynamaz"],
      options: ["Kaptan", "Kaleci", "Teknik direktör", "Hakem"],
    },
    en: {
      question: "Who is this person on the pitch?",
      clues: ["Blows a whistle", "Shows cards", "Plays for neither team"],
      options: ["Captain", "Goalkeeper", "Head coach", "Referee"],
    },
  },
  {
    id: "t09",
    format: "odd_one_out",
    category: "fpl",
    answer: 3,
    keep_order: false,
    tr: {
      question: "Hangisi bir FPL çipi değil?",
      clues: [],
      options: ["Wildcard", "Free Hit", "Bench Boost", "Golden Goal"],
    },
    en: {
      question: "Which is not an FPL chip?",
      clues: [],
      options: ["Wildcard", "Free Hit", "Bench Boost", "Golden Goal"],
    },
  },
  {
    id: "t10",
    format: "odd_one_out",
    category: "cards",
    answer: 2,
    keep_order: false,
    tr: {
      question: "Hangisi bir hakemin gösterdiği kart değil?",
      clues: [],
      options: ["Sarı kart", "Kırmızı kart", "Mavi kart", "İkinci sarı kart"],
    },
    en: {
      question: "Which is not a card a referee shows?",
      clues: [],
      options: ["Yellow card", "Red card", "Blue card", "Second yellow card"],
    },
  },
];

/** A fresh copy of the test bank, so a test may change it. */
export function sampleBank(): QuestionBank {
  return structuredClone({ season: "2026-27", through_gameweek: 16, questions: QUESTIONS });
}

/** The bank as the file writes it: a plain document, clues only where a question has them. */
export function sampleBankDocument(): Record<string, unknown> & {
  questions: Record<string, unknown>[];
} {
  const text = ({ question, clues, options }: Question["tr"]) =>
    clues.length > 0
      ? { question, clues: [...clues], options: [...options] }
      : { question, options: [...options] };
  return {
    season: "2026-27",
    through_gameweek: 16,
    questions: QUESTIONS.map((question) => ({
      ...question,
      tr: text(question.tr),
      en: text(question.en),
    })),
  };
}
