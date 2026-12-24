import { describe, expect, it } from "vitest";

import type { Fixture, FixturesPayload } from "../../../fixtures/types";
import type { ChipWindowState, EntrySquad } from "../../types";
import type { DevicePlanDocument } from "../types";
import { calendarSolves, wayTo, type CalendarQuery } from "./fifteens";
import { calendarQuery, memberChipCalendar, type SolvedCalendar } from "./member";

const CLUBS = ["Alpha", "Beta", "Gamma", "Delta"];
const open = (stop: number): ChipWindowState => ({
  state: "available",
  gameweek: null,
  start_event: 1,
  stop_event: stop,
});
const later: ChipWindowState = {
  state: "not_yet",
  gameweek: null,
  start_event: 20,
  stop_event: 38,
};

function chips(first: Partial<Record<string, ChipWindowState | null>>): EntrySquad["chips"] {
  const used: ChipWindowState = { ...open(19), state: "used", gameweek: 3 };
  return {
    known: true,
    gameweek: 16,
    states: Object.fromEntries(
      ["wildcard", "freehit", "bboost", "3xc"].map((name) => [
        name,
        { first_half: first[name] ?? used, second_half: later },
      ]),
    ),
  } as EntrySquad["chips"];
}

const team = (club: number) => ({
  team_id: club + 1,
  name: CLUBS[club]!,
  short_name: CLUBS[club]!.slice(0, 3).toUpperCase(),
});
const match = (id: number, home: number, away: number): Fixture => ({
  fixture_id: id,
  kickoff_utc: null,
  home: team(home),
  away: team(away),
  finished: false,
  home_score: null,
  away_score: null,
});

/**
 * Gameweeks 15 to 19: one match a club, but for Alpha's double in 18 and Gamma's blank there
 * unless every week is `even`.
 */
function fixtures({ even = false }: { even?: boolean } = {}): FixturesPayload {
  return {
    season: "2026-27",
    source_snapshot_id: "capture",
    captured_at_utc: "2026-12-16T02:00:00Z",
    current_gameweek: 16,
    unscheduled_count: 1,
    gameweeks: [15, 16, 17, 18, 19].map((gameweek) => ({
      gameweek,
      deadline_utc: `2026-12-${gameweek + 3}T11:00:00Z`,
      fixtures:
        gameweek === 18 && !even
          ? [match(181, 0, 1), match(182, 3, 0)]
          : [match(gameweek * 10, 0, 1), match(gameweek * 10 + 1, 2, 3)],
    })),
  };
}

describe("what the calendar asks the device for", () => {
  const ask = (
    held: Parameters<typeof chips>[0],
    gameweek = 16,
    list: FixturesPayload | null = fixtures({ even: true }),
  ) => calendarQuery({ chips: chips(held), gameweek, season: "2026-27" }, list);

  it("is every chip still held, over the weeks to their last one", () => {
    expect(ask({ wildcard: open(19), "3xc": open(19) })).toEqual({
      chips: ["wildcard", "3xc"],
      weeks: [16, 17, 18, 19],
    });
    expect(ask({ bboost: open(19) }, 19)).toEqual({ chips: ["bboost"], weeks: [19] });
  });

  it("is nothing with no chip held or no history known", () => {
    expect(ask({})).toBeNull();
    const list = fixtures({ even: true });
    const base = { gameweek: 16, season: "2026-27" };
    const unknown = { ...chips({ bboost: open(19) })!, known: false };
    expect(calendarQuery({ ...base, chips: unknown }, list)).toBeNull();
    expect(calendarQuery({ ...base, chips: undefined }, list)).toBeNull();
  });

  it("is nothing while the last week is further than a calendar reaches", () => {
    expect(ask({ bboost: open(19) }, 15)?.weeks).toHaveLength(5);
    expect(ask({ bboost: open(19) }, 14)).toBeNull();
  });

  it("names the clubs whose weeks differ, by their matches over the ones they play now", () => {
    // Alpha plays twice in 18, when Gamma has no match.
    expect(ask({ bboost: open(19) }, 16, fixtures())).toEqual({
      chips: ["bboost"],
      weeks: [16, 17, 18, 19],
      shares: { Alpha: [1, 1, 2, 1], Gamma: [1, 1, 0, 1] },
    });
  });

  it("reads a club with no match this week from one match, by its matches in each week", () => {
    const blank = fixtures({ even: true });
    blank.gameweeks.find((week) => week.gameweek === 16)!.fixtures.pop();
    expect(ask({ bboost: open(19) }, 16, blank)).toEqual({
      chips: ["bboost"],
      weeks: [16, 17, 18, 19],
      shares: { Gamma: [0, 1, 1, 1], Delta: [0, 1, 1, 1] },
      idle: ["Gamma", "Delta"],
    });
    // The week after it is a week like any other.
    expect(ask({ bboost: open(19) }, 17, blank)).toEqual({
      chips: ["bboost"],
      weeks: [17, 18, 19],
    });
  });

  it("is nothing while the list lacks one of the weeks", () => {
    const short = fixtures({ even: true });
    short.gameweeks.pop();
    expect(ask({ bboost: open(19) }, 16, short)).toBeNull();
    expect(ask({ bboost: open(19) }, 16, null)).toBeNull();
    expect(ask({ bboost: open(19) }, 16, { ...fixtures(), season: "2025-26" })).toBeNull();
  });
});

const POSITIONS = ["GK", "DEF", "DEF", "DEF", "MID", "MID", "MID", "MID", "FWD", "FWD", "FWD"];
const FIFTEEN = Array.from({ length: 15 }, (_, index) => 101 + index);
const table = {
  season: "2026-27",
  gameweek: 16,
  rules: {
    max_free_transfers: 5,
    banked_values_scaled: [0, 2900, 2480, 2110, 1650],
    expected_points_scale: 1000,
  },
  players: FIFTEEN.map((id, index) => ({
    id,
    // The captain is Alpha's; the rest take turns over the other three clubs.
    team: index === 8 ? "Alpha" : CLUBS[1 + (index % 3)]!,
    position: [...POSITIONS, "GK", "DEF", "DEF", "MID"][index]!,
    expected_points: index === 8 ? 6 : index < 11 ? 4 : 1,
  })),
} as unknown as DevicePlanDocument;
const query: CalendarQuery = {
  chips: ["3xc"],
  weeks: [16, 17, 18, 19],
  shares: { Alpha: [1, 1, 2, 1], Gamma: [1, 1, 0, 1] },
};
/** A fifteen held in a week, where a Free Hit and a Bench Boost are played in these weeks. */
const at = (
  week: number,
  fifteen: number[],
  freehit: number | null = null,
  bboost: number | null = null,
) => ({ way: wayTo(query)(week, freehit, bboost), fifteen, paid: 0, left: 1 });
const solved: SolvedCalendar = {
  table,
  query,
  fifteens: {
    free: 1,
    held: query.weeks.map((week) => at(week, FIFTEEN)),
    freehit: [],
    wildcard: [],
    wildcardBoost: [],
  },
};

describe("a member's calendar", () => {
  it("reads a later week by the matches each club plays in it", () => {
    const { inputs, weeks, best } = memberChipCalendar(solved, fixtures())!;
    expect(weeks[2]).toEqual({
      gameweek: 18,
      deadline: "2026-12-21T11:00:00Z",
      twice: 1,
      blank: 1,
      expected: null,
    });
    const captain = 109;
    expect([16, 17, 18, 19].map((week) => inputs.points(captain, week))).toEqual([6, 6, 12, 6]);
    const gamma = FIFTEEN.find((_, index) => index !== 8 && index % 3 === 1)!;
    expect([16, 18].map((week) => inputs.points(gamma, week))).toEqual([4, 0]);
    expect(best).toEqual({ "3xc": 18 });
  });

  it("weighs whom each club meets, by position, where the table states it", () => {
    const weighed = (gameweeks: number[]) =>
      memberChipCalendar(
        {
          ...solved,
          table: {
            ...table,
            club_weeks: {
              gameweeks,
              clubs: { Alpha: { FWD: [1, 0.5, 1.5, 1.25, 1], GK: [1, 9, 9, 9, 9] } },
            },
          },
        },
        fixtures(),
      )!;
    const captain = 109;
    const weeks = [16, 17, 18, 19];
    const { inputs, best } = weighed([16, 17, 18, 19, 20]);
    expect(weeks.map((week) => inputs.points(captain, week))).toEqual([6, 3, 9, 7.5]);
    // Who starts stays the forecast's choice, and a club the table does not rate its matches'.
    expect(weeks.map((week) => inputs.forecast(captain, week))).toEqual([6, 6, 12, 6]);
    expect(weeks.map((week) => inputs.points(101, week))).toEqual([4, 4, 4, 4]);
    expect(best).toEqual({ "3xc": 18 });
    // A table whose weeks stop short of the calendar's is not read at all.
    expect(weeks.map((week) => weighed([16, 17]).inputs.points(captain, week))).toEqual([
      6, 6, 12, 6,
    ]);
  });

  it("hands the plan its fifteens by week and by the chips played on the way to it", () => {
    // The same players each time: the test is about which list is handed on.
    const [own, after, free, built, boost] = [1, 2, 3, 4, 5].map(() => [...FIFTEEN]) as [
      number[],
      number[],
      number[],
      number[],
      number[],
    ];
    const { fifteens, transfers } = memberChipCalendar(
      {
        ...solved,
        fifteens: {
          free: 3,
          held: [
            ...query.weeks.map((week) => at(week, own)),
            at(18, after, 16),
            at(17, boost, null, 17),
          ],
          freehit: [[17, free]],
          wildcard: [[16, built]],
          wildcardBoost: [[18, boost]],
        },
      },
      fixtures(),
    )!.inputs;
    expect(fifteens.held(18, null, null)?.fifteen).toBe(own);
    expect(fifteens.held(18, 16, null)?.fifteen).toBe(after);
    expect(fifteens.held(17, null, 17)?.fifteen).toBe(boost);
    // A chip still to come changes nothing yet, and a way nobody solved is not there.
    expect(fifteens.held(17, 19, 18)?.fifteen).toBe(own);
    expect(fifteens.held(18, null, 17)).toBeUndefined();
    expect(fifteens.freehit(17)).toBe(free);
    expect(fifteens.rebuilt(16, null)).toEqual([built]);
    expect(fifteens.rebuilt(16, 18)).toEqual([built, boost]);
    expect(fifteens.rebuilt(17, null)).toEqual([]);
    expect([transfers.now, transfers.most]).toEqual([3, 5]);
  });

  it("prices the free transfers a plan ends with as the week's plan does", () => {
    const worth = (rules: object) =>
      memberChipCalendar(
        { ...solved, table: { ...table, rules: { ...table.rules, ...rules } } },
        fixtures(),
      )!.inputs.transfers.worth;
    expect([0, 1, 2, 5].map(worth({}))).toEqual([0, 0, 2.9, 2.9 + 2.48 + 2.11 + 1.65]);
    expect(worth({ banked_values_scaled: undefined })(5)).toBe(0);
  });

  it("reads a club with no match this week from its players' next match", () => {
    const blank = fixtures({ even: true });
    blank.gameweeks.find((week) => week.gameweek === 16)!.fixtures.pop();
    const idleQuery: CalendarQuery = {
      chips: ["3xc"],
      weeks: [16, 17, 18, 19],
      shares: { Gamma: [0, 1, 1, 1], Delta: [0, 1, 1, 1] },
      idle: ["Gamma", "Delta"],
    };
    // Gamma and Delta are worth nothing this week, and their next match what they were.
    const resting = {
      ...table,
      players: table.players.map((player) =>
        ["Gamma", "Delta"].includes(player.team)
          ? { ...player, expected_points: 0, next_match_expected_points: player.expected_points }
          : player,
      ),
    } as DevicePlanDocument;
    const way = wayTo(idleQuery);
    const { inputs } = memberChipCalendar(
      {
        table: resting,
        query: idleQuery,
        fifteens: {
          free: 1,
          held: idleQuery.weeks.map((week) => ({
            way: way(week, null, null),
            fifteen: FIFTEEN,
            paid: 0,
            left: 1,
          })),
          freehit: [],
          wildcard: [],
          wildcardBoost: [],
        },
      },
      blank,
    )!;
    const gamma = FIFTEEN.find((_, index) => index !== 8 && index % 3 === 1)!;
    expect([16, 17, 18, 19].map((week) => inputs.points(gamma, week))).toEqual([0, 4, 4, 4]);
    expect([16, 17].map((week) => inputs.forecast(gamma, week))).toEqual([0, 4]);
    // A club that plays now keeps this week's points, as before.
    expect([16, 17].map((week) => inputs.points(101, week))).toEqual([4, 4]);
    // The table's own shares of an idle club are of one match too.
    const rated = memberChipCalendar(
      {
        table: {
          ...resting,
          club_weeks: { gameweeks: [16, 17, 18, 19], clubs: { Gamma: { DEF: [0, 1.5, 1, 0.5] } } },
        } as DevicePlanDocument,
        query: idleQuery,
        fifteens: {
          free: 1,
          held: idleQuery.weeks.map((week) => ({
            way: way(week, null, null),
            fifteen: FIFTEEN,
            paid: 0,
            left: 1,
          })),
          freehit: [],
          wildcard: [],
          wildcardBoost: [],
        },
      },
      blank,
    )!;
    expect([16, 17, 18, 19].map((week) => rated.inputs.points(gamma, week))).toEqual([0, 6, 4, 2]);
  });

  it("is nothing without every one of its weeks, or with another season's fixtures", () => {
    const short = fixtures();
    short.gameweeks.pop();
    expect(memberChipCalendar(solved, short)).toBeNull();
    expect(memberChipCalendar(solved, { ...fixtures(), season: "2025-26" })).toBeNull();
    expect(memberChipCalendar(solved, null)).toBeNull();
  });
});

/** Gameweeks 19 to 38, one match a club but in the weeks `odd` names. */
function spring(odd: Record<number, Fixture[]> = {}): FixturesPayload {
  return {
    ...fixtures(),
    unscheduled_count: 0,
    gameweeks: Array.from({ length: 20 }, (_, index) => {
      const gameweek = 19 + index;
      return {
        gameweek,
        deadline_utc: new Date(Date.UTC(2027, 0, 1 + 7 * index)).toISOString(),
        fixtures: odd[gameweek] ?? [match(gameweek * 10, 0, 1), match(gameweek * 10 + 1, 2, 3)],
      };
    }),
  };
}
const BLANK = [match(1, 0, 1)];
const DOUBLE = [match(2, 0, 1), match(3, 2, 3), match(4, 0, 2)];
/** The second half's chips as they stand in `gameweek`. */
function second(
  gameweek: number,
  changed: Partial<Record<string, Partial<ChipWindowState>>> = {},
): Pick<EntrySquad, "chips" | "gameweek" | "season"> {
  const states = Object.fromEntries(
    ["wildcard", "freehit", "bboost", "3xc"].map((name) => [
      name,
      {
        first_half: { ...open(19), state: "expired" },
        second_half: { ...later, state: "available", ...changed[name] },
      },
    ]),
  );
  return { season: "2026-27", gameweek, chips: { known: true, gameweek, states } } as ReturnType<
    typeof second
  >;
}

describe("a second half's calendar", () => {
  const weeks = (gameweek: number, odd: Record<number, Fixture[]> = {}) =>
    calendarQuery(second(gameweek), spring(odd))?.weeks;
  const span = (first: number, last: number) =>
    Array.from({ length: last - first + 1 }, (_, index) => first + index);

  it("looks at the next five weeks from the half's first one", () => {
    expect(weeks(20)).toEqual(span(20, 24));
    expect(weeks(25)).toEqual(span(25, 29));
    expect(weeks(34)).toEqual(span(34, 38));
    expect(weeks(37)).toEqual(span(37, 38));
  });

  it("stops before a week the cups may change, until the fixture list shows it", () => {
    expect(weeks(27)).toEqual(span(27, 29));
    expect(weeks(27, { 30: BLANK })).toEqual(span(27, 31));
    // 32 has a free midweek for the matches of 30 and 33, so it may become a double one.
    expect(weeks(29, { 30: BLANK })).toEqual(span(29, 31));
    expect(weeks(31)).toEqual([31]);
    // Every weekend shown and every match dated: nothing is left to stop for.
    expect(weeks(31, { 30: BLANK, 33: BLANK })).toEqual(span(31, 34));
  });

  it("never ends between the Wildcard's week and the double one that week is for", () => {
    const shown = { 33: BLANK, 35: DOUBLE };
    // Five weeks take too many solves here, and four would weigh a Wildcard by its first one.
    expect(weeks(31, shown)).toEqual(span(31, 33));
    expect(weeks(32, shown)).toEqual(span(32, 35));
  });

  it("looks at fewer weeks where each of them needs solves of its own", () => {
    const solves = (gameweek: number, odd: Record<number, Fixture[]>) =>
      calendarSolves(calendarQuery(second(gameweek), spring(odd))!);
    const odd = { 30: BLANK, 33: BLANK };
    expect(weeks(29, odd)).toEqual(span(29, 32));
    expect(solves(29, odd)).toBeLessThanOrEqual(44);
    // At the season's end every chip needs a week, so four are the fewest four chips get.
    expect(weeks(34, { 36: DOUBLE, 37: BLANK })).toEqual(span(34, 37));
    const two = second(34, {
      wildcard: { state: "used", gameweek: 30 },
      freehit: { state: "used", gameweek: 33 },
    });
    expect(calendarQuery(two, spring({ 36: DOUBLE, 37: BLANK }))?.weeks).toEqual(span(34, 38));
  });

  it("is nothing in a season whose cup weeks are not known, but for its last weeks", () => {
    const another = (gameweek: number) =>
      calendarQuery({ ...second(gameweek), season: "2027-28" }, { ...spring(), season: "2027-28" });
    expect(another(22)).toBeNull();
    expect(another(34)?.weeks).toEqual(span(34, 38));
  });

  it("gives a Free Hit that has to wait no week before it opens", () => {
    const query = calendarQuery(second(20, { freehit: { state: "not_yet" } }), spring())!;
    expect(query.chips).toEqual(["wildcard", "freehit", "bboost", "3xc"]);
    expect(query.opens).toEqual({ freehit: 21 });
  });

  const own = { chips: ["bboost", "3xc"], weeks: span(20, 24) } as CalendarQuery;
  /** What the device solved over 20 to 24, with the fifteen each week ends with. */
  const solvedFor = (fifteen: (week: number) => number[] = () => FIFTEEN): SolvedCalendar => ({
    table: {
      ...table,
      gameweek: 20,
      players: [
        ...table.players,
        { ...table.players[0]!, id: 116, team: "Delta", position: "FWD", expected_points: 1 },
      ],
    },
    query: own,
    fifteens: {
      free: 1,
      held: own.weeks.flatMap((week) =>
        [null, ...own.weeks].map((bboost) => ({
          way: wayTo(own)(week, null, bboost),
          fifteen: fifteen(week),
          paid: 0,
          left: 1,
        })),
      ),
      freehit: [],
      wildcard: [],
      wildcardBoost: [],
    },
  });

  it("keeps a chip for a later week and says what is special about the weeks", () => {
    // Alpha plays twice in 27, and the captain is his.
    const calendar = memberChipCalendar(solvedFor(), spring({ 22: BLANK, 27: DOUBLE }))!;
    expect(calendar.second).toBe(true);
    expect(calendar.weeks.map(({ gameweek }) => gameweek)).toEqual(span(20, 38));
    const special = calendar.weeks.filter((week) => week.twice || week.blank || week.expected);
    expect(
      special.map(({ gameweek, twice, blank, expected }) => [gameweek, twice, blank, expected]),
    ).toEqual([
      [22, 0, 2, null],
      [27, 2, 0, null],
      [30, 0, 0, "blank"],
      [32, 0, 0, "double"],
      [33, 0, 0, "blank"],
      [35, 0, 0, "double"],
      [36, 0, 0, "double"],
    ]);
    // His club plays twice in 27: that is the captain's best week left.
    expect(calendar.inputs.kept?.bboost).toEqual([{ gameweek: 36, worth: 20 }]);
    expect(calendar.inputs.kept?.["3xc"]).toContainEqual({ gameweek: 27, worth: 14 });
    expect(calendar.best).toEqual({ bboost: 36, "3xc": 27 });
  });

  it("still counts on a captain the weeks on the way would sell", () => {
    // Sold for 24, where his club has no match, and back in every week after it.
    const sold = solvedFor((week) => FIFTEEN.map((id) => (id === 109 && week === 24 ? 116 : id)));
    const later = memberChipCalendar(sold, spring({ 24: BLANK, 27: DOUBLE }))!.inputs.kept!["3xc"]!;
    expect(later.map(({ gameweek }) => gameweek)).toContain(27);
    expect(Math.max(...later.map(({ worth }) => worth))).toBe(14);
    // Twelve points in 27 against six in any other week, the same hope added to each.
    const [best, other] = [27, 25].map((week) => later.find((one) => one.gameweek === week)!.worth);
    expect(best! - other!).toBe(6);
  });
});
