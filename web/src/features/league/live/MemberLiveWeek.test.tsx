import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { mockEntrySquadEnvelopes } from "../../../fixtures/league";
import {
  exampleBundle,
  exampleCalendar,
  exampleMember,
  exampleTable,
  forwardedLive,
  type LiveExample,
} from "../../../fixtures/forwarder";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { withLeague } from "../../../testSupport/league";
import { AS_A_CAVEAT, AS_A_CHANCE } from "../../../testSupport/honesty";
import { testFixtures, testPicks, testWeek } from "../../../testSupport/liveWeek";
import { createForwarderClient, type ForwarderClient } from "../forwarder/client";
import type { FplEntryBundle } from "../forwarder/documents";
import { MemberLiveWeek, MemberLiveWeekView } from "./MemberLiveWeek";
import { NO_PLACE } from "./liveCardPlace";
import { memberLiveScore, type MemberLiveScore } from "./memberLiveScore";
import type { MemberLive, MemberLiveDependencies } from "./useMemberLiveScore";

afterEach(() => {
  cleanup();
  vi.useRealTimers();
});

/** A week the page has read and draws, with nothing more on its way. */
const drawn = (shown: MemberLiveScore): MemberLive => ({
  shown,
  firstReading: false,
  refreshing: false,
  reading: false,
  refresh: () => {},
  moments: null,
  matches: null,
  start: 1,
});

const ENTRY = 35249001;
const SQUAD = mockEntrySquadEnvelopes[ENTRY]!.payload;
const WEEK = SQUAD.gameweek;
const SEASON = SQUAD.season;
const CAPTURE = SQUAD.source_snapshot_id!;
const CALENDAR = exampleCalendar({
  season: SEASON,
  gameweek: WEEK,
  deadline: "2026-08-21T17:30:00Z",
});
const TABLE = exampleTable({ season: SEASON, gameweek: WEEK, capture: CAPTURE });
const MEMBER = exampleMember(ENTRY, WEEK);
const BUNDLE = exampleBundle(ENTRY, WEEK, MEMBER);

/** The forwarder's answers, in the order they are asked, and the reads made. */
function forwarderAnswering(
  bundle: Awaited<ReturnType<ForwarderClient["entryBundle"]>>,
  ...lives: Awaited<ReturnType<ForwarderClient["liveWeek"]>>[]
) {
  const queue = [...lives];
  return {
    entryBundle: vi.fn<ForwarderClient["entryBundle"]>(async () => bundle),
    liveWeek: vi.fn<ForwarderClient["liveWeek"]>(async () => queue.shift() ?? queue.at(-1)!),
  };
}

const okBundle = (document: FplEntryBundle = BUNDLE) =>
  ({ ok: true, document, copy: "miss" }) as const;
const okLive = (name: LiveExample) =>
  ({ ok: true, document: forwardedLive(name, WEEK), copy: "miss" }) as const;

const tableLoader = () =>
  vi.fn<NonNullable<MemberLiveDependencies["loadTable"]>>(async () => ({
    contract_version: "provisional_league_ui_v1",
    generated_at_utc: "2026-08-21T07:00:00Z",
    source_kind: "live",
    payload: TABLE,
  }));

function show(dependencies: MemberLiveDependencies, language: "tr" | "en" = "tr") {
  return render(
    <LanguageProvider initialLanguage={language}>
      {withLeague(<MemberLiveWeek squad={SQUAD} fixtures={CALENDAR} dependencies={dependencies} />)}
    </LanguageProvider>,
  );
}

const expected = (name: LiveExample) => {
  const result = memberLiveScore({
    live: forwardedLive(name, WEEK),
    member: MEMBER,
    table: TABLE,
    fixtures: CALENDAR,
  });
  if (!result.ok) throw new Error(result.reason);
  return result.live.score;
};

// The net's own figure: its label is the plain points word once FPL has finished its matches.
const net = () => document.querySelector("[data-live-total]");

it("reads and refreshes through the real opt-in client without extra live requests", async () => {
  const live = forwardedLive("in_progress", WEEK);
  const fixture = live.fixtures.find((row) => !row.finished)!;
  const scorer = live.elements.find(
    (row) => MEMBER.pick_order.includes(row.element_id) && row.minutes > 0,
  )!;
  let goals = 0;
  let minute = 0;
  const transport = vi.fn(async (input: string) => {
    const document = input.includes("/bundle")
      ? BUNDLE
      : {
          contract_version: "week_matches_v1",
          week: {
            ...live,
            source_time: new Date(Date.parse(live.source_time) + minute * 60_000).toISOString(),
          },
          activity: {
            in_play_fixtures: [fixture.id],
            appearances: live.elements.map((row) => ({
              element_id: row.element_id,
              fixture_id: fixture.id,
              minutes: row.minutes,
              goals: row.element_id === scorer.element_id ? goals : 0,
              assists: 0,
            })),
          },
          matches: live.fixtures.map((row) => ({
            id: row.id,
            started: true,
            full_time: row.finished,
            minute: row.finished ? 90 : 30 + minute,
            home_score: row.finished ? 1 : goals,
            away_score: 0,
          })),
        };
    // The newest view: the activity view whole, with each match's score and minute.
    if (!input.includes("/bundle")) expect(input).toContain("?view=matches");
    return Response.json(document, { headers: { "x-squadopt-fpl": "1" } });
  });
  show({
    forwarder: createForwarderClient({ fetch: transport }),
    loadTable: tableLoader(),
  });
  await screen.findByText("Canlı puan", { exact: true });
  expect(transport).toHaveBeenCalledTimes(2);
  goals = 1;
  minute = 1;
  fireEvent.click(screen.getByRole("button", { name: "Yenile" }));
  await waitFor(() => expect(transport).toHaveBeenCalledTimes(3));
  minute = 2;
  fireEvent.click(screen.getByRole("button", { name: "Yenile" }));
  await waitFor(() => expect(transport).toHaveBeenCalledTimes(4));
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Yenile" })).not.toHaveAttribute("aria-disabled"),
  );
});

it("reads the activity view when the matches view cannot be read", async () => {
  const live = forwardedLive("in_progress", WEEK);
  const asked: string[] = [];
  const transport = vi.fn(async (input: string) => {
    if (!input.includes("/bundle")) asked.push(input.slice(input.indexOf("/live/")));
    // Every view answered with the activity document: the matches view's own is unreadable.
    const document = input.includes("/bundle")
      ? BUNDLE
      : { contract_version: "week_activity_v1", week: live, activity: null };
    return Response.json(document, { headers: { "x-squadopt-fpl": "1" } });
  });
  show({ forwarder: createForwarderClient({ fetch: transport }), loadTable: tableLoader() });
  await screen.findByText("Canlı puan", { exact: true });
  expect(asked).toEqual([`/live/${WEEK}?view=matches`, `/live/${WEEK}?view=activity`]);
});

it.each(["rate_limited", "network"] as const)(
  "does not ask the activity view after a matches view refused as %s, which it would wait on too",
  async (reason) => {
    const forwarder = {
      ...forwarderAnswering(okBundle(), okLive("in_progress")),
      liveMatches: vi.fn(async () => ({ ok: false, reason }) as const),
      liveActivity: vi.fn(async () => ({ ok: false, reason: "not_found" }) as const),
    };
    show({ forwarder, loadTable: tableLoader() });
    await waitFor(() => expect(forwarder.liveMatches).toHaveBeenCalledTimes(1));
    await new Promise((resolve) => setTimeout(resolve, 50));
    expect(forwarder.liveActivity).not.toHaveBeenCalled();
    expect(forwarder.liveWeek).not.toHaveBeenCalled();
  },
);

it("asks the activity view, then the plain route, where an older Worker has no matches view", async () => {
  const forwarder = {
    ...forwarderAnswering(okBundle(), okLive("in_progress")),
    liveMatches: vi.fn(async () => ({ ok: false, reason: "not_found" }) as const),
    liveActivity: vi.fn(async () => ({ ok: false, reason: "not_found" }) as const),
  };
  show({ forwarder, loadTable: tableLoader() });
  await screen.findByText("Canlı puan", { exact: true });
  expect(forwarder.liveMatches).toHaveBeenCalledTimes(1);
  expect(forwarder.liveActivity).toHaveBeenCalledTimes(1);
  expect(forwarder.liveWeek).toHaveBeenCalledTimes(1);
});

it("uses the original score route when an older Worker has no activity view", async () => {
  const forwarder = {
    ...forwarderAnswering(okBundle(), okLive("in_progress")),
    liveActivity: vi.fn(async () => ({ ok: false, reason: "not_found" }) as const),
  };
  show({ forwarder, loadTable: tableLoader() });
  await screen.findByText("Canlı puan", { exact: true });
  expect(forwarder.liveActivity).toHaveBeenCalledTimes(1);
  expect(forwarder.liveWeek).toHaveBeenCalledTimes(1);
});

it("does not replace a newer visible score with an older last-good refresh", async () => {
  const current = okLive("in_progress");
  const older = structuredClone(current);
  older.document.source_time = new Date(
    Date.parse(current.document.source_time) - 60_000,
  ).toISOString();
  older.document.elements.forEach((row) => {
    row.points = 0;
  });
  const forwarder = forwarderAnswering(okBundle(), current, older);
  const { container } = show({ forwarder, loadTable: tableLoader() });
  await screen.findByText("Canlı puan", { exact: true });
  const heldNet = net()?.textContent;
  fireEvent.click(screen.getByRole("button", { name: "Yenile" }));
  await waitFor(() => expect(forwarder.liveWeek).toHaveBeenCalledTimes(2));
  await waitFor(() =>
    expect(screen.getByRole("button", { name: "Yenile" })).not.toHaveAttribute("aria-disabled"),
  );
  expect(net()).toHaveTextContent(heldNet!);
  expect(container.querySelector("time")).toHaveAttribute("datetime", current.document.source_time);
});

describe.each(["tr", "en"] as const)("the member's live week in %s", (language) => {
  const liveWord = language === "tr" ? "Canlı puan" : "Live Points";
  const plainWord = language === "tr" ? "Puan" : "Points";

  it("shows a week in progress, read once on open", async () => {
    const forwarder = forwarderAnswering(okBundle(), okLive("in_progress"));
    const loadTable = tableLoader();
    const { container } = show({ forwarder, loadTable }, language);
    const score = expected("in_progress");
    expect(await screen.findByText(liveWord, { exact: true })).toBeInTheDocument();
    // Every match of the example is past its window, so all are over; FPL has finished one.
    expect(score.fixtures_finished).toBe(1);
    expect(container).toHaveTextContent(`${score.fixtures_total} / ${score.fixtures_total}`);
    // Past their windows but not all finished by FPL, the member's points are still live: a
    // figure without its bonus is never called the week's.
    expect(screen.getByText(liveWord, { exact: true })).toBeInTheDocument();
    expect(screen.queryByText(plainWord, { exact: true })).toBeNull();
    expect(container.querySelector("time")).toHaveAttribute("datetime", score.source_time);
    expect(screen.getByRole("heading", { level: 2 })).toHaveTextContent(String(WEEK));
    expect(container.textContent).not.toMatch(AS_A_CHANCE);
    expect(container.textContent).not.toMatch(AS_A_CAVEAT);
    // The bundle for the page's table gameweek, then its current week's live points.
    expect(forwarder.entryBundle).toHaveBeenCalledExactlyOnceWith(ENTRY, WEEK, expect.anything());
    expect(forwarder.liveWeek).toHaveBeenCalledExactlyOnceWith(MEMBER.gameweek, expect.anything());
    expect(loadTable).toHaveBeenCalledTimes(1);
  });

  it("shows a finished week under the plain points word", async () => {
    const forwarder = forwarderAnswering(okBundle(), okLive("finished"));
    const { container } = show({ forwarder, loadTable: tableLoader() }, language);
    const score = expected("finished");
    expect(await screen.findByText(plainWord, { exact: true })).toBeInTheDocument();
    expect(container).toHaveTextContent(`${score.fixtures_total} / ${score.fixtures_total}`);
    // FPL has finished every match of the member's clubs: the points are the week's own.
    const card = container.querySelector<HTMLElement>("[data-member-live-score]")!;
    expect(within(card).getByText(plainWord, { exact: true })).toBeInTheDocument();
    expect(within(card).queryByText(liveWord, { exact: true })).toBeNull();
  });

  it("calls the points the week's own while another club's match is on", () => {
    // FPL has finished the member's three matches; clubs 7 and 8, none of the member's, play.
    const result = memberLiveScore(
      testWeek({
        picks: testPicks().map((pick) => ({ ...pick, minutes: 90, points: 2 })),
        fixtures: [
          ...testFixtures().map((fixture) => ({ ...fixture, finished: true })),
          { id: 104, home: 7, away: 8, kickoff: "2026-11-21T20:00:00Z", finished: false },
        ],
        sourceTime: "2026-11-21T20:30:00Z",
      }),
    );
    if (!result.ok) throw new Error(result.reason);
    expect(result.live.score.bonus_confirmed).toBe(false);
    const { container } = render(
      <LanguageProvider initialLanguage={language}>
        <MemberLiveWeekView squad={SQUAD} live={drawn(result.live)} place={NO_PLACE} />
      </LanguageProvider>,
    );
    const card = container.querySelector<HTMLElement>("[data-member-live-score]")!;
    expect(within(card).getByText(plainWord, { exact: true })).toBeInTheDocument();
    expect(within(card).queryByText(liveWord, { exact: true })).toBeNull();
    expect(card.textContent).not.toMatch(/Bonus/);
  });
});

it("shows the scorer's net, and names no player", async () => {
  const forwarder = forwarderAnswering(okBundle(), okLive("finished"));
  const { container } = show({ forwarder, loadTable: tableLoader() });
  const score = expected("finished");
  await waitFor(() => expect(net()).toHaveTextContent(new RegExp(`^${score.net}$`)));
  expect(score.autosubs.length).toBeGreaterThan(0);
  expect(container.textContent).not.toMatch(/Player \d/);
});

describe("no card when the source does not answer", () => {
  /** The site's own client over a transport that answers every route with `answer`. */
  const client = (answer: () => Response) => createForwarderClient({ fetch: async () => answer() });
  const marked = (status: number, error: string) => () =>
    new Response(JSON.stringify({ error }), {
      status,
      headers: { "content-type": "application/json", "x-squadopt-fpl": "1" },
    });
  const shell = () =>
    new Response("<!doctype html><html></html>", {
      status: 200,
      headers: { "content-type": "text/html" },
    });

  it.each([
    ["the forwarder's 404", marked(404, "not_found")],
    ["an entry FPL does not have", marked(404, "entry_not_found")],
    ["the forwarder's 503", marked(503, "upstream_unavailable")],
    ["the site's HTML shell, at 200", shell],
  ])("for %s", async (_, answer) => {
    const forwarder = client(answer);
    const read = vi.spyOn(forwarder, "entryBundle");
    const live = vi.spyOn(forwarder, "liveWeek");
    const loadTable = tableLoader();
    const { container } = show({ forwarder, loadTable });
    await waitFor(() => expect(read).toHaveBeenCalledTimes(1));
    await read.mock.results[0]!.value;
    expect(container).toBeEmptyDOMElement();
    // Without a bundle nothing more is asked: no live points, no table.
    expect(live).not.toHaveBeenCalled();
    expect(loadTable).not.toHaveBeenCalled();
  });

  it("for a live week the forwarder does not answer", async () => {
    const forwarder = forwarderAnswering(okBundle(), { ok: false, reason: "upstream_unavailable" });
    const { container } = show({ forwarder, loadTable: tableLoader() });
    await waitFor(() => expect(forwarder.liveWeek).toHaveBeenCalledTimes(1));
    await forwarder.liveWeek.mock.results[0]!.value;
    expect(container).toBeEmptyDOMElement();
  });

  it("for a bundle without a current week", async () => {
    const forwarder = forwarderAnswering(okBundle({ ...BUNDLE, current_week: null }));
    const { container } = show({ forwarder, loadTable: tableLoader() });
    await waitFor(() => expect(forwarder.entryBundle).toHaveBeenCalledTimes(1));
    await forwarder.entryBundle.mock.results[0]!.value;
    expect(container).toBeEmptyDOMElement();
    expect(forwarder.liveWeek).not.toHaveBeenCalled();
  });

  it("for a table that cannot be read", async () => {
    const forwarder = forwarderAnswering(okBundle(), okLive("in_progress"));
    const loadTable = vi.fn<NonNullable<MemberLiveDependencies["loadTable"]>>(async () => {
      throw new Error("missing");
    });
    const { container } = show({ forwarder, loadTable });
    await waitFor(() => expect(loadTable).toHaveBeenCalledTimes(1));
    await Promise.allSettled([loadTable.mock.results[0]!.value]);
    await forwarder.liveWeek.mock.results[0]!.value;
    expect(container).toBeEmptyDOMElement();
  });
});

describe("refresh", () => {
  it("reads the live points again on the member's press, and only then", async () => {
    const forwarder = forwarderAnswering(okBundle(), okLive("in_progress"), okLive("finished"));
    const loadTable = tableLoader();
    show({ forwarder, loadTable });
    await screen.findByText("Canlı puan", { exact: true });
    // No timer reads it again.
    vi.useFakeTimers();
    vi.advanceTimersByTime(30 * 60_000);
    vi.useRealTimers();
    expect(forwarder.liveWeek).toHaveBeenCalledTimes(1);

    fireEvent.click(screen.getByRole("button", { name: "Yenile" }));
    expect(screen.getByRole("button", { name: "Yenileniyor" })).toHaveAttribute(
      "aria-disabled",
      "true",
    );
    expect(await screen.findByText("Puan", { exact: true })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Yenile" })).not.toHaveAttribute("aria-disabled");
    // A refresh asks for the live points alone: the bundle and the table are kept.
    expect(forwarder.liveWeek).toHaveBeenCalledTimes(2);
    expect(forwarder.entryBundle).toHaveBeenCalledTimes(1);
    expect(loadTable).toHaveBeenCalledTimes(1);
  });

  it("leaves no card when the refresh is not answered", async () => {
    const forwarder = forwarderAnswering(okBundle(), okLive("in_progress"), {
      ok: false,
      reason: "network",
    });
    const { container } = show({ forwarder, loadTable: tableLoader() });
    fireEvent.click(await screen.findByRole("button", { name: "Yenile" }));
    await waitFor(() => expect(container).toBeEmptyDOMElement());
  });
});

it("keeps the card's place while the first read is on its way, and hands it to the card", async () => {
  const forwarder = forwarderAnswering(okBundle(), okLive("in_progress"));
  let answer!: (value: Awaited<ReturnType<ForwarderClient["entryBundle"]>>) => void;
  forwarder.entryBundle.mockImplementationOnce(
    () =>
      new Promise((resolve) => {
        answer = resolve;
      }),
  );
  const { container } = show({ forwarder, loadTable: tableLoader() });
  const hold = container.querySelector("[data-member-live-hold]");
  expect(hold).not.toBeNull();
  expect(hold).toHaveAttribute("aria-hidden", "true");
  expect(hold).toHaveTextContent("");
  await act(async () => answer(okBundle()));
  await screen.findByText("Canlı puan", { exact: true });
  expect(container.querySelector("[data-member-live-hold]")).toBeNull();
});

it.each(["entry", "capture"] as const)(
  "drops the previous score and ignores its pending refresh when the %s changes",
  async (changed) => {
    const forwarder = forwarderAnswering(okBundle(), okLive("in_progress"));
    const dependencies = { forwarder, loadTable: tableLoader() };
    const draw = (squad: typeof SQUAD) => (
      <LanguageProvider initialLanguage="tr">
        {withLeague(
          <MemberLiveWeek squad={squad} fixtures={CALENDAR} dependencies={dependencies} />,
        )}
      </LanguageProvider>
    );
    const view = render(draw(SQUAD));
    await screen.findByText("Canlı puan", { exact: true });
    let finishRefresh!: (value: Awaited<ReturnType<ForwarderClient["liveWeek"]>>) => void;
    forwarder.liveWeek.mockImplementationOnce(
      () =>
        new Promise((resolve) => {
          finishRefresh = resolve;
        }),
    );
    fireEvent.click(screen.getByRole("button", { name: "Yenile" }));
    forwarder.entryBundle.mockResolvedValueOnce({ ok: false, reason: "upstream_unavailable" });
    const next =
      changed === "entry"
        ? { ...SQUAD, entry: { ...SQUAD.entry, entry_id: ENTRY + 1 } }
        : { ...SQUAD, source_snapshot_id: CAPTURE + "-next" };
    view.rerender(draw(next));
    // The previous score goes at once; the card's place is kept while the new first read is
    // on its way, and given back when it brings no week.
    expect(view.container.querySelector("[data-member-live-score]")).toBeNull();
    expect(view.container.querySelector("[data-member-live-hold]")).not.toBeNull();
    await act(async () => finishRefresh(okLive("finished")));
    expect(view.container).toBeEmptyDOMElement();
    expect(forwarder.entryBundle).toHaveBeenCalledTimes(2);
  },
);
