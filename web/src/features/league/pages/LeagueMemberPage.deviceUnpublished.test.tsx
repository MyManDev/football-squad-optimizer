/**
 * A plan nobody published, solved on the member's device, on the whole page. The tree
 * publishes every member as a device menu, nothing listed and nothing computed, so the
 * one-week most-points plan is the device's to answer: nothing on the page calls the
 * selection unlisted or unsupported while the device can answer it, and once a run ends
 * without a plan the page stops offering the device and says the selection has no plan.
 */

/// <reference types="node" />
import { readFileSync } from "node:fs";
import { createRequire } from "node:module";

import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, cleanup, render, screen, waitFor } from "@testing-library/react";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, beforeAll, beforeEach, describe, expect, it, vi } from "vitest";

import fixture from "../../../fixtures/device-plan/instances.json";
import {
  mockEntryAdviceEnvelope,
  mockEntryAdviceIndex,
  mockEntrySquadEnvelopes,
  mockLeagueMembersEnvelope,
} from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import { MESSAGES } from "../../../i18n/messages";
import { notFound } from "../../../testSupport/fetchByUrl";
import { stubTree, withLeague } from "../../../testSupport/league";
import * as clients from "../advice/adviceClient";
import { COMPUTE_COPY } from "../advice/computeCopy";
import type { LeagueTree } from "../data";
import { LeagueDataMissing } from "../dataErrors";
import type { LpSolver } from "../device/lp/problem";
import { solveRequest, type DevicePlanRequest } from "../device/requests";
import type { DevicePlanReply } from "../device/deviceSolver.worker";
import { DevicePlanRefused } from "../device/solve/week";
import type { DevicePlanDocument, DevicePlanEntry } from "../device/types";
import type { EntryAdviceIndex, EntrySquad, LeagueViewEnvelope } from "../types";
import { LeagueMemberPage } from "./LeagueMemberPage";

const require = createRequire(import.meta.url);
let highs: LpSolver;
beforeAll(async () => {
  const load = (await import("highs")).default;
  highs = (await load({
    wasmBinary: readFileSync(require.resolve("highs/runtime")),
  })) as unknown as LpSolver;
}, 60_000);

/** How the next worker answers: the real solve, or a run that ends without a plan. */
let workerAnswer: "solve" | "failed" | "refused" = "solve";

/** The worker the page creates, answered in process by the real solver. */
class InProcessWorker {
  onmessage: ((event: MessageEvent<DevicePlanReply>) => void) | null = null;
  onerror: ((event: unknown) => void) | null = null;
  postMessage(request: DevicePlanRequest): void {
    let reply: DevicePlanReply;
    try {
      if (workerAnswer === "failed") throw new Error("The solver could not load here.");
      if (workerAnswer === "refused") throw new DevicePlanRefused("infeasible", "plan");
      reply = { id: request.id, kind: "answer", answer: solveRequest(highs, request, () => 0) };
    } catch (error) {
      reply =
        error instanceof DevicePlanRefused
          ? { id: request.id, kind: "refused", status: error.status, stage: error.stage }
          : { id: request.id, kind: "failed" };
    }
    queueMicrotask(() => {
      this.onmessage?.({
        data: { id: request.id, kind: "ready" },
      } as MessageEvent<DevicePlanReply>);
      this.onmessage?.({ data: reply } as MessageEvent<DevicePlanReply>);
    });
  }
  terminate(): void {}
}

beforeEach(() => {
  workerAnswer = "solve";
  vi.stubGlobal("Worker", InProcessWorker);
  // Nothing leaves the test: the fixture calendar and anything else unstubbed is absent.
  vi.stubGlobal(
    "fetch",
    vi.fn(async () => notFound()),
  );
});

afterEach(() => {
  cleanup();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
});

/** The device inputs of a live capture of the league on screen (352490). */
const world = fixture.rivals;
const document = world.document as unknown as DevicePlanDocument;
const SNAPSHOT = document.source_snapshot_id;
const ENTRY = 35249001;
const copy = MESSAGES.tr.leagueMembers;
const computeCopy = COMPUTE_COPY.tr;

function live(envelope: LeagueViewEnvelope<EntrySquad>, payload: Partial<EntrySquad> = {}) {
  return {
    ...envelope,
    source_kind: "live" as const,
    payload: { ...envelope.payload, source_snapshot_id: SNAPSHOT, ...payload },
  };
}

/** Every member's entry document on that capture, the member's with their device inputs. */
function squads(): Record<number, LeagueViewEnvelope<EntrySquad>> {
  const all: Record<number, LeagueViewEnvelope<EntrySquad>> = {};
  for (const [id, envelope] of Object.entries(mockEntrySquadEnvelopes))
    all[Number(id)] = live(envelope);
  all[ENTRY] = live(mockEntrySquadEnvelopes[ENTRY]!, {
    device_plan: world.members["101"] as unknown as DevicePlanEntry,
  });
  return all;
}

/** The member's index as the tree publishes it: a device menu, nothing listed or computed. */
function deviceMenu(): LeagueViewEnvelope<EntryAdviceIndex> {
  const index = mockEntryAdviceIndex(ENTRY);
  return {
    ...index,
    payload: {
      ...index.payload,
      menu: "device",
      windows: { "saf-puan": [], "ortak-koru": [], "fark-yarat": [] },
      computed: [],
      unavailable: [],
    },
  };
}

class UnreachableClient extends clients.StaticOnlyAdviceClient {
  async readCapabilities(): Promise<null> {
    throw new Error("The compute service could not be reached.");
  }
}

interface PageOptions {
  service?: "static" | "unreachable";
  /** The shared device document: published, absent, or from another capture. */
  devicePlan?: "published" | "missing" | "other-capture";
}

function renderPage(search: string, options: PageOptions | PageOptions["service"] = {}) {
  const { service = "static", devicePlan = "published" } =
    typeof options === "string" ? { service: options } : options;
  const documents = squads();
  stubTree({
    entrySquad: vi.fn<LeagueTree["entrySquad"]>().mockImplementation(async (id) => {
      const found = documents[id];
      if (!found) throw new LeagueDataMissing(`entries/${id}.json`);
      return found;
    }),
    members: vi.fn<LeagueTree["members"]>().mockResolvedValue(mockLeagueMembersEnvelope),
    entryAdviceIndex: vi.fn<LeagueTree["entryAdviceIndex"]>().mockResolvedValue(deviceMenu()),
    entryAdvice: vi
      .fn<LeagueTree["entryAdvice"]>()
      .mockImplementation(async (id, mode, window, other) =>
        mockEntryAdviceEnvelope(id, mode, window, other),
      ),
    devicePlan: vi.fn<LeagueTree["devicePlan"]>().mockImplementation(async () => {
      if (devicePlan === "missing") throw new LeagueDataMissing("device-plan.json");
      return {
        contract_version: "provisional_league_ui_v1",
        generated_at_utc: "2026-10-03T00:00:00Z",
        source_kind: "live",
        payload:
          devicePlan === "other-capture"
            ? { ...document, source_snapshot_id: "fpl-live-another-capture" }
            : document,
      };
    }),
  });
  if (service === "unreachable") {
    vi.spyOn(clients, "createAdviceClient").mockImplementation(
      (loader) => new UnreachableClient(loader),
    );
  }
  const queries = new QueryClient({ defaultOptions: { queries: { retry: false, gcTime: 0 } } });
  return render(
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
}

const deviceButton = () => screen.queryByRole("button", { name: copy.deviceButton });

describe("a plan nobody published, solved on the member's device", () => {
  it.each(["static", "unreachable"] as const)(
    "is offered plainly, never as unlisted or unsupported (service %s)",
    async (service) => {
      const { container } = renderPage("window=1", service);
      await waitFor(() => expect(deviceButton()).not.toBeNull());
      if (service === "unreachable")
        await waitFor(() =>
          expect(container).toHaveTextContent(computeCopy.serviceUnreachableDevice),
        );
      const contradictions = [
        copy.publicationStates["not-listed"].title,
        copy.publicationStates["not-listed"].body,
        computeCopy.notComputable,
      ];
      for (const sentence of contradictions) expect(container).not.toHaveTextContent(sentence);

      await act(async () => deviceButton()!.click());
      await waitFor(
        () => expect(container.querySelector("[data-device-state='done']")).not.toBeNull(),
        { timeout: 30_000 },
      );
      for (const sentence of contradictions) expect(container).not.toHaveTextContent(sentence);
      // The plan is on the page; the offer to compute it here has done its work.
      expect(container).not.toHaveTextContent(computeCopy.serviceUnreachableDevice);
    },
    60_000,
  );

  it.each([
    { ending: "failed", service: "unreachable" },
    { ending: "refused", service: "unreachable" },
    { ending: "unpublished", service: "unreachable" },
    { ending: "other-capture", service: "unreachable" },
    { ending: "failed", service: "static" },
  ] as const)(
    "stops offering the device once a run ends without a plan ($ending, service $service)",
    async ({ ending, service }) => {
      if (ending === "failed" || ending === "refused") workerAnswer = ending;
      const { container } = renderPage("window=1", {
        service,
        devicePlan:
          ending === "unpublished"
            ? "missing"
            : ending === "other-capture"
              ? "other-capture"
              : "published",
      });
      await waitFor(() => expect(deviceButton()).not.toBeNull());
      if (service === "unreachable")
        await waitFor(() =>
          expect(container).toHaveTextContent(computeCopy.serviceUnreachableDevice),
        );
      await act(async () => deviceButton()!.click());
      await waitFor(() =>
        expect(container.querySelector(`[data-device-state='${ending}']`)).not.toBeNull(),
      );
      expect(container).not.toHaveTextContent(computeCopy.serviceUnreachableDevice);
      // The decision area says this selection has no plan; it is not left empty.
      const decision = screen.getByRole("region", { name: copy.decisionTitle });
      expect(decision).toHaveTextContent(copy.publicationStates["not-listed"].title);
    },
    60_000,
  );
});
