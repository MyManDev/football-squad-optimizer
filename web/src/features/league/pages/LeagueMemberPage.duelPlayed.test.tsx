/**
 * Side by side once the week's deadline has passed: the two published documents are from
 * before it, so the page sets each team's played picks in their place, read from the
 * forwarder. It draws nothing until both are read, and it never falls back to the squads
 * from before the deadline when the played picks cannot be read.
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
const RIVAL = 35249002;
const OWN = mockEntrySquadEnvelopes[ENTRY]!;
const THEIRS = mockEntrySquadEnvelopes[RIVAL]!;
const { season, gameweek, source_snapshot_id: capture } = OWN.payload;
const DEADLINE = "2026-08-21T17:30:00Z";
const COPY = MESSAGES.tr.leagueMembers;

const OWN_WEEK = exampleMember(ENTRY, gameweek);
const ORDER = OWN_WEEK.pick_order;
// The rival starts the member's first substitute in place of the eleventh pick, under
// another armband.
const RIVAL_WEEK: MemberWeek = {
  ...exampleMember(RIVAL, gameweek),
  pick_order: [...ORDER.slice(0, 10), ORDER[11]!, ORDER[10]!, ...ORDER.slice(12)],
  captain: ORDER[1]!,
  vice: ORDER[0]!,
};
const named = (element: number) => `Player ${element}`;

type Bundle = Awaited<ReturnType<ForwarderClient["entryBundle"]>>;

function dependencies(rival: (week: number) => Bundle | Promise<Bundle>) {
  const forwarder = {
    entryBundle: vi.fn<ForwarderClient["entryBundle"]>(async (entry, week) =>
      entry === RIVAL
        ? rival(week)
        : { ok: true, document: exampleBundle(entry, week, OWN_WEEK), copy: "miss" },
    ),
    liveWeek: vi.fn<ForwarderClient["liveWeek"]>(async () => ({
      ok: false,
      reason: "not_found",
    })),
  };
  const loadTable = vi.fn<NonNullable<MemberLiveDependencies["loadTable"]>>(async () => ({
    contract_version: "provisional_league_ui_v1",
    generated_at_utc: DEADLINE,
    source_kind: "live",
    payload: exampleTable({ season, gameweek, capture: capture! }),
  }));
  return { forwarder, loadTable };
}

const playedRival = (week: number): Bundle => ({
  ok: true,
  document: exampleBundle(RIVAL, week, RIVAL_WEEK),
  copy: "miss",
});

function renderDuel(props: Partial<LeagueMemberViewProps>) {
  return render(
    <LanguageProvider initialLanguage="tr">
      <MemoryRouter initialEntries={[`/league/352490/members/${ENTRY}/duel?duel=${RIVAL}`]}>
        {withLeague(
          <LeagueMemberView
            squad={OWN}
            advice={null}
            members={mockLeagueMembersEnvelope.payload.members}
            duelSquad={THEIRS}
            tool="duel"
            {...props}
          />,
        )}
      </MemoryRouter>
    </LanguageProvider>,
  );
}

const board = (container: HTMLElement) => container.querySelector<HTMLElement>("[data-duel]");
const sides = (container: HTMLElement) => within(board(container)!).getAllByRole("region");
const names = (side: HTMLElement) =>
  within(side)
    .getAllByRole("listitem")
    .map((row) => row.textContent ?? "");

describe("side by side after the deadline", () => {
  it("sets the two teams' played elevens side by side, not the documents' squads", async () => {
    const live = dependencies(playedRival);
    const { container } = renderDuel({ deadlinePassed: DEADLINE, liveDependencies: live });
    await waitFor(() => expect(board(container)).not.toBeNull());
    const [own, rival] = sides(container);
    for (const element of ORDER.slice(0, 11)) {
      expect(names(own!).some((row) => row.includes(named(element)))).toBe(true);
    }
    // The rival's eleven holds the pick the member benches and not the one he starts.
    expect(names(rival!).some((row) => row.includes(named(ORDER[11]!)))).toBe(true);
    expect(names(rival!).some((row) => row.includes(named(ORDER[10]!)))).toBe(false);
    // No row of either published document is drawn.
    const published = [...OWN.payload.starting_xi, ...THEIRS.payload.starting_xi].map(
      (player) => player.short_name || player.name,
    );
    for (const row of [...names(own!), ...names(rival!)]) {
      expect(published.some((name) => row.includes(name))).toBe(false);
    }
    expect(live.forwarder.entryBundle).toHaveBeenCalledWith(ENTRY, gameweek, expect.anything());
    expect(live.forwarder.entryBundle).toHaveBeenCalledWith(RIVAL, gameweek, expect.anything());
  });

  it("gives each side the armband it plays under", async () => {
    const live = dependencies(playedRival);
    const { container } = renderDuel({ deadlinePassed: DEADLINE, liveDependencies: live });
    await waitFor(() => expect(board(container)).not.toBeNull());
    const [own, rival] = sides(container);
    const captain = (side: HTMLElement) =>
      names(side).filter((row) => row.includes(MESSAGES.tr.squad.captainLabel));
    expect(captain(own!)).toHaveLength(1);
    expect(captain(own!)[0]).toContain(named(OWN_WEEK.captain!));
    expect(captain(rival!)).toHaveLength(1);
    expect(captain(rival!)[0]).toContain(named(ORDER[1]!));
  });

  it("draws nothing while the played picks are read", async () => {
    const live = dependencies(() => new Promise<Bundle>(() => {}));
    const { container } = renderDuel({ deadlinePassed: DEADLINE, liveDependencies: live });
    await waitFor(() => expect(live.forwarder.entryBundle).toHaveBeenCalledTimes(2));
    expect(board(container)).toBeNull();
    expect(screen.getByText(COPY.duelLoading)).toBeInTheDocument();
  });

  it("says the squad could not be read when a team's played picks cannot", async () => {
    const live = dependencies(() => ({ ok: false, reason: "upstream_unavailable" }));
    const { container } = renderDuel({ deadlinePassed: DEADLINE, liveDependencies: live });
    expect(await screen.findByText(COPY.duelUnreadable)).toBeInTheDocument();
    expect(board(container)).toBeNull();
  });

  it("takes no picks of another week for the week's", async () => {
    const live = dependencies((week) => ({
      ok: true,
      document: exampleBundle(RIVAL, week, { ...RIVAL_WEEK, gameweek: week - 1 }),
      copy: "miss",
    }));
    const { container } = renderDuel({ deadlinePassed: DEADLINE, liveDependencies: live });
    expect(await screen.findByText(COPY.duelUnreadable)).toBeInTheDocument();
    expect(board(container)).toBeNull();
  });
});

describe("side by side while the week is open", () => {
  it("sets the two published elevens side by side and reads no played picks", async () => {
    const live = dependencies(playedRival);
    const { container } = renderDuel({ deadlinePassed: null, liveDependencies: live });
    expect(board(container)).not.toBeNull();
    const [own] = sides(container);
    const first = OWN.payload.starting_xi[0]!;
    expect(names(own!).some((row) => row.includes(first.short_name || first.name))).toBe(true);
    await Promise.resolve();
    expect(live.forwarder.entryBundle).not.toHaveBeenCalled();
  });
});
