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
import { withLeague } from "../../../testSupport/league";
import type { MemberWeek } from "../../liveScore/weekLive";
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
        {withLeague(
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

/** The first half's cell of one chip's column in the chip table. */
function firstHalf(chip: keyof typeof COPY.chipNames): HTMLElement {
  const table = screen.getByRole("table");
  const column = within(table)
    .getAllByRole("columnheader")
    .findIndex((header) => header.textContent === COPY.chipNames[chip]);
  expect(column).toBeGreaterThanOrEqual(0);
  // The header row opens with an empty cell, the body rows with their row header.
  const row = within(table).getAllByRole("row")[1]!;
  return within(row).getAllByRole("cell")[column]!;
}

describe("the chips page after the deadline", () => {
  it("writes in the chip played at the deadline", async () => {
    const live = dependencies({ ...exampleMember(ENTRY, gameweek), active_chip: "bboost" });
    renderChips({ deadlinePassed: DEADLINE, liveDependencies: live });
    await waitFor(() => expect(firstHalf("bboost")).toHaveAttribute("data-state", "used"));
    expect(firstHalf("bboost")).toHaveTextContent(COPY.weekLabel(gameweek));
    expect(firstHalf("wildcard")).toHaveAttribute("data-state", "available");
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
    await waitFor(() => expect(firstHalf("3xc")).toHaveAttribute("data-state", "used"));
  });

  it("keeps the published record when no chip was played", async () => {
    const live = dependencies(exampleMember(ENTRY, gameweek));
    renderChips({ deadlinePassed: DEADLINE, liveDependencies: live });
    await waitFor(() => expect(live.forwarder.entryBundle).toHaveBeenCalledOnce());
    for (const chip of ["wildcard", "freehit", "bboost", "3xc"] as const) {
      expect(firstHalf(chip)).toHaveAttribute("data-state", "available");
    }
  });

  it("does not take a chip from a bundle that names another week", async () => {
    const live = dependencies({ ...exampleMember(ENTRY, gameweek - 1), active_chip: "bboost" });
    renderChips({ deadlinePassed: DEADLINE, liveDependencies: live });
    await waitFor(() => expect(live.forwarder.entryBundle).toHaveBeenCalledOnce());
    expect(firstHalf("bboost")).toHaveAttribute("data-state", "available");
  });

  it("reads nothing while the week is open", async () => {
    const live = dependencies({ ...exampleMember(ENTRY, gameweek), active_chip: "bboost" });
    renderChips({ deadlinePassed: null, liveDependencies: live });
    expect(firstHalf("bboost")).toHaveAttribute("data-state", "available");
    await waitFor(() => expect(live.forwarder.entryBundle).not.toHaveBeenCalled());
  });
});
