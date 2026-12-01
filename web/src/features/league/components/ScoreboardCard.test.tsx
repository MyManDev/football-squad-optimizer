import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { cleanup, render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES, type Language } from "../../../i18n/messages";
import { AS_A_CHANCE } from "../../../testSupport/honesty";
import { textByNode } from "../../../testSupport/textByNode";
import type { LeagueViewEnvelope, Scoreboard } from "../types";
import { ScoreboardCard, ScoreboardSection } from "./ScoreboardCard";
import { withLeague } from "../../../testSupport/league";

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

/** The document the producer wrote from the 2026-09-07 GW4 capture, as typed, numbers rounded. */
const scoreboard: LeagueViewEnvelope<Scoreboard> = {
  contract_version: "provisional_league_ui_v1",
  generated_at_utc: "2026-09-07T13:20:00Z",
  source_kind: "live",
  payload: {
    season: "2026-27",
    league_id: 352490,
    source_snapshot_id: "fpl-live-20260907T131414Z-db9314d00961",
    captured_at_utc: "2026-09-07T13:14:14Z",
    cohort_snapshot_id: "fpl-top100-20260907T131112Z-1b1419176245",
    cohort_picks_snapshot_id: "fpl-elite-picks-20260907T131133Z-6517b37b5afe",
    gameweeks: [
      {
        gameweek: 1,
        deadline_utc: "2026-08-21T17:30:00Z",
        finished: true,
        data_checked: true,
        average_entry_score: 50,
        highest_score: 131,
        ours: {
          net: 26,
          xi: 26,
          hits: 0,
          projected: 56.1,
          scoring_basis: "named_eleven_no_autosubs",
          vice_captain_named: false,
        },
        top100: null,
        members: [],
        members_mean_net: 54.3,
        members_counted: 15,
      },
      {
        gameweek: 2,
        deadline_utc: "2026-08-28T17:30:00Z",
        finished: true,
        data_checked: true,
        average_entry_score: 81,
        highest_score: 161,
        ours: {
          net: null,
          xi: null,
          hits: 4,
          projected: 60.2,
          scoring_basis: "named_eleven_no_autosubs",
          vice_captain_named: false,
        },
        top100: null,
        members: [],
        members_mean_net: 86.3,
        members_counted: 15,
      },
      {
        gameweek: 3,
        deadline_utc: "2026-09-04T17:30:00Z",
        finished: true,
        data_checked: true,
        average_entry_score: 51,
        highest_score: 119,
        ours: null,
        top100: {
          gameweek: 3,
          basis: "net",
          mean_score: 68.75,
          cohort_size: 100,
          final: true,
        },
        members: [],
        members_mean_net: 58.7,
        members_counted: 15,
      },
      {
        gameweek: 4,
        deadline_utc: "2026-09-12T12:30:00Z",
        finished: false,
        data_checked: false,
        average_entry_score: null,
        highest_score: null,
        ours: null,
        top100: null,
        members: [],
        members_mean_net: null,
        members_counted: 0,
      },
    ],
    cumulative: {
      through_gameweek: 3,
      gameweeks: [1, 2, 3],
      members_mean_total_points: 199.2,
      members_counted: 15,
      average_entry_score: 182,
    },
  },
};

/** What a screen reader hears for a cell the English table leaves empty. */
const NO_FIGURE = MESSAGES.en.leagueScoreboard.noFigure;

/** The pipeline's own English words, as whole words. */
const PIPELINE_WORDS = /\b(capture|ledger|live|replay|bench|snapshot|GW)\b/i;

/** The same capture with its most qualified figure: a gross, unfinal Top-100 in an unchecked week. */
function qualified(): LeagueViewEnvelope<Scoreboard> {
  const value = structuredClone(scoreboard);
  const top100 = value.payload.gameweeks[2].top100!;
  top100.basis = "gross";
  top100.final = false;
  value.payload.gameweeks[2].data_checked = false;
  return value;
}

/** Each cell's text, the row's own header first. */
function cellsOf(row: Element): (string | null)[] {
  return [...row.querySelectorAll("th, td")].map((cell) => cell.textContent);
}

function renderCard(envelope: LeagueViewEnvelope<Scoreboard>, language: Language = "en") {
  return render(
    <LanguageProvider initialLanguage={language}>
      {withLeague(<ScoreboardCard envelope={envelope} />)}
    </LanguageProvider>,
  );
}

function renderSection(language: Language = "en") {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  return render(
    <LanguageProvider initialLanguage={language}>
      <QueryClientProvider client={client}>{withLeague(<ScoreboardSection />)}</QueryClientProvider>
    </LanguageProvider>,
  );
}

describe("scoreboard card", () => {
  it("shows finished N while the league total stays on its checked row, then retains that row if the new total is absent", () => {
    const value = structuredClone(scoreboard);
    value.payload.captured_at_utc = "2026-09-13T12:00:00Z";
    value.payload.gameweeks[3]!.finished = true;
    value.payload.gameweeks[3]!.average_entry_score = 60;
    renderCard(value);
    expect(screen.getByRole("rowheader", { name: "4" })).toBeInTheDocument();
    expect(
      screen.getByRole("rowheader", { name: MESSAGES.en.leagueScoreboard.cumulative(3) }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("rowheader", { name: MESSAGES.en.leagueScoreboard.cumulative(4) }),
    ).toBeNull();
    cleanup();
    value.payload.gameweeks[3]!.data_checked = true;
    renderCard(value);
    expect(
      screen.getByRole("rowheader", { name: MESSAGES.en.leagueScoreboard.cumulative(3) }),
    ).toBeInTheDocument();
    expect(
      screen.queryByRole("rowheader", { name: MESSAGES.en.leagueScoreboard.cumulative(4) }),
    ).toBeNull();
  });

  it.each(["tr", "en"] as const)("shows one row per finished gameweek in %s", (language) => {
    const copy = MESSAGES[language].leagueScoreboard;
    const { container } = renderCard(scoreboard, language);

    expect(screen.getByRole("heading", { name: copy.title })).toBeInTheDocument();
    // Three finished weeks in the body, one cumulative row in the foot, one header row.
    expect(screen.getAllByRole("row")).toHaveLength(5);
    expect(screen.getByRole("rowheader", { name: copy.cumulative(3) })).toBeInTheDocument();
    expect(container.textContent).not.toMatch(AS_A_CHANCE);
  });

  it.each(["en", "tr"] as const)(
    "heads the table with the week and its four figures in %s",
    (language) => {
      const copy = MESSAGES[language].leagueScoreboard;
      renderCard(scoreboard, language);
      const { members, top100, average, highest } = copy.figures;
      const table = screen.getByRole("table", {
        name: copy.caption([members, top100, average, highest]),
      });
      expect(
        within(table)
          .getAllByRole("columnheader")
          .map((header) => header.textContent),
      ).toEqual([copy.gameweek, copy.members, copy.top100, copy.average, copy.highest]);
    },
  );

  it("shows the members' mean net, the Top-100 mean for its own week, the average and the highest", () => {
    renderCard(scoreboard);
    const rows = screen.getAllByRole("row");
    expect(cellsOf(rows[3])).toEqual(["3", "58.7", "68.8", "51", "119"]);
    // The Top-100 capture describes one week; the others are left empty, not given a copy.
    expect(cellsOf(rows[1])).toEqual(["1", "54.3", NO_FIGURE, "50", "131"]);
  });

  it.each(["en", "tr"] as const)(
    "leaves a cell without a figure empty on screen and names it for a screen reader, in %s",
    (language) => {
      const copy = MESSAGES[language].leagueScoreboard;
      const { container } = renderCard(scoreboard, language);
      const empty = screen.getAllByRole("row")[1]!.querySelectorAll("td")[1]!;
      expect(empty).toHaveTextContent(copy.noFigure);
      expect(empty.children).toHaveLength(1);
      expect(empty.firstElementChild).toHaveClass("visually-hidden");
      // No dash stands in for a figure anywhere in the table, its cumulative row included.
      expect(container.querySelector("table")!.textContent).not.toMatch(/[‒-―]/);
    },
  );

  it.each(["en", "tr"] as const)(
    "leaves out a column with no figure in any week shown, in %s",
    (language) => {
      const copy = MESSAGES[language].leagueScoreboard;
      const value = structuredClone(scoreboard);
      value.payload.gameweeks = value.payload.gameweeks.map((week) => ({
        ...week,
        top100: null,
        highest_score: null,
      }));
      renderCard(value, language);
      // The table and its scrolling region are named by the two figures left, not by four.
      const name = copy.caption([copy.figures.members, copy.figures.average]);
      const table = screen.getByRole("table", { name });
      expect(screen.getByRole("region", { name })).toContainElement(table);
      expect(name).not.toContain(copy.figures.top100);
      expect(name).not.toContain(copy.figures.highest);
      expect(
        within(table)
          .getAllByRole("columnheader")
          .map((header) => header.textContent),
      ).toEqual([copy.gameweek, copy.members, copy.average]);
      const rows = within(table).getAllByRole("row");
      expect(cellsOf(rows[1]).slice(1)).toEqual(
        language === "en" ? ["54.3", "50"] : ["54,3", "50"],
      );
      expect(cellsOf(rows[4]).slice(1)).toEqual(
        language === "en" ? ["199.2", "182"] : ["199,2", "182"],
      );
    },
  );

  it.each(["en", "tr"] as const)(
    "shows each week's own Top-100 mean when several weeks carry one, in %s",
    (language) => {
      // A week the store fills names its own captures beside the figure, which the page
      // does not draw; the run's own week is as the named captures give it.
      const stored = (gameweek: number, mean_score: number, basis: "net" | "gross") => ({
        gameweek,
        basis,
        mean_score,
        cohort_size: 100,
        final: true,
        hit_points: basis === "net" ? 412 : null,
        picks_snapshot_id: basis === "net" ? `fpl-elite-picks-gw${gameweek}` : null,
        cohort_snapshot_id: `fpl-top100-gw${gameweek}`,
      });
      const value = structuredClone(scoreboard);
      value.payload.gameweeks[0]!.top100 = stored(1, 62.34, "net");
      value.payload.gameweeks[1]!.top100 = stored(2, 88.06, "gross");
      renderCard(value, language);
      const rows = screen.getAllByRole("row");
      const decimal = (text: string) => (language === "tr" ? text.replace(".", ",") : text);
      expect(cellsOf(rows[1])).toEqual(["1", decimal("54.3"), decimal("62.3"), "50", "131"]);
      expect(cellsOf(rows[2])).toEqual(["2", decimal("86.3"), decimal("88.1"), "81", "161"]);
      expect(cellsOf(rows[3])).toEqual(["3", decimal("58.7"), decimal("68.8"), "51", "119"]);
    },
  );

  it("keeps a column that has a figure in only some of the weeks shown", () => {
    renderCard(scoreboard);
    const headers = screen.getAllByRole("columnheader").map((header) => header.textContent);
    expect(headers).toContain(MESSAGES.en.leagueScoreboard.top100);
    expect(cellsOf(screen.getAllByRole("row")[2])).toEqual(["2", "86.3", NO_FIGURE, "81", "161"]);
  });

  it("judges a column by the weeks shown, not by a week still to finish", () => {
    const value = structuredClone(scoreboard);
    value.payload.gameweeks[2]!.top100 = null;
    value.payload.gameweeks[3]!.top100 = {
      gameweek: 4,
      basis: "net",
      mean_score: 70,
      cohort_size: 100,
      final: false,
    };
    renderCard(value);
    expect(screen.getAllByRole("columnheader").map((header) => header.textContent)).not.toContain(
      MESSAGES.en.leagueScoreboard.top100,
    );
  });

  it("shows a qualified figure on its own", () => {
    renderCard(qualified());
    expect(cellsOf(screen.getAllByRole("row")[3])).toEqual(["3", "58.7", "68.8", "51", "119"]);
  });

  it("totals the members and the FPL average in the cumulative row", () => {
    renderCard(scoreboard);
    const foot = screen.getByRole("rowheader", { name: /cumulative through GW3/ }).closest("tr")!;
    expect(cellsOf(foot).slice(1)).toEqual(["199.2", NO_FIGURE, "182", NO_FIGURE]);
  });

  it("speaks Turkish to a Turkish reader, the hidden caption included", () => {
    const { container } = renderCard(qualified(), "tr");
    // Read node by node: textContent glues a header cell to the next element's text
    // and a whole-word check cannot see it there.
    expect(textByNode(container)).not.toMatch(PIPELINE_WORDS);
  });

  it("leaves the pipeline's words out of the English card too", () => {
    const { container } = renderCard(qualified(), "en");
    // GW is the game's own word for a week, and the English table heads its column with it.
    expect(textByNode(container).replace(/\bGW\d*\b/g, "")).not.toMatch(PIPELINE_WORDS);
    expect(container.textContent).not.toContain(scoreboard.payload.source_snapshot_id.slice(0, 24));
  });

  it("names the table and words its empty states in the reader's terms", () => {
    const { tr, en } = MESSAGES;
    const all = (copy: typeof tr.leagueScoreboard) => [
      copy.figures.members,
      copy.figures.top100,
      copy.figures.average,
      copy.figures.highest,
    ];
    expect(tr.leagueScoreboard.caption(all(tr.leagueScoreboard))).toBe(
      "Biten her oyun haftası için: lig üyelerinin ortalama neti, Top-100 ortalaması, FPL ortalaması, en yüksek puan",
    );
    expect(en.leagueScoreboard.caption(all(en.leagueScoreboard))).toBe(
      "Per finished gameweek: the league members' mean net, the Top-100 mean, the FPL average, the highest score",
    );
    expect(tr.leagueScoreboard.caption([])).toBe("Biten oyun haftaları");
    expect(en.leagueScoreboard.caption([])).toBe("Finished gameweeks");
    expect(tr.leagueScoreboard.noFigure).toBe("veri yok");
    expect(en.leagueScoreboard.noFigure).toBe("no figure");
    expect(tr.leagueScoreboard.noGameweek).toBe("Henüz biten oyun haftası yok.");
    expect(en.leagueScoreboard.noGameweek).toBe("No gameweek has finished yet.");
    expect(tr.leagueScoreboard.notPublished).toBe("Skor tablosu henüz yayımlanmadı.");
    expect(en.leagueScoreboard.notPublished).toBe("The scoreboard is not published yet.");
  });

  it.each(["en", "tr"] as const)(
    "says when no gameweek has finished instead of drawing an empty table, in %s",
    (language) => {
      const empty = structuredClone(scoreboard);
      empty.payload.gameweeks = empty.payload.gameweeks.map((week) => ({
        ...week,
        finished: false,
      }));
      empty.payload.cumulative = {
        through_gameweek: null,
        gameweeks: [],
        members_mean_total_points: null,
        members_counted: 0,
        average_entry_score: null,
      };
      const { container } = renderCard(empty, language);
      expect(screen.getByText(MESSAGES[language].leagueScoreboard.noGameweek)).toBeInTheDocument();
      expect(screen.queryByRole("table")).not.toBeInTheDocument();
      // The empty card, its line included, is Turkish to a Turkish reader.
      if (language === "tr") expect(textByNode(container)).not.toMatch(PIPELINE_WORDS);
    },
  );
});

describe("scoreboard section", () => {
  it.each(["tr", "en"] as const)(
    "reads as not published yet when the file is missing, in %s",
    async (language) => {
      vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("", { status: 404 })));
      renderSection(language);
      expect(
        await screen.findByText(MESSAGES[language].leagueScoreboard.notPublished),
      ).toBeInTheDocument();
    },
  );

  it("treats the app shell served for an unknown path as not published", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn().mockResolvedValue(
        new Response("<!doctype html><html></html>", {
          status: 200,
          headers: { "Content-Type": "text/html" },
        }),
      ),
    );
    renderSection();
    expect(await screen.findByText(MESSAGES.en.leagueScoreboard.notPublished)).toBeInTheDocument();
  });

  it("reports a server failure as unreadable rather than as unpublished", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response("", { status: 500 })));
    renderSection();
    expect(await screen.findByText(MESSAGES.en.leagueScoreboard.notAvailable)).toBeInTheDocument();
  });

  it("renders the published document, the only one it reads", async () => {
    const reads = vi
      .fn()
      .mockResolvedValue(new Response(JSON.stringify(scoreboard), { status: 200 }));
    vi.stubGlobal("fetch", reads);
    renderSection();
    expect(
      await screen.findByRole("rowheader", { name: /cumulative through GW3/ }),
    ).toBeInTheDocument();
    expect(reads).toHaveBeenCalledTimes(1);
  });
});
