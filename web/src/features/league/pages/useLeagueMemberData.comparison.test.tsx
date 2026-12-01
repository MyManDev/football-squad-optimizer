import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, expect, it, vi } from "vitest";
import {
  mockEntryAdviceEnvelope,
  mockEntryAdviceIndex,
  mockEntryAdviceTop100Envelope,
  mockEntrySquadEnvelopes,
  mockLeagueMembersEnvelope,
} from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES } from "../../../i18n/messages";
import * as clients from "../advice/adviceClient";
import { TOP100_COPY } from "../advice/top100Copy";
import type { LeagueTree } from "../data";
import { LeagueMemberPage } from "./LeagueMemberPage";
import { stubTree, withLeague } from "../../../testSupport/league";

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
});
const ENTRY = 35249001;
it.each([
  { published: true, computable: true, malformed: false },
  { published: false, computable: true, malformed: false },
  { published: true, computable: false, malformed: false },
  { published: true, computable: true, malformed: true },
])(
  "the computed page reads only a valid published control: %j",
  async ({ published, computable, malformed }) => {
    const squad = mockEntrySquadEnvelopes[ENTRY];
    const index = mockEntryAdviceIndex(ENTRY);
    index.payload.windows = { ...index.payload.windows, "saf-puan": published ? [1, 3, 5] : [1] };
    // Three weeks with the Top 100 influence at 20, which nobody published: the service
    // computes it, and the published pure-points plan over the same weeks is its control.
    const selected = mockEntryAdviceTop100Envelope(ENTRY, 20, false, {
      strategy: "saf-puan",
      window: 3,
      rivalEntryId: null,
    });
    // The service computes the current model only, so the football model's plan is a
    // selection it cannot compute.
    const search = computable ? "window=3&top100=20" : "window=3&top100=20&model=football";
    const api = {
      readCapabilities: vi.fn(async () => ({
        leagueId: squad.payload.league_id,
        season: squad.payload.season,
        gameweek: squad.payload.gameweek,
        captureSnapshotId: squad.payload.source_snapshot_id!,
        strategies: {
          "saf-puan": { windows: [1, 3, 5], requiresRival: false },
          "fark-yarat": { windows: [1, 3, 5], requiresRival: true },
        },
        top100Weights: [0, 20],
        managersWord: false,
      })),
      readAdvice: vi.fn(async (_request: clients.AdviceRequest) => ({
        kind: "advice",
        envelope: selected,
        source: "api-cache",
      })),
      requestAdvice: vi.fn(),
      readJob: vi.fn(),
    };
    vi.spyOn(clients, "createAdviceClient").mockReturnValue(api as unknown as clients.AdviceClient);
    const load = vi
      .fn<LeagueTree["entryAdvice"]>()
      .mockImplementation(async (id, mode, window, other) => {
        const envelope = mockEntryAdviceEnvelope(id, mode, window, other);
        if (malformed && mode === "saf-puan")
          Object.assign(envelope.payload, { plan_weeks: [null, null, null] });
        return envelope;
      });
    stubTree({
      entrySquad: vi.fn<LeagueTree["entrySquad"]>().mockResolvedValue(squad),
      members: vi.fn<LeagueTree["members"]>().mockResolvedValue(mockLeagueMembersEnvelope),
      entryAdviceIndex: vi.fn<LeagueTree["entryAdviceIndex"]>().mockResolvedValue(index),
      entryAdvice: load,
    });
    const query = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
    const { unmount, container } = render(
      <QueryClientProvider client={query}>
        <LanguageProvider initialLanguage="en">
          <MemoryRouter initialEntries={["/league/352490/members/" + ENTRY + "?" + search]}>
            {withLeague(
              <Routes>
                <Route path="/league/:leagueId/members/:entryId" element={<LeagueMemberPage />} />
              </Routes>,
            )}
          </MemoryRouter>
        </LanguageProvider>
      </QueryClientProvider>,
    );
    await waitFor(() => expect(api.readCapabilities).toHaveBeenCalledOnce());
    await act(async () => {
      await Promise.resolve();
    });
    if (computable) {
      await screen.findByText(MESSAGES.en.leagueMembers.computeDone, { exact: true });
      expect(api.readAdvice).toHaveBeenCalledTimes(1);
      expect(api.readAdvice.mock.calls[0]?.[0]).toMatchObject({
        strategy: "saf-puan",
        window: 3,
        rivalEntryId: null,
        top100Weight: 20,
      });
    } else expect(api.readAdvice).not.toHaveBeenCalled();
    expect(api.requestAdvice).not.toHaveBeenCalled();
    expect(api.readJob).not.toHaveBeenCalled();
    expect(
      load.mock.calls.filter(([, mode, window]) => mode === "saf-puan" && window === 3),
    ).toHaveLength(published && computable ? 1 : 0);
    const comparison = () =>
      screen.queryByRole("region", { name: TOP100_COPY.en.windowComparisonTitle });
    if (published && computable && !malformed)
      await waitFor(() => expect(comparison()).toBeVisible());
    else expect(comparison()).toBeNull();
    if (malformed) {
      const controlCall = load.mock.calls.findIndex(
        ([, mode, window]) => mode === "saf-puan" && window === 3,
      );
      expect(controlCall).toBeGreaterThanOrEqual(0);
      await act(async () => {
        await load.mock.results[controlCall]!.value;
      });
      await waitFor(() => expect(query.isFetching()).toBe(0));
      expect(comparison()).toBeNull();
      expect(container.querySelector('[aria-labelledby="entry-advice-title"]')).toBeVisible();
    }
    unmount();
    query.clear();
  },
);
