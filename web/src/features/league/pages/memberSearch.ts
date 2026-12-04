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

/**
 * A name as it is compared: without case, accents or doubled spaces, so "isik" finds "Işık"
 * and "ozgur" finds "Özgür" on a keyboard that has neither letter.
 */
export function foldedName(text: string): string {
  return text
    .replace(/[ıİ]/g, "i")
    .normalize("NFKD")
    .replace(/\p{M}+/gu, "")
    .toLowerCase()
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
