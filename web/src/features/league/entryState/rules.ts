import { DEVICE_CHIPS, type DeviceChip } from "../types/devicePlan";
import {
  EntryStateError,
  gameweek,
  integer,
  type EntryPicks,
  type TransferHistory,
} from "./parsers";

export function bankedFreeTransfers(
  history: TransferHistory,
  week: number,
  cap: number | null,
  activeChip: string | null = null,
): { count: number; known: boolean } {
  gameweek(week);
  if (cap === null) return { count: 1, known: false };
  integer(cap, "free-transfer cap", 1);
  const unlimited = new Set([
    ...(history.chips_used.wildcard ?? []),
    ...(history.chips_used.freehit ?? []),
  ]);
  if (activeChip === "wildcard" || activeChip === "freehit") unlimited.add(week);
  let available = 0;
  for (let at = 1; at <= week; at++) {
    const row = history.weeks[at];
    if (!row) return { count: 1, known: false };
    const chip = at === 1 || unlimited.has(at);
    available = Math.min(cap, available + (chip ? 0 : 1));
    const consumed = chip ? 0 : Math.min(row.transfers, available);
    const expectedCost = chip ? 0 : (row.transfers - consumed) * 4;
    if (row.cost !== expectedCost) return { count: 1, known: false };
    available -= consumed;
  }
  return { count: Math.min(cap, available + 1), known: true };
}

/** Walk actual picks, refusing a missing intervening week rather than assuming no chip. */
export function heldSquadBasis(
  captured: EntryPicks,
  read: (week: number) => EntryPicks,
): EntryPicks {
  if (captured.active_chip !== "freehit") return captured;
  for (let week = captured.gameweek - 1; week >= 1; week--) {
    const previous = read(week);
    if (previous.gameweek !== week || previous.entry_id !== captured.entry_id)
      throw new EntryStateError("Free Hit basis identity mismatch.");
    if (previous.active_chip !== "freehit") return previous;
  }
  throw new EntryStateError("Free Hit has no earlier squad basis.");
}

/**
 * The `(element_in, element_out)` pairs a picks document reports for this entry and week, in
 * the order the platform lists them; a row that is not a well-formed substitution of this
 * entry in this week is not one of them (`data.member_picks.automatic_substitutions`).
 */
export function automaticSubstitutions(
  document: unknown,
  entryId: number,
  week: number,
): [elementIn: number, elementOut: number][] {
  const rows =
    document !== null && typeof document === "object" && !Array.isArray(document)
      ? (document as Record<string, unknown>).automatic_subs
      : undefined;
  if (!Array.isArray(rows)) return [];
  const pairs: [number, number][] = [];
  for (const value of rows) {
    if (value === null || typeof value !== "object" || Array.isArray(value)) continue;
    const row = value as Record<string, unknown>;
    if (
      !["entry", "event", "element_in", "element_out"].every((key) =>
        Number.isSafeInteger(row[key]),
      )
    )
      continue;
    if (row.entry === entryId && row.event === week)
      pairs.push([row.element_in as number, row.element_out as number]);
  }
  return pairs;
}

/**
 * The picks in the order the member named them, before the week's automatic substitutions
 * (`data.member_picks.named_lineup`). FPL reports a scored week with its substitutions
 * applied, a captain who did not play included, but keeps the member's own selection for the
 * next week, so the squad held at the next deadline is the named one. Each pair is undone,
 * the last applied first; a pair that does not fit the order it is undone in is left as the
 * platform reported it. The captain, the vice-captain, the bank and the chip are the week's.
 */
export function namedLineup(
  picks: EntryPicks,
  substitutions: readonly (readonly [number, number])[],
): EntryPicks {
  const order = [...picks.squad];
  for (const [elementIn, elementOut] of [...substitutions].reverse()) {
    const atIn = order.indexOf(elementIn);
    const atOut = order.indexOf(elementOut);
    if (atIn < 0 || atOut < 0 || atIn >= 11 || atOut < 11) continue;
    order[atIn] = elementOut;
    order[atOut] = elementIn;
  }
  return { ...picks, squad: order, starting_xi: order.slice(0, 11) };
}

export interface ChipWindow {
  name: DeviceChip;
  number: number;
  start_event: number;
  stop_event: number;
}
interface ChipState {
  state: "unknown" | "used" | "expired" | "not_yet" | "available";
  gameweek: number | null;
  start_event: number;
  stop_event: number;
}

export function chipStates(
  windows: readonly ChipWindow[],
  week: number,
  played: Partial<Record<string, readonly number[]>> | null,
): Record<DeviceChip, { first_half: ChipState | null; second_half: ChipState | null }> {
  gameweek(week);
  for (const window of windows) {
    if (!DEVICE_CHIPS.includes(window.name)) throw new EntryStateError("Unknown chip window.");
    integer(window.number, "chip uses", 1);
    gameweek(window.start_event);
    gameweek(window.stop_event);
    if (window.stop_event < window.start_event) throw new EntryStateError("Reversed chip window.");
  }
  return Object.fromEntries(
    DEVICE_CHIPS.map((name) => {
      const own = windows
        .filter((window) => window.name === name)
        .toSorted((a, b) => a.start_event - b.start_event);
      if (own.length > 2) throw new EntryStateError("More chip windows than halves.");
      const weeks = played === null ? null : [...(played[name] ?? [])].sort((a, b) => a - b);
      if (
        weeks?.some(
          (at) => !own.some((window) => at >= window.start_event && at <= window.stop_event),
        )
      )
        throw new EntryStateError("Chip played outside its windows.");
      const states = own.map((window): ChipState => {
        const inside = weeks?.filter((at) => at >= window.start_event && at <= window.stop_event);
        const used = inside !== undefined && inside.length >= window.number;
        const state =
          weeks === null
            ? "unknown"
            : used
              ? "used"
              : week > window.stop_event
                ? "expired"
                : week < window.start_event || (name === "freehit" && weeks.includes(week - 1))
                  ? "not_yet"
                  : "available";
        return {
          state,
          gameweek: used ? inside[0]! : null,
          start_event: window.start_event,
          stop_event: window.stop_event,
        };
      });
      return [name, { first_half: states[0] ?? null, second_half: states[1] ?? null }];
    }),
  ) as Record<DeviceChip, { first_half: ChipState | null; second_half: ChipState | null }>;
}
