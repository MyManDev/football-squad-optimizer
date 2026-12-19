/**
 * The chip calendar page and the line on the decision page, drawn from a calendar the test
 * states: four weeks, flat points, and fifteens that make each chip's gain a round number.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { mockEntrySquadEnvelopes } from "../../../fixtures/league";
import { claimIn, forgetIdentity, withLeague } from "../../../testSupport/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import type { Language } from "../../../i18n/messages";
import { AS_A_CHANCE } from "../../../testSupport/honesty";
import type { Fixture, FixturesPayload } from "../../fixtures/types";
import { CHIP_NAMES, type ChipName } from "../chipShape";
import { wayTo, type CalendarQuery } from "../device/chipCalendar/fifteens";
import type { SolvedCalendar } from "../device/chipCalendar/member";
import type { DevicePlan, DevicePlanPhase } from "../device/useDevicePlan";
import type { DevicePlanDocument } from "../device/types";
import type { ChipWindowState, EntrySquad } from "../types";
import { ChipCalendarPage } from "./ChipCalendarPage";
import { CHIP_CALENDAR_COPY } from "./chipCalendarCopy";
import { reminderStore, sharedPageBrowser } from "../../reminder/reminderStore";
import { WeekChipLine } from "./WeekChipLine";

afterEach(cleanup);

const WEEKS = [16, 17, 18, 19];
const copy = CHIP_CALENDAR_COPY.tr;

function squad(states: Partial<Record<ChipName, number | "held">>): EntrySquad {
  const window = (state: number | "held" | undefined): ChipWindowState => ({
    state: state === "held" ? "available" : "used",
    gameweek: state === "held" ? null : (state ?? 3),
    start_event: 1,
    stop_event: 19,
  });
  return {
    ...mockEntrySquadEnvelopes[35249001]!.payload,
    gameweek: 16,
    chips: {
      known: true,
      gameweek: 16,
      states: Object.fromEntries(
        CHIP_NAMES.map((name) => [
          name,
          {
            first_half: window(states[name]),
            second_half: { state: "not_yet", gameweek: null, start_event: 20, stop_event: 38 },
          },
        ]),
      ),
    } as EntrySquad["chips"],
  };
}

const team = (id: number) => ({ team_id: id, name: `Club ${id}`, short_name: `C${id}` });
const match = (id: number, home: number, away: number): Fixture => ({
  fixture_id: id,
  kickoff_utc: null,
  home: team(home),
  away: team(away),
  finished: false,
  home_score: null,
  away_score: null,
});
/** One match a club every week, and a second one for Club 1, the captain's, in gameweek 18. */
const fixtures: FixturesPayload = {
  season: "2026-27",
  source_snapshot_id: "capture",
  captured_at_utc: "2026-12-17T02:00:00Z",
  current_gameweek: 16,
  unscheduled_count: 0,
  gameweeks: WEEKS.map((gameweek, index) => ({
    gameweek,
    deadline_utc: ["2026-12-19T11:00", "2026-12-26T11:00", "2026-12-29T18:00", "2027-01-01T18:30"][
      index
    ]!.concat(":00Z"),
    fixtures: [
      match(gameweek * 10, 1, 2),
      match(gameweek * 10 + 1, 3, 4),
      match(gameweek * 10 + 2, 5, 6),
      ...(gameweek === 18 ? [match(189, 5, 1)] : []),
    ],
  })),
};

const SHAPE = ["GK", "DEF", "DEF", "DEF", "MID", "MID", "MID", "MID", "FWD", "FWD", "FWD"];
const BENCH = ["GK", "DEF", "DEF", "MID"];
const OWN = Array.from({ length: 15 }, (_, index) => 101 + index);
/** The captain, Club 1's, is worth 8; the other starters 4 and the bench 2.5 each. */
const table = {
  season: "2026-27",
  gameweek: 16,
  rules: { max_free_transfers: 5, expected_points_scale: 1000 },
  players: OWN.map((id, index) => ({
    id,
    team: index === 8 ? "Club 1" : `Club ${2 + (index % 3)}`,
    position: [...SHAPE, ...BENCH][index]!,
    expected_points: index === 8 ? 8 : index < 11 ? 4 : 2.5,
  })),
} as unknown as DevicePlanDocument;

function solved(chips: ChipName[], weeks = WEEKS): SolvedCalendar {
  const query: CalendarQuery = {
    chips,
    weeks,
    // Club 1, the captain's, plays twice in 18 (`fixtures`).
    shares: { "Club 1": weeks.map((week) => (week === 18 ? 2 : 1)) },
  };
  const way = wayTo(query);
  const played = [null, ...weeks];
  const ways = played.flatMap((freehit) =>
    played.flatMap((bboost) => weeks.map((week) => way(week, freehit, bboost))),
  );
  const each = weeks.map((week): [number, number[]] => [week, OWN]);
  return {
    table,
    query,
    fifteens: {
      free: 1,
      held: [...new Set(ways)].map((one) => ({ way: one, fifteen: OWN, paid: 0, left: 1 })),
      freehit: each,
      wildcard: each,
      wildcardBoost: each,
    },
  };
}

function device(state: DevicePlanPhase, available = true): DevicePlan & { run: () => void } {
  return { available, state, run: vi.fn(), reset: vi.fn() };
}
const done = (calendar: SolvedCalendar | null): DevicePlanPhase => ({
  phase: "done",
  envelope: {} as never,
  calendar,
});

function show(
  own: EntrySquad,
  plan: DevicePlan,
  {
    language = "tr",
    closed = false,
    list = fixtures,
  }: { language?: Language; closed?: boolean; list?: FixturesPayload } = {},
) {
  return render(page(own, plan, language, closed, list));
}

const page = (
  own: EntrySquad,
  plan: DevicePlan,
  language: Language = "tr",
  closed = false,
  list = fixtures,
) => (
  <QueryClientProvider client={new QueryClient()}>
    <LanguageProvider initialLanguage={language}>
      {withLeague(
        <ChipCalendarPage
          squad={own}
          device={plan}
          table={undefined}
          fixtures={list}
          closed={closed}
        />,
      )}
    </LanguageProvider>
  </QueryClientProvider>
);

/** The chips listed with no week beside them. */
const left = () =>
  within(screen.getByRole("region", { name: new RegExp(`^(${copy.left}|Chips Left)$`) }))
    .getAllByRole("listitem")
    .map((item) => item.textContent);
const line = (chip: ChipName) => document.querySelector<HTMLElement>(`[data-chip="${chip}"]`)!;
const reads = (chip: ChipName) => ({
  week: line(chip).dataset.gameweek,
  text: line(chip).textContent,
});
const move = (chip: string, gameweek: number) =>
  fireEvent.click(screen.getByRole("button", { name: copy.moveTo(chip, gameweek) }));

describe("the chip calendar page", () => {
  it("names a week for each held chip, with what it adds and the next best week", () => {
    const { container } = show(
      squad({ bboost: "held", "3xc": "held", wildcard: 2, freehit: 9 }),
      device(done(solved(["bboost", "3xc"]))),
    );
    expect(screen.getByRole("heading", { name: copy.title })).toBeInTheDocument();
    // The captain plays twice in 18: tripled there he adds 16, not 8.
    expect(reads("3xc").week).toBe("18");
    expect(line("3xc")).toHaveTextContent("+16,0");
    expect(line("3xc")).toHaveTextContent("29 Ara Sal");
    // The bench is worth 10 in every week: the first, and any other is as good.
    expect(reads("bboost").week).toBe("16");
    expect(line("bboost")).toHaveTextContent("+10,0");
    expect(line("bboost")).toHaveTextContent(copy.orElse(17, null));
    // A second week eight points worse is not a choice, so it is not named.
    expect(line("3xc")).not.toHaveTextContent("ya da");
    expect(container.textContent).not.toMatch(AS_A_CHANCE);
  });

  it("moves a chip with its arrows, says what that costs and goes back", () => {
    show(squad({ bboost: "held", "3xc": "held" }), device(done(solved(["bboost", "3xc"]))));
    expect(screen.queryByText(/puan geride/)).toBeNull();
    move("Triple Captain", 17);
    expect(reads("3xc").week).toBe("17");
    expect(screen.getByRole("status")).toHaveTextContent(copy.behind("8,0"));
    // Back where the calendar put it, its best week is named again beside this one.
    fireEvent.click(screen.getByRole("button", { name: copy.backToBest }));
    expect(reads("3xc").week).toBe("18");
    expect(screen.queryByText(/puan geride/)).toBeNull();
  });

  it("gives a chip's week to the one moved onto it, and back once that one has gone on", () => {
    show(squad({ bboost: "held", "3xc": "held" }), device(done(solved(["bboost", "3xc"]))));
    move("Bench Boost", 17);
    move("Bench Boost", 18);
    expect(reads("bboost").week).toBe("18");
    // The best week left to the captain: they are all the same but the one he lost.
    expect(reads("3xc").week).toBe("16");
    move("Bench Boost", 19);
    expect([reads("bboost").week, reads("3xc").week]).toEqual(["19", "18"]);
    // A chip put somewhere by hand stays there while another is moved.
    move("Triple Captain", 17);
    move("Bench Boost", 18);
    expect([reads("bboost").week, reads("3xc").week]).toEqual(["18", "17"]);
  });

  it("keeps the arrows inside the weeks there are", () => {
    show(squad({ bboost: "held" }), device(done(solved(["bboost"]))));
    const [before, after] = within(line("bboost")).getAllByRole("button", { hidden: true });
    expect(before).toBeDisabled();
    expect(after).toBeEnabled();
  });

  it("says when no week is left for a chip", () => {
    show(squad({ bboost: "held", "3xc": "held" }), device(done(solved(["bboost", "3xc"], [19]))));
    // One week for two chips: the bench is worth more than the captain there.
    expect(reads("bboost").week).toBe("19");
    expect(line("3xc")).toHaveTextContent(copy.noWeek);
    expect(reads("3xc").week).toBeUndefined();
  });

  it("starts the device once as it opens, and shows how far it has come", async () => {
    const idle = device({ phase: "idle" });
    const { rerender } = show(squad({ bboost: "held" }), idle);
    expect(idle.run).toHaveBeenCalledOnce();
    expect(screen.getByRole("progressbar", { name: copy.working })).toHaveAttribute(
      "aria-valuenow",
      "0",
    );
    const solving = device({
      phase: "solving",
      progress: { step: "plan", done: 2, total: 5 },
    });
    rerender(page(squad({ bboost: "held" }), solving));
    await waitFor(() =>
      expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "40"),
    );
    expect(solving.run).not.toHaveBeenCalled();
  });

  it.each<[string, DevicePlanPhase]>([
    ["the run failed", { phase: "failed" }],
    ["its calendar did not arrive", done(null)],
  ])("offers to try again when %s", (_, state) => {
    const plan = device(state);
    show(squad({ bboost: "held" }), plan);
    expect(screen.getByRole("status")).toHaveTextContent(copy.failed);
    fireEvent.click(screen.getByRole("button", { name: copy.retry }));
    expect(plan.run).toHaveBeenCalledOnce();
  });

  it("lists the chips already played in the order of their weeks, and asks for nothing more", () => {
    const plan = device({ phase: "idle" });
    show(squad({ bboost: 4, "3xc": 7, wildcard: 11, freehit: 15 }), plan);
    const played = screen.getByRole("region", { name: copy.playedTitle });
    expect(
      within(played)
        .getAllByRole("listitem")
        .map((item) => item.firstChild?.textContent),
    ).toEqual([
      "Bench Boost, 4. hafta",
      "Triple Captain, 7. hafta",
      "Wildcard, 11. hafta",
      "Free Hit, 15. hafta",
    ]);
    expect(plan.run).not.toHaveBeenCalled();
    expect(document.querySelector("[data-chip-calendar]")).toBeNull();
  });

  it("waits for the next week once the deadline has passed, and keeps the chips in sight", () => {
    const plan = device({ phase: "idle" });
    show(squad({ bboost: "held" }), plan, { closed: true, language: "en" });
    expect(screen.getByText(CHIP_CALENDAR_COPY.en.closed(17))).toBeInTheDocument();
    expect(left()).toEqual(["Bench Boost"]);
    expect(plan.run).not.toHaveBeenCalled();
  });

  it("promises no calendar for a week it will not have one in", () => {
    const own = { ...squad({ bboost: "held" }), gameweek: 19 };
    const after = { ...own, chips: { ...own.chips!, gameweek: 19 } };
    // The fixture list ends with gameweek 19 here, so nothing can be placed after it.
    show(after, device({ phase: "idle" }), { closed: true });
    expect(screen.queryByText(copy.closed(20))).toBeNull();
    // What is left is the second set, whole: the Bench Boost not played by then is lost.
    expect(left()).toEqual(["Wildcard", "Free Hit", "Bench Boost", "Triple Captain"]);
    cleanup();
    // With the second half's weeks in it, their calendar comes with the half.
    show(after, device({ phase: "idle" }), { closed: true, list: spring });
    expect(screen.getByText(copy.closed(20))).toBeInTheDocument();
  });

  it("lists the chips the half still holds, whether or not one can be played this week", () => {
    const late = (
      gameweek: number,
      second: Partial<Record<ChipName, Partial<ChipWindowState>>>,
    ) => {
      const own = { ...squad({ freehit: 19 }), gameweek };
      const states = Object.fromEntries(
        CHIP_NAMES.map((name) => [
          name,
          {
            ...own.chips!.states[name],
            second_half: {
              state: "available",
              gameweek: null,
              start_event: 20,
              stop_event: 38,
              ...second[name],
            },
          },
        ]),
      );
      return { ...own, chips: { ...own.chips!, gameweek, states } } as EntrySquad;
    };
    // The week after a Free Hit has none to play, and the second one is still the member's.
    show(late(20, { freehit: { state: "not_yet" } }), device({ phase: "idle" }));
    expect(left()).toEqual(["Wildcard", "Free Hit", "Bench Boost", "Triple Captain"]);
    cleanup();
    // The season's last deadline leaves nothing to play.
    show(late(38, {}), device({ phase: "idle" }), { closed: true });
    expect(screen.queryByRole("region", { name: copy.left })).toBeNull();
  });

  it("lists the chips alone while it cannot place them", () => {
    const own = squad({ bboost: "held", "3xc": "held" });
    // The device has no inputs for this member; nothing is started and nothing is empty.
    const plan = device({ phase: "idle" }, false);
    show(own, plan);
    expect(left()).toEqual(["Bench Boost", "Triple Captain"]);
    expect(plan.run).not.toHaveBeenCalled();
    cleanup();
    // Four gameweeks is not five more: from 14 the last week is out of the calendar's reach.
    const early = { ...own, gameweek: 14, chips: { ...own.chips!, gameweek: 14 } };
    show(early, device({ phase: "idle" }));
    expect(left()).toEqual(["Bench Boost", "Triple Captain"]);
  });
});

/** Gameweeks 20 to 38, one match a club: the cups' weeks are not in the list yet. */
const spring: FixturesPayload = {
  ...fixtures,
  gameweeks: Array.from({ length: 19 }, (_, index) => ({
    gameweek: 20 + index,
    deadline_utc: new Date(Date.UTC(2027, 0, 5 + 7 * index, 18)).toISOString(),
    fixtures: [
      match(2000 + 10 * index, 1, 2),
      match(2001 + 10 * index, 3, 4),
      match(2002 + 10 * index, 5, 6),
    ],
  })),
};

describe("the chip calendar of a season's second half", () => {
  const NEXT = [20, 21, 22, 23, 24];
  const second = (): EntrySquad => {
    const own = squad({});
    const states = Object.fromEntries(
      CHIP_NAMES.map((name) => [
        name,
        {
          ...own.chips!.states[name],
          second_half: { state: "available", gameweek: null, start_event: 20, stop_event: 38 },
        },
      ]),
    );
    return { ...own, gameweek: 20, chips: { known: true, gameweek: 20, states } } as EntrySquad;
  };
  const open = (chips: ChipName[], language: Language = "tr", list = spring) => {
    const { table: own, query, fifteens } = solved(chips, NEXT);
    const calendar = { table: { ...own, gameweek: 20 }, query: { ...query, shares: {} }, fifteens };
    return show(second(), device(done(calendar)), { language, list });
  };
  const weeks = () =>
    within(screen.getByRole("list", { name: copy.weeks })).getAllByRole("listitem");

  it("keeps each chip for the week it waits for, and says what that week is", () => {
    open([...CHIP_NAMES]);
    // Every week is worth the same to the captain here, so he takes the first one after these.
    expect(CHIP_NAMES.map((chip) => reads(chip).week)).toEqual(["34", "33", "36", "25"]);
    // A round number: what a chip brings in a week that far is not known to a tenth.
    expect(line("bboost")).toHaveTextContent("+20");
    expect(line("bboost")).not.toHaveTextContent("+20,0");
    expect(line("bboost")).toHaveTextContent("çift hafta olabilir");
    expect(line("freehit")).toHaveTextContent("boş hafta bekleniyor");
    expect(line("3xc")).toHaveTextContent("+14");
  });

  it("moves a kept chip into the next five weeks and back with the same arrows", () => {
    open(["bboost"]);
    move("Bench Boost", 24);
    expect(reads("bboost").week).toBe("24");
    expect(line("bboost")).toHaveTextContent("+10,0");
    expect(screen.getByRole("status")).toHaveTextContent(copy.behind("10,0"));
    move("Bench Boost", 36);
    expect(screen.queryByText(/puan geride/)).toBeNull();
  });

  it("walks a chip over another's later week, which that one has back", () => {
    // Club 1, the captain's, plays twice in 36 and 37: one for him, one for the bench.
    const list: FixturesPayload = {
      ...spring,
      gameweeks: spring.gameweeks.map((week) =>
        week.gameweek === 36 || week.gameweek === 37
          ? { ...week, fixtures: [...week.fixtures, match(week.gameweek, 1, 4)] }
          : week,
      ),
    };
    open(["bboost", "3xc"], "tr", list);
    const places = () => [reads("3xc").week, reads("bboost").week];
    expect(places()).toEqual(["37", "36"]);
    move("Triple Captain", 36);
    expect(places()).toEqual(["36", "20"]);
    move("Triple Captain", 27);
    expect(places()).toEqual(["27", "36"]);
  });

  it("shows the next five weeks, and the rest of the season on a tap", () => {
    open(["bboost"]);
    expect(weeks().map((week) => week.dataset.gameweek)).toEqual(NEXT.map(String));
    const more = screen.getByRole("button", { name: copy.laterWeeks });
    expect(more).toHaveAttribute("aria-expanded", "false");
    fireEvent.click(more);
    expect(more).toHaveAttribute("aria-expanded", "true");
    expect(weeks()).toHaveLength(19);
    const at = (gameweek: number) =>
      weeks().find((week) => week.dataset.gameweek === String(gameweek))!;
    expect(at(36)).toHaveTextContent("BB");
    expect(at(36)).toHaveTextContent("çift olabilir");
    expect(at(30)).toHaveTextContent("boş");
    expect([30, 31].map((gameweek) => at(gameweek).dataset.special)).toEqual([
      "expected",
      undefined,
    ]);
    fireEvent.click(more);
    expect(weeks()).toHaveLength(5);
  });

  it("stays the lines alone in the first half, whose weeks are few", () => {
    show(squad({ bboost: "held" }), device(done(solved(["bboost"]))));
    expect(screen.queryByRole("list", { name: copy.weeks })).toBeNull();
    // Club 1 plays twice in 18, and only a second half's calendar speaks of it.
    move("Bench Boost", 17);
    move("Bench Boost", 18);
    expect(line("bboost")).not.toHaveTextContent("çift");
  });

  it("speaks English too", () => {
    open(["bboost"], "en");
    expect(line("bboost")).toHaveTextContent("may be a double gameweek");
  });
});

describe("the chip line on the decision page", () => {
  function showLine(calendar: SolvedCalendar | null) {
    return render(
      <LanguageProvider initialLanguage="tr">
        <MemoryRouter initialEntries={["/league/1/members/2"]}>
          {withLeague(
            <WeekChipLine
              entryId={35249001}
              solved={calendar}
              fixtures={fixtures}
              calendarAddress="/league/1/members/2/chips"
            />,
          )}
        </MemoryRouter>
      </LanguageProvider>,
    );
  }

  it("names the chip to play now, its plan and the way to the calendar", () => {
    const { container } = showLine(solved(["bboost", "3xc"]));
    expect(container).toHaveTextContent("Bench Boostbu hafta oyna, +10,0 puan");
    expect(screen.getByRole("link", { name: copy.playNow })).toHaveAttribute(
      "href",
      "/league/1/members/2?chip=bboost",
    );
    expect(screen.getByRole("link", { name: new RegExp(copy.title) })).toHaveAttribute(
      "href",
      "/league/1/members/2/chips",
    );
  });

  it("says how far a Wildcard's number reaches, since the plan beside it is one week's", () => {
    const { container } = showLine(solved(["wildcard"]));
    expect(container).toHaveTextContent(/bu hafta oyna, 19\. haftaya kadar \+?0,0 puan/);
  });

  it("names the next chip and its week when none is played now", () => {
    const { container } = showLine(solved(["3xc"]));
    expect(container).toHaveTextContent(`${copy.nothingNow}, ${copy.next("Triple Captain", 18)}`);
    expect(screen.queryByRole("link", { name: copy.playNow })).toBeNull();
  });

  it("draws nothing without a calendar", () => {
    expect(showLine(null).container).toBeEmptyDOMElement();
  });
});

describe("the chip the reminder names", () => {
  const tell = vi.spyOn(reminderStore(sharedPageBrowser()), "tell");
  beforeEach(() => {
    forgetIdentity();
    tell.mockClear();
  });
  const open = (entryId: number, calendar: SolvedCalendar) =>
    render(
      <LanguageProvider initialLanguage="tr">
        <MemoryRouter>
          {withLeague(
            <WeekChipLine
              entryId={entryId}
              solved={calendar}
              fixtures={fixtures}
              calendarAddress="/chips"
            />,
          )}
        </MemoryRouter>
      </LanguageProvider>,
    );

  it("is the one the visitor's own calendar plays this week, or none", () => {
    claimIn(35249001);
    open(35249001, solved(["bboost", "3xc"]));
    const target = { leagueId: 352490, entryId: 35249001, language: "tr" };
    expect(tell).toHaveBeenCalledExactlyOnceWith(target, { gameweek: 16, name: "bboost" });
    cleanup();
    // Its week is 18, where the captain plays twice.
    open(35249001, solved(["3xc"]));
    expect(tell).toHaveBeenLastCalledWith(target, null);
  });

  it("is never somebody else's", () => {
    claimIn(35249002);
    open(35249001, solved(["bboost"]));
    expect(tell).not.toHaveBeenCalled();
  });
});
