import type { Language } from "../../../i18n/messages";
import type { ChipName } from "../chipShape";
import type { CalendarWeek } from "../device/chipCalendar/member";

/** The letters the game's players call the chips by, in either language. */
export const CHIP_LETTERS: Readonly<Record<ChipName, string>> = {
  wildcard: "WC",
  freehit: "FH",
  bboost: "BB",
  "3xc": "TC",
};

/** What is special about a week: shown by the fixture list, or what the cups will make of it. */
type Special = Pick<CalendarWeek, "twice" | "blank" | "expected">;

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
  /** Under a chip: some clubs play twice in its week, or not at all; null where every club plays once. */
  special: (week: Special) => string | null;
  /** The same in a narrow place. */
  specialShort: (week: Special) => string | null;
  weeks: string;
  laterWeeks: string;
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

/** What to call a week, by what the list shows of it or, before that, by what may come. */
const called =
  (names: Record<"double" | "blank" | "both" | "mayDouble" | "willBlank", string>) =>
  ({ twice, blank, expected }: Special): string | null => {
    if (expected === "double") return names.mayDouble;
    if (expected === "blank") return names.willBlank;
    if (twice > 0) return blank > 0 ? names.both : names.double;
    return blank > 0 ? names.blank : null;
  };

const tr: ChipCalendarCopy = {
  title: "Çip takvimi",
  orElse: (gameweek, difference) =>
    `ya da ${gameweek}. hafta${difference === null ? "" : `, ${difference}`}`,
  moveTo: (chip, gameweek) => `${chip}: ${gameweek}. haftaya al`,
  noWeek: "hafta kalmadı",
  behind: (points) => `Öneriden ${points} puan geride`,
  backToBest: "Önerilene dön",
  special: called({
    double: "çift hafta",
    blank: "boş hafta",
    both: "çift ve boş hafta",
    mayDouble: "çift hafta olabilir",
    willBlank: "boş hafta bekleniyor",
  }),
  specialShort: called({
    double: "çift",
    blank: "boş",
    both: "çift ve boş",
    mayDouble: "çift olabilir",
    willBlank: "boş",
  }),
  weeks: "Önümüzdeki haftalar",
  laterWeeks: "Sonraki haftalar",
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
  special: called({
    double: "double gameweek",
    blank: "blank gameweek",
    both: "double and blank gameweek",
    mayDouble: "may be a double gameweek",
    willBlank: "blank gameweek expected",
  }),
  specialShort: called({
    double: "double",
    blank: "blank",
    both: "double and blank",
    mayDouble: "may be double",
    willBlank: "blank",
  }),
  weeks: "The weeks ahead",
  laterWeeks: "Later weeks",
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
