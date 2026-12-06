/** The boundary's whole contract: empty origin is today's site; a dead backend degrades. */

import { describe, expect, it, vi } from "vitest";

import { mockEntryAdviceEnvelope } from "../../../fixtures/league";
import { exampleTree } from "../../../testSupport/league";
import { LeagueDataMissing } from "../data";
import { AdviceContextError, AdviceResponseError } from "./adviceResponse";
import { adviceRequestKey } from "./adviceJobStore";
import {
  createAdviceClient,
  AdviceApiError,
  FallbackAdviceClient,
  HttpAdviceClient,
  retryAfterSeconds,
  StaticOnlyAdviceClient,
  type AdviceRequest,
} from "./adviceClient";

const REQUEST: AdviceRequest = {
  leagueId: 352490,
  entryId: 101,
  strategy: "saf-puan",
  window: 1,
};

function jsonResponse(status: number, body: unknown): Response {
  return new Response(JSON.stringify(body), {
    status,
    headers: { "Content-Type": "application/json" },
  });
}

/**
 * A 204 as a browser hands it to the page: an empty body stream, open until it is read.
 * `new Response` gives a 204 no stream at all, so the status is laid over an empty answer.
 * `drained` says the stream was read to its close. `bodyUsed` alone is also true for a body
 * cancelled unread, which Chromium still records as a cancelled request.
 */
function browserNoContent() {
  let drained = false;
  const body = new ReadableStream<Uint8Array>(
    {
      pull(controller) {
        drained = true;
        controller.close();
      },
    },
    { highWaterMark: 0 },
  );
  const response = new Response(body);
  Object.defineProperty(response, "status", { value: 204 });
  return { response, json: vi.spyOn(response, "json"), drained: () => drained };
}

describe("createAdviceClient", () => {
  it("an empty origin (the default) is the static client — today's site", () => {
    expect(createAdviceClient(exampleTree.entryAdvice, "")).toBeInstanceOf(StaticOnlyAdviceClient);
  });

  it("a configured origin wraps HTTP in the fallback rule", () => {
    expect(createAdviceClient(exampleTree.entryAdvice, "https://api.example")).toBeInstanceOf(
      FallbackAdviceClient,
    );
  });
});

function missingLoader(): never {
  // What data.ts raises for a document the producer never published.
  throw new LeagueDataMissing("advice/101/saf-puan/5.json");
}

it("a cancelled HTTP call never starts the static fallback", async () => {
  const controller = new AbortController();
  const fallback = vi.fn(async () => mockEntryAdviceEnvelope(101, "saf-puan", 1));
  const transport = vi.fn(async () => new Promise<Response>(() => {}));
  const client = new FallbackAdviceClient(
    new HttpAdviceClient("https://api.example", transport),
    new StaticOnlyAdviceClient(fallback),
  );
  const response = client.readAdvice(REQUEST, { signal: controller.signal });
  await Promise.resolve();
  controller.abort();
  await expect(response).rejects.toMatchObject({ name: "AbortError" });
  expect(fallback).not.toHaveBeenCalled();
});

it("the HTTP deadline includes a hanging response body", async () => {
  vi.useFakeTimers();
  try {
    const response = new Response("{}");
    vi.spyOn(response, "json").mockImplementation(() => new Promise(() => {}));
    const client = new HttpAdviceClient("https://api.example", async () => response);
    const result = client.readAdvice(REQUEST, { timeoutMs: 50 });
    const assertion = expect(result).rejects.toMatchObject({ name: "TimeoutError" });
    await vi.advanceTimersByTimeAsync(50);
    await assertion;
  } finally {
    vi.useRealTimers();
  }
});

describe("StaticOnlyAdviceClient", () => {
  it("serves the published tree and reports an uncomputed combination honestly", async () => {
    const client = new StaticOnlyAdviceClient(exampleTree.entryAdvice);
    const hit = await client.readAdvice(REQUEST);
    expect(hit.kind).toBe("advice");
    if (hit.kind === "advice") {
      expect(hit.source).toBe("static");
      expect(hit.envelope.payload.entry_id).toBe(101);
    }
    const missing = new StaticOnlyAdviceClient(async () => missingLoader());
    const miss = await missing.readAdvice({ ...REQUEST, window: 5 });
    expect(miss.kind).toBe("not-computed");
  });

  it("cannot compute: requestAdvice degrades to the published answer or unavailable", async () => {
    const client = new StaticOnlyAdviceClient(exampleTree.entryAdvice);
    const hit = await client.requestAdvice(REQUEST);
    expect(hit.kind).toBe("advice");
    const missing = new StaticOnlyAdviceClient(async () => missingLoader());
    const miss = await missing.requestAdvice({ ...REQUEST, window: 5 });
    expect(miss.kind).toBe("unavailable");
  });
});

describe("HttpAdviceClient", () => {
  it.each([
    [new DOMException("The string did not match the expected pattern.", "SyntaxError"), true],
    [new DOMException("The operation was aborted.", "AbortError"), false],
    [new TypeError("The network connection was lost."), false],
  ])(
    "classifies a response body rejection by its JSON error type: %s",
    async (error, unreadable) => {
      const response = jsonResponse(200, {});
      vi.spyOn(response, "json").mockRejectedValue(error);
      const client = new HttpAdviceClient("https://api.example", async () => response);
      if (unreadable) {
        await expect(client.readAdvice(REQUEST)).rejects.toBeInstanceOf(AdviceResponseError);
        await expect(client.requestAdvice(REQUEST)).rejects.toBeInstanceOf(AdviceResponseError);
        await expect(client.readJob("json-body")).rejects.toBeInstanceOf(AdviceResponseError);
      } else {
        await expect(client.readAdvice(REQUEST)).rejects.toBe(error);
        await expect(client.requestAdvice(REQUEST)).rejects.toBe(error);
        await expect(client.readJob("json-body")).rejects.toBe(error);
      }
    },
  );

  it("identifies malformed successful advice and acceptance bodies as unreadable responses", async () => {
    for (const status of [200, 202]) {
      const client = new HttpAdviceClient(
        "https://api.example",
        async () => new Response("<html>", { status }),
      );
      await expect(client.requestAdvice(REQUEST)).rejects.toBeInstanceOf(AdviceResponseError);
      if (status === 200)
        await expect(client.readAdvice(REQUEST)).rejects.toBeInstanceOf(AdviceResponseError);
    }
  });

  it.each([239, 0])(
    "addresses public league %s separately for reads, writes and resume",
    async (leagueId) => {
      const transport = vi.fn(async (_url: string, init?: RequestInit) =>
        init?.method === "POST"
          ? jsonResponse(202, { job_id: "public-1", status: "queued" })
          : jsonResponse(404, { error: { code: "NOT_COMPUTED" } }),
      );
      const client = new HttpAdviceClient("https://api.example", transport);
      const selected = { ...REQUEST, leagueId, publicEntry: true };
      await client.readAdvice(selected);
      await client.requestAdvice(selected, { idempotencyKey: "one-click" });
      for (const [url] of transport.mock.calls)
        expect(url).toBe(
          `https://api.example/api/v1/public/leagues/${leagueId}/entries/${REQUEST.entryId}/advice?strategy=saf-puan&window=1`,
        );
      expect(adviceRequestKey(selected)).not.toBe(
        adviceRequestKey({ ...selected, publicEntry: false }),
      );
      expect(transport.mock.calls[1]![1]?.headers).toMatchObject({
        "Idempotency-Key": "one-click",
      });
    },
  );

  it("carries the football identity in GET and POST without a published fallback", async () => {
    const transport = vi.fn(async (_url: string, init?: RequestInit) =>
      init?.method === "POST"
        ? jsonResponse(202, { job_id: "job-1", status: "queued" })
        : jsonResponse(404, { error: { code: "NOT_COMPUTED" } }),
    );
    const client = new HttpAdviceClient("https://api.example", transport);
    const selected = { ...REQUEST, model: "football", window: 5, top100Weight: 20 } as const;
    await client.readAdvice(selected);
    expect(transport.mock.calls[0]![0]).toContain("model=football");
    await client.requestAdvice(selected);
    expect(JSON.parse(String(transport.mock.calls[1]![1]?.body))).toMatchObject({
      model: "football",
      window: 5,
      top100_weight: 20,
    });
    const loader = vi.fn(async () => mockEntryAdviceEnvelope(101, "saf-puan", 1));
    expect((await new StaticOnlyAdviceClient(loader).readAdvice(selected)).kind).toBe(
      "not-computed",
    );
    expect(loader).not.toHaveBeenCalled();
  });
  it("calls browser fetch with a valid receiver for reads, requests and job polls", async () => {
    // Native browser fetch rejects a client instance as its receiver. Injected
    // arrow-function fetch stubs do not exercise that browser requirement.
    const browserFetch = vi.fn(function (this: unknown, url: string, init?: RequestInit) {
      if (this !== undefined && this !== globalThis) throw new TypeError("Illegal invocation");
      if (url.endsWith("/advice-jobs/job-1")) {
        return Promise.resolve(jsonResponse(200, { job_id: "job-1", status: "completed" }));
      }
      if (init?.method === "POST") {
        return Promise.resolve(jsonResponse(202, { job_id: "job-1", status: "queued" }));
      }
      return Promise.resolve(jsonResponse(200, mockEntryAdviceEnvelope(101, "saf-puan", 1)));
    });
    vi.stubGlobal("fetch", browserFetch);
    try {
      const client = new HttpAdviceClient("https://api.example");
      expect((await client.readAdvice(REQUEST)).kind).toBe("advice");
      expect(await client.requestAdvice(REQUEST)).toEqual({
        kind: "job",
        jobId: "job-1",
        status: "queued",
      });
      expect(await client.readJob("job-1")).toEqual({ jobId: "job-1", status: "completed" });
      expect(browserFetch).toHaveBeenCalledTimes(3);
    } finally {
      vi.unstubAllGlobals();
    }
  });

  it("reads a cache hit and carries the rival in the query", async () => {
    const calls: string[] = [];
    const envelope = mockEntryAdviceEnvelope(101, "saf-puan", 1);
    Object.assign(envelope.payload, { rival_entry_id: 202 });
    const client = new HttpAdviceClient("https://api.example/", async (url) => {
      calls.push(url);
      return jsonResponse(200, envelope);
    });

    const result = await client.readAdvice({ ...REQUEST, rivalEntryId: 202 });

    expect(result.kind).toBe("advice");
    if (result.kind === "advice") expect(result.source).toBe("api-cache");
    expect(calls[0]).toBe(
      "https://api.example/api/v1/leagues/352490/entries/101/advice?strategy=saf-puan&window=1&rival=202",
    );
  });

  it("204 means not computed; its empty body is read to its end and never parsed as JSON", async () => {
    const answers: ReturnType<typeof browserNoContent>[] = [];
    const client = new HttpAdviceClient("https://api.example", async () => {
      const answer = browserNoContent();
      answers.push(answer);
      return answer.response;
    });
    await expect(client.readAdvice(REQUEST)).resolves.toEqual({ kind: "not-computed" });
    await expect(client.readAdvice({ ...REQUEST, publicEntry: true })).resolves.toEqual({
      kind: "not-computed",
    });
    expect(answers).toHaveLength(2);
    for (const { response, json, drained } of answers) {
      expect(drained()).toBe(true);
      expect(response.bodyUsed).toBe(true);
      expect(json).not.toHaveBeenCalled();
    }
  });

  it("an older service's 404 NOT_COMPUTED still means not computed; 202 means a job", async () => {
    const notComputed = new HttpAdviceClient("https://api.example", async () =>
      jsonResponse(404, { error: { code: "NOT_COMPUTED" } }),
    );
    expect((await notComputed.readAdvice(REQUEST)).kind).toBe("not-computed");

    const queued = new HttpAdviceClient("https://api.example", async () =>
      jsonResponse(202, { job_id: "job-0001" }),
    );
    const result = await queued.requestAdvice(REQUEST);
    expect(result).toEqual({ kind: "job", jobId: "job-0001" });
  });
});

describe("FallbackAdviceClient", () => {
  it.each([
    ["a different member", mockEntryAdviceEnvelope(999, "saf-puan", 1), AdviceContextError],
    ["an unreadable plan", {}, AdviceResponseError],
  ])(
    "preserves the validation error for %s when the static tree has no answer",
    async (_name, body, error) => {
      const client = new FallbackAdviceClient(
        new HttpAdviceClient("https://api.example", async () => jsonResponse(200, body)),
        new StaticOnlyAdviceClient(async () => missingLoader()),
      );
      await expect(client.readAdvice(REQUEST)).rejects.toBeInstanceOf(error);
      await expect(client.requestAdvice(REQUEST)).rejects.toBeInstanceOf(error);
    },
  );

  it.each([
    ["a different member", mockEntryAdviceEnvelope(999, "saf-puan", 1)],
    ["an unreadable plan", {}],
  ])("still serves a matching published plan after the service returns %s", async (_name, body) => {
    const client = new FallbackAdviceClient(
      new HttpAdviceClient("https://api.example", async () => jsonResponse(200, body)),
      new StaticOnlyAdviceClient(exampleTree.entryAdvice),
    );
    await expect(client.readAdvice(REQUEST)).resolves.toMatchObject({
      kind: "advice",
      source: "static-fallback",
    });
    await expect(client.requestAdvice(REQUEST)).resolves.toMatchObject({
      kind: "advice",
      source: "static-fallback",
    });
  });

  it.each([204, 404, 503])(
    "an on-open read never guesses a static file after HTTP %s",
    async (status) => {
      const fallback = vi.fn(async () => mockEntryAdviceEnvelope(101, "saf-puan", 1));
      const client = new FallbackAdviceClient(
        new HttpAdviceClient("https://api.example", async () =>
          status === 204
            ? new Response(null, { status })
            : jsonResponse(status, { error: { code: "NOT_COMPUTED", message: "missing" } }),
        ),
        new StaticOnlyAdviceClient(fallback),
      );
      const read = client.readAdvice(REQUEST, { publishedFallback: false });
      if (status === 503) await expect(read).rejects.toBeDefined();
      else await expect(read).resolves.toEqual({ kind: "not-computed" });
      expect(fallback).not.toHaveBeenCalled();
    },
  );
  it("a dead backend degrades to the static tree and says so", async () => {
    const dead = new HttpAdviceClient("https://api.example", async () => {
      throw new TypeError("fetch failed");
    });
    const client = new FallbackAdviceClient(
      dead,
      new StaticOnlyAdviceClient(exampleTree.entryAdvice),
    );

    const read = await client.readAdvice(REQUEST);
    expect(read.kind).toBe("advice");
    if (read.kind === "advice") expect(read.source).toBe("static-fallback");

    const requested = await client.requestAdvice(REQUEST);
    expect(requested.kind).toBe("advice");
    if (requested.kind === "advice") expect(requested.source).toBe("static-fallback");
  });

  it("a healthy backend's cache hit wins; its honest 204 or 404 still lets the baseline answer", async () => {
    const envelope = mockEntryAdviceEnvelope(101, "saf-puan", 1);
    const healthy = new HttpAdviceClient("https://api.example", async () =>
      jsonResponse(200, envelope),
    );
    const client = new FallbackAdviceClient(
      healthy,
      new StaticOnlyAdviceClient(exampleTree.entryAdvice),
    );
    const hit = await client.readAdvice(REQUEST);
    if (hit.kind === "advice") expect(hit.source).toBe("api-cache");

    // Nothing stored, as the service says it now and as an older service said it.
    for (const nothingStored of [
      () => new Response(null, { status: 204 }),
      () => jsonResponse(404, { error: { code: "NOT_COMPUTED" } }),
    ]) {
      const empty = new HttpAdviceClient("https://api.example", async () => nothingStored());
      const emptyClient = new FallbackAdviceClient(
        empty,
        new StaticOnlyAdviceClient(exampleTree.entryAdvice),
      );
      const baseline = await emptyClient.readAdvice(REQUEST);
      expect(baseline.kind).toBe("advice");
      if (baseline.kind === "advice") expect(baseline.source).toBe("static");
    }
  });
});

describe("advice response identity", () => {
  it.each([
    { entry_id: 999 },
    { league_id: 123 },
    { mode: "garantici" },
    { window: 3 },
    { season: "2024-25" },
    { gameweek: 99 },
    { moves: null },
  ])("refuses a successful response that does not answer the selection: %j", async (change) => {
    const envelope = mockEntryAdviceEnvelope(101, "saf-puan", 1);
    const request = {
      ...REQUEST,
      season: envelope.payload.season,
      gameweek: envelope.payload.gameweek,
    };
    const wrong = { ...envelope, payload: { ...envelope.payload, ...change } };
    const client = new HttpAdviceClient("https://api.example", async () =>
      jsonResponse(200, wrong),
    );
    await expect(client.readAdvice(request)).rejects.toBeInstanceOf(AdviceResponseError);
    await expect(client.requestAdvice(request)).rejects.toBeInstanceOf(AdviceResponseError);
  });

  it("does not treat a published rival-free answer as an explicit rival answer", async () => {
    const client = new StaticOnlyAdviceClient(exampleTree.entryAdvice);
    await expect(client.readAdvice({ ...REQUEST, rivalEntryId: 202 })).rejects.toBeInstanceOf(
      AdviceResponseError,
    );
  });

  it("rejects an unknown contract", async () => {
    const envelope = { ...mockEntryAdviceEnvelope(101, "saf-puan", 1), contract_version: "other" };
    const client = new HttpAdviceClient("https://api.example", async () =>
      jsonResponse(200, envelope),
    );
    await expect(client.requestAdvice(REQUEST)).rejects.toBeInstanceOf(AdviceResponseError);
  });

  it.each([400, 401, 403, 404, 409, 422, 429])(
    "does not mask API rejection %i with a published answer",
    async (status) => {
      const primary = new HttpAdviceClient("https://api.example", async () =>
        jsonResponse(status, { error: { code: "UNKNOWN_ENTRY" } }),
      );
      const client = new FallbackAdviceClient(
        primary,
        new StaticOnlyAdviceClient(exampleTree.entryAdvice),
      );
      await expect(client.requestAdvice(REQUEST)).rejects.toBeInstanceOf(AdviceApiError);
      await expect(client.readAdvice(REQUEST)).rejects.toBeInstanceOf(AdviceApiError);
    },
  );

  it("rejects a queued response with no job identity", async () => {
    const client = new HttpAdviceClient("https://api.example", async () => jsonResponse(202, {}));
    await expect(client.requestAdvice(REQUEST)).rejects.toBeInstanceOf(AdviceResponseError);
  });

  it.each([
    { job_id: "different-job", status: "completed" },
    { job_id: "job-1", status: "unknown" },
  ])("rejects a mismatched job response: %j", async (body) => {
    const client = new HttpAdviceClient("https://api.example", async () => jsonResponse(200, body));
    await expect(client.readJob("job-1")).rejects.toBeInstanceOf(AdviceResponseError);
  });
});

describe("retryAfterSeconds", () => {
  const now = Date.parse("2026-11-17T12:00:00Z");

  it.each([
    ["30", 30],
    ["1.2", 2],
    [" 7 ", 7],
    ["Tue, 17 Nov 2026 12:00:45 GMT", 45],
    [null, null],
    ["", null],
    ["0", null],
    ["-5", null],
    ["soon", null],
    ["Tue, 17 Nov 2026 11:59:00 GMT", null],
  ])("reads %j as %j seconds from now", (header, seconds) => {
    expect(retryAfterSeconds(header, now)).toBe(seconds);
  });

  it("carries an HTTP-date Retry-After on a refused job poll", async () => {
    const client = new HttpAdviceClient(
      "https://api.example",
      async () =>
        new Response(JSON.stringify({ error: { code: "RATE_LIMITED" } }), {
          status: 429,
          headers: { "Retry-After": new Date(Date.now() + 90_000).toUTCString() },
        }),
    );
    const refusal = await client.readJob("job-1").catch((error: unknown) => error);
    expect(refusal).toBeInstanceOf(AdviceApiError);
    expect((refusal as AdviceApiError).status).toBe(429);
    expect((refusal as AdviceApiError).retryAfterSeconds).toBeGreaterThanOrEqual(89);
    expect((refusal as AdviceApiError).retryAfterSeconds).toBeLessThanOrEqual(90);
  });
});
