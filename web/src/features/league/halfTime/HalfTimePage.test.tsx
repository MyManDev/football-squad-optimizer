import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import example from "../../../fixtures/half-time.json";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import type { Language } from "../../../i18n/messages";
import { HALF_TIME_ADDRESS, halfTimeAddress } from "../../../lib/leagueAddresses";
import { AS_A_CHANCE } from "../../../testSupport/honesty";
import { claimIn, forgetIdentity } from "../../../testSupport/league";
import { LeagueDataError, LeagueDataMissing } from "../dataErrors";
import { HALF_TIME_COPY } from "./copy";
import { HalfTimePage } from "./HalfTimePage";
import { summaryImage } from "./posterImage";
import * as reports from "./report";
import type { HalfTimeReport } from "./report";

vi.mock("./posterImage", () => ({ summaryImage: vi.fn() }));

const report = example.payload as HalfTimeReport;
const copy = HALF_TIME_COPY.tr;
const load = vi.spyOn(reports, "loadHalfTimeReport");

beforeEach(() => {
  forgetIdentity();
  load.mockResolvedValue(report);
});
afterEach(() => {
  cleanup();
  vi.clearAllMocks();
});

function open(address: string, language: Language = "tr") {
  return render(
    <QueryClientProvider
      client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}
    >
      <LanguageProvider initialLanguage={language}>
        <MemoryRouter initialEntries={[address]}>
          <Routes>
            <Route path={`${HALF_TIME_ADDRESS}/:entryId?`} element={<HalfTimePage />} />
          </Routes>
        </MemoryRouter>
      </LanguageProvider>
    </QueryClientProvider>,
  );
}
const strip = async (team: string) =>
  screen.findByRole("list", { name: copy.posters(team) }, { timeout: 3000 });

describe("the half-time report's first page", () => {
  it("asks whose half to open, every member in the order of the table", async () => {
    open(HALF_TIME_ADDRESS);
    const names = await screen.findByRole("region", { name: copy.whose });
    expect(
      within(names)
        .getAllByRole("link")
        .map((link) => link.getAttribute("href")),
    ).toEqual(report.members.map((member) => halfTimeAddress(member.entry_id)));
    expect(screen.queryByRole("link", { name: copy.mine })).toBeNull();
  });

  it("offers a member who has said who they are their own half first", async () => {
    claimIn(2, report.league_id);
    open(HALF_TIME_ADDRESS);
    expect(await screen.findByRole("link", { name: copy.mine })).toHaveAttribute(
      "href",
      halfTimeAddress(2),
    );
  });

  it("names everyone who shares an award, and a week or a transfer only where it is one", async () => {
    open(HALF_TIME_ADDRESS);
    const awards = await screen.findByRole("region", { name: copy.awards });
    const said = (title: string) => within(awards).getByText(title).nextElementSibling!;
    expect(said(copy.award.captain)).toHaveTextContent("Team 1");
    expect(said(copy.award.best_transfer)).toHaveTextContent("+16P3 > P22");
    // Two members had 59, each in a week of their own.
    expect(said(copy.award.week)).toHaveTextContent(/^Team 1, Team 259$/);
    expect(within(awards).queryByText(copy.award.climb)).toBeNull();
  });

  it("says when there is no report, and offers to read an unreadable one again", async () => {
    load.mockRejectedValue(new LeagueDataMissing("half-time.json"));
    open(HALF_TIME_ADDRESS);
    expect(await screen.findByText(copy.none)).toBeInTheDocument();
    expect(screen.queryByRole("button")).toBeNull();
    cleanup();
    load.mockRejectedValue(new LeagueDataError("another shape"));
    open(HALF_TIME_ADDRESS);
    const again = await screen.findByRole("button", { name: copy.again });
    load.mockResolvedValue(report);
    act(() => again.click());
    expect(await screen.findByRole("region", { name: copy.whose })).toBeInTheDocument();
  });
});

describe("a member's posters", () => {
  it.each(report.members.map((member) => [member.team_name, member] as const))(
    "are eight for %s, each with its figure",
    async (team, member) => {
      open(halfTimeAddress(member.entry_id));
      const posters = [...(await strip(team)).children] as HTMLElement[];
      expect(posters).toHaveLength(8);
      expect(screen.getAllByRole("heading", { level: 1 })).toHaveLength(1);
      expect(posters[0]).toHaveTextContent(`${member.place}.`);
      expect(posters[0]).toHaveTextContent(String(member.total_points));
      expect(posters[2]).toHaveTextContent(String(member.best_week.points));
      expect(posters[2]).toHaveTextContent(String(member.worst_week.points));
      expect(posters[3]).toHaveTextContent(String(member.captain.points));
      expect(posters[5]).toHaveTextContent(String(member.bench.points));
      expect(within(posters[6]!).queryAllByRole("listitem")).toHaveLength(member.chips.length);
      expect(within(posters[7]!).getAllByRole("term")).toHaveLength(6);
      expect(document.body.textContent).not.toMatch(AS_A_CHANCE);
    },
  );

  it("say what a member without a transfer or a chip did", async () => {
    open(halfTimeAddress(4));
    const posters = [...(await strip("Team 4")).children] as HTMLElement[];
    expect(posters[4]).toHaveTextContent(copy.noTransfer);
    expect(posters[6]).toHaveTextContent(copy.noChip);
  });

  it("show the one transfer of a member who made one, once", async () => {
    open(halfTimeAddress(2));
    const poster = (await strip("Team 2")).children[4] as HTMLElement;
    expect(poster).toHaveTextContent(copy.onlyTransfer);
    expect(within(poster).getAllByText("P22")).toHaveLength(1);
    expect(poster).not.toHaveTextContent(copy.worstTransfer);
  });

  it("show the best and the worst of several, and praise even a worst one that paid", async () => {
    const best = { gameweek: 2, sold: "Mitchell", bought: "De Cuyper", points: 37, weeks: 13 };
    const with_ = (worst: typeof best) => ({
      ...report,
      members: [{ ...report.members[0]!, transfers: { count: 5, best, worst } }],
    });
    load.mockResolvedValue(with_({ ...best, sold: "Ndiaye", bought: "Belloumi", points: -3 }));
    open(halfTimeAddress(1));
    const poster = (await strip("Team 1")).children[4] as HTMLElement;
    expect(poster).toHaveTextContent("+37");
    expect(poster).toHaveTextContent(copy.stayed("Mitchell", 13));
    expect(poster).toHaveTextContent("−3");
    expect(poster).toHaveTextContent(copy.instead("Ndiaye", 2));
    cleanup();
    load.mockResolvedValue(with_({ ...best, sold: "Ndiaye", bought: "Belloumi", points: 4 }));
    open(halfTimeAddress(1));
    expect((await strip("Team 1")).children[4]).toHaveTextContent(copy.evenTheWorst);
  });

  it("are nobody's where the report does not name the team", async () => {
    open(halfTimeAddress(99));
    expect(await screen.findByText(copy.unknown)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: copy.another })).toHaveAttribute(
      "href",
      HALF_TIME_ADDRESS,
    );
  });

  it("read in English too", async () => {
    open(halfTimeAddress(1), "en");
    const posters = await screen.findByRole("list", { name: HALF_TIME_COPY.en.posters("Team 1") });
    expect(posters).toHaveTextContent("You lead at half-time.");
  });
});

describe("the last poster's buttons", () => {
  const image = new Blob(["image"], { type: "image/png" });

  it("copy the member's own address", async () => {
    const writeText = vi.fn(async () => undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    open(halfTimeAddress(2));
    const button = await screen.findByRole("button", { name: copy.link });
    await act(async () => button.click());
    expect(writeText).toHaveBeenCalledWith(`${location.origin}${halfTimeAddress(2)}`);
    expect(screen.getByRole("button", { name: copy.copied })).toBeInTheDocument();
    vi.unstubAllGlobals();
  });

  it("save the summary as an image, and say when it could not be made", async () => {
    vi.mocked(summaryImage).mockResolvedValueOnce(image);
    const saved: string[] = [];
    URL.createObjectURL = vi.fn(() => "blob:poster");
    URL.revokeObjectURL = vi.fn();
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (
      this: HTMLAnchorElement,
    ) {
      saved.push(this.download);
    });
    open(halfTimeAddress(1));
    const button = await screen.findByRole("button", { name: copy.save });
    await act(async () => button.click());
    expect(saved).toEqual([`${copy.title} Team 1.png`]);
    const [, summary] = vi.mocked(summaryImage).mock.calls[0]!;
    expect(summary).toMatchObject({ team: "Team 1", address: `${location.host}/devre-arasi` });
    expect(summary.rows).toHaveLength(6);

    vi.mocked(summaryImage).mockRejectedValueOnce(new Error("no canvas"));
    await act(async () => button.click());
    await waitFor(() => expect(screen.getByText(copy.noImage)).toBeInTheDocument());
    click.mockRestore();
  });
});
