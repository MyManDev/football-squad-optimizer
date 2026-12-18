import { act, cleanup, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import { StrictMode } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { mockEntryAdviceEnvelope, mockEntrySquadEnvelopes } from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import type { FixturesPayload } from "../../fixtures/types";
import { MemberSquad } from "../pages/MemberSquad";
import { squadOnPitch } from "../pages/squadOnPitch";
import type { CoachAbsence } from "../advice/coachAbsences";
import type { FplPlayer, FplPlayers } from "../forwarder/documents";
import type { EntryAdvice } from "../types";

const ENTRY = 35249001;
const held = mockEntrySquadEnvelopes[ENTRY]!.payload;
const original = mockEntryAdviceEnvelope(ENTRY, "saf-puan", 1).payload;
const player = original.starting_xi![0]!;

beforeEach(() => {
  Object.defineProperty(HTMLDialogElement.prototype, "showModal", {
    configurable: true,
    value: function (this: HTMLDialogElement) {
      this.open = true;
    },
  });
  Object.defineProperty(HTMLDialogElement.prototype, "close", {
    configurable: true,
    value: function (this: HTMLDialogElement) {
      this.open = false;
    },
  });
});
afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});

function calendar(): FixturesPayload {
  return {
    season: original.season,
    source_snapshot_id: original.source_snapshot_id!,
    captured_at_utc: "2026-10-21T10:00:00Z",
    current_gameweek: original.gameweek,
    unscheduled_count: 0,
    gameweeks: [
      {
        gameweek: original.gameweek,
        deadline_utc: "2026-10-23T17:30:00Z",
        fixtures: [
          {
            fixture_id: 40,
            kickoff_utc: "2026-10-24T14:00:00Z",
            finished: false,
            home_score: null,
            away_score: null,
            home: { team_id: 1, name: player.team, short_name: "HOM" },
            away: { team_id: 2, name: "Visitors", short_name: "VIS" },
          },
        ],
      },
    ],
  };
}
function plan(): EntryAdvice {
  return {
    ...original,
    moves: [
      {
        move_id: "in",
        player_in: player,
        player_out: null,
        expected_points_delta: 2,
        reason_code: "points_gain",
      },
    ],
    role_forecast: {
      version: "football_role_forecast_v1",
      model_version: "football_composite_v1",
      calibration: "not_independently_verified",
      scope: "current_gameweek_fixtures",
      rows: [
        {
          player_id: player.player_id,
          name: player.name,
          fixture_id: 40,
          gameweek: original.gameweek,
          kickoff: "2026-10-24T14:00:00Z",
          expected_minutes: 67.5,
          status: "fitted_known_start_labels",
          captured_eligibility_multiplier: 1,
          news_applied: false,
        },
      ],
    },
  };
}
/** The same capture's plan with the chosen player replaced in the eleven. */
function planWithout(): EntryAdvice {
  return {
    ...plan(),
    moves: [],
    starting_xi: original.starting_xi!.map((row) =>
      row.player_id === player.player_id
        ? { ...row, player_id: row.player_id + 100000, name: "Stand In", short_name: "In" }
        : row,
    ),
  };
}
function view(
  advice: EntryAdvice | null = plan(),
  fixtures: FixturesPayload | null = calendar(),
  language: "tr" | "en" = "tr",
  news = new Map<number, CoachAbsence>(),
) {
  return (
    <LanguageProvider initialLanguage={language}>
      <MemberSquad
        onPitch={squadOnPitch(advice, held)}
        plan={advice}
        held={held}
        codes={new Map()}
        fixtures={fixtures}
        news={news}
        list={null}
      />
    </LanguageProvider>
  );
}
function open() {
  const trigger = screen.getByRole("button", { name: `${player.name}: Oyuncu ayrıntıları` });
  trigger.focus();
  fireEvent.click(trigger);
  return trigger;
}

it.each([0, -2, 12, null])(
  "shows actual week points %s without falling back to the forecast",
  (points) => {
    const squad = {
      ...held,
      starting_xi: held.starting_xi.map((row) => ({
        ...row,
        event_points: points,
        expected_points: 7.25,
      })),
      bench: held.bench.map((row) => ({ ...row, event_points: points, expected_points: 7.25 })),
    };
    const { container } = render(
      <LanguageProvider initialLanguage="tr">
        <MemberSquad
          onPitch={squadOnPitch(null, squad)}
          plan={null}
          held={squad}
          codes={new Map()}
          list={null}
          pointsKind="actual"
        />
      </LanguageProvider>,
    );
    const numbers = container.querySelectorAll("#kadro [data-player-points]");
    expect(numbers).toHaveLength(points === null ? 0 : 15);
    for (const number of numbers)
      expect(number).toHaveAttribute("data-player-points", String(points));
    fireEvent.click(
      screen.getByRole("button", {
        name: `${squad.starting_xi[0]!.name}: Oyuncu ayrıntıları`,
      }),
    );
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).queryByText("Beklenen puan")).toBeNull();
    expect(within(dialog).queryByText("Hafta puanı") !== null).toBe(points !== null);
    if (points !== null) expect(dialog.querySelector("dd")).toHaveTextContent(String(points));
  },
);

it("opens the chosen player's published points, fixture and minutes, then restores focus", async () => {
  render(view());
  const trigger = open();
  expect(screen.getByRole("dialog", { name: player.name })).toBeVisible();
  expect(screen.getByText("Beklenen dakika: 67,5")).toBeVisible();
  expect(screen.getByText("Visitors")).toBeVisible();
  fireEvent.click(screen.getByRole("button", { name: "Kapat" }));
  await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
  expect(trigger).toHaveFocus();
});

it.each([
  ["manager_word", "Kulübün sayfasının dediği için planda."],
  ["top100_preference", "Top 100 etkisi nedeniyle planda."],
] as const)("states why a move with reason %s is in the plan", (reason_code, said) => {
  const advice = plan();
  advice.moves[0]!.reason_code = reason_code;
  render(view(advice));
  open();
  expect(screen.getByRole("heading", { name: "Bu transfer neden?" })).toBeVisible();
  expect(screen.getByText(said)).toBeVisible();
});

it.each(["points_gain", "window_value", "mode_tradeoff"] as const)(
  "has no reason section for a move with reason %s",
  (reason_code) => {
    const advice = plan();
    advice.moves[0]!.reason_code = reason_code;
    render(view(advice));
    open();
    expect(screen.getByRole("dialog", { name: player.name })).toBeVisible();
    expect(screen.queryByRole("heading", { name: "Bu transfer neden?" })).toBeNull();
  },
);

it.each(["missing", "stale", "other-season"])(
  "does not invent a fixture or minutes from a %s calendar",
  (kind) => {
    const fixtures = calendar();
    if (kind === "stale") fixtures.source_snapshot_id = "other-capture";
    if (kind === "other-season") fixtures.season = "2025-26";
    render(view(plan(), kind === "missing" ? null : fixtures));
    open();
    expect(screen.queryByText("Bu haftanın maçları")).toBeNull();
    expect(screen.queryByText(/Beklenen dakika/)).toBeNull();
  },
);

it.each([
  "absent",
  "other-player",
  "other-week",
  "other-fixture",
  "duplicate",
  "invalid",
  "unavailable",
])("does not show %s minutes as this player's estimate", (kind) => {
  const advice = plan();
  const row = advice.role_forecast!.rows[0]!;
  if (kind === "absent") delete advice.role_forecast;
  if (kind === "other-player") row.player_id += 100000;
  if (kind === "other-week") row.gameweek += 1;
  if (kind === "other-fixture") row.fixture_id += 1;
  if (kind === "duplicate") advice.role_forecast!.rows.push({ ...row });
  if (kind === "invalid") row.expected_minutes = NaN;
  if (kind === "unavailable") row.status = "unavailable_no_known_start_labels";
  render(view(advice));
  open();
  expect(screen.queryByText(/Beklenen dakika/)).toBeNull();
  expect(screen.getByText("Visitors")).toBeVisible();
});

it("keeps a published fitted zero distinct from an unavailable minutes estimate", () => {
  const advice = plan();
  advice.role_forecast!.rows[0]!.expected_minutes = 0;
  render(view(advice));
  open();
  expect(screen.getByText("Beklenen dakika: 0,0")).toBeVisible();
});

it("closes a selected player when the capture or member changes", () => {
  const { rerender } = render(view());
  open();
  rerender(view({ ...plan(), source_snapshot_id: "next-capture" }));
  expect(screen.queryByRole("dialog")).toBeNull();
  rerender(view());
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("does not reopen a player that a later plan of the same capture dropped", () => {
  const { rerender } = render(view());
  open();
  // A later plan that still draws the player keeps the details open.
  rerender(view({ ...plan(), moves: [] }));
  expect(screen.getByRole("dialog", { name: player.name })).toBeVisible();
  // A device or server plan that drops the player closes them.
  rerender(view(planWithout()));
  expect(screen.queryByRole("dialog")).toBeNull();
  // Drawing the player again, in a plan or in the held squad, does not reopen them.
  rerender(view());
  expect(screen.queryByRole("dialog")).toBeNull();
  rerender(view(null));
  expect(screen.getByRole("button", { name: `${player.name}: Oyuncu ayrıntıları` })).toBeVisible();
  expect(screen.queryByRole("dialog")).toBeNull();
});

it("stays open in StrictMode when the replayed effect's close event arrives late", async () => {
  // A browser fires close from a queued task, so the close in the replayed effect's cleanup
  // reaches the dialog only after the replay has opened it again.
  const close = vi.fn(function (this: HTMLDialogElement) {
    if (!this.open) return;
    this.open = false;
    setTimeout(() => this.dispatchEvent(new Event("close")), 0);
  });
  Object.defineProperty(HTMLDialogElement.prototype, "close", { configurable: true, value: close });
  const settle = () => act(() => new Promise((resolve) => setTimeout(resolve, 0)));
  render(<StrictMode>{view()}</StrictMode>);
  const trigger = open();
  await settle();
  const dialog = screen.getByRole<HTMLDialogElement>("dialog", { name: player.name });
  expect(dialog).toBeVisible();
  // Only the replay's cleanup has closed it, while it stayed mounted.
  expect(close).toHaveBeenCalledOnce();
  // Escape closes the dialog the same way: that close event is real and ends the selection.
  dialog.close();
  await settle();
  expect(screen.queryByRole("dialog")).toBeNull();
  expect(trigger).toHaveFocus();
});

it("provides a named button for a bench player's details too", () => {
  render(view());
  const bench = original.bench![0]!;
  fireEvent.click(screen.getByRole("button", { name: `${bench.name}: Oyuncu ayrıntıları` }));
  expect(screen.getByRole("dialog", { name: bench.name })).toBeVisible();
  expect(screen.queryByText("Bu transfer neden?")).toBeNull();
});

it("keeps the news source independent from the player button and shows its exact quote in the dialog", () => {
  const news = new Map([
    [
      player.player_id,
      {
        playerId: player.player_id,
        words: "He will not play on Saturday.",
        sourceUrl: "https://www.liverpoolfc.com/news/team-news",
        publishedAt: "2026-10-21T09:00:00Z",
      },
    ],
  ]);
  render(view(plan(), calendar(), "tr", news));
  const mark = screen.getByRole("link", { name: /Hoca: bu maçta yok/ });
  expect(mark.closest("button")).toBeNull();
  expect(mark).toHaveAttribute("href", news.get(player.player_id)!.sourceUrl);
  open();
  const dialog = screen.getByRole("dialog");
  expect(within(dialog).getByText("He will not play on Saturday.")).toBeVisible();
  expect(within(dialog).getByRole("link", { name: "Haberi oku" })).toHaveAttribute(
    "href",
    news.get(player.player_id)!.sourceUrl,
  );
});

describe("FPL's newest word on a player", () => {
  const starter = held.starting_xi[0]!;
  const benched = held.bench[0]!;
  const word = (rows: Array<{ code: number } & Partial<FplPlayer>>): FplPlayers => ({
    contract_version: "fpl_players_v1",
    source_time: "2026-10-23T12:00:00Z",
    players: rows.map((row, index) => ({
      id: index + 1,
      status: "a",
      chance_of_playing_next_round: null,
      news: "",
      news_added: null,
      now_cost: 50,
      cost_change_event: 0,
      ...row,
    })),
  });
  const latest = word([
    {
      code: starter.player_id,
      status: "d",
      chance_of_playing_next_round: 75,
      news: "Knock - 75% chance of playing",
      news_added: "2026-10-23T15:30:00Z",
      now_cost: 64,
      cost_change_event: 1,
    },
    {
      code: benched.player_id,
      status: "i",
      chance_of_playing_next_round: 0,
      news: "Calf injury - Expected back 26 Oct",
      news_added: "2026-10-22T20:00:00Z",
      now_cost: 45,
      cost_change_event: -1,
    },
  ]);
  const squad = {
    ...held,
    device_plan: {
      held: [...held.starting_xi, ...held.bench].map((row) => row.player_id),
      bank_tenths: held.bank_tenths,
      free_transfers: 1,
      sell_tenths: Object.fromEntries(
        [...held.starting_xi, ...held.bench].map((row) => [String(row.player_id), 50]),
      ),
      purchase_tenths: { [String(starter.player_id)]: 60 },
    },
  };
  const page = (pointsKind: "expected" | "actual" = "expected") => (
    <LanguageProvider initialLanguage="tr">
      <MemberSquad
        onPitch={squadOnPitch(null, squad)}
        plan={null}
        held={squad}
        codes={new Map()}
        list={null}
        live={latest}
        pointsKind={pointsKind}
      />
    </LanguageProvider>
  );

  it("marks the plate and the bench, and opens the status, the price and the sale price", () => {
    const { container } = render(page());
    const marks = [...container.querySelectorAll("[data-player-flag]")];
    expect(marks).toHaveLength(2);
    // The plate's mark is a picture named in words; the bench says the word, and the reason
    // to a screen reader.
    expect(marks[0]).toHaveAttribute("role", "img");
    expect(marks[0]).toHaveAttribute("aria-label", "Şüpheli: Darbe");
    expect(marks[0]).toHaveAttribute("data-level", "doubt");
    expect(marks[1]).not.toHaveAttribute("aria-label");
    expect(marks[1]).toHaveTextContent("Sakat: Baldır sakatlığı");
    expect(marks[1]).toHaveAttribute("data-level", "out");
    fireEvent.click(screen.getByRole("button", { name: `${starter.name}: Oyuncu ayrıntıları` }));
    const dialog = screen.getByRole("dialog");
    expect(within(dialog).getByRole("heading", { name: "Durum" })).toBeVisible();
    expect(within(dialog).getByText("Darbe. Büyük ihtimalle oynar.")).toBeVisible();
    expect(dialog.querySelector("[data-player-status] time")).toHaveAttribute(
      "datetime",
      "2026-10-23T15:30:00Z",
    );
    expect(dialog.querySelector("[data-player-price] dd")).toHaveTextContent("£6,4▲ 0,1 bu hafta");
    // What was paid, 6.0, at 6.4 now: the game keeps half the rise, rounded down.
    expect(dialog.querySelector("[data-player-sale] dd")).toHaveTextContent("£6,2");
    expect(dialog.textContent).not.toMatch(/%/);
  });

  it("shows a played week as it was published: no flag, no price lines", () => {
    const { container } = render(page("actual"));
    expect(container.querySelectorAll("[data-player-flag]")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: `${starter.name}: Oyuncu ayrıntıları` }));
    const dialog = screen.getByRole("dialog");
    expect(dialog.querySelector("[data-player-status]")).toBeNull();
    expect(dialog.querySelector("[data-player-price]")).toBeNull();
    expect(dialog.querySelector("[data-player-sale]")).toBeNull();
  });

  it("draws nothing from a word read before the capture the page shows", () => {
    const captured = { ...squad, source_snapshot_id: "fpl-live-20261023T020000Z-abc" };
    const { container } = render(
      <LanguageProvider initialLanguage="tr">
        <MemberSquad
          onPitch={squadOnPitch(null, captured)}
          plan={null}
          held={captured}
          codes={new Map()}
          list={null}
          live={{ ...latest, source_time: "2026-10-22T23:00:00Z" }}
        />
      </LanguageProvider>,
    );
    expect(container.querySelectorAll("[data-player-flag]")).toHaveLength(0);
  });

  it("draws nothing new without a players document", () => {
    const { container } = render(
      <LanguageProvider initialLanguage="tr">
        <MemberSquad
          onPitch={squadOnPitch(null, squad)}
          plan={null}
          held={squad}
          codes={new Map()}
          list={null}
        />
      </LanguageProvider>,
    );
    expect(container.querySelectorAll("[data-player-flag]")).toHaveLength(0);
    fireEvent.click(screen.getByRole("button", { name: `${starter.name}: Oyuncu ayrıntıları` }));
    expect(screen.getByRole("dialog").querySelector("[data-player-status]")).toBeNull();
  });
});
