import type {
  ChipWindowState,
  ChipWindowStateName,
  EntryChipAvailability,
  EntrySquad,
} from "./types";

export const CHIP_NAMES = ["wildcard", "freehit", "bboost", "3xc"] as const;
export const CHIP_HALVES = ["first_half", "second_half"] as const;
export type ChipName = (typeof CHIP_NAMES)[number];

function record(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}
function positive(value: unknown): value is number {
  return typeof value === "number" && Number.isSafeInteger(value) && value > 0;
}

export function isEntryChips(value: unknown, gameweek: number): value is EntryChipAvailability {
  if (
    !record(value) ||
    typeof value.known !== "boolean" ||
    value.gameweek !== gameweek ||
    !positive(value.gameweek) ||
    !record(value.states)
  )
    return false;
  const states = value.states;
  const names = value.known ? CHIP_NAMES : Object.keys(states);
  return names.every((chip) => {
    const halves = states[chip];
    if (
      !record(halves) ||
      !Object.keys(halves).every((key) => CHIP_HALVES.some((half) => half === key))
    )
      return false;
    return CHIP_HALVES.every((half) => {
      const window = halves[half];
      if (window === null) return true;
      if (
        !record(window) ||
        !positive(window.start_event) ||
        !positive(window.stop_event) ||
        window.stop_event < window.start_event ||
        typeof window.state !== "string" ||
        !["available", "used", "expired", "not_yet", "unknown"].includes(window.state)
      )
        return false;
      return window.state === "used"
        ? positive(window.gameweek) &&
            window.gameweek >= window.start_event &&
            window.gameweek <= window.stop_event
        : window.gameweek === null;
    });
  });
}

/**
 * The chips the member has to play in `gameweek` or after it, in the game's order, each with
 * the last gameweek it can be played in; null where the history is not known. A chip whose
 * window is open and has to wait all the same carries the gameweek it opens in: the game takes
 * no Free Hit in the week after another.
 */
export function heldChips(
  chips: EntrySquad["chips"],
  gameweek: number,
): { name: ChipName; lastGameweek: number; opens?: number }[] | null {
  if (chips === undefined || !chips.known) return null;
  const windows = CHIP_NAMES.flatMap((name) =>
    CHIP_HALVES.flatMap((half) => {
      const window = chips.states[name]?.[half];
      return window ? [{ name, window }] : [];
    }),
  );
  if (windows.some(({ window }) => window.state === "unknown")) return null;
  return windows.flatMap(({ name, window }) => {
    if (gameweek < window.start_event || gameweek > window.stop_event) return [];
    const chip = { name, lastGameweek: window.stop_event };
    if (window.state === "available") return [chip];
    if (window.state !== "not_yet") return [];
    const opens = chips.gameweek + 1;
    return [opens > gameweek ? { ...chip, opens } : chip];
  });
}

/** A published window a page can state: the document knows which state it is in. */
export type KnownChipWindow = ChipWindowState & {
  state: Exclude<ChipWindowStateName, "unknown">;
};

export function isKnownWindow(
  window: ChipWindowState | null | undefined,
): window is KnownChipWindow {
  return window != null && window.state !== "unknown";
}

/** The member's chips where the document is well formed and knows them; null otherwise. */
export function knownChips(
  squad: Pick<EntrySquad, "chips" | "gameweek">,
): EntryChipAvailability | null {
  return isEntryChips(squad.chips, squad.gameweek) && squad.chips.known ? squad.chips : null;
}

/** The gameweek a season's second set of chips opens in, by season: the game's own rule. */
export const SECOND_CHIPS_FROM: Readonly<Record<string, number>> = { "2026-27": 20 };
export const LAST_GAMEWEEK = 38;

/**
 * The chips a team has left for `gameweek`, in the game's order, from the ones it has played
 * this season: the set of the half that gameweek is in, less those played in it. Null for a
 * season whose halves are not known here.
 */
export function chipsLeft(
  season: string,
  gameweek: number,
  played: readonly { name: string; event: number }[],
): ChipName[] | null {
  const second = SECOND_CHIPS_FROM[season];
  if (second === undefined) return null;
  if (gameweek > LAST_GAMEWEEK) return [];
  const late = gameweek >= second;
  return CHIP_NAMES.filter(
    (name) => !played.some((chip) => chip.name === name && chip.event >= second === late),
  );
}
