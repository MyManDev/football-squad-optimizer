/**
 * What FPL's newest word on a player means here: the share of his points the capture's
 * availability rule keeps (`src/squadopt/prediction/availability.py`), and the flag a plate
 * and the player's details show, in the page's own words.
 *
 * The page never prints a chance as a number: a stated chance becomes a phrase, and FPL's news
 * line is read for its injury, its return date or its suspension, which are said in the page's
 * language. A line this file does not recognise is shown as FPL wrote it, less its percentage.
 */

import type { Language } from "../../../i18n/messages";
import type { FplPlayer } from "../forwarder/documents";

/** The rule's statuses that keep none of a player's points. */
const RULED_OUT = new Set(["i", "s", "u", "n"]);

/**
 * The share of a player's points the capture's availability rule keeps: a stated chance takes
 * precedence; without one, available keeps all, doubtful half, the rest none. `floor` is the
 * rule's floor (0 in the configuration the publication applies).
 */
export function availabilityShare(
  player: Pick<FplPlayer, "status" | "chance_of_playing_next_round">,
  floor = 0,
): number {
  const chance = player.chance_of_playing_next_round;
  const share =
    chance !== null
      ? chance / 100
      : player.status === "a"
        ? 1
        : player.status === "d"
          ? 0.5
          : RULED_OUT.has(player.status)
            ? 0
            : 1;
  return Math.min(1, Math.max(floor, share));
}

/** `doubt`: some of his points kept; `out`: none. */
export type FlagLevel = "doubt" | "out";

export interface PlayerFlag {
  level: FlagLevel;
  /** One word for a plate: 'Şüpheli', 'Sakat', 'Cezalı', 'Yok'. */
  word: string;
  /** What FPL says is wrong, in the page's words, or null when it says nothing usable. */
  reason: string | null;
  /** The chance as a phrase, a return date or a suspension's end, as one sentence. */
  outlook: string;
  /** When FPL wrote its news line, for the details. */
  newsAt: string | null;
}

const WORDS = {
  tr: {
    doubt: "Şüpheli",
    i: "Sakat",
    s: "Cezalı",
    u: "Yok",
    n: "Yok",
    d: "Sakat",
    a: "Yok",
    likely: "Büyük ihtimalle oynar.",
    even: "Oynayıp oynamayacağı belli değil.",
    unlikely: "Oynaması zor.",
    outThisWeek: "Bu hafta oynamaz.",
    back: (date: string) => `Beklenen dönüş: ${date}.`,
    unknownReturn: "Dönüşü belli değil.",
    suspendedUntil: (date: string) => `Ceza bitişi: ${date}.`,
    joined: (club: string) => `Takımdan ayrıldı: ${club}.`,
    loaned: (club: string) => `Kiralık gitti: ${club}.`,
    left: "Takımdan ayrıldı.",
  },
  en: {
    doubt: "Doubtful",
    i: "Injured",
    s: "Suspended",
    u: "Unavailable",
    n: "Unavailable",
    d: "Injured",
    a: "Unavailable",
    likely: "Likely to play.",
    even: "Could go either way.",
    unlikely: "Unlikely to play.",
    outThisWeek: "Out this week.",
    back: (date: string) => `Expected back ${date}.`,
    unknownReturn: "No return date yet.",
    suspendedUntil: (date: string) => `Suspended until ${date}.`,
    joined: (club: string) => `Left for ${club}.`,
    loaned: (club: string) => `On loan at ${club}.`,
    left: "Left the club.",
  },
} as const;

/** FPL's injury words, as a Turkish page says them; English keeps FPL's own. */
const INJURIES_TR: Readonly<Record<string, string>> = {
  knock: "Darbe",
  "hamstring injury": "Arka adale sakatlığı",
  "calf injury": "Baldır sakatlığı",
  "thigh injury": "Uyluk sakatlığı",
  "knee injury": "Diz sakatlığı",
  "ankle injury": "Ayak bileği sakatlığı",
  "foot injury": "Ayak sakatlığı",
  "toe injury": "Ayak parmağı sakatlığı",
  "groin injury": "Kasık sakatlığı",
  "hip injury": "Kalça sakatlığı",
  "back injury": "Bel sakatlığı",
  "shoulder injury": "Omuz sakatlığı",
  "muscle injury": "Kas sakatlığı",
  "muscular injury": "Kas sakatlığı",
  "achilles injury": "Aşil sakatlığı",
  "head injury": "Kafa sakatlığı",
  "face injury": "Yüz sakatlığı",
  "neck injury": "Boyun sakatlığı",
  "chest injury": "Göğüs sakatlığı",
  "rib injury": "Kaburga sakatlığı",
  "wrist injury": "Bilek sakatlığı",
  "hand injury": "El sakatlığı",
  "arm injury": "Kol sakatlığı",
  "leg injury": "Bacak sakatlığı",
  "heel injury": "Topuk sakatlığı",
  "abdominal injury": "Karın sakatlığı",
  "unspecified injury": "Sakatlık",
  injury: "Sakatlık",
  concussion: "Beyin sarsıntısı",
  illness: "Hastalık",
  "lack of match fitness": "Maç eksiği",
  "personal reasons": "Kişisel nedenler",
  "international duty": "Milli takım görevi",
  "not included in squad": "Kadroda yok",
};

const MONTHS_TR: Readonly<Record<string, string>> = {
  jan: "Oca",
  feb: "Şub",
  mar: "Mar",
  apr: "Nis",
  may: "May",
  jun: "Haz",
  jul: "Tem",
  aug: "Ağu",
  sep: "Eyl",
  oct: "Eki",
  nov: "Kas",
  dec: "Ara",
};

/** FPL's '26 Dec' as the page writes a day: '26 Ara' in Turkish, as FPL wrote it in English. */
function day(text: string, language: Language): string {
  const match = /^(\d{1,2}) ([A-Za-z]{3})$/.exec(text.trim());
  if (!match || language === "en") return text.trim();
  const month = MONTHS_TR[match[2]!.toLowerCase()];
  return month ? `${match[1]} ${month}` : text.trim();
}

/** The injury FPL names, in the page's words; FPL's own words where this file has none. */
function injury(text: string, language: Language): string | null {
  const said = text.trim().replace(/\s+/g, " ");
  if (said === "") return null;
  if (language === "en") return said;
  return INJURIES_TR[said.toLowerCase()] ?? said;
}

/** A sentence for a stated chance; a chance of 100 is no flag at all. */
function chanceOutlook(chance: number, words: (typeof WORDS)[Language]): string {
  if (chance >= 75) return words.likely;
  if (chance >= 50) return words.even;
  if (chance > 0) return words.unlikely;
  return words.outThisWeek;
}

/**
 * The flag for a player FPL marks, or null for one whose points the rule keeps whole. A line FPL
 * writes about a fit player (a return from injury, say) is no flag: the page says only what
 * takes points away.
 */
export function playerFlag(player: FplPlayer, language: Language): PlayerFlag | null {
  const share = availabilityShare(player);
  if (share >= 1) return null;
  const words = WORDS[language];
  const level: FlagLevel = share > 0 ? "doubt" : "out";
  const word = level === "doubt" ? words.doubt : words[player.status];
  const news = player.news.trim();
  let reason: string | null = null;
  let outlook: string | null = null;
  const chance = /^(.*?)\s*-\s*\d{1,3}% chance of playing\.?$/i.exec(news);
  const back = /^(.*?)\s*-\s*Expected back (\d{1,2} [A-Za-z]{3})\.?$/i.exec(news);
  const unknown = /^(.*?)\s*-\s*Unknown return date\.?$/i.exec(news);
  const suspended = /^Suspended until (\d{1,2} [A-Za-z]{3})\.?$/i.exec(news);
  const joined = /^Has joined (.+?) (on loan|permanently)\b.*$/i.exec(news);
  if (chance) reason = injury(chance[1]!, language);
  else if (back) {
    reason = injury(back[1]!, language);
    outlook = words.back(day(back[2]!, language));
  } else if (unknown) {
    reason = injury(unknown[1]!, language);
    outlook = words.unknownReturn;
  } else if (suspended) {
    outlook = words.suspendedUntil(day(suspended[1]!, language));
  } else if (joined) {
    outlook = /loan/i.test(joined[2]!) ? words.loaned(joined[1]!) : words.joined(joined[1]!);
  } else if (/left the club/i.test(news)) {
    outlook = words.left;
  } else if (news !== "") {
    // A line in no shape this file knows: FPL's words, less any percentage in them.
    const plain = news
      .replace(/\s*-?\s*\d{1,3}% chance of playing\.?/gi, "")
      .replace(/\d{1,3}%/g, "")
      .trim();
    reason = plain === "" ? null : injury(plain, language);
  }
  return {
    level,
    word,
    reason,
    outlook:
      outlook ??
      chanceOutlook(player.chance_of_playing_next_round ?? (level === "out" ? 0 : 50), words),
    newsAt: player.news_added,
  };
}
