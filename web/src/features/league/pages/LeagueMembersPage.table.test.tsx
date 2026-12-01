/**
 * The league table as direction D draws it (D-Lig): the column order, the gap to the
 * leader, the viewer's lime row, the score bug and the viewer's chips and chaser, which
 * exist only once the visitor has said who they are. No row carries a control to say so.
 */

import { cleanup, render, screen, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, beforeEach, describe, expect, it } from "vitest";

import { exampleCalendar } from "../../../fixtures/forwarder";
import { mockEntrySquadEnvelopes, mockLeagueMembersEnvelope } from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES, type Language } from "../../../i18n/messages";
import { deadlineLong } from "../../../lib/format";
import { AS_A_CHANCE } from "../../../testSupport/honesty";
import { livePhase, liveWindow } from "../../liveScore/liveWindow";
import { LeagueMembersView } from "./LeagueMembersPage";
import { claimIn, forgetIdentity, withLeague } from "../../../testSupport/league";

afterEach(cleanup);
beforeEach(() => forgetIdentity());

const humans = mockLeagueMembersEnvelope.payload.members.filter(
  (member) => member.member_kind === "human",
);
const leader = humans[0]!;
const second = humans[1]!;

function show(
  props: Partial<Parameters<typeof LeagueMembersView>[0]> = {},
  language: Language = "tr",
) {
  return render(
    <LanguageProvider initialLanguage={language}>
      <MemoryRouter initialEntries={["/league/352490/members"]}>
        {withLeague(<LeagueMembersView envelope={mockLeagueMembersEnvelope} {...props} />)}
      </MemoryRouter>
    </LanguageProvider>,
  );
}

/** The top bar's score bug, or null when the page shows none. */
function scoreBug() {
  return document.querySelector<HTMLElement>("header dl");
}

function rowOf(managerName: string) {
  return screen.getByRole("link", { name: managerName }).closest("tr")!;
}

describe.each(["tr", "en"] as const)("the league table in %s", (language) => {
  const copy = MESSAGES[language].leagueMembers;

  it("reads rank, movement, team, last week, total and the gap to the leader, in that order", () => {
    show({}, language);
    const headers = screen.getAllByRole("columnheader");
    expect(headers.map((header) => header.textContent)).toEqual([
      copy.rank,
      copy.movement,
      copy.team,
      `${copy.lastWeekLabel}${copy.gameweekNetPointsFor(1)}`,
      copy.total,
      copy.leaderGap,
    ]);
    // The last week's header names the week and its net basis to a screen reader.
    expect(headers[3]).toHaveAccessibleName(copy.gameweekNetPointsFor(1));
    // The team is the first line of its cell and the manager, the link, the second.
    const cells = within(rowOf(second.manager_name!)).getAllByRole("cell");
    expect(cells[2]).toHaveTextContent(`${second.team_name}${second.manager_name}`);
  });

  it("gives every member's link, in the podium and in the table, the shared tap target", () => {
    show({}, language);
    const links = screen
      .getAllByRole("link")
      .filter((link) => /\/league\/352490\/members\/\d+$/.test(link.getAttribute("href") ?? ""));
    expect(links.length).toBeGreaterThanOrEqual(humans.length);
    for (const link of links) expect(link).toHaveClass("tap-target");
  });

  it("measures each gap from the leader's total, and the leader reads 'leader'", () => {
    show({}, language);
    const gap = (managerName: string) =>
      within(rowOf(managerName)).getAllByRole("cell").at(-1)!.textContent;
    expect(gap(leader.manager_name!)).toBe(copy.leaderMark);
    expect(gap(second.manager_name!)).toBe(String(leader.total_points! - second.total_points!));
    // A member with no published total has no gap: a dash, never the whole lead.
    const unknown = humans.findIndex((member) => member.total_points === null);
    expect(unknown).toBeGreaterThan(0);
    const unknownRow = screen.getAllByRole("row")[unknown + 1]!;
    expect(within(unknownRow).getAllByRole("cell").at(-1)!.textContent).toBe("—");
    expect(document.body.textContent).not.toMatch(AS_A_CHANCE);
  });

  it("has no gaps at all when the leader's own total is unknown", () => {
    const envelope = structuredClone(mockLeagueMembersEnvelope);
    envelope.payload.members[0]!.total_points = null;
    show({ envelope }, language);
    const gaps = screen
      .getAllByRole("row")
      .slice(1)
      .map((row) => within(row).getAllByRole("cell").at(-1)!.textContent);
    expect(new Set(gaps)).toEqual(new Set(["—"]));
  });

  it("gives no row a lime fill, a score bug or chips before the visitor says who they are", () => {
    show({}, language);
    expect(document.querySelector('tr[aria-current="true"]')).toBeNull();
    expect(scoreBug()).toBeNull();
    expect(
      screen.queryByRole("heading", { name: MESSAGES[language].memberResources.chipsTitle }),
    ).toBeNull();
    expect(screen.queryByText(copy.followerLabel)).toBeNull();
  });

  it("carries no control on any row to say who the visitor is, and no line asking for it", () => {
    show({}, language);
    expect(screen.queryByRole("button", { name: /Bu benim|This is me/ })).toBeNull();
    expect(document.body).not.toHaveTextContent(/Bu benim|This is me/);
    expect(document.body).not.toHaveTextContent(/Hangisi sensin|Which one is you/);
  });

  it("marks the viewer's own row and fills the score bug from the published row", () => {
    claimIn(leader.entry_id);
    show({}, language);
    const own = rowOf(leader.manager_name!);
    expect(own).toHaveAttribute("aria-current", "true");
    expect(own).toHaveTextContent(`· ${copy.viewerYouBadge}`);
    expect(document.querySelectorAll('tr[aria-current="true"]')).toHaveLength(1);
    // Rank among the members, total and the week net of its hit; without the squad
    // document there is no bank and no free-transfer cell, rather than a 0.
    const bug = scoreBug()!;
    expect(bug).toHaveTextContent(copy.rankLabel);
    expect(within(bug).getByText(`${leader.rank}/${humans.length}`)).toBeInTheDocument();
    expect(within(bug).getByText(String(leader.total_points))).toBeInTheDocument();
    expect(bug).not.toHaveTextContent(copy.bankLabel);
    expect(bug).not.toHaveTextContent(copy.freeTransfersLabel);
  });

  it("sets the viewer's mark after their name as a space, a word joiner and the mark", () => {
    claimIn(leader.entry_id);
    show({}, language);
    // The joiner is where a line may end when the last word and the mark cannot share one; without
    // it Firefox splits the word instead (see .viewerMark).
    const mark = screen.getByRole("link", { name: leader.manager_name! }).nextElementSibling!;
    expect([...mark.childNodes].map((node) => node.textContent)).toEqual([
      " ",
      "\u2060",
      `· ${copy.viewerYouBadge}`,
    ]);
  });

  it("states a chip played at the passed deadline as used, from the viewer's played week", () => {
    claimIn(leader.entry_id);
    const squad = mockEntrySquadEnvelopes[leader.entry_id!]!;
    const week = squad.payload.gameweek;
    const resources = MESSAGES[language].memberResources;
    const card = () =>
      screen.getByRole("heading", { name: resources.chipsTitle }).closest("section")!;
    // As published, before the deadline: the wildcard is there to play.
    show({ viewerSquad: squad }, language);
    expect(card()).toHaveTextContent(copy.chipLine.available);
    const before = card().textContent;
    cleanup();
    show(
      {
        viewerSquad: squad,
        deadlinePassed: true,
        viewerPlayedWeek: { active_chip: "wildcard", gameweek: week },
      },
      language,
    );
    expect(card().textContent).not.toBe(before);
    expect(card()).toHaveTextContent(copy.chipLine.used(week));
    // A week with no chip leaves the card as published.
    cleanup();
    show(
      {
        viewerSquad: squad,
        deadlinePassed: true,
        viewerPlayedWeek: { active_chip: null, gameweek: week },
      },
      language,
    );
    expect(card().textContent).toBe(before);
  });

  it("leaves the bank out of the bug once the week's deadline has passed", () => {
    claimIn(leader.entry_id);
    show(
      { viewerSquad: mockEntrySquadEnvelopes[leader.entry_id!]!, deadlinePassed: true },
      language,
    );
    expect(scoreBug()).toHaveTextContent(copy.rankLabel);
    expect(scoreBug()).not.toHaveTextContent(copy.bankLabel);
    expect(scoreBug()).not.toHaveTextContent(copy.freeTransfersLabel);
  });

  it("adds the viewer's chips, bank and chaser once their squad document is read", () => {
    claimIn(leader.entry_id);
    const squad = mockEntrySquadEnvelopes[leader.entry_id!]!;
    show({ viewerSquad: squad }, language);
    const resources = MESSAGES[language].memberResources;
    const chips = screen.getByRole("heading", { name: resources.chipsTitle }).closest("section")!;
    expect(chips).toHaveTextContent(resources.halves.first_half);
    expect(chips).toHaveTextContent(copy.chipNames.wildcard);
    expect(chips).toHaveTextContent(copy.chipLine.available);
    expect(scoreBug()).toHaveTextContent(copy.bankLabel);
    // This document does not know the free transfers, so the bug has no cell for them.
    expect(squad.payload.free_transfers_known).toBe(false);
    expect(scoreBug()).not.toHaveTextContent(copy.freeTransfersLabel);
    expect(chips).toHaveTextContent(copy.chipsHalfNote);
    const chaser = screen.getByText(copy.followerLabel, { exact: false });
    expect(chaser).toHaveTextContent(second.manager_name!);
    expect(chaser).toHaveTextContent(
      copy.followerBehind(String(leader.total_points! - second.total_points!)),
    );
  });

  it("names the chaser without a distance, and without a stray comma, when a total is unknown", () => {
    claimIn(leader.entry_id);
    const envelope = structuredClone(mockLeagueMembersEnvelope);
    envelope.payload.members.find((member) => member.entry_id === second.entry_id)!.total_points =
      null;
    show({ envelope }, language);
    const chaser = screen.getByText(copy.followerLabel, { exact: false });
    expect(chaser.textContent).toBe(`${copy.followerLabel} ${second.manager_name}.`);
  });

  it("calls a chaser with neither a manager nor a team an unknown member, never a number", () => {
    claimIn(leader.entry_id);
    const envelope = structuredClone(mockLeagueMembersEnvelope);
    const chaser = envelope.payload.members.find((member) => member.entry_id === second.entry_id)!;
    chaser.manager_name = null;
    chaser.team_name = null;
    show({ envelope }, language);
    expect(screen.getByText(copy.followerLabel, { exact: false })).toHaveTextContent(
      `${copy.followerLabel} ${copy.unknownMember}`,
    );
    expect(screen.queryByText(`#${second.entry_id}`, { exact: false })).toBeNull();
  });

  it("draws no chips and nothing beside the table when the document does not know the chips", () => {
    const last = humans.at(-1)!;
    claimIn(last.entry_id);
    const squad = structuredClone(mockEntrySquadEnvelopes[leader.entry_id!]!);
    squad.payload.entry = { ...squad.payload.entry, entry_id: last.entry_id! };
    squad.payload.chips!.known = false;
    show({ viewerSquad: squad }, language);
    const resources = MESSAGES[language].memberResources;
    expect(screen.queryByRole("heading", { name: resources.chipsTitle })).toBeNull();
    expect(screen.queryByText(copy.chipsHalfNote)).toBeNull();
    // The last member has no chaser, so the column has nothing to hold and is not drawn.
    expect(screen.queryByText(copy.followerLabel)).toBeNull();
    expect(screen.getByRole("table").closest("section")!.nextElementSibling).toBeNull();
  });

  it("holds the column beside the table, empty, while the last member's squad is read", () => {
    claimIn(humans.at(-1)!.entry_id);
    show({ viewerSquadPending: true }, language);
    expect(screen.getByRole("table").closest("section")!.nextElementSibling).toBeEmptyDOMElement();
  });

  it("ignores a squad document that belongs to someone else", () => {
    claimIn(leader.entry_id);
    show({ viewerSquad: mockEntrySquadEnvelopes[second.entry_id!]! }, language);
    expect(
      screen.queryByRole("heading", { name: MESSAGES[language].memberResources.chipsTitle }),
    ).toBeNull();
    expect(scoreBug()).not.toHaveTextContent(copy.bankLabel);
  });
});

describe.each(["tr", "en"] as const)(
  "the top bar between the deadline and the next publish in %s",
  (language) => {
    const copy = MESSAGES[language].leagueMembers;
    const { season, gameweek, scored_gameweek: scored } = mockLeagueMembersEnvelope.payload;
    const deadline = "2026-08-21T17:30:00Z";
    const next = "2026-08-28T17:30:00Z";
    // The week's matches all kick off at its deadline; the calendar names the week after.
    const oneWeek = exampleCalendar({ season, gameweek, deadline });
    const calendar = {
      ...oneWeek,
      gameweeks: [
        ...oneWeek.gameweeks,
        { gameweek: gameweek + 1, deadline_utc: next, fixtures: [] },
      ],
    };
    const playing = Date.parse(deadline) + 60 * 60_000;
    const after = Date.parse("2026-08-25T12:00:00Z");
    const live = (now: number) => {
      const phase = livePhase(calendar, now);
      return phase.on ? liveWindow(calendar, now).gameweek : phase.nextGameweek;
    };
    const bar = () => document.querySelector<HTMLElement>('header[data-zone="topbar"]')!;
    const weekHeader = () => screen.getAllByRole("columnheader")[3]!;

    it("names the published week while its matches are played, with last week beside it", () => {
      claimIn(leader.entry_id);
      show({ fixtures: calendar, now: playing, deadlinePassed: true }, language);
      expect(live(playing)).toBe(gameweek);
      expect(within(bar()).getByText(copy.weekLabel(gameweek))).toBeInTheDocument();
      expect(bar()).toHaveTextContent(copy.deadlinePassedLabel);
      expect(within(scoreBug()!).getByText(copy.lastWeekLabel)).toBeInTheDocument();
      expect(weekHeader()).toHaveTextContent(copy.lastWeekLabel);
    });

    it("names the coming week and its deadline once LIVE waits for it, and the scored week by itself", () => {
      claimIn(leader.entry_id);
      show({ fixtures: calendar, now: after, deadlinePassed: true }, language);
      expect(live(after)).toBe(gameweek + 1);
      expect(within(bar()).getByText(copy.weekLabel(gameweek + 1))).toBeInTheDocument();
      expect(bar()).toHaveTextContent(copy.deadlineLabel);
      expect(bar()).not.toHaveTextContent(copy.deadlinePassedLabel);
      expect(bar()).toHaveTextContent(deadlineLong(next, language === "tr" ? "tr-TR" : "en-GB"));
      // The members' week figures are the scored week's, two weeks before the bar's.
      const short = MESSAGES[language].common.gameweekShort(scored!);
      expect(within(scoreBug()!).getByText(short)).toBeInTheDocument();
      expect(within(scoreBug()!).queryByText(copy.lastWeekLabel)).toBeNull();
      expect(weekHeader()).toHaveTextContent(short);
      expect(weekHeader()).not.toHaveTextContent(copy.lastWeekLabel);
      expect(weekHeader()).toHaveAccessibleName(copy.gameweekNetPointsFor(scored!));
    });

    it("keeps the passed week where the calendar names none after it", () => {
      show({ fixtures: oneWeek, now: after, deadlinePassed: true }, language);
      expect(within(bar()).getByText(copy.weekLabel(gameweek))).toBeInTheDocument();
      expect(bar()).toHaveTextContent(copy.deadlinePassedLabel);
      expect(weekHeader()).toHaveTextContent(copy.lastWeekLabel);
    });
  },
);
