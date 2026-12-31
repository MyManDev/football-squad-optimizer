/**
 * The advice client boundary: one interface, two transports, and a fallback rule.
 *
 * The pages will ask this interface for advice and never know which side answered.
 * With no configured backend (`VITE_ADVICE_API_ORIGIN` empty — the default), the
 * static client serves exactly what the published league tree already serves today.
 * With one, the HTTP client reads the backend's cache and can request a computation;
 * and when that backend is down, slow, or broken, the fallback client quietly answers
 * from the static tree instead — the site degrades to what it is today, never to an
 * error. That behaviour is the product requirement stated in the plan, so it lives
 * here in the boundary, not in page-by-page error handling.
 */

import {
  cancellableDelay,
  discardBody,
  isAbortError,
  withRequestDeadline,
  type RequestOptions,
} from "../../../data/request";
import type { WindowSize } from "../../../lib/decisionVocabulary";
import { LeagueDataError, LeagueDataMissing } from "../data";
import type { AdviceStrategy, EntryAdvice, LeagueViewEnvelope } from "../types";
import { checkedCapabilities, type AdviceCapabilities } from "./adviceCapabilities";
import { AdviceResponseError, checkedAdvice } from "./adviceResponse";
import type { CarriedChoice } from "./carriedValue";
import type { ChipSelection } from "../types/chipChoice";

import { preferencesKey, type DecisionPreferences } from "../types/decisionPreferences";
import { bundleKey, type PreferenceBundle } from "./preferenceBundle";
import { checkedPlanInfeasibility, type PlanInfeasibility } from "../types/planInfeasibility";

/** Original rules may conflict. Each fragment contains only its active fields. */
export type RepairRuleFragment = Partial<Omit<DecisionPreferences, "week_rules">> & {
  week_rules?: {
    week: 1 | 2 | 3;
    rules: Partial<NonNullable<DecisionPreferences["week_rules"]>[number]["rules"]>;
  }[];
};

export interface AdviceRequest {
  /** Local plan menu; never serialized to the advice service. */
  deviceAlternatives?: boolean;
  /** A run with an unsupported rule remains entirely on the service. */
  deviceRun?: boolean;
  /** Browser-only repair witness or selection, pinned to the verified device inputs. */
  deviceRepair?: { dataId: string; verify?: boolean };
  /** Private device main for a confirmed total-allowance run. */
  priorityMain?: true;
  shownDeviceMain?: {
    fingerprint: string;
    decisions: import("../device/priorityWitness").DevicePriorityReference;
  } | null;
  run?: {
    contract_version: "llmopt_run_v1";
    run_id: string;
    stage: "base" | "followup" | "repair";
    repair_origin?: { preferences: RepairRuleFragment[]; wildcard_weeks: number[] };
  };
  /** Fetch and pin this public team's inputs only when computation is requested. */
  publicEntry?: boolean;
  preferences?: DecisionPreferences;
  preferenceBundle?: PreferenceBundle;
  leagueId: number;
  entryId: number;
  strategy: AdviceStrategy;
  window: WindowSize;
  rivalEntryId?: number | null;
  /**
   * The member's two switches. Absent is off, and a request with both off goes out exactly
   * as it did before the switches existed. A request that states them (the page does once
   * a compute service is configured) also asks for the answer to be held to them.
   */
  model?: "current" | "football";
  top100Weight?: number;
  managersWord?: boolean;
  chip?: ChipSelection | null;
  /**
   * What a kept free transfer is worth in the member's own device solve; absent is the
   * default. The service is never asked for it.
   */
  carriedValue?: CarriedChoice;
  /** Display context only; the server resolves its own immutable computation inputs. */
  season?: string;
  gameweek?: number;
}

/** Where a shown answer came from; `device` is a plan the member's own device solved. */
export type AdviceSource = "static" | "api-cache" | "static-fallback" | "device";

export type AdviceReadResult =
  | { kind: "advice"; envelope: LeagueViewEnvelope<EntryAdvice>; source: AdviceSource }
  | { kind: "not-computed" };

export type AdviceRequestResult =
  | { kind: "advice"; envelope: LeagueViewEnvelope<EntryAdvice>; source: AdviceSource }
  /** `status` is the job's word when the answer says it: a press can join a running job. */
  | { kind: "job"; jobId: string; status?: "queued" | "running" }
  /** `reason` is a service code when a configured service refused or could not be reached. */
  | { kind: "unavailable"; reason?: string | null; infeasibility?: PlanInfeasibility };

/** One click's identity: sent as `Idempotency-Key`, the same for every retry of that click. */
export interface AdviceRequestOptions extends RequestOptions {
  idempotencyKey?: string;
  /** A completed device plan available while optional alternatives continue. */
  onPlan?: (result: Extract<AdviceReadResult, { kind: "advice" }>) => void;
}

export interface AdviceReadOptions extends RequestOptions {
  /** An on-open cache read already knows the static index has no answer. */
  publishedFallback?: boolean;
}

export interface AdviceClient {
  readDeviceDataId?(): Promise<string>;
  /** Bind a new local run without spending work before its location is confirmed. */
  prepareDeviceRun?(request: AdviceRequest): Promise<boolean>;
  /** Local computation waits for its worker ceiling; network transports keep their own deadline. */
  localRequestAllowanceMs?(request: AdviceRequest): number | undefined;
  cancelRun?(runId: string): Promise<void>;
  /** Read an already-computed answer; never triggers computation. */
  readAdvice(request: AdviceRequest, options?: AdviceReadOptions): Promise<AdviceReadResult>;
  /** Read the published document alone, whatever the service would say. */
  readPublished(request: AdviceRequest, options?: AdviceReadOptions): Promise<AdviceReadResult>;
  /** Ask for the answer, computing it if needed (202 + job when it will take time). */
  requestAdvice(
    request: AdviceRequest,
    options?: AdviceRequestOptions,
  ): Promise<AdviceRequestResult>;
  /** Poll one job. */
  readJob(jobId: string, options?: RequestOptions): Promise<AdviceJobStatus>;
  /**
   * What the service computes right now, or null when there is none to ask or it cannot
   * say. Optional: a client without it is a static site, and the page asks nothing.
   */
  readCapabilities?(leagueId: number, options?: RequestOptions): Promise<AdviceCapabilities | null>;
  /**
   * What the service computes right now for a team outside its published leagues (league
   * 0 is a team on its own), or null when it cannot say. Optional, like `readCapabilities`.
   */
  readPublicCapabilities?(
    leagueId: number,
    entryId: number,
    options?: RequestOptions,
  ): Promise<AdviceCapabilities | null>;
}

export interface AdviceJobStatus {
  jobId: string;
  status: "queued" | "running" | "completed" | "failed" | "cancelled";
  /** The service's coded reason for a failed job; never its text. */
  errorCode?: string | null;
  infeasibility?: PlanInfeasibility;
  /** The attempt on the job, from 1; a new attempt starts its count again. */
  attempt?: number;
  /** While queued: how many queued jobs will be claimed first, 0 when this one is next. */
  queuePosition?: number;
  /** While running: the documents this attempt has solved out of those it has to solve. */
  progress?: AdviceJobProgress;
  /** The workers alive now and how many of them hold a job. */
  workers?: AdviceJobWorkers;
}

export interface AdviceJobProgress {
  done: number;
  total: number;
}

export interface AdviceJobWorkers {
  busy: number;
  total: number;
}

/** Whether a request asks for a Top 100 setting or the manager's word. */
export function isSwitchedRequest(request: AdviceRequest): boolean {
  return (
    !!preferencesKey(request.preferences) ||
    request.model === "football" ||
    (request.top100Weight ?? 0) !== 0 ||
    request.managersWord === true ||
    request.chip != null
  );
}

type AdviceLoader = (
  entryId: number,
  mode: AdviceStrategy,
  window: WindowSize,
  rivalEntryId?: number | null,
  options?: RequestOptions,
) => Promise<LeagueViewEnvelope<EntryAdvice>>;

/** Serves the published static tree — today's site, byte for byte. */
export class StaticOnlyAdviceClient implements AdviceClient {
  private readonly loader: AdviceLoader;

  constructor(loader: AdviceLoader) {
    this.loader = loader;
  }

  readPublished(request: AdviceRequest, options?: RequestOptions): Promise<AdviceReadResult> {
    return this.readAdvice(request, options);
  }

  async readAdvice(request: AdviceRequest, options?: RequestOptions): Promise<AdviceReadResult> {
    // The plain path below is the plan with both switches off. A switched document is
    // read by the page from the one path the index names, never guessed at from here.
    if (isSwitchedRequest(request)) return { kind: "not-computed" };
    try {
      const envelope = checkedAdvice(
        await withRequestDeadline(
          (signal) =>
            this.loader(
              request.entryId,
              request.strategy,
              request.window,
              request.rivalEntryId ?? null,
              { ...options, signal },
            ),
          options,
        ),
        request,
      );
      return { kind: "advice", envelope, source: "static" };
    } catch (error) {
      if (error instanceof LeagueDataMissing) return { kind: "not-computed" };
      throw error;
    }
  }

  async requestAdvice(
    request: AdviceRequest,
    options?: RequestOptions,
  ): Promise<AdviceRequestResult> {
    // The static tree cannot compute; the published answer is the whole menu.
    const read = await this.readAdvice(request, options);
    return read.kind === "advice" ? read : { kind: "unavailable" };
  }

  async readJob(jobId: string, options?: RequestOptions): Promise<AdviceJobStatus> {
    options?.signal?.throwIfAborted();
    // No backend, no jobs: a job id in hand means the configuration changed under us.
    return { jobId, status: "failed" };
  }
}

interface FetchLike {
  (input: string, init?: RequestInit): Promise<Response>;
}

export class AdviceApiError extends LeagueDataError {
  readonly status: number;
  /** The service's stable error code, when the body carried one. */
  readonly code: string | null;
  /** `Retry-After` in seconds, when the browser was allowed to read it. */
  readonly retryAfterSeconds: number | null;

  constructor(status: number, code: string | null = null, retryAfterSeconds: number | null = null) {
    super(`Advice API answered ${status}.`);
    this.status = status;
    this.code = code;
    this.retryAfterSeconds = retryAfterSeconds;
  }
}

const SERVICE_CODE = /^[A-Z][A-Z0-9_]{0,63}$/;

/** A count in a job view: a whole number from zero up, or nothing the page can show. */
function jobCount(value: unknown): number | null {
  return typeof value === "number" && Number.isSafeInteger(value) && value >= 0 ? value : null;
}

/** `advice_job_view_v1`'s `progress`; one outside the contract's rules says nothing. */
function jobProgress(value: unknown): AdviceJobProgress | null {
  const { done, total } = (value ?? {}) as { done?: unknown; total?: unknown };
  const [solved, all] = [jobCount(done), jobCount(total)];
  return solved !== null && all !== null && all >= 1 && solved <= all
    ? { done: solved, total: all }
    : null;
}

/** `advice_job_view_v1`'s `workers`; one outside the contract's rules says nothing. */
function jobWorkers(value: unknown): AdviceJobWorkers | null {
  const { busy, total } = (value ?? {}) as { busy?: unknown; total?: unknown };
  const [held, alive] = [jobCount(busy), jobCount(total)];
  return held !== null && alive !== null && held <= alive ? { busy: held, total: alive } : null;
}

/** The refusal as the service coded it. Its message is for operators and is never read. */
async function apiError(response: Response): Promise<AdviceApiError> {
  let code: string | null = null;
  try {
    const body = (await response.json()) as { error?: { code?: unknown } };
    const stated = body?.error?.code;
    if (typeof stated === "string" && SERVICE_CODE.test(stated)) code = stated;
  } catch {
    code = null;
  }
  const header =
    typeof response.headers?.get === "function" ? response.headers.get("Retry-After") : null;
  return new AdviceApiError(response.status, code, retryAfterSeconds(header));
}

/**
 * `Retry-After` in whole seconds from now, whether the header gives seconds or an HTTP
 * date; null when it is absent, unreadable, or already past.
 */
export function retryAfterSeconds(header: string | null, now: number = Date.now()): number | null {
  const stated = header?.trim();
  if (!stated) return null;
  const seconds = /^\d+(\.\d+)?$/.test(stated) ? Number(stated) : (Date.parse(stated) - now) / 1000;
  return Number.isFinite(seconds) && seconds > 0 ? Math.ceil(seconds) : null;
}

/** A queue that was only busy says so with 503 and these codes; the same click may ask again. */
const BUSY_CODES = new Set(["NOT_READY", "QUEUE_UNAVAILABLE"]);
const BUSY_RETRIES = 2;
const BUSY_RETRY_MS = 2000;
const BUSY_RETRY_CEILING_MS = 5000;

/** A key the service's pattern accepts, from the platform's generator where there is one. */
export function newIdempotencyKey(): string {
  const random = globalThis.crypto?.randomUUID?.();
  if (random) return random;
  return `web-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
}

function isRequestRejection(error: unknown): boolean {
  return error instanceof AdviceApiError && error.status >= 400 && error.status < 500;
}

async function adviceJson(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch (error) {
    if (
      error instanceof SyntaxError ||
      (error instanceof DOMException && error.name === "SyntaxError")
    )
      throw new AdviceResponseError("Advice response is not JSON.");
    throw error;
  }
}

export function adviceRequestBody(request: AdviceRequest): string {
  return JSON.stringify({
    ...(request.run ? { run: request.run } : {}),
    ...(request.preferenceBundle ? { preference_bundle: request.preferenceBundle } : {}),
    ...(preferencesKey(request.preferences) ? { preferences: request.preferences } : {}),
    strategy: request.strategy,
    window: request.window,
    rival_entry_id: request.rivalEntryId ?? null,
    ...(request.model === "football" ? { model: "football" } : {}),
    ...(request.top100Weight ? { top100_weight: request.top100Weight } : {}),
    ...(request.managersWord === true ? { managers_word: true } : {}),
    ...(request.chip == null ? {} : { chip: request.chip }),
  });
}

/**
 * Talks to the advice backend; understands 200 (hit), 202 (job), and 204 or an older
 * service's 404 NOT_COMPUTED (not computed).
 */
export class HttpAdviceClient implements AdviceClient {
  private readonly origin: string;
  private readonly fetcher: FetchLike;

  /** The service holds no published tree; a caller wanting the document reads the tree. */
  async readPublished(): Promise<AdviceReadResult> {
    return { kind: "not-computed" };
  }

  constructor(origin: string, fetcher: FetchLike = (input, init) => fetch(input, init)) {
    this.origin = origin.replace(/\/$/, "");
    this.fetcher = fetcher;
  }

  async cancelRun(runId: string): Promise<void> {
    const response = await this.fetcher(
      `${this.origin}/api/v1/llmopt/runs/${encodeURIComponent(runId)}/cancel`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: "{}",
        keepalive: true,
      },
    );
    if (!response.ok) throw await apiError(response);
  }

  private adviceUrl(request: AdviceRequest): string {
    const rival =
      request.rivalEntryId == null ? "" : `&rival=${encodeURIComponent(request.rivalEntryId)}`;
    // Only a switch that is on is named, so a plain request's address does not move.
    const weight = request.top100Weight ? `&top100_weight=${request.top100Weight}` : "";
    const word = request.managersWord === true ? "&managers_word=true" : "";
    const chip = request.chip == null ? "" : `&chip=${encodeURIComponent(request.chip)}`;
    return (
      `${this.origin}/api/v1/${request.publicEntry ? "public/" : ""}leagues/${request.leagueId}/entries/${request.entryId}/advice` +
      `?strategy=${encodeURIComponent(request.strategy)}&window=${request.window}${rival}` +
      weight +
      word +
      chip +
      (preferencesKey(request.preferences)
        ? `&preferences=${encodeURIComponent(preferencesKey(request.preferences))}`
        : "") +
      (request.preferenceBundle
        ? `&preference_bundle=${encodeURIComponent(bundleKey(request.preferenceBundle))}`
        : "") +
      (request.model === "football" ? "&model=football" : "")
    );
  }

  async readAdvice(request: AdviceRequest, options?: RequestOptions): Promise<AdviceReadResult> {
    return withRequestDeadline(async (signal) => {
      const response = await this.fetcher(this.adviceUrl(request), { cache: "no-cache", signal });
      // Nothing is stored for this request: 204 with no body, so nothing is parsed from it.
      // The empty body is still read to its end: Chromium records a fetch whose body is
      // never read as a cancelled request, and the read would show as failed. A service
      // released before that answer said the same with 404 NOT_COMPUTED, below.
      if (response.status === 204) {
        await discardBody(response);
        return { kind: "not-computed" };
      }
      if (response.status === 404) {
        const body = (await response.json()) as { error?: { code?: string } };
        if (body?.error?.code === "NOT_COMPUTED") return { kind: "not-computed" };
        const stated = body?.error?.code;
        throw new AdviceApiError(
          404,
          typeof stated === "string" && SERVICE_CODE.test(stated) ? stated : null,
        );
      }
      if (!response.ok) throw await apiError(response);
      const envelope = checkedAdvice(await adviceJson(response), request);
      return { kind: "advice", envelope, source: "api-cache" };
    }, options);
  }

  async requestAdvice(
    request: AdviceRequest,
    options?: AdviceRequestOptions,
  ): Promise<AdviceRequestResult> {
    const idempotencyKey = options?.idempotencyKey ?? newIdempotencyKey();
    for (let attempt = 0; ; attempt += 1) {
      try {
        return await this.postAdvice(request, idempotencyKey, options);
      } catch (error) {
        const busy =
          error instanceof AdviceApiError &&
          error.status === 503 &&
          error.code !== null &&
          BUSY_CODES.has(error.code);
        // Without a signal nothing could end the wait, so a caller that passes none
        // hears about the first refusal.
        if (!busy || attempt >= BUSY_RETRIES || !options?.signal) throw error;
        const wait = Math.min(
          error.retryAfterSeconds === null ? BUSY_RETRY_MS : error.retryAfterSeconds * 1000,
          BUSY_RETRY_CEILING_MS,
        );
        await cancellableDelay(wait, options.signal);
        options.signal.throwIfAborted();
      }
    }
  }

  private async postAdvice(
    request: AdviceRequest,
    idempotencyKey: string,
    options?: RequestOptions,
  ): Promise<AdviceRequestResult> {
    return withRequestDeadline(async (signal) => {
      const response = await this.fetcher(this.adviceUrl(request), {
        signal,
        method: "POST",
        headers: { "Content-Type": "application/json", "Idempotency-Key": idempotencyKey },
        body: adviceRequestBody(request),
      });
      if (response.status === 202) {
        const body = (await adviceJson(response)) as { job_id: string; status?: unknown };
        if (typeof body?.job_id !== "string" || !body.job_id.trim()) {
          throw new AdviceResponseError("Accepted advice request has no job identity.");
        }
        return {
          kind: "job",
          jobId: body.job_id,
          ...(body.status === "queued" || body.status === "running" ? { status: body.status } : {}),
        };
      }
      if (!response.ok) throw await apiError(response);
      const envelope = checkedAdvice(await adviceJson(response), request);
      return { kind: "advice", envelope, source: "api-cache" };
    }, options);
  }

  async readJob(jobId: string, options?: RequestOptions): Promise<AdviceJobStatus> {
    return withRequestDeadline(async (signal) => {
      const response = await this.fetcher(
        `${this.origin}/api/v1/advice-jobs/${encodeURIComponent(jobId)}`,
        { cache: "no-cache", signal },
      );
      if (!response.ok) throw await apiError(response);
      const body = (await adviceJson(response)) as {
        job_id: string;
        status: AdviceJobStatus["status"];
        error_code?: unknown;
        infeasibility?: unknown;
        attempt?: unknown;
        queue_position?: unknown;
        progress?: unknown;
        workers?: unknown;
      };
      if (
        body?.job_id !== jobId ||
        !["queued", "running", "completed", "failed", "cancelled"].includes(body?.status)
      ) {
        throw new AdviceResponseError("Advice job response has an invalid identity or status.");
      }
      const errorCode =
        typeof body.error_code === "string" && SERVICE_CODE.test(body.error_code)
          ? body.error_code
          : null;
      const infeasibility =
        body.status === "failed" && errorCode === "PLAN_NOT_FOUND"
          ? checkedPlanInfeasibility(body.infeasibility)
          : undefined;
      // How the wait is going never decides the job: what cannot be read is simply not said.
      const attempt = jobCount(body.attempt);
      const queuePosition = body.status === "queued" ? jobCount(body.queue_position) : null;
      const progress = body.status === "running" ? jobProgress(body.progress) : null;
      const workers = jobWorkers(body.workers);
      return {
        jobId: body.job_id,
        status: body.status,
        ...(errorCode === null ? {} : { errorCode }),
        ...(infeasibility ? { infeasibility } : {}),
        ...(attempt === null ? {} : { attempt }),
        ...(queuePosition === null ? {} : { queuePosition }),
        ...(progress === null ? {} : { progress }),
        ...(workers === null ? {} : { workers }),
      };
    }, options);
  }

  async readCapabilities(
    leagueId: number,
    options?: RequestOptions,
  ): Promise<AdviceCapabilities | null> {
    return withRequestDeadline(async (signal) => {
      const response = await this.fetcher(
        `${this.origin}/api/v1/leagues/${leagueId}/capabilities`,
        { cache: "no-cache", signal },
      );
      if (!response.ok) throw await apiError(response);
      return checkedCapabilities(await response.json(), leagueId);
    }, options);
  }

  async readPublicCapabilities(
    leagueId: number,
    entryId: number,
    options?: RequestOptions,
  ): Promise<AdviceCapabilities | null> {
    return withRequestDeadline(async (signal) => {
      const response = await this.fetcher(
        `${this.origin}/api/v1/public/leagues/${leagueId}/entries/${entryId}/capabilities`,
        { cache: "no-cache", signal },
      );
      if (!response.ok) throw await apiError(response);
      return checkedCapabilities(await response.json(), leagueId);
    }, options);
  }
}

/**
 * The degradation rule as a client: try the backend, and when it cannot answer (network
 * failure, 5xx), serve the static tree and say so in `source`. A backend that has nothing
 * stored (204, or an older backend's 404 NOT_COMPUTED) has not failed: it honestly says
 * "not computed", and the static tree still gets to answer, because the published baseline
 * may exist where the cache is empty.
 */
export class FallbackAdviceClient implements AdviceClient {
  async cancelRun(runId: string): Promise<void> {
    await this.primary.cancelRun?.(runId);
  }
  private readonly primary: AdviceClient;
  private readonly fallback: StaticOnlyAdviceClient;

  constructor(primary: AdviceClient, fallback: StaticOnlyAdviceClient) {
    this.primary = primary;
    this.fallback = fallback;
  }

  readPublished(request: AdviceRequest, options?: AdviceReadOptions): Promise<AdviceReadResult> {
    return this.fallback.readPublished(request, options);
  }

  async readAdvice(request: AdviceRequest, options?: AdviceReadOptions): Promise<AdviceReadResult> {
    let primaryResult: AdviceReadResult | null = null;
    let primaryError: unknown;
    try {
      primaryResult = await this.primary.readAdvice(request, options);
    } catch (error) {
      if (
        options?.publishedFallback === false ||
        isRequestRejection(error) ||
        isAbortError(error) ||
        options?.signal?.aborted
      )
        throw error;
      primaryError = error;
      primaryResult = null;
    }
    if (primaryResult && primaryResult.kind === "advice") return primaryResult;
    if (options?.publishedFallback === false) return primaryResult ?? { kind: "not-computed" };
    const fallbackResult = await this.fallback.readAdvice(request, options);
    if (fallbackResult.kind === "advice") {
      return primaryResult === null
        ? { ...fallbackResult, source: "static-fallback" }
        : fallbackResult;
    }
    if (primaryError instanceof AdviceResponseError) throw primaryError;
    return primaryResult ?? fallbackResult;
  }

  async requestAdvice(
    request: AdviceRequest,
    options?: AdviceRequestOptions,
  ): Promise<AdviceRequestResult> {
    try {
      return await this.primary.requestAdvice(request, options);
    } catch (error) {
      if (isRequestRejection(error) || isAbortError(error) || options?.signal?.aborted) throw error;
      const read = await this.fallback.readAdvice(request, options);
      if (read.kind === "advice") return { ...read, source: "static-fallback" };
      if (error instanceof AdviceResponseError) throw error;
      // Nothing published to fall back on: say why the service could not help.
      const code = error instanceof AdviceApiError ? error.code : null;
      return { kind: "unavailable", reason: code ?? SERVICE_UNREACHABLE };
    }
  }

  async readJob(jobId: string, options?: RequestOptions): Promise<AdviceJobStatus> {
    return this.primary.readJob(jobId, options);
  }

  /** Any failure is "no service to ask": the page stays what the static site is. */
  async readCapabilities(
    leagueId: number,
    options?: RequestOptions,
  ): Promise<AdviceCapabilities | null> {
    if (!this.primary.readCapabilities) return null;
    try {
      return await this.primary.readCapabilities(leagueId, options);
    } catch (error) {
      if (isAbortError(error) || options?.signal?.aborted) throw error;
      return null;
    }
  }

  /** As `readCapabilities`: a public route that does not answer is no capabilities. */
  async readPublicCapabilities(
    leagueId: number,
    entryId: number,
    options?: RequestOptions,
  ): Promise<AdviceCapabilities | null> {
    if (!this.primary.readPublicCapabilities) return null;
    try {
      return await this.primary.readPublicCapabilities(leagueId, entryId, options);
    } catch (error) {
      if (isAbortError(error) || options?.signal?.aborted) throw error;
      return null;
    }
  }
}

/** The page's own code for a service that did not answer at all. */
export const SERVICE_UNREACHABLE = "SERVICE_UNREACHABLE";

/**
 * The composition root: the published documents are read through the league's tree, and
 * an empty origin (the default) is the static site alone.
 */
export function createAdviceClient(loader: AdviceLoader, origin?: string): AdviceClient {
  const configured = origin ?? (import.meta.env.VITE_ADVICE_API_ORIGIN as string | undefined) ?? "";
  if (!configured) return new StaticOnlyAdviceClient(loader);
  return new FallbackAdviceClient(
    new HttpAdviceClient(configured),
    new StaticOnlyAdviceClient(loader),
  );
}
