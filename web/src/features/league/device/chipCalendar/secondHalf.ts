/**
 * What a chip can be kept for in a season's second half, where its last week is further than
 * one calendar reaches.
 *
 * The cups' weekends take league matches away, and the midweeks with nothing else in them give
 * those back. So it is known long before the fixture list shows it about when some clubs will
 * have no match and when some may have two. A Free Hit waits for the first, a Bench Boost for
 * the second, and a Wildcard for the week before the second. A Triple Captain waits for the
 * best week left to its captain. A better one can still turn up, and less and less of the
 * season is left for it to.
 */

import type { FixturesPayload } from "../../../fixtures/types";
import { LAST_GAMEWEEK, SECOND_CHIPS_FROM, type ChipName } from "../../chipShape";
import type { CalendarInputs, Kept } from "./calendar";
import { oddClubs } from "./fixtureWeeks";

type Waits = Partial<Record<ChipName, readonly number[]>>;

interface CupWeeks {
  /** The gameweeks some clubs will have no match in. */
  blank: readonly number[];
  /** The ones with a free midweek to play those matches in. */
  double: readonly number[];
  /** The gameweeks each chip waits for, in turn. */
  waits: Waits;
}

/**
 * By season. In 2026-27 the EFL Cup final falls on gameweek 30 and the FA Cup semi-finals on
 * 33, and neither the league nor Europe plays in the midweeks of 32, 35 and 36. From 2021-22 to
 * 2024-25 a club played twice in a week after the semi-finals 39 times, 18 of them three weeks
 * after, more than in any other week: the Bench Boost's.
 */
const CUP_WEEKS: Readonly<Record<string, CupWeeks>> = {
  "2026-27": {
    blank: [30, 33],
    double: [32, 35, 36],
    waits: { freehit: [33, 35], wildcard: [34], bboost: [36] },
  },
};

export interface Outlook {
  /** The gameweeks the fixture list will still change, by what they may become. */
  expected: ReadonlyMap<number, "blank" | "double">;
  waits: Waits;
}

/**
 * What the rest of a second half holds, seen from one of its gameweeks; null in a first half,
 * and in a season whose cup weeks are not known. Once the list shows every cup weekend and has
 * no match left without a date, it says itself what the chips wait for.
 */
export function outlook(
  season: string,
  gameweek: number,
  fixtures: FixturesPayload,
): Outlook | null {
  const [from, cups] = [SECOND_CHIPS_FROM[season], CUP_WEEKS[season]];
  if (from === undefined || cups === undefined || gameweek < from) return null;
  const ahead = new Map(
    fixtures.gameweeks
      .filter((week) => week.gameweek > gameweek)
      .map((week) => [week.gameweek, oddClubs(fixtures, week.gameweek)]),
  );
  const hidden = (weeks: readonly number[], kind: "blank" | "twice") =>
    weeks.filter((week) => ahead.get(week)?.[kind] === 0);
  const weekends = hidden(cups.blank, "blank");
  if (fixtures.unscheduled_count > 0 || weekends.length > 0) {
    return {
      expected: new Map([
        ...hidden(cups.double, "twice").map((week) => [week, "double"] as const),
        ...weekends.map((week) => [week, "blank"] as const),
      ]),
      waits: cups.waits,
    };
  }
  const having = (kind: "blank" | "twice") =>
    [...ahead].filter(([, odd]) => odd[kind] > 0).map(([week]) => week);
  const [blank, double] = [having("blank"), having("twice")];
  const clubs = (week: number) => ahead.get(week)!.twice;
  const [fullest, ...others] = [...double].sort((a, b) => clubs(b) - clubs(a));
  if (fullest === undefined) return { expected: new Map(), waits: { freehit: blank } };
  // A rebuilt squad is for every double week in a row with the fullest.
  let first = fullest;
  while (double.includes(first - 1)) first -= 1;
  return {
    expected: new Map(),
    waits: {
      freehit: [...new Set([...blank, ...others])].sort((a, b) => a - b),
      wildcard: [first - 1],
      bboost: [fullest],
    },
  };
}

/**
 * What a chip adds in the week it is kept for. They are the holding values the season chains
 * were walked with (`PROTOCOL_HOLDING_VALUES` in `squadopt/application/chip_forecast.py`), but
 * for the Wildcard's: those chains weighed one week of it and a calendar weighs up to five. Over
 * two such windows it gained the middle one of a league's fifteen teams 14 points and 23.
 */
const KEPT_WORTH: Readonly<Record<ChipName, number>> = {
  bboost: 20,
  "3xc": 18,
  wildcard: 20,
  freehit: 15,
};

/** The most later weeks a Triple Captain is offered: one is free whatever the others take. */
const CAPTAIN_WEEKS = 5;

/**
 * The later weeks of each chip that can wait past the calendar's, with its worth in them. A
 * Triple Captain's are the best ones left to its captain. Waiting with it is worth its holding
 * value at the half's start and nothing at its end; where that is more than the best of them
 * brings, what is missing is added to them all.
 */
export function keptChips(
  season: string,
  { waits, expected }: Outlook,
  { chips, weeks }: Pick<CalendarInputs, "chips" | "weeks">,
  captain: (gameweek: number) => number,
): Partial<Record<ChipName, Kept[]>> {
  const last = weeks.at(-1)!;
  const kept: Partial<Record<ChipName, Kept[]>> = {};
  for (const chip of chips) {
    const later = (waits[chip] ?? []).filter((week) => week > last);
    if (later.length > 0) {
      kept[chip] = later.map((gameweek) => ({ gameweek, worth: KEPT_WORTH[chip] }));
    }
  }
  if (!chips.includes("3xc") || last >= LAST_GAMEWEEK) return kept;
  const best = Array.from({ length: LAST_GAMEWEEK - last }, (_, index) => last + 1 + index)
    .filter((gameweek) => expected.get(gameweek) !== "blank")
    .map((gameweek) => ({ gameweek, worth: captain(gameweek) }))
    .sort((a, b) => b.worth - a.worth || a.gameweek - b.gameweek)
    .slice(0, CAPTAIN_WEEKS);
  const hope =
    (KEPT_WORTH["3xc"] * (LAST_GAMEWEEK - last)) / (LAST_GAMEWEEK - SECOND_CHIPS_FROM[season]!);
  const missing = Math.max(0, hope - best[0]!.worth);
  kept["3xc"] = best
    .map(({ gameweek, worth }) => ({ gameweek, worth: worth + missing }))
    .sort((a, b) => a.gameweek - b.gameweek);
  return kept;
}
