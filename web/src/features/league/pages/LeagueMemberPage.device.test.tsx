/**
 * The device solve on the member page: offered where the publisher wrote the member's
 * inputs, the plan it proves shown with its ready mark and its transfers, one answer at a
 * time with the service, a solve still running or a plan it finished ended by a new selection
 * and by no read that lands, and nothing offered where the inputs are absent or the manager's
 * word is on.
 */

import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, useSearchParams } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import fixture from "../../../fixtures/device-plan/instances.json";
import {
  mockEntryAdviceEnvelope,
  mockEntryAdviceIndex,
  mockEntrySquadEnvelopes,
  mockLeagueMembersEnvelope,
} from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES } from "../../../i18n/messages";
import type {
  AdviceClient,
  AdviceJobStatus,
  AdviceReadResult,
  AdviceRequest,
  AdviceRequestResult,
} from "../advice/adviceClient";
import type { DevicePlanReply, DevicePlanRequest } from "../device/deviceSolver.worker";
import type { DevicePlanDocument, DevicePlanEntry } from "../device/types";
import type { DeviceSolver } from "../device/useDevicePlan";
import type { EntryAdviceIndex, EntrySquad, LeagueViewEnvelope } from "../types";
import { LeagueMemberView } from "./LeagueMemberPage";
import type { LeagueMemberViewProps } from "./memberPageTypes";
import { exampleCalendar } from "../../../fixtures/forwarder";
import { exampleTree, withLeague, withLeagueQueries } from "../../../testSupport/league";
import type { RequestOptions } from "../../../data/request";
import { StaticOnlyAdviceClient } from "../advice/adviceClient";

afterEach(cleanup);

const ENTRY = 35249001;
const MEMBERS = mockLeagueMembersEnvelope.payload.members;
const INDEX = mockEntryAdviceIndex(ENTRY).payload;
/** The same publish with the manager's word solved for the member. */
const WORD_INDEX: EntryAdviceIndex = {
  ...INDEX,
  evidence: {
    available: true,
    path: `advice/${ENTRY}/saf-puan/1/hoca-sozu.json`,
    applied_count: 1,
    source_kind: "synthetic_fixture",
    source_label: "club_news_v1.fixture.json",
    clubs_covered: ["Arsenal"],
    rule_version: "managers_word_rule_v1",
  },
};
/** A device menu, as the tree publishes every member now: nothing computed, nothing listed. */
const DEVICE_INDEX: EntryAdviceIndex = {
  ...INDEX,
  windows: { "saf-puan": [], "ortak-koru": [], "fark-yarat": [] },
  computed: [],
  unavailable: [],
  menu: "device",
};
const copy = MESSAGES.tr.leagueMembers;
const PLAN_SHOWN = copy.squadAfterTitle;
const document = fixture.document as unknown as DevicePlanDocument;
const member = fixture.members[2]!;
const entryBlock = member.entry as unknown as DevicePlanEntry;
/** The players the device's plan brings in, by the names the document gives them. */
const TRANSFERS_IN = member.reference.moves.map(
  (move) => document.players.find((player) => player.id === move.in)!.name,
);

function squadWith(block: DevicePlanEntry | null): LeagueViewEnvelope<EntrySquad> {
  const base = mockEntrySquadEnvelopes[ENTRY]!;
  return {
    ...base,
    payload: {
      ...base.payload,
      source_snapshot_id: document.source_snapshot_id,
      device_plan: block,
    },
  };
}

/** The real model, answered in process without a worker thread. */
class CannedSolver implements DeviceSolver {
  onmessage: ((event: MessageEvent<DevicePlanReply>) => void) | null = null;
  /** Holding the fifteen instead: a plan that makes no transfer. Or no plan at all. */
  private readonly hold: boolean | "fail";
  constructor(hold: boolean | "fail" = false) {
    this.hold = hold;
  }
  terminate(): void {}
  postMessage(request: DevicePlanRequest): void {
    const reply: DevicePlanReply = {
      id: request.id,
      kind: "answer",
      answer: {
        objective_scaled: 0,
        chip: null,
        objective: member.reference.objective_value,
        squad: member.reference.squad,
        starting_xi: member.reference.starting_xi,
        captain: member.reference.captain,
        vice_captain: member.reference.vice_captain,
        bench: member.reference.bench,
        transfers_in: this.hold ? [] : member.reference.transfers_in,
        transfers_out: this.hold ? [] : member.reference.transfers_out,
        transfer_hit_points: this.hold ? 0 : member.reference.transfer_hit_points,
        expected_own_points: member.reference.expected_own_points,
        hold_points: member.reference.hold_points,
        moves: this.hold ? [] : member.reference.moves,
        expected_gain_vs_hold: this.hold ? 0 : member.reference.expected_gain_vs_hold,
        seconds: 0.42,
      },
    };
    queueMicrotask(() => {
      this.onmessage?.({
        data: { id: request.id, kind: "ready" },
      } as MessageEvent<DevicePlanReply>);
      this.onmessage?.({
        data: this.hold === "fail" ? { id: request.id, kind: "failed" } : reply,
      } as MessageEvent<DevicePlanReply>);
    });
  }
}

/** A worker that loads and never answers: its solve is still running while the page changes. */
class StillSolving implements DeviceSolver {
  onmessage: ((event: MessageEvent<DevicePlanReply>) => void) | null = null;
  terminated = false;
  postMessage(request: DevicePlanRequest): void {
    queueMicrotask(() =>
      this.onmessage?.({
        data: { id: request.id, kind: "ready" },
      } as MessageEvent<DevicePlanReply>),
    );
  }
  terminate(): void {
    this.terminated = true;
  }
}

/** Moves the selection to a three-week window and back, through the URL as the page does. */
function SwitchWindow() {
  const [params, setParams] = useSearchParams();
  const to = (window: string) => {
    const next = new URLSearchParams(params);
    next.set("window", window);
    setParams(next);
  };
  return (
    <>
      <button type="button" onClick={() => to("3")}>
        to-3
      </button>
      <button type="button" onClick={() => to("1")}>
        to-1
      </button>
    </>
  );
}

/** Switches the manager's word on, through the URL as the page does. */
function SwitchWord() {
  const [params, setParams] = useSearchParams();
  const on = () => {
    const next = new URLSearchParams(params);
    next.set("llm", "on");
    setParams(next);
  };
  return (
    <button type="button" onClick={on}>
      word-on
    </button>
  );
}

class ServiceClient implements AdviceClient {
  async readAdvice(): Promise<AdviceReadResult> {
    return { kind: "not-computed" };
  }
  /** The published baseline is the example tree's document, as the static client reads it. */
  readPublished(request: AdviceRequest, options?: RequestOptions): Promise<AdviceReadResult> {
    return new StaticOnlyAdviceClient(exampleTree.entryAdvice).readPublished(request, options);
  }
  async requestAdvice(request: AdviceRequest): Promise<AdviceRequestResult> {
    return {
      kind: "advice",
      envelope: mockEntryAdviceEnvelope(request.entryId, request.strategy, request.window),
      source: "api-cache",
    };
  }
  async readJob(jobId: string): Promise<AdviceJobStatus> {
    return { jobId, status: "completed" };
  }
}

/** The shared device document, as the tree serves it. */
async function deviceDocument(): Promise<LeagueViewEnvelope<DevicePlanDocument>> {
  return {
    contract_version: "provisional_league_ui_v1",
    generated_at_utc: "2026-10-03T00:00:00Z",
    source_kind: "live",
    payload: document,
  };
}

function renderView(
  squad: LeagueViewEnvelope<EntrySquad>,
  search = "mode=saf-puan&window=1",
  hold: boolean | "fail" = false,
  index: EntryAdviceIndex = INDEX,
) {
  return render(
    <LanguageProvider initialLanguage="tr">
      <MemoryRouter initialEntries={[`/league/352490/members/${ENTRY}?${search}`]}>
        <SwitchWindow />
        <SwitchWord />
        {withLeague(
          <LeagueMemberView
            squad={squad}
            advice={null}
            adviceIssue="not-listed"
            members={MEMBERS}
            index={index}
            client={new ServiceClient()}
            deviceDependencies={{
              loadDocument: deviceDocument,
              createSolver: () => new CannedSolver(hold),
              now: () => new Date("2026-10-03T01:02:03Z"),
            }}
          />,
        )}
      </MemoryRouter>
    </LanguageProvider>,
  );
}

/** The page's compute button where a press solves on the device; null where it would not. */
const deviceButton = () =>
  globalThis.document.querySelector<HTMLButtonElement>("button[data-device-compute]");
/** Every compute button on the page: there is one, wherever it stands. */
const computeButtons = () => screen.queryAllByRole("button", { name: copy.computeButton });
/** The panel's line for a run that finished; it holds the plan's ready mark. */
const deviceDone = (container: HTMLElement) =>
  container.querySelector("[data-device-state='done']");

describe("the device solve on the member page", () => {
  it("is offered where the publisher wrote the member's inputs, and nowhere else", () => {
    renderView(squadWith(entryBlock));
    expect(deviceButton()).not.toBeNull();
    cleanup();
    renderView(squadWith(null));
    expect(deviceButton()).toBeNull();
    cleanup();
    renderView(squadWith(entryBlock), "mode=saf-puan&window=3");
    expect(deviceButton()).toBeNull();
  });

  it("is not offered while the manager's word is on, which only the service solves", () => {
    renderView(squadWith(entryBlock), "mode=saf-puan&window=1", false, WORD_INDEX);
    expect(deviceButton()).not.toBeNull();
    cleanup();
    renderView(squadWith(entryBlock), "mode=saf-puan&window=1&llm=on", false, WORD_INDEX);
    expect(deviceButton()).toBeNull();
  });

  it("does not keep a plan it proved once the manager's word is switched on", async () => {
    const { container } = renderView(
      squadWith(entryBlock),
      "mode=saf-puan&window=1",
      false,
      WORD_INDEX,
    );
    await act(async () => deviceButton()!.click());
    await waitFor(() => expect(deviceDone(container)).not.toBeNull());
    await act(async () => screen.getByText("word-on").click());
    expect(deviceDone(container)).toBeNull();
    expect(screen.queryByText(PLAN_SHOWN)).toBeNull();
    expect(deviceButton()).toBeNull();
  });

  it("shows the plan the device proved, with its ready mark and its transfers", async () => {
    const { container } = renderView(squadWith(entryBlock));
    expect(screen.queryByText(PLAN_SHOWN)).toBeNull();
    await act(async () => deviceButton()!.click());
    await waitFor(() => expect(screen.getByText(PLAN_SHOWN)).toBeVisible());
    expect(deviceDone(container)).toHaveTextContent(copy.computeDone);
    for (const name of TRANSFERS_IN) expect(container).toHaveTextContent(name);
    expect(container).not.toHaveTextContent("%");
  });

  it("is dropped by a new selection and does not come back with the old one", async () => {
    const { container } = renderView(squadWith(entryBlock));
    await act(async () => deviceButton()!.click());
    await waitFor(() => expect(deviceDone(container)).not.toBeNull());
    await act(async () => screen.getByText("to-3").click());
    expect(deviceDone(container)).toBeNull();
    expect(deviceButton()).toBeNull();
    await act(async () => screen.getByText("to-1").click());
    expect(deviceDone(container)).toBeNull();
    expect(screen.queryByText(PLAN_SHOWN)).toBeNull();
    expect(deviceButton()).not.toBeNull();
  });

  it("asks the service with the same button once the device has ended without a plan", async () => {
    const { container } = renderView(squadWith(entryBlock), undefined, "fail");
    await act(async () => deviceButton()!.click());
    await waitFor(() =>
      expect(container.querySelector("[data-device-state='failed']")).not.toBeNull(),
    );
    expect(deviceButton()).toBeNull();
    const [button, ...others] = computeButtons();
    expect(others).toEqual([]);
    await act(async () => button!.click());
    await waitFor(() =>
      expect(container).toHaveTextContent(copy.computeEcho(copy.computeEchoStates.done)),
    );
    // The service's plan is on the page, and it makes none of the device's transfers.
    expect(screen.getByText(PLAN_SHOWN)).toBeVisible();
    for (const name of TRANSFERS_IN) expect(container).not.toHaveTextContent(name);
  });

  it.each([
    ["its own address", ""],
    ["a page whose address names a chip", "?chip=3xc"],
  ])("runs once for the chips page, which starts it as it opens from %s", async (_, search) => {
    const base = squadWith(entryBlock);
    const { gameweek, season, chips } = base.payload;
    const weeks = [gameweek, gameweek + 1];
    const read = vi.fn(deviceDocument);
    const page = (tool?: "chips") => (
      <LanguageProvider initialLanguage="tr">
        <MemoryRouter initialEntries={[`/league/352490/members/${ENTRY}${search}`]}>
          {withLeagueQueries(
            <LeagueMemberView
              squad={{
                ...base,
                payload: {
                  ...base.payload,
                  chips: {
                    ...chips!,
                    states: Object.fromEntries(
                      Object.entries(chips!.states).map(([name, halves]) => [
                        name,
                        {
                          ...halves,
                          first_half: { ...halves!.first_half!, stop_event: weeks[1]! },
                        },
                      ]),
                    ),
                  },
                },
              }}
              advice={null}
              members={MEMBERS}
              index={INDEX}
              tool={tool}
              fixtures={{
                ...exampleCalendar({ season, gameweek, deadline: "2099-01-01T00:00:00Z" }),
                gameweeks: weeks.flatMap(
                  (week) =>
                    exampleCalendar({ season, gameweek: week, deadline: "2099-01-01T00:00:00Z" })
                      .gameweeks,
                ),
              }}
              deviceDependencies={{ loadDocument: read, createSolver: () => new CannedSolver() }}
            />,
          )}
        </MemoryRouter>
      </LanguageProvider>
    );
    const { rerender } = render(page(search === "" ? "chips" : undefined));
    rerender(page("chips"));
    await waitFor(() => expect(read).toHaveBeenCalled());
    await act(async () => {});
    expect(read).toHaveBeenCalledOnce();
  });

  it("is one button: on the decision first, under the settings once one is changed", async () => {
    const { container } = renderView(squadWith(entryBlock), undefined, false, {
      ...DEVICE_INDEX,
      evidence: WORD_INDEX.evidence,
    });
    const inDecision = () => container.querySelector("[data-decision-compute] button");
    const inSettings = () => container.querySelector("[data-compute-dock] button");
    expect(computeButtons()).toEqual([inDecision()]);
    expect(inSettings()).toBeNull();

    // The manager's word changes no plan made here, but the member is in the settings now.
    const word = container.querySelector<HTMLInputElement>(
      '#plan-settings input[type="checkbox"]',
    )!;
    await act(async () => word.click());
    expect(computeButtons()).toEqual([inSettings()]);
    expect(inDecision()).toBeNull();

    // It stays with the settings while the decision shows the plan it was pressed for.
    await act(async () => deviceButton()!.click());
    await waitFor(() => expect(deviceDone(container)).not.toBeNull());
    expect(computeButtons()).toEqual([inSettings()]);
    // The next empty decision has it again, whatever was changed before the plan.
    await act(async () => screen.getByText("to-3").click());
    await act(async () => screen.getByText("to-1").click());
    expect(computeButtons()).toEqual([inDecision()]);
  });

  it("moves under the settings when one of them is changed over a drawn plan", async () => {
    const { container } = renderView(squadWith(entryBlock), undefined, false, DEVICE_INDEX);
    await act(async () => deviceButton()!.click());
    await waitFor(() => expect(deviceDone(container)).not.toBeNull());
    const chip = container.querySelector<HTMLInputElement>('#plan-settings input[value="3xc"]')!;
    await act(async () => chip.click());
    expect(deviceDone(container)).toBeNull();
    expect(computeButtons()).toEqual([container.querySelector("[data-compute-dock] button")]);
  });

  it("offers its press in the decision itself, which stands empty no longer", async () => {
    const { container } = renderView(
      squadWith(entryBlock),
      "mode=saf-puan&window=1",
      false,
      DEVICE_INDEX,
    );
    const decision = screen.getByRole("region", { name: copy.decisionTitle });
    const press = () => decision.querySelector<HTMLButtonElement>("[data-decision-compute] button");
    expect(press()).toHaveTextContent(copy.computeButton);
    await act(async () => press()!.click());
    await waitFor(() => expect(deviceDone(container)).not.toBeNull());
    expect(screen.getByText(PLAN_SHOWN)).toBeVisible();
    for (const name of TRANSFERS_IN) expect(container).toHaveTextContent(name);
    expect(press()).toBeNull();
    // The button it began with is gone, so focus goes to the heading over the plan.
    expect(screen.getByRole("heading", { name: copy.decisionTitle })).toHaveFocus();
  });

  it("does not offer the decision's press where the device has nothing to solve", () => {
    const { container } = renderView(
      squadWith(null),
      "mode=saf-puan&window=1",
      false,
      DEVICE_INDEX,
    );
    expect(container.querySelector("[data-decision-compute]")).toBeNull();
  });

  it("says a device plan that holds the fifteen makes no transfer, without calling it published", async () => {
    const { container } = renderView(squadWith(entryBlock), "mode=saf-puan&window=1", true);
    await act(async () => deviceButton()!.click());
    await waitFor(() => expect(deviceDone(container)).not.toBeNull());
    const decision = screen.getByRole("region", { name: copy.decisionTitle });
    expect(decision).toHaveTextContent(copy.noMove);
    expect(decision).not.toHaveTextContent(/yayımlanan plan|yayınlanan plan/i);
  });
});

/** What the page has read of the index and the published advice. */
type Reads = Pick<LeagueMemberViewProps, "advice" | "adviceIssue" | "adviceLoading" | "index">;
const READING_INDEX: Reads = {
  advice: null,
  adviceIssue: "index-missing",
  adviceLoading: true,
  index: null,
};
const READING_ADVICE: Reads = {
  advice: null,
  adviceIssue: undefined,
  adviceLoading: true,
  index: INDEX,
};
const ALL_READ: Reads = {
  advice: null,
  adviceIssue: "published-missing",
  adviceLoading: false,
  index: INDEX,
};

/** The published plan for the selection, held to the capture the device's inputs are from. */
const PUBLISHED_ADVICE = (() => {
  const published = mockEntryAdviceEnvelope(ENTRY, "saf-puan", 1);
  return {
    ...published,
    payload: { ...published.payload, source_snapshot_id: document.source_snapshot_id },
  };
})();
const PUBLISHED_READ: Reads = { ...ALL_READ, advice: PUBLISHED_ADVICE, adviceIssue: undefined };

/** The member page as its reads land, its device solving in the workers it creates. */
function memberPage(createSolver: () => DeviceSolver) {
  const squad = squadWith(entryBlock);
  const client = new ServiceClient();
  return (reads: Reads) => (
    <LanguageProvider initialLanguage="tr">
      <MemoryRouter initialEntries={[`/league/352490/members/${ENTRY}?mode=saf-puan&window=1`]}>
        <SwitchWindow />
        {withLeague(
          <LeagueMemberView
            squad={squad}
            members={MEMBERS}
            client={client}
            deviceDependencies={{
              loadDocument: deviceDocument,
              // Written inline, as a caller may: each rerender of the page gives the device
              // new timers.
              setTimer: (callback: () => void, milliseconds: number) =>
                setTimeout(callback, milliseconds),
              clearTimer: (handle: unknown) =>
                clearTimeout(handle as ReturnType<typeof setTimeout>),
              createSolver,
            }}
            {...reads}
          />,
        )}
      </MemoryRouter>
    </LanguageProvider>
  );
}

describe("a device solve on the member page as the page's reads land", () => {
  /** The page from its first reads, its device solving in a worker that does not answer. */
  async function solvingFrom(first: Reads) {
    const workers: StillSolving[] = [];
    const page = memberPage(() => {
      const made = new StillSolving();
      workers.push(made);
      return made;
    });
    const { container, rerender } = render(page(first));
    await act(async () => deviceButton()!.click());
    await waitFor(() =>
      expect(container.querySelector("[data-device-state='solving']")).not.toBeNull(),
    );
    return { container, workers, land: (reads: Reads) => rerender(page(reads)) };
  }

  /**
   * A new selection still ends the solve. The device's own cleanup ends it before the page's
   * reset runs; the page's reset is what "is dropped by a new selection" above shows.
   */
  async function endsWithTheSelection(container: HTMLElement, worker: StillSolving) {
    await act(async () => screen.getByText("to-3").click());
    expect(worker.terminated).toBe(true);
    await act(async () => screen.getByText("to-1").click());
    expect(container.querySelector("[data-device-state]")).toBeNull();
    expect(deviceButton()).toBeEnabled();
  }

  it("goes on solving when the index read lands after it began", async () => {
    const { container, workers, land } = await solvingFrom(READING_INDEX);
    land(READING_ADVICE);
    await act(async () => {});
    expect(container.querySelector("[data-device-state='solving']")).not.toBeNull();
    expect(workers).toHaveLength(1);
    expect(workers[0]!.terminated).toBe(false);
    await endsWithTheSelection(container, workers[0]!);
  });

  it("goes on solving when the advice read lands and the service may now be asked", async () => {
    const { container, workers, land } = await solvingFrom(READING_ADVICE);
    land(ALL_READ);
    await act(async () => {});
    expect(container.querySelector("[data-device-state='solving']")).not.toBeNull();
    expect(workers).toHaveLength(1);
    expect(workers[0]!.terminated).toBe(false);
    await endsWithTheSelection(container, workers[0]!);
  });

  it("keeps the plan it finished when the published plan lands after it", async () => {
    const page = memberPage(() => new CannedSolver());
    const { container, rerender } = render(page(READING_INDEX));
    await act(async () => deviceButton()!.click());
    await waitFor(() => expect(deviceDone(container)).not.toBeNull());
    rerender(page(PUBLISHED_READ));
    await act(async () => {});
    expect(deviceDone(container)).not.toBeNull();
    // The published plan makes no transfer, so the device's transfers say whose plan is shown.
    for (const name of TRANSFERS_IN) expect(container).toHaveTextContent(name);
  });
});
