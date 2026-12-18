/**
 * Hesapla reaches the card: a member whose published advice is missing keeps the compute
 * control; a computed answer lands in the advice card; a failure leaves the published plan
 * standing; a changed selection never wears an earlier selection's answer.
 */

import { act, cleanup, render, screen } from "@testing-library/react";
import { MemoryRouter, useSearchParams } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import {
  mockEntryAdviceEnvelope,
  mockEntryAdviceIndex,
  mockEntrySquadEnvelopes,
  mockLeagueMembersEnvelope,
} from "../../../fixtures/league";
import { LanguageProvider } from "../../../i18n/LanguageProvider";
import type { ComputeService } from "../advice/AdviceRequestPanel";
import type {
  AdviceClient,
  AdviceJobStatus,
  AdviceReadResult,
  AdviceRequest,
  AdviceRequestResult,
} from "../advice/adviceClient";
import { HttpAdviceClient, StaticOnlyAdviceClient } from "../advice/adviceClient";
import type {
  AdviceMove,
  EntryAdvice,
  EntryAdviceIndex,
  EntrySquad,
  LeagueViewEnvelope,
} from "../types";
import { LeagueMemberView, type AdviceIssue } from "./LeagueMemberPage";
import { exampleTree, withLeague } from "../../../testSupport/league";
import type { RequestOptions } from "../../../data/request";

afterEach(cleanup);

const ENTRY = 35249001;
const MEMBERS = mockLeagueMembersEnvelope.payload.members;
const COMPUTED_MOVE: AdviceMove = {
  move_id: "computed-1",
  player_out: {
    player_id: 901,
    name: "Static Winger",
    short_name: "Winger",
    position: "MID",
    team: "HAR",
  },
  player_in: {
    player_id: 902,
    name: "Computed Striker",
    short_name: "Striker",
    position: "FWD",
    team: "HAR",
  },
  expected_points_delta: 2.5,
  reason_code: "points_gain",
};

function computedEnvelope(): LeagueViewEnvelope<EntryAdvice> {
  const base = mockEntryAdviceEnvelope(ENTRY, "saf-puan", 1);
  return {
    ...base,
    generated_at_utc: "2026-09-06T10:00:00Z",
    payload: { ...base.payload, source_snapshot_id: "fpl-live-computed", moves: [COMPUTED_MOVE] },
  };
}

class FakeClient implements AdviceClient {
  private readonly outcome: (request: AdviceRequest) => Promise<AdviceRequestResult>;

  constructor(outcome: (request: AdviceRequest) => Promise<AdviceRequestResult>) {
    this.outcome = outcome;
  }

  async readAdvice(_request: AdviceRequest): Promise<AdviceReadResult> {
    return { kind: "not-computed" };
  }

  /** The published baseline is the example tree's document, as the static client reads it. */
  readPublished(request: AdviceRequest, options?: RequestOptions): Promise<AdviceReadResult> {
    return new StaticOnlyAdviceClient(exampleTree.entryAdvice).readPublished(request, options);
  }

  requestAdvice(request: AdviceRequest): Promise<AdviceRequestResult> {
    return this.outcome(request);
  }

  async readJob(jobId: string): Promise<AdviceJobStatus> {
    return { jobId, status: "failed" };
  }
}

/** The example publish with pure points solved for one week only: a longer window is unlisted. */
function oneWeekIndex(): EntryAdviceIndex {
  const index = mockEntryAdviceIndex(ENTRY).payload;
  return { ...index, windows: { ...index.windows, "saf-puan": [1] } };
}

function SwitchWindow() {
  const [params, setParams] = useSearchParams();
  return (
    <button
      type="button"
      onClick={() => {
        const next = new URLSearchParams(params);
        next.set("window", "3");
        setParams(next);
      }}
    >
      switch-window
    </button>
  );
}

function renderView({
  advice,
  adviceIssue,
  client,
  initialEntry = `/league/352490/members/${ENTRY}`,
  language = "tr",
  index = mockEntryAdviceIndex(ENTRY).payload,
  computeService,
}: {
  advice: LeagueViewEnvelope<EntryAdvice> | null;
  adviceIssue?: AdviceIssue;
  client: AdviceClient;
  initialEntry?: string;
  language?: "tr" | "en";
  index?: EntryAdviceIndex | null;
  computeService?: ComputeService;
}) {
  const content = (squad: LeagueViewEnvelope<EntrySquad>) => (
    <LanguageProvider initialLanguage={language}>
      <MemoryRouter initialEntries={[initialEntry]}>
        <SwitchWindow />
        {withLeague(
          <LeagueMemberView
            squad={squad}
            advice={advice}
            adviceIssue={adviceIssue}
            members={MEMBERS}
            index={index}
            client={client}
            computeService={computeService}
          />,
        )}
      </MemoryRouter>
    </LanguageProvider>
  );
  const rendered = render(content(mockEntrySquadEnvelopes[ENTRY]!));
  return {
    ...rendered,
    updateSquad: (squad: LeagueViewEnvelope<EntrySquad>) => rendered.rerender(content(squad)),
  };
}

async function compute(): Promise<void> {
  await act(async () => {
    screen.getByRole("button", { name: "Haftanın planını çıkar" }).click();
    await Promise.resolve();
  });
}

describe("league member advice flow", () => {
  it("connects the HTTP request, completed job and advice read to the visible card", async () => {
    const calls: { url: string; method: string; body: unknown }[] = [];
    const client = new HttpAdviceClient("https://api.example", async (url, init) => {
      calls.push({
        url,
        method: init?.method ?? "GET",
        body: init?.body ? JSON.parse(String(init.body)) : null,
      });
      const queued = init?.method === "POST";
      const body = queued
        ? { job_id: "job-entry", status: "queued" }
        : url.includes("advice-jobs/")
          ? { job_id: "job-entry", status: "completed" }
          : computedEnvelope();
      return new Response(JSON.stringify(body), { status: queued ? 202 : 200 });
    });
    renderView({ advice: null, client });
    await compute();
    expect(screen.getByText("Kuyrukta")).toBeInTheDocument();
    expect(await screen.findByText("Computed Striker", {}, { timeout: 4000 })).toBeInTheDocument();
    expect(screen.getByText("Plan hazır")).toBeInTheDocument();
    expect(calls.map((call) => call.method)).toEqual(["POST", "GET", "GET"]);
    expect(calls[0]?.body).toEqual({ strategy: "saf-puan", window: 1, rival_entry_id: null });
    expect(calls[1]?.url).toBe("https://api.example/api/v1/advice-jobs/job-entry");
  });

  it("keeps the compute control when the published advice is missing", () => {
    renderView({
      advice: null,
      adviceIssue: "not-computed",
      client: new FakeClient(async () => ({ kind: "unavailable" })),
      computeService: "ready",
    });

    expect(screen.getByRole("button", { name: "Haftanın planını çıkar" })).toBeInTheDocument();
    expect(screen.getByText("Bu kombinasyon bu yayın için hesaplanmadı.")).toBeInTheDocument();
    expect(screen.getByText("Plan ayarlarından isteyebilirsin.")).toBeInTheDocument();
  });

  it.each(["not-computed", "published-missing", "unavailable"] as const)(
    "sends nobody to Hesapla on a build with no service when the advice is %s",
    (adviceIssue) => {
      renderView({
        advice: null,
        adviceIssue,
        client: new FakeClient(async () => ({ kind: "unavailable" })),
      });

      expect(screen.getByRole("button", { name: "Haftanın planını çıkar" })).toBeInTheDocument();
      expect(screen.queryByText("Plan ayarlarından isteyebilirsin.")).toBeNull();
    },
  );

  it("shows the computed moves in the advice card", async () => {
    renderView({
      advice: null,
      adviceIssue: "not-computed",
      client: new FakeClient(async () => ({
        kind: "advice",
        envelope: computedEnvelope(),
        source: "api-cache",
      })),
    });

    await compute();

    expect(await screen.findByText("Computed Striker")).toBeInTheDocument();
    expect(screen.getByText("Plan hazır")).toBeInTheDocument();
    expect(screen.getByText("Hesap: plan hazır")).toBeInTheDocument();
    expect(screen.queryByText("Şimdi hesaplandı")).toBeNull();
    expect(screen.queryByText("Bu kombinasyon bu yayın için hesaplanmadı.")).toBeNull();
  });

  it("leaves the published plan standing when the request fails", async () => {
    const published = mockEntryAdviceEnvelope(ENTRY, "saf-puan", 1);
    published.payload.solver_status = "OPTIMAL";
    renderView({
      advice: published,
      client: new FakeClient(async () => {
        throw new Error("backend down");
      }),
    });

    await compute();

    expect(await screen.findByText(/Hesap tamamlanamadı/)).toBeInTheDocument();
    expect(
      screen.getByText(published.payload.moves.length === 0 ? /plan transfer önermiyor/ : /Çıkan/),
    ).toBeInTheDocument();
    expect(screen.queryByText("Plan hazır")).toBeNull();
  });

  it("does not carry a computed answer over to a changed selection", async () => {
    renderView({
      advice: mockEntryAdviceEnvelope(ENTRY, "saf-puan", 1),
      // The three weeks the switch moves to were not published, and this build computes
      // only what was.
      index: oneWeekIndex(),
      client: new FakeClient(async () => ({
        kind: "advice",
        envelope: computedEnvelope(),
        source: "api-cache",
      })),
    });
    await compute();
    expect(await screen.findByText("Computed Striker")).toBeInTheDocument();

    await act(async () => {
      screen.getByRole("button", { name: "switch-window" }).click();
      await Promise.resolve();
    });

    expect(screen.queryByText("Computed Striker")).toBeNull();
    expect(screen.queryByText("Plan hazır")).toBeNull();
    expect(screen.getByRole("button", { name: "Haftanın planını çıkar" })).toBeDisabled();
  });

  it.each([3, 5] as const)(
    "does not read or compute an unlisted %i-week restored selection",
    async (window) => {
      const requests: AdviceRequest[] = [];
      renderView({
        advice: mockEntryAdviceEnvelope(ENTRY, "saf-puan", 1),
        index: oneWeekIndex(),
        initialEntry: `/league/352490/members/${ENTRY}?window=${window}`,
        client: new FakeClient(async (request) => {
          requests.push(request);
          return { kind: "unavailable" };
        }),
      });
      expect(screen.getByRole("button", { name: "Haftanın planını çıkar" })).toBeDisabled();
      expect(screen.getByText("Bu seçim için plan yok.")).toBeInTheDocument();
      await compute();
      expect(requests).toEqual([]);
    },
  );

  it.each([
    ["ortak-koru", 3],
    ["fark-yarat", 5],
  ] as const)(
    "reads an old %s link as the most-points plan over its %i weeks",
    async (mode, window) => {
      const requests: AdviceRequest[] = [];
      const rival = mockEntryAdviceIndex(ENTRY).payload.default_rival_entry_id;
      renderView({
        advice: mockEntryAdviceEnvelope(ENTRY, "saf-puan", window),
        initialEntry: `/league/352490/members/${ENTRY}?mode=${mode}&window=${window}&rival=${rival}`,
        client: new FakeClient(async (request) => {
          requests.push(request);
          return { kind: "unavailable" };
        }),
      });
      // The link's strategy and rival are not read: the page names and draws the published
      // most-points plan for the weeks it asks.
      expect(screen.getByTestId("member-selection-summary").textContent).toBe(
        `En çok puan · ${window} hafta`,
      );
      expect(screen.getByRole("radio", { name: new RegExp(`${window} hafta`) })).toBeChecked();
      expect(screen.getByText("Kadro, transferlerden sonra")).toBeInTheDocument();
      expect(screen.queryByText("Bu seçim için plan yok.")).toBeNull();
      expect(screen.queryByText("Dönen öneri bu görünümle eşleşmiyor.")).toBeNull();
      await compute();
      expect(requests).toHaveLength(1);
      expect(requests[0]).toMatchObject({ strategy: "saf-puan", window, rivalEntryId: null });
    },
  );

  it("separates an advice document that could not be read from one nobody computed", () => {
    // The squad above loaded, so "this member is not available yet" states a cause the
    // page has not established: the fault is in reading the advice document.
    renderView({
      advice: null,
      adviceIssue: "unavailable",
      client: new FakeClient(async () => ({ kind: "unavailable" })),
    });

    expect(screen.getByRole("list", { name: "Pozisyona göre ilk on bir" })).toBeInTheDocument();
    expect(screen.getByText("Bu üyenin önerisi okunamadı.")).toBeInTheDocument();
    expect(screen.queryByText("Bu üye henüz kullanılamıyor.")).toBeNull();
    expect(screen.queryByText("Bu kombinasyon bu yayın için hesaplanmadı.")).toBeNull();
  });

  it.each([3, 5] as const)("submits pure points over a %i-week window", async (window) => {
    const requests: AdviceRequest[] = [];
    renderView({
      advice: null,
      adviceIssue: "not-computed",
      initialEntry: `/league/352490/members/${ENTRY}?window=${window}`,
      client: new FakeClient(async (request) => {
        requests.push(request);
        return { kind: "unavailable" };
      }),
      computeService: "ready",
    });

    expect(screen.getByRole("radio", { name: new RegExp(`${window} hafta`) })).toBeChecked();
    expect(screen.getByRole("button", { name: "Haftanın planını çıkar" })).toBeEnabled();
    expect(screen.getByText("Plan ayarlarından isteyebilirsin.")).toBeInTheDocument();
    await compute();
    expect(requests).toHaveLength(1);
    expect(requests[0]).toMatchObject({ strategy: "saf-puan", window, rivalEntryId: null });
  });

  it("posts the window in the HTTP request body", async () => {
    const bodies: unknown[] = [];
    const client = new HttpAdviceClient("https://api.example", async (url, init) => {
      if (init?.method === "POST") bodies.push(JSON.parse(String(init.body)));
      const body =
        init?.method === "POST"
          ? { job_id: "job-window", status: "queued" }
          : url.includes("advice-jobs/")
            ? { job_id: "job-window", status: "failed" }
            : {};
      return new Response(JSON.stringify(body), { status: init?.method === "POST" ? 202 : 200 });
    });
    renderView({
      advice: null,
      initialEntry: `/league/352490/members/${ENTRY}?window=3`,
      client,
    });
    await compute();
    expect(bodies).toEqual([{ strategy: "saf-puan", window: 3, rival_entry_id: null }]);
  });

  it("turns Compute off for an unsupported selection in English, promising no calculation", () => {
    // Five weeks of pure points, which this publish did not solve: a build with no service
    // computes a published plan only, so the button is off.
    renderView({
      advice: null,
      index: oneWeekIndex(),
      initialEntry: `/league/352490/members/${ENTRY}?window=5`,
      language: "en",
      client: new FakeClient(async () => ({ kind: "unavailable" })),
    });
    expect(screen.getByText("There is no plan for this selection.")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: "Compute this week's plan" })).toBeDisabled();
    expect(screen.queryByText(/not computed over a longer window/)).toBeNull();
    expect(screen.queryByText("You can ask for it with Compute above.")).toBeNull();
    expect(screen.queryByText("You can ask for it with Compute in the plan.")).toBeNull();
  });

  it("marks a press that lands on the published plan as ready, in the panel and the echo", async () => {
    renderView({
      advice: null,
      client: new FakeClient(async () => ({
        kind: "advice",
        envelope: computedEnvelope(),
        source: "static",
      })),
    });

    await compute();

    expect(screen.getByText("Computed Striker")).toBeInTheDocument();
    expect(screen.getByText("Plan hazır")).toBeInTheDocument();
    expect(screen.getByText("Hesap: plan hazır")).toBeInTheDocument();
    expect(screen.queryByText("Şimdi hesaplandı")).toBeNull();
  });

  it("says the service could not be reached, with no ready mark, when it falls back", async () => {
    renderView({
      advice: null,
      client: new FakeClient(async () => ({
        kind: "advice",
        envelope: computedEnvelope(),
        source: "static-fallback",
      })),
    });

    await compute();

    expect(screen.getByText("Computed Striker")).toBeInTheDocument();
    expect(screen.getByText("Hesaplama servisine ulaşılamadı.")).toBeInTheDocument();
    expect(screen.queryByText("Plan hazır")).toBeNull();
    expect(screen.queryByText("Hesap: plan hazır")).toBeNull();
  });

  it("uses squad context and removes a stale rival from the pure-points request", async () => {
    const requests: AdviceRequest[] = [];
    const published = mockEntryAdviceEnvelope(ENTRY, "saf-puan", 1);
    renderView({
      advice: { ...published, payload: { ...published.payload, league_id: 999 } },
      initialEntry: `/league/352490/members/${ENTRY}?rival=35249002`,
      client: new FakeClient(async (request) => {
        requests.push(request);
        return { kind: "unavailable" };
      }),
    });

    await compute();

    const squad = mockEntrySquadEnvelopes[ENTRY]!.payload;
    expect(requests).toEqual([
      {
        leagueId: squad.league_id,
        entryId: ENTRY,
        strategy: "saf-puan",
        window: 1,
        rivalEntryId: null,
        season: squad.season,
        gameweek: squad.gameweek,
      },
    ]);
    expect(screen.queryByRole("combobox", { name: "Rakip" })).toBeNull();
  });

  it.each([
    { league_id: 999 },
    { entry_id: ENTRY + 1 },
    { mode: "garantici" },
    { window: 3 },
    { season: "2027-28" },
    { gameweek: mockEntrySquadEnvelopes[ENTRY]!.payload.gameweek + 1 },
  ] satisfies Partial<EntryAdvice>[])(
    "hides published advice with mismatched context %j",
    (changed) => {
      const published = computedEnvelope();
      renderView({
        advice: { ...published, payload: { ...published.payload, ...changed } },
        client: new FakeClient(async () => ({ kind: "unavailable" })),
      });

      expect(screen.queryByText("Computed Striker")).toBeNull();
      expect(screen.getByText("Dönen öneri bu görünümle eşleşmiyor.")).toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Haftanın planını çıkar" })).toBeEnabled();
    },
  );

  it("discards a completed result when the published squad capture changes", async () => {
    const view = renderView({
      advice: null,
      client: new FakeClient(async () => ({
        kind: "advice",
        envelope: computedEnvelope(),
        source: "api-cache",
      })),
    });
    await compute();
    expect(screen.getByText("Computed Striker")).toBeInTheDocument();

    const squad = mockEntrySquadEnvelopes[ENTRY]!;
    view.updateSquad({
      ...squad,
      payload: { ...squad.payload, source_snapshot_id: "fpl-live-next-capture" },
    });

    expect(screen.queryByText("Computed Striker")).toBeNull();
    expect(screen.queryByText("Plan hazır")).toBeNull();
    expect(screen.getByRole("button", { name: "Haftanın planını çıkar" })).toBeEnabled();
  });

  it("ignores an old in-flight result after the published squad is refreshed", async () => {
    let finish!: (result: AdviceRequestResult) => void;
    const view = renderView({
      advice: null,
      client: new FakeClient(
        () =>
          new Promise((resolve) => {
            finish = resolve;
          }),
      ),
    });
    await compute();
    expect(screen.getByRole("button", { name: "Haftanın planını çıkar" })).toBeDisabled();

    const squad = mockEntrySquadEnvelopes[ENTRY]!;
    view.updateSquad({ ...squad, generated_at_utc: "2026-09-07T10:00:00Z" });
    await act(async () => {
      finish({ kind: "advice", envelope: computedEnvelope(), source: "api-cache" });
      await Promise.resolve();
    });

    expect(screen.queryByText("Computed Striker")).toBeNull();
    expect(screen.queryByText("Plan hazır")).toBeNull();
    expect(screen.getByRole("button", { name: "Haftanın planını çıkar" })).toBeEnabled();
  });
});
