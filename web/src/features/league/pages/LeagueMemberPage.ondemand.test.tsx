/**
 * The member page with a compute service configured.
 *
 * With the service's capabilities, a selection nobody published is offered to Hesapla
 * instead of ending in "not listed", the request carries the member's switches, the
 * computed plan is held to the squad's capture, and a wait survives a reload. A published
 * selection is still shown at once with no request. And a bundle built with an origin
 * whose service is down is the static site, silent about the service until Hesapla is
 * pressed, never an error page.
 */

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";

import {
  mockEntryAdviceEnvelope,
  mockEntryAdviceChipEnvelope,
  mockEntryAdviceIndex,
  mockEntryAdviceTop100Envelope,
  mockEntrySquadEnvelopes,
  mockLeagueMembersEnvelope,
} from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES } from "../../../i18n/messages";
import type { AdviceCapabilities } from "../advice/adviceCapabilities";
import type {
  AdviceClient,
  AdviceJobStatus,
  AdviceReadResult,
  AdviceRequest,
  AdviceRequestResult,
} from "../advice/adviceClient";
import { rememberJob } from "../advice/adviceJobStore";
import { AdviceApiError, StaticOnlyAdviceClient } from "../advice/adviceClient";
import { CHIP_COPY } from "../advice/chipCopy";
import { COMPUTE_COPY } from "../advice/computeCopy";
import { TOP100_WEIGHTS } from "../advice/top100";
import type * as data from "../data";
import type { RequestOptions } from "../../../data/request";
import type { EntryAdvice, EntryAdviceIndex, LeagueViewEnvelope } from "../types";
import { LeagueMemberPage, LeagueMemberView } from "./LeagueMemberPage";
import { exampleTree, stubTree, withLeague } from "../../../testSupport/league";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllEnvs();
  vi.unstubAllGlobals();
});

/** The example publish with pure points solved for one week only: a longer window is unpublished. */
function oneWeekIndex(entryId: number): LeagueViewEnvelope<EntryAdviceIndex> {
  const index = mockEntryAdviceIndex(entryId);
  index.payload.windows = { ...index.payload.windows, "saf-puan": [1] };
  return index;
}

const ENTRY = 35249001;
const MEMBERS = mockLeagueMembersEnvelope.payload.members;
const INDEX = oneWeekIndex(ENTRY).payload;
const SQUAD = mockEntrySquadEnvelopes[ENTRY]!;
const copy = MESSAGES.tr.leagueMembers;
// A heading only a shown plan carries: its eleven drawn after the transfers.
const PLAN_SHOWN = copy.squadAfterTitle;
const computeCopy = COMPUTE_COPY.tr;

const CAPABILITIES: AdviceCapabilities = {
  leagueId: INDEX.league_id,
  captureSnapshotId: SQUAD.payload.source_snapshot_id!,
  season: INDEX.season,
  gameweek: INDEX.gameweek,
  strategies: {
    "saf-puan": { windows: [1, 3, 5], requiresRival: false },
    "ortak-koru": { windows: [1, 3, 5], requiresRival: true },
    "fark-yarat": { windows: [1, 3, 5], requiresRival: true },
  },
  top100Weights: [...TOP100_WEIGHTS],
  managersWord: true,
};

class RecordingClient implements AdviceClient {
  requests: AdviceRequest[] = [];
  polls: string[] = [];
  answer: (request: AdviceRequest) => AdviceRequestResult;

  constructor(answer: (request: AdviceRequest) => AdviceRequestResult) {
    this.answer = answer;
  }

  /** The published baseline is the example tree's document, as the static client reads it. */
  readPublished(request: AdviceRequest, options?: RequestOptions): Promise<AdviceReadResult> {
    return new StaticOnlyAdviceClient(exampleTree.entryAdvice).readPublished(request, options);
  }

  async readAdvice(request: AdviceRequest): Promise<AdviceReadResult> {
    const outcome = this.answer(request);
    return outcome.kind === "advice" ? outcome : { kind: "not-computed" };
  }

  async requestAdvice(request: AdviceRequest): Promise<AdviceRequestResult> {
    this.requests.push(request);
    return this.answer(request);
  }

  async readJob(jobId: string): Promise<AdviceJobStatus> {
    this.polls.push(jobId);
    return { jobId, status: "completed" };
  }
}

function computed(
  request: AdviceRequest,
  overrides: Partial<EntryAdvice> = {},
): LeagueViewEnvelope<EntryAdvice> {
  // A weighted plan is solved over the weeks asked for, as the plain one is.
  const base =
    (request.top100Weight ?? 0) !== 0
      ? mockEntryAdviceTop100Envelope(ENTRY, request.top100Weight!, false, {
          strategy: request.strategy,
          window: request.window,
          rivalEntryId: request.rivalEntryId ?? null,
        })
      : mockEntryAdviceEnvelope(ENTRY, request.strategy, request.window, request.rivalEntryId);
  return { ...base, payload: { ...base.payload, ...overrides } as EntryAdvice };
}

function renderView(
  search: string,
  client: AdviceClient,
  props: Partial<Parameters<typeof LeagueMemberView>[0]> = {},
) {
  const element = (updated: Partial<Parameters<typeof LeagueMemberView>[0]> = {}) => (
    <LanguageProvider initialLanguage="tr">
      <MemoryRouter initialEntries={[`/league/352490/members/${ENTRY}?${search}`]}>
        {withLeague(
          <LeagueMemberView
            squad={SQUAD}
            advice={null}
            members={MEMBERS}
            index={INDEX}
            client={client}
            capabilities={CAPABILITIES}
            {...props}
            {...updated}
          />,
        )}
      </MemoryRouter>
    </LanguageProvider>
  );
  const rendered = render(element());
  return {
    ...rendered,
    update: (updated: Partial<Parameters<typeof LeagueMemberView>[0]>) =>
      rendered.rerender(element(updated)),
  };
}

async function pressCompute(): Promise<void> {
  await act(async () => {
    screen.getByRole("button", { name: "Hesapla" }).click();
    await Promise.resolve();
  });
}

describe("a selection nobody published, with the service answering", () => {
  // Three weeks, which this publish did not solve, with the Top 100 influence switched on.
  const link = "window=3&top100=20";

  it.each(["hit", "miss", "failure"])("reads the cache on open: %s", async (outcome) => {
    const client = new RecordingClient((request) => ({
      kind: "advice",
      envelope: computed(request),
      source: "api-cache",
    }));
    const read = vi.spyOn(client, "readAdvice");
    if (outcome === "miss") read.mockResolvedValue({ kind: "not-computed" });
    if (outcome === "failure") read.mockRejectedValue(new Error("unreachable"));
    const { container } = renderView(link, client, {
      adviceIssue: "not-listed",
      computeService: "ready",
    });
    await act(async () => {
      await Promise.resolve();
    });
    expect(read).toHaveBeenCalledTimes(1);
    expect(client.requests).toEqual([]);
    expect(container).not.toHaveTextContent(copy.computeFailed);
    if (outcome === "hit") {
      await waitFor(() => expect(container).toHaveTextContent(copy.computeDone));
      expect(screen.getByText(PLAN_SHOWN)).toBeVisible();
    } else {
      expect(screen.getByRole("button", { name: "Hesapla" })).toBeEnabled();
      expect(container).not.toHaveTextContent(copy.computeDone);
    }
  });

  it.each(["selection", "capture"])(
    "silently ignores an on-open answer for another %s",
    async (mismatch) => {
      const client = new RecordingClient((request) => ({
        kind: "advice",
        source: "api-cache",
        envelope: computed(
          request,
          mismatch === "capture"
            ? { source_snapshot_id: "another-capture" }
            : { mode: "fark-yarat" },
        ),
      }));
      const read = vi.spyOn(client, "readAdvice");
      const { container } = renderView(link, client, {
        adviceIssue: "not-listed",
        computeService: "ready",
      });
      await act(async () => {
        await Promise.resolve();
        await read.mock.results[0]!.value;
      });
      expect(read).toHaveBeenCalledTimes(1);
      expect(screen.queryByText(PLAN_SHOWN)).toBeNull();
      expect(screen.getByRole("button", { name: "Hesapla" })).toBeEnabled();
      expect(container).not.toHaveTextContent(copy.computeFailed);
      expect(container).not.toHaveTextContent(computeCopy.failures.ANSWER_OTHER_CAPTURE!);
    },
  );

  it("keeps a finished computed plan when the service becomes unreachable", async () => {
    const client = new RecordingClient((request) => ({
      kind: "advice",
      envelope: computed(request),
      source: "api-cache",
    }));
    const read = vi.spyOn(client, "readAdvice").mockResolvedValue({ kind: "not-computed" });
    const { container, update } = renderView(link, client, {
      adviceIssue: "not-listed",
      computeService: "ready",
    });
    await act(async () => {
      await Promise.resolve();
    });
    await pressCompute();
    await waitFor(() => expect(container).toHaveTextContent(copy.computeDone));
    update({ computeService: "unreachable" });
    expect(screen.getByText(PLAN_SHOWN)).toBeVisible();
    expect(container).toHaveTextContent(copy.computeDone);
    expect(read).toHaveBeenCalledTimes(1);
  });

  it("does not read the cache in a static build", async () => {
    const client = new RecordingClient(() => ({ kind: "unavailable" }));
    const read = vi.spyOn(client, "readAdvice");
    renderView(link, client, { adviceIssue: "not-listed", capabilities: null });
    await act(async () => {
      await Promise.resolve();
    });
    expect(read).not.toHaveBeenCalled();
  });

  it("is offered to Hesapla instead of ending in 'not listed'", () => {
    const { container } = renderView(link, new RecordingClient(() => ({ kind: "unavailable" })), {
      adviceIssue: "not-listed",
    });
    expect(screen.getByRole("button", { name: "Hesapla" })).toBeEnabled();
    expect(container).toHaveTextContent(computeCopy.notPrecomputed);
    // The invitation is all the note says: nothing about how long a computation takes.
    expect(screen.getByRole("note").textContent).toBe(computeCopy.notPrecomputed);
    expect(container).not.toHaveTextContent(copy.publicationStates["not-listed"].title);
    expect(container).not.toHaveTextContent(computeCopy.notComputable);
  });

  it("stays the dead end it was on a static build", () => {
    const { container } = renderView(link, new RecordingClient(() => ({ kind: "unavailable" })), {
      adviceIssue: "not-listed",
      capabilities: null,
    });
    expect(screen.getByRole("button", { name: "Hesapla" })).toBeDisabled();
    expect(container).toHaveTextContent(copy.publicationStates["not-listed"].title);
    expect(container).not.toHaveTextContent(computeCopy.notPrecomputed);
  });

  it.each(["missing", "other-season"] as const)(
    "keeps compute-start available with a %s calendar",
    async (kind) => {
      const client = new RecordingClient((request) => ({
        kind: "advice",
        envelope: computed(request),
        source: "api-cache",
      }));
      renderView(link, client, {
        adviceIssue: "not-listed",
        fixtures:
          kind === "missing"
            ? null
            : {
                season: "2024-25",
                source_snapshot_id: "synthetic-other-season",
                captured_at_utc: "2024-08-01T00:00:00Z",
                current_gameweek: SQUAD.payload.gameweek,
                unscheduled_count: 0,
                gameweeks: [
                  {
                    gameweek: SQUAD.payload.gameweek,
                    deadline_utc: "2024-08-15T17:30:00Z",
                    fixtures: [],
                  },
                ],
              },
      });
      await pressCompute();
      expect(client.requests).toHaveLength(1);
    },
  );

  it("sends the member's switches and shows the computed plan as computed", async () => {
    const client = new RecordingClient((request) => ({
      kind: "advice",
      envelope: computed(request),
      source: "api-cache",
    }));
    const { container } = renderView(link, client, { adviceIssue: "not-listed" });
    await pressCompute();
    expect(client.requests).toHaveLength(1);
    expect(client.requests[0]).toMatchObject({
      entryId: ENTRY,
      strategy: "saf-puan",
      window: 3,
      rivalEntryId: null,
      top100Weight: 20,
      managersWord: false,
    });
    expect(container).toHaveTextContent(copy.computeDone);
    expect(container.querySelector('[data-testid="top100-influence"]')).not.toBeNull();
  });

  it("refuses a plan the service solved from another capture, in the panel and the card", async () => {
    const client = new RecordingClient((request) => ({
      kind: "advice",
      envelope: computed(request, { source_snapshot_id: "another-capture" }),
      source: "api-cache",
    }));
    const { container } = renderView(link, client, { adviceIssue: "not-listed" });
    await pressCompute();
    expect(container).toHaveTextContent(computeCopy.failures.ANSWER_OTHER_CAPTURE!);
    expect(container).toHaveTextContent(copy.publicationStates["context-mismatch"].title);
    expect(container).not.toHaveTextContent(copy.computeDone);
    expect(container.querySelector('[data-testid="top100-influence"]')).toBeNull();
  });

  it("keeps the answer this selection already received when a later attempt is refused", async () => {
    const client = new RecordingClient((request) => ({
      kind: "advice",
      envelope: computed(request),
      source: "api-cache",
    }));
    const { container } = renderView(link, client, { adviceIssue: "not-listed" });
    await pressCompute();
    await waitFor(() => expect(container).toHaveTextContent(copy.computeDone));
    expect(screen.getByText(PLAN_SHOWN)).toBeVisible();

    client.answer = () => {
      throw new AdviceApiError(503, "ADVICE_BACKEND_DISABLED");
    };
    await pressCompute();
    await waitFor(() => expect(container).toHaveTextContent(computeCopy.failures.unknown));
    expect(screen.getByText(PLAN_SHOWN)).toBeVisible();
    expect(container).not.toHaveTextContent(copy.computeDone);
  });

  it("drops an earlier answer from another capture instead of letting it mask the attempt", async () => {
    const client = new RecordingClient((request) => ({
      kind: "advice",
      envelope: computed(request, { source_snapshot_id: "another-capture" }),
      source: "api-cache",
    }));
    const { container } = renderView(link, client, { adviceIssue: "not-listed" });
    await pressCompute();
    await waitFor(() =>
      expect(container).toHaveTextContent(computeCopy.failures.ANSWER_OTHER_CAPTURE!),
    );

    client.answer = () => {
      throw new AdviceApiError(503, "ADVICE_BACKEND_DISABLED");
    };
    await pressCompute();
    await waitFor(() => expect(container).toHaveTextContent(computeCopy.failures.unknown));
    expect(container).not.toHaveTextContent(computeCopy.failures.ANSWER_OTHER_CAPTURE!);
    expect(screen.queryByText(PLAN_SHOWN)).toBeNull();
  });

  it.each<[string, AdviceJobStatus, string]>([
    [
      "its place in line",
      { jobId: "job-1", status: "queued", queuePosition: 2, workers: { busy: 1, total: 1 } },
      `${copy.computeEchoStates.queued}, ${computeCopy.queueAhead(2)}`,
    ],
    [
      "that it is next",
      { jobId: "job-1", status: "queued", queuePosition: 0 },
      `${copy.computeEchoStates.queued}, ${computeCopy.queueNext}`,
    ],
    [
      "how much is solved",
      { jobId: "job-1", status: "running", progress: { done: 1, total: 3 } },
      `${copy.computeEchoStates.running}, %33`,
    ],
    [
      "only its word for one stage",
      { jobId: "job-1", status: "running", progress: { done: 0, total: 1 } },
      copy.computeEchoStates.running,
    ],
  ])("says %s beside the result while it waits", async (_name, view, said) => {
    const client = new RecordingClient(() => ({ kind: "job", jobId: "job-1" }));
    vi.spyOn(client, "readJob").mockResolvedValue(view);
    const { container } = renderView(link, client, {
      adviceIssue: "not-listed",
      computeService: "ready",
    });
    await pressCompute();
    await waitFor(
      () => {
        const echoes = [...container.querySelectorAll("[aria-live]")].map(
          (node) => node.textContent,
        );
        expect(echoes).toContain(copy.computeEcho(said));
      },
      { timeout: 4000 },
    );
  });

  it("stops offering a press on the missing plan's card once one has been made", async () => {
    const client = new RecordingClient(() => ({ kind: "job", jobId: "job-1" }));
    vi.spyOn(client, "readPublished").mockResolvedValue({ kind: "not-computed" });
    vi.spyOn(client, "readJob").mockResolvedValue({ jobId: "job-1", status: "running" });
    const { container } = renderView("mode=saf-puan&window=1", client, {
      adviceIssue: "published-missing",
      computeService: "ready",
    });
    await waitFor(() => expect(container).toHaveTextContent(copy.adviceRequestHint));
    await pressCompute();
    await waitFor(() => expect(container).toHaveTextContent(computeCopy.leaveOpen));
    expect(container).not.toHaveTextContent(copy.adviceRequestHint);
  });

  it.each([false, true])(
    "resumes a remembered job before reading the cache (missing: %s)",
    async (missing) => {
      const request: AdviceRequest = {
        leagueId: INDEX.league_id,
        entryId: ENTRY,
        strategy: "saf-puan",
        window: 3,
        rivalEntryId: null,
        top100Weight: 20,
        managersWord: false,
        season: INDEX.season,
        gameweek: INDEX.gameweek,
      };
      rememberJob(request, { jobId: "advice-0123456789abcdef-1", startedAt: Date.now() - 20_000 });
      const client = new RecordingClient((asked) => ({
        kind: "advice",
        envelope: computed(asked),
        source: "api-cache",
      }));
      if (missing)
        vi.spyOn(client, "readJob").mockRejectedValue(new AdviceApiError(404, "JOB_NOT_FOUND"));
      const read = vi.spyOn(client, "readAdvice");
      const { container } = renderView(link, client, {
        adviceIssue: "not-listed",
        computeService: "ready",
      });
      expect(read).not.toHaveBeenCalled();
      // The service has said nothing yet, so neither does the page, beyond leaving it open.
      expect(container).not.toHaveTextContent(copy.computeQueued);
      expect(container).not.toHaveTextContent(copy.computeRunning);
      expect(container).not.toHaveTextContent(copy.computeEcho(copy.computeEchoStates.queued));
      expect(container).toHaveTextContent(computeCopy.leaveOpen);
      await waitFor(() => expect(container).toHaveTextContent(copy.computeDone), { timeout: 4000 });
      if (!missing) expect(client.polls).toEqual(["advice-0123456789abcdef-1"]);
      expect(read).toHaveBeenCalledTimes(1);
      expect(client.requests).toEqual([]);
    },
  );
});

describe("a published selection, with the service answering", () => {
  it("computes an unpublished chip and shows its result without claiming a measured duration", async () => {
    const client = new RecordingClient(() => ({
      kind: "advice",
      source: "api-cache",
      envelope: mockEntryAdviceChipEnvelope(ENTRY, "bboost"),
    }));
    const { container } = renderView("chip=bboost", client, {
      capabilities: { ...CAPABILITIES, chipsByEntry: { [ENTRY]: ["bboost"] } },
    });
    expect(screen.getByRole("button", { name: "Hesapla" })).toBeEnabled();
    // Neither a measured duration nor a sentence saying none was measured: the note only
    // invites the press.
    expect(container).not.toHaveTextContent("hesaplama süresi ölçülmedi");
    expect(screen.getByRole("note").textContent).toBe(computeCopy.notPrecomputed);
    await pressCompute();
    expect(client.requests[0]).toMatchObject({ chip: "bboost" });
    await waitFor(() =>
      expect(screen.getByRole("heading", { name: PLAN_SHOWN })).toBeInTheDocument(),
    );
    // The decision names the chip the computed plan plays, and its section what that adds.
    const line = screen.getByText(copy.chipNames.bboost, { selector: "strong" }).closest("p")!;
    expect(line).toHaveTextContent(copy.chipLabel);
    expect(screen.getByTestId("chip-choice")).toHaveTextContent(CHIP_COPY.tr.gain("+17,6"));
  });
  it("is shown at once with no request, and Hesapla can still recompute it", async () => {
    const client = new RecordingClient(() => ({ kind: "unavailable" }));
    const read = vi.spyOn(client, "readAdvice");
    const { container } = renderView("", client, {
      advice: mockEntryAdviceEnvelope(ENTRY, "saf-puan", 1),
      computeService: "ready",
    });
    await act(async () => {
      await Promise.resolve();
    });
    expect(read).not.toHaveBeenCalled();
    expect(client.requests).toEqual([]);
    expect(screen.getByRole("button", { name: "Hesapla" })).toBeEnabled();
    // A published plan needs no note beside the button.
    expect(screen.queryByRole("note")).toBeNull();
    expect(container).not.toHaveTextContent(computeCopy.notPrecomputed);
  });

  it("keeps a chosen chip published-only", () => {
    const index = {
      ...INDEX,
      chips: {
        available: true as const,
        paths: { wildcard: `advice/${ENTRY}/saf-puan/1/chip-wildcard.json` },
        unavailable: [],
        held: ["wildcard" as const],
      },
    };
    renderView("chip=wildcard", new RecordingClient(() => ({ kind: "unavailable" })), { index });
    expect(screen.getByRole("button", { name: "Hesapla" })).toBeDisabled();
    expect(screen.queryByRole("note")).toBeNull();
  });
});

describe("a bundle built with an origin whose service is down", () => {
  function open(search = "") {
    const queries = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
    const rendered = render(
      <QueryClientProvider client={queries}>
        <LanguageProvider initialLanguage="tr">
          <MemoryRouter initialEntries={[`/league/352490/members/${ENTRY}?${search}`]}>
            {withLeague(
              <Routes>
                <Route path="/league/:leagueId/members/:entryId" element={<LeagueMemberPage />} />
              </Routes>,
            )}
          </MemoryRouter>
        </LanguageProvider>
      </QueryClientProvider>,
    );
    return { ...rendered, queries };
  }

  function stubStaticTree() {
    stubTree({
      members: vi.fn<data.LeagueTree["members"]>().mockResolvedValue(mockLeagueMembersEnvelope),
      entrySquad: vi
        .fn<data.LeagueTree["entrySquad"]>()
        .mockImplementation(async (id) => mockEntrySquadEnvelopes[id]!),
      entryAdviceIndex: vi
        .fn<data.LeagueTree["entryAdviceIndex"]>()
        .mockImplementation(async (id) => oneWeekIndex(id)),
      entryAdvice: vi
        .fn<data.LeagueTree["entryAdvice"]>()
        .mockImplementation(async (id, mode, window, rival) =>
          mockEntryAdviceEnvelope(id, mode, window, rival),
        ),
    });
  }

  it("is the static page, silent about the service, and Hesapla lands on the published plan", async () => {
    vi.stubEnv("VITE_ADVICE_API_ORIGIN", "https://squadopt-api.example");
    const calls: string[] = [];
    vi.stubGlobal("fetch", async (input: string) => {
      calls.push(String(input));
      throw new TypeError("Failed to fetch");
    });
    stubStaticTree();
    const { container, queries } = open();
    // The plan is drawn and every read has settled, the service's refused one among them.
    await waitFor(() => {
      expect(container).toHaveTextContent(PLAN_SHOWN);
      expect(queries.isFetching()).toBe(0);
    });
    expect(screen.queryByRole("note")).toBeNull();
    expect(container).not.toHaveTextContent(copy.computeStaticFallback);
    const service = "https://squadopt-api.example";
    expect(calls.filter((url) => url.startsWith(service))).toEqual([
      `${service}/api/v1/leagues/${INDEX.league_id}/capabilities`,
    ]);
    // The only other reads are the site's own published documents: the calendar, which says
    // whether the advised gameweek's deadline has passed, and the league's scoreboard, for
    // the card of the member's latest finished week. Neither is a service.
    expect(calls.filter((url) => !url.startsWith(service)).sort()).toEqual([
      "/data/fixtures.json",
      "/data/league/scoreboard.json",
    ]);
    expect(screen.getByRole("heading", { level: 1 })).toHaveTextContent(
      SQUAD.payload.entry.team_name!,
    );
    expect(container).toHaveTextContent(PLAN_SHOWN);
    expect(screen.queryByRole("alert")).toBeNull();
    // An unpublished selection stays the static dead end: nothing pretends to compute.
    expect(container).not.toHaveTextContent(computeCopy.notPrecomputed);

    await pressCompute();
    await waitFor(() => expect(container).toHaveTextContent(copy.computeStaticFallback));
    // A failed attempt prints the same sentence with its echo beside it; a landing prints no echo.
    expect(container).not.toHaveTextContent(copy.computeEcho(copy.computeEchoStates.unavailable));
    expect(container).not.toHaveTextContent(copy.computeEcho(copy.computeEchoStates.failed));
    expect(container).toHaveTextContent(PLAN_SHOWN);
  });

  it("asks nothing at all when no origin is configured", async () => {
    const fetched = vi.fn(async () => {
      throw new TypeError("Failed to fetch");
    });
    vi.stubGlobal("fetch", fetched);
    stubStaticTree();
    const { container } = open();
    await screen.findByRole("heading", { level: 1 });
    await waitFor(() => expect(container).toHaveTextContent(PLAN_SHOWN));
    // No service is asked anything. The reads are the site's own published calendar and the
    // league's scoreboard.
    expect(fetched.mock.calls.map((call) => String((call as unknown[])[0])).sort()).toEqual([
      "/data/fixtures.json",
      "/data/league/scoreboard.json",
    ]);
    expect(screen.queryByRole("note")).toBeNull();
    expect(container).not.toHaveTextContent(copy.computeStaticFallback);
  });

  it("offers the unpublished selection once the service answers", async () => {
    vi.stubEnv("VITE_ADVICE_API_ORIGIN", "https://squadopt-api.example");
    vi.stubGlobal(
      "fetch",
      async () =>
        new Response(
          JSON.stringify({
            contract_version: "league_capabilities_v1",
            league_id: INDEX.league_id,
            capture_snapshot_id: SQUAD.payload.source_snapshot_id,
            season: INDEX.season,
            gameweek: INDEX.gameweek,
            strategies: {
              "ortak-koru": { windows: [1, 3, 5], requires_rival: true },
              "saf-puan": { windows: [1, 3, 5], requires_rival: false },
            },
            top100: { available: false, weights: [0] },
            managers_word: { available: false },
          }),
          { status: 200 },
        ),
    );
    stubStaticTree();
    open("window=5");
    // The note invites the press and says nothing more.
    expect(await screen.findByText(computeCopy.notPrecomputed)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Hesapla" })).toBeEnabled();
  });

  it("computes nothing, and keeps the published plan, when the service works from another capture", async () => {
    vi.stubEnv("VITE_ADVICE_API_ORIGIN", "https://squadopt-api.example");
    vi.stubGlobal(
      "fetch",
      async () =>
        new Response(
          JSON.stringify({
            contract_version: "league_capabilities_v1",
            league_id: INDEX.league_id,
            capture_snapshot_id: "a-newer-capture",
            season: INDEX.season,
            gameweek: INDEX.gameweek,
            strategies: { "saf-puan": { windows: [1, 3, 5], requires_rival: false } },
            top100: { available: false, weights: [0] },
            managers_word: { available: false },
          }),
          { status: 200 },
        ),
    );
    stubStaticTree();
    const { container } = open();
    // A published plan on the page leaves Hesapla off only for a service on another capture.
    await waitFor(() => expect(container).toHaveTextContent(PLAN_SHOWN));
    await waitFor(() => expect(screen.getByRole("button", { name: "Hesapla" })).toBeDisabled());
    expect(container).toHaveTextContent(PLAN_SHOWN);
    expect(screen.queryByRole("note")).toBeNull();
  });
});
