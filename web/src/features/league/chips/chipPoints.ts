/**
 * The chips a member has played this season, and what each one brought.
 *
 * A chip brought its week's score less what the same week would have scored without it, both
 * by the game's own rules for substitutes and the armband. Without a Bench Boost or a Triple
 * Captain the fifteen is the same one; without a Free Hit it is the one named the week before.
 * A Wildcard's fifteen plays on, so no single week holds what it brought and it has no number.
 */

import type { FixturesPayload } from "../../fixtures/types";
import type { MemberWeek, WeekLive } from "../../liveScore/weekLive";
import { CHIP_HALVES, CHIP_NAMES, isKnownWindow, knownChips, type ChipName } from "../chipShape";
import type { DevicePlanDocument } from "../device/types";
import type { FplEntryBundle } from "../forwarder/documents";
import { memberLiveScore } from "../live/memberLiveScore";
import type { EntrySquad } from "../types";

export interface PlayedChip {
  name: ChipName;
  gameweek: number;
}

/** The chips the member has played this season, in the order of their weeks. */
export function playedChips(squad: Pick<EntrySquad, "chips" | "gameweek">): PlayedChip[] {
  const chips = knownChips(squad);
  if (chips === null) return [];
  return CHIP_NAMES.flatMap((name) =>
    CHIP_HALVES.flatMap((half) => {
      const window = chips.states[name]?.[half];
      return isKnownWindow(window) && window.state === "used" && window.gameweek !== null
        ? [{ name, gameweek: window.gameweek }]
        : [];
    }),
  ).sort((a, b) => a.gameweek - b.gameweek);
}

/** A week of the bundle as the member named it at the deadline; null where it holds none. */
function namedWeek(bundle: FplEntryBundle, gameweek: number): MemberWeek | null {
  if (bundle.current_week?.gameweek === gameweek) return bundle.current_week;
  const week = bundle.picks.find((picks) => picks.entry_history.event === gameweek);
  const captain = week?.picks.find((pick) => pick.is_captain);
  const vice = week?.picks.find((pick) => pick.is_vice_captain);
  if (week === undefined || captain === undefined || vice === undefined) return null;
  const order = [...week.picks].sort((a, b) => a.position - b.position).map((pick) => pick.element);
  for (const { element_in: substitute, element_out: starter } of week.automatic_subs) {
    const [into, out] = [order.indexOf(substitute), order.indexOf(starter)];
    // The game moves a substitute into the starter's place; some answers keep the named one.
    if (into >= 0 && into < 11 && out >= 11) [order[into], order[out]] = [starter, substitute];
  }
  return {
    entry_id: bundle.entry_id,
    gameweek,
    pick_order: order,
    captain: captain.element,
    vice: vice.element,
    active_chip: week.active_chip as MemberWeek["active_chip"],
    transfer_cost: 0,
  };
}

/** What a played chip brought, or null: a Wildcard, a week still played, a read that lacks it. */
export function chipPoints(
  { name, gameweek }: PlayedChip,
  bundle: FplEntryBundle,
  week: { live: WeekLive; table: DevicePlanDocument; fixtures: FixturesPayload },
): number | null {
  if (name === "wildcard" || !week.live.fixtures.every((match) => match.finished)) return null;
  const played = namedWeek(bundle, gameweek);
  const otherwise = name === "freehit" ? namedWeek(bundle, gameweek - 1) : played;
  if (played?.active_chip !== name || otherwise === null) return null;
  const [scored, instead] = [played, { ...otherwise, gameweek, active_chip: null }].map(
    (member) => {
      const read = memberLiveScore({ ...week, member });
      return read.ok ? read.live.score.gross : null;
    },
  );
  return scored == null || instead == null ? null : scored - instead;
}
