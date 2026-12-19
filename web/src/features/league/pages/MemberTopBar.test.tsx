/**
 * The member page's top bar leads to this member's LIVE page: under the league's address for
 * a league's member, and under /entry for a team on its own. It does so only on match days,
 * while the live week is being played. The tag follows the score bug, so it never stands
 * between the team's name and its week.
 */
import { cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import { mockEntrySquadEnvelopes, mockLeagueMembersEnvelope } from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES } from "../../../i18n/messages";
import { EXAMPLE_LEAGUE, withLeague } from "../../../testSupport/league";
import type { Fixture, FixturesPayload } from "../../fixtures/types";
import { MemberTopBar } from "./MemberTopBar";

afterEach(cleanup);

const ENTRY = 35249001;
const SQUAD = mockEntrySquadEnvelopes[ENTRY]!;

function match(id: number, kickoff: string): Fixture {
  return {
    fixture_id: id,
    kickoff_utc: kickoff,
    home: { team_id: 1, name: "Arsenal", short_name: "ARS" },
    away: { team_id: 2, name: "Chelsea", short_name: "CHE" },
    finished: false,
    home_score: null,
    away_score: null,
  };
}

/** A week whose deadline is the 19th at 11:00, played from the 19th to the 21st. */
const CALENDAR: FixturesPayload = {
  season: "2026-27",
  source_snapshot_id: "test",
  captured_at_utc: "2026-12-18T02:00:00Z",
  current_gameweek: 15,
  unscheduled_count: 0,
  gameweeks: [
    {
      gameweek: 16,
      deadline_utc: "2026-12-19T11:00:00Z",
      fixtures: [match(1, "2026-12-19T12:30:00Z"), match(2, "2026-12-21T20:00:00Z")],
    },
  ],
};
const BEFORE_THE_WEEK = Date.parse("2026-12-18T12:00:00Z");
const IN_THE_WEEK = Date.parse("2026-12-20T10:00:00Z");

function show(leagueId: number, now = IN_THE_WEEK) {
  render(
    <LanguageProvider initialLanguage="tr">
      <MemoryRouter>
        {withLeague(
          <MemberTopBar
            squad={SQUAD}
            members={mockLeagueMembersEnvelope.payload.members}
            fixtures={CALENDAR}
            deadlinePassed={null}
            now={now}
          />,
          { ...EXAMPLE_LEAGUE, leagueId },
        )}
      </MemoryRouter>
    </LanguageProvider>,
  );
  return screen.queryByRole("link", { name: MESSAGES.tr.shell.live });
}

describe("the top bar's way to LIVE", () => {
  it("opens a league member's LIVE page under the league's address", () => {
    expect(show(EXAMPLE_LEAGUE.leagueId)).toHaveAttribute(
      "href",
      `/league/${EXAMPLE_LEAGUE.leagueId}/members/${ENTRY}/live`,
    );
  });

  it("opens a team on its own at its /entry address", () => {
    expect(show(0)).toHaveAttribute("href", `/entry/${ENTRY}/live`);
  });

  it("follows the score bug, after the team's name and its week", () => {
    const link = show(EXAMPLE_LEAGUE.leagueId)!;
    const bar = link.closest("header")!;
    expect(bar.lastElementChild).toBe(link);
    expect(screen.getByRole("heading", { level: 1 }).compareDocumentPosition(link)).toBe(
      Node.DOCUMENT_POSITION_FOLLOWING,
    );
  });

  it("is not there before the week's first kickoff", () => {
    expect(show(EXAMPLE_LEAGUE.leagueId, BEFORE_THE_WEEK)).toBeNull();
  });
});
