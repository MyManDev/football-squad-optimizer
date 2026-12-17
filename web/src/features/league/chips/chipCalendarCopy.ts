import type { Language } from "../../../i18n/messages";

/** The chip calendar's words, on its own page and in its line on the decision page. */
export interface ChipCalendarCopy {
  title: string;
  /** The next best week for a chip, and what the plan loses by it; null where that is nothing. */
  orElse: (gameweek: number, difference: string | null) => string;
  /** The buttons beside a chip's week. */
  moveTo: (chip: string, gameweek: number) => string;
  /** A chip there is no week left for. */
  noWeek: string;
  behind: (points: string) => string;
  backToBest: string;
  working: string;
  failed: string;
  retry: string;
  /** Once the week's deadline has passed, the calendar waits for the next week. */
  closed: (gameweek: number) => string;
  /** The league table's column, and a team with no chip to play. */
  left: string;
  noneLeft: string;
  playedTitle: string;
  played: (chip: string, gameweek: number) => string;
  /** The calendar's own address, where anyone types a team number. */
  question: string;
  number: string;
  show: string;
  /** The line on the decision page. */
  playNow: string;
  /** What the chip adds; a Wildcard's is over every week to the last one, so it names it. */
  points: (gain: string, until: number | null) => string;
  nothingNow: string;
  next: (chip: string, gameweek: number) => string;
}

const tr: ChipCalendarCopy = {
  title: "Çip takvimi",
  orElse: (gameweek, difference) =>
    `ya da ${gameweek}. hafta${difference === null ? "" : `, ${difference}`}`,
  moveTo: (chip, gameweek) => `${chip}: ${gameweek}. haftaya al`,
  noWeek: "hafta kalmadı",
  behind: (points) => `Öneriden ${points} puan geride`,
  backToBest: "Önerilene dön",
  working: "Çip takvimi hesaplanıyor",
  failed: "Çip takvimi hesaplanamadı.",
  retry: "Yeniden dene",
  closed: (gameweek) => `Çip takvimi ${gameweek}. haftayla birlikte yenilenir.`,
  left: "Kalan çipler",
  noneLeft: "Yok",
  playedTitle: "Oynadıkların",
  played: (chip, gameweek) => `${chip}, ${gameweek}. hafta`,
  question: "Hangi çipi ne zaman?",
  number: "FPL numaran",
  show: "Göster",
  playNow: "bu hafta oyna",
  points: (gain, until) =>
    until === null ? `${gain} puan` : `${until}. haftaya kadar ${gain} puan`,
  nothingNow: "Bu hafta çip oynama",
  next: (chip, gameweek) => `sıradaki ${gameweek}. hafta ${chip}`,
};

const en: ChipCalendarCopy = {
  title: "Chip Calendar",
  orElse: (gameweek, difference) =>
    `or gameweek ${gameweek}${difference === null ? "" : `, ${difference}`}`,
  moveTo: (chip, gameweek) => `${chip}: move to gameweek ${gameweek}`,
  noWeek: "no week left",
  behind: (points) => `${points} points behind the suggestion`,
  backToBest: "Back to the suggestion",
  working: "Working out the chip calendar",
  failed: "The chip calendar could not be worked out.",
  retry: "Try again",
  closed: (gameweek) => `The chip calendar returns with gameweek ${gameweek}.`,
  left: "Chips Left",
  noneLeft: "None",
  playedTitle: "Played",
  played: (chip, gameweek) => `${chip}, gameweek ${gameweek}`,
  question: "Which chip, when?",
  number: "Your FPL number",
  show: "Show",
  playNow: "play it this week",
  points: (gain, until) =>
    until === null ? `${gain} points` : `${gain} points by gameweek ${until}`,
  nothingNow: "No chip this week",
  next: (chip, gameweek) => `next is ${chip} in gameweek ${gameweek}`,
};

export const CHIP_CALENDAR_COPY: Record<Language, ChipCalendarCopy> = { tr, en };
