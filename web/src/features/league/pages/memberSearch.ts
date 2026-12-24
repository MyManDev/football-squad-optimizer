/**
 * What a visitor types to find their own row: the team number the game gives, the team's
 * name or the manager's name. The number is theirs alone and leaves one row; a name can be
 * shared or typed in part, so every row carrying it stays, and the visitor picks among them.
 */

import type { RosterEntry } from "../identity/useLeagueIdentity";

/** The whole positive number typed, or null for anything else. */
export function teamNumberIn(typed: string): number | null {
  const trimmed = typed.trim();
  const id = Number(trimmed);
  return /^\d+$/.test(trimmed) && Number.isSafeInteger(id) && id > 0 ? id : null;
}

/** The letters that carry no accent to take off, as a keyboard without them writes them. */
const PLAIN: Readonly<Record<string, string>> = {
  ı: "i",
  ø: "o",
  đ: "d",
  ð: "d",
  ł: "l",
  ß: "ss",
  æ: "ae",
  œ: "oe",
  þ: "th",
};

/**
 * A name as it is compared: without case, accents, apostrophes or doubled spaces, so "isik"
 * finds "Işık", "ozgur" finds "Özgür" and "odegaard" finds "Ødegaard" on a keyboard that has
 * none of these letters, and "O’Reilly" finds "O'Reilly" on a phone, which types the curly one.
 */
export function foldedName(text: string): string {
  return text
    .normalize("NFKD")
    .replace(/\p{M}+/gu, "")
    .toLowerCase()
    .replace(/[ıøđðłßæœþ]/g, (letter) => PLAIN[letter]!)
    .replace(/['‘’ʼ]/g, "")
    .replace(/\s+/g, " ")
    .trim();
}

/**
 * The rows the typed text finds: the row with that team number, and every row whose team
 * or manager name carries the text. Nothing typed leaves every row.
 */
export function rowsMatching(
  rows: readonly RosterEntry[],
  sought: string | null,
): readonly RosterEntry[] {
  const text = foldedName(sought ?? "");
  if (text === "") return rows;
  const id = teamNumberIn(text);
  return rows.filter(
    (row) =>
      row.entryId === id ||
      foldedName(row.teamName ?? "").includes(text) ||
      foldedName(row.managerName ?? "").includes(text),
  );
}
