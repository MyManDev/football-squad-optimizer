/**
 * The chips page once the week's deadline has passed: the published chip record is from
 * before it, so a chip played at that deadline would still stand as available. The page
 * reads the played week from the forwarder and writes the chip in; an open week reads
 * nothing and draws the published record.
 */
import { cleanup, render, screen, waitFor, within } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import { exampleBundle, exampleMember, exampleTable } from "../../../fixtures/forwarder";
import { mockEntrySquadEnvelopes, mockLeagueMembersEnvelope } from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES } from "../../../i18n/messages";
import { withLeagueQueries } from "../../../testSupport/league";
import type { MemberWeek } from "../../liveScore/weekLive";
import { CHIP_CALENDAR_COPY } from "../chips/chipCalendarCopy";
import type { ForwarderClient } from "../forwarder/client";
import type { MemberLiveDependencies } from "../live/useMemberLiveScore";
import { LeagueMemberView } from "./LeagueMemberPage";
import type { LeagueMemberViewProps } from "./memberPageTypes";

afterEach(cleanup);

const ENTRY = 35249001;
const OWN = mockEntrySquadEnvelopes[ENTRY]!;
const { season, gameweek, source_snapshot_id: capture } = OWN.payload;
const DEADLINE = "2026-08-21T17:30:00Z";
const COPY = MESSAGES.tr.leagueMembers;

type Bundle = Awaited<ReturnType<ForwarderClient["entryBundle"]>>;

function dependencies(week: MemberWeek, table = true) {
  const forwarder = {
    entryBundle: vi.fn<ForwarderClient["entryBundle"]>(async (entry, asked): Promise<Bundle> => ({
      ok: true,
      document: exampleBundle(entry, asked, week),
      copy: "miss",
    })),
    liveWeek: vi.fn<ForwarderClient["liveWeek"]>(async () => ({
      ok: false,
      reason: "not_found",
    })),
  };
  const loadTable = vi.fn<NonNullable<MemberLiveDependencies["loadTable"]>>(async () => {
    if (!table) throw new Error("no table");
    return {
      contract_version: "provisional_league_ui_v1",
      generated_at_utc: DEADLINE,
      source_kind: "live",
      payload: exampleTable({ season, gameweek, capture: capture! }),
    };
  });
  return { forwarder, loadTable };
}

function renderChips(props: Partial<LeagueMemberViewProps>) {
  return render(
    <LanguageProvider initialLanguage="tr">
      <MemoryRouter initialEntries={[`/league/352490/members/${ENTRY}/chips`]}>
        {withLeagueQueries(
          <LeagueMemberView
            squad={OWN}
            advice={null}
            members={mockLeagueMembersEnvelope.payload.members}
            tool="chips"
            {...props}
          />,
        )}
      </MemoryRouter>
    </LanguageProvider>,
  );
}

/** The chips the page lists as played, each with its week. */
function played(): string[] {
  const list = screen.queryByRole("region", { name: CHIP_CALENDAR_COPY.tr.playedTitle });
  return list === null
    ? []
    : within(list)
        .getAllByRole("listitem")
        .map((item) => item.firstChild?.textContent ?? "");
}
const playedNow = (chip: keyof typeof COPY.chipNames) =>
  CHIP_CALENDAR_COPY.tr.played(COPY.chipNames[chip]!, gameweek);

describe("the chips page after the deadline", () => {
  it("writes in the chip played at the deadline", async () => {
    const live = dependencies({ ...exampleMember(ENTRY, gameweek), active_chip: "bboost" });
    renderChips({ deadlinePassed: DEADLINE, liveDependencies: live });
    await waitFor(() => expect(played()).toEqual([playedNow("bboost")]));
    // The closed week's chips can no longer be changed, so nothing is placed; and no calendar
    // is promised for the next week, whose chips have most of the half left.
    expect(document.querySelector("[data-chip-calendar]")).toBeNull();
    expect(screen.queryByText(CHIP_CALENDAR_COPY.tr.closed(gameweek + 1))).toBeNull();
    expect(live.forwarder.entryBundle).toHaveBeenCalledExactlyOnceWith(
      ENTRY,
      gameweek,
      expect.anything(),
    );
    expect(live.forwarder.liveWeek).not.toHaveBeenCalled();
  });

  it("writes the chip in when the capture's table cannot be read", async () => {
    const live = dependencies({ ...exampleMember(ENTRY, gameweek), active_chip: "3xc" }, false);
    renderChips({ deadlinePassed: DEADLINE, liveDependencies: live });
    await waitFor(() => expect(played()).toEqual([playedNow("3xc")]));
  });

  it("keeps the published record when no chip was played", async () => {
    const live = dependencies(exampleMember(ENTRY, gameweek));
    renderChips({ deadlinePassed: DEADLINE, liveDependencies: live });
    await waitFor(() => expect(live.forwarder.entryBundle).toHaveBeenCalledOnce());
    expect(played()).toEqual([]);
  });

  it("does not take a chip from a bundle that names another week", async () => {
    const live = dependencies({ ...exampleMember(ENTRY, gameweek - 1), active_chip: "bboost" });
    renderChips({ deadlinePassed: DEADLINE, liveDependencies: live });
    await waitFor(() => expect(live.forwarder.entryBundle).toHaveBeenCalledOnce());
    expect(played()).toEqual([]);
  });

  it("reads nothing while the week is open", async () => {
    const live = dependencies({ ...exampleMember(ENTRY, gameweek), active_chip: "bboost" });
    renderChips({ deadlinePassed: null, liveDependencies: live });
    expect(played()).toEqual([]);
    await waitFor(() => expect(live.forwarder.entryBundle).not.toHaveBeenCalled());
  });
});
