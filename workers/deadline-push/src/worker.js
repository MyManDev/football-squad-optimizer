// The deadline reminder Worker: two handlers. `fetch` keeps and drops push subscriptions under
// /api/v1/push/ on the site's host; `scheduled` runs every quarter hour, reads the site's own
// fixture list, and when a deadline is within three hours sends each subscriber one
// notification for that gameweek. Nothing about a visitor is kept but the subscription itself.
//
// index.js is the entry point and exports one set of these handlers; tests build their own.
// See docs/architecture/decisions/0013-deadline-reminders.md.

import {
  KEY_CONTRACT,
  MARKER_HEADER,
  MARKER_VALUE,
  MAX_BODY_BYTES,
  PUSH_TTL_SECONDS,
  RefusedError,
  SCHEDULE_URL,
  deadlinesFrom,
  endpointFrom,
  payloadFor,
  subscriptionFrom,
  subscriptionGone,
  windowGameweek,
} from "./rules.js";
import {
  FORWARDER_PLAYERS_URL,
  MAX_SQUADS_PER_READ,
  NEWS_BATCH,
  NEWS_SUBSCRIBERS,
  NEWS_TTL_SECONDS,
  PLAYERS_URL,
  isNews,
  isOlder,
  namesFrom,
  newsKey,
  newsPayloadFor,
  playersFrom,
  squadsFrom,
  squadsUrl,
  standingGameweek,
} from "./news.js";
import { d1Store } from "./store.js";
import { importVapidKey, pushRequest } from "./webpush.js";

const JSON_HEADERS = {
  "content-type": "application/json; charset=utf-8",
  "cache-control": "no-store",
  "x-content-type-options": "nosniff",
  [MARKER_HEADER]: MARKER_VALUE,
};

/** How many subscribers one run reminds; the next run takes the rest. */
export const BATCH = 500;

/** The Worker gives up on a push service that does not answer in this time. */
export const PUSH_TIMEOUT_MS = 10_000;

/** The site's fixture list is read with this much patience. */
const SCHEDULE_TIMEOUT_MS = 8_000;

function json(body, status = 200) {
  return new Response(JSON.stringify(body), { status, headers: JSON_HEADERS });
}

function empty(status) {
  return new Response(null, { status, headers: JSON_HEADERS });
}

function refusal(status, reason) {
  return json({ error: reason }, status);
}

function failure(error) {
  return { error: error instanceof Error ? `${error.name}: ${error.message}` : String(error) };
}

/** The route a request names: the key, the subscriptions, or nothing under the prefix. */
export function routeFor(pathname) {
  if (pathname === "/api/v1/push/key") return "key";
  if (pathname === "/api/v1/push/subscriptions") return "subscriptions";
  return null;
}

async function readBody(request) {
  const length = Number(request.headers.get("content-length") ?? "0");
  if (length > MAX_BODY_BYTES) throw new RefusedError("body_too_large");
  const text = await request.text();
  if (text.length > MAX_BODY_BYTES) throw new RefusedError("body_too_large");
  try {
    return JSON.parse(text);
  } catch {
    throw new RefusedError("body_not_json");
  }
}

/**
 * The handlers over the given reads and clock. `fetch` and `now` are replaced by the tests;
 * `store` is read from the D1 binding when the tests do not hand one in.
 */
export function createWorker(options = {}) {
  const now = options.now ?? (() => Date.now());
  const fetchImpl = options.fetch ?? ((input, init) => globalThis.fetch(input, init));
  const log = options.log ?? ((event, fields) => console.log(JSON.stringify({ event, ...fields })));
  const randomness = options.randomness ?? crypto;
  const storeOf = (env) => options.store ?? d1Store(env.PUSH_DB);
  // The forwarder Worker, through its service binding: a fetch to its route on this zone would
  // reach the site rather than the forwarder.
  const forwarderOf = (env) =>
    options.forwarder ??
    (env.FORWARDER ? (input, init) => env.FORWARDER.fetch(input, init) : null);

  async function handle(request, env) {
    const url = new URL(request.url);
    const route = routeFor(url.pathname);
    if (route === null) return refusal(404, "no_such_route");
    if (route === "key") {
      if (request.method !== "GET") return refusal(405, "method_not_allowed");
      return json({ contract_version: KEY_CONTRACT, public_key: env.VAPID_PUBLIC_KEY });
    }
    const store = storeOf(env);
    try {
      if (request.method === "PUT") {
        const subscription = subscriptionFrom(await readBody(request));
        await store.upsert(subscription, new Date(now()).toISOString());
        log("subscribed", { league: subscription.league_id > 0 });
        return empty(204);
      }
      if (request.method === "DELETE") {
        const removed = await store.remove(endpointFrom(await readBody(request)));
        log("unsubscribed", { removed });
        return empty(204);
      }
      return refusal(405, "method_not_allowed");
    } catch (error) {
      if (error instanceof RefusedError) return refusal(400, error.reason);
      log("store_failed", failure(error));
      return refusal(503, "store_unavailable");
    }
  }

  async function readDeadlines() {
    const response = await fetchImpl(SCHEDULE_URL, {
      headers: { accept: "application/json" },
      signal: AbortSignal.timeout(SCHEDULE_TIMEOUT_MS),
    });
    if (!response.ok) throw new RefusedError(`fixtures_status_${response.status}`);
    return deadlinesFrom(await response.json());
  }

  /** The signing key, read on every run, so a secret the Worker cannot use fails each run. */
  async function vapidOf(env) {
    return {
      signingKey: await importVapidKey(env.VAPID_PRIVATE_KEY, env.VAPID_PUBLIC_KEY),
      publicKey: env.VAPID_PUBLIC_KEY,
      subject: env.VAPID_SUBJECT,
    };
  }

  /** One push: "sent", "gone" (the push service has dropped the subscription), or "failed". */
  async function push(subscription, payload, vapid, nowMs, ttlSeconds) {
    try {
      const request = await pushRequest({
        subscription,
        payload: JSON.stringify(payload),
        vapid,
        nowMs,
        ttlSeconds,
        randomness,
      });
      const response = await fetchImpl(request, { signal: AbortSignal.timeout(PUSH_TIMEOUT_MS) });
      if (response.ok) return "sent";
      if (subscriptionGone(response.status)) return "gone";
      log("push_refused", { status: response.status });
      return "failed";
    } catch (error) {
      log("push_failed", failure(error));
      return "failed";
    }
  }

  /** The due gameweek, if any, and one message to each subscriber not yet reminded of it. */
  async function remindWith(env, vapid, deadlines, nowMs) {
    const due = windowGameweek(deadlines, nowMs);
    if (due === null) return { gameweek: null, sent: 0, gone: 0, failed: 0 };
    const store = storeOf(env);
    const counts = { gameweek: due.gameweek, sent: 0, gone: 0, failed: 0 };
    for (const subscription of await store.due(due.gameweek, BATCH)) {
      const answer = await push(
        subscription,
        payloadFor(due.gameweek, subscription),
        vapid,
        nowMs,
        PUSH_TTL_SECONDS,
      );
      if (answer === "sent") {
        await store.markSent(subscription.id, due.gameweek);
        counts.sent += 1;
      } else if (answer === "gone") {
        await store.removeById(subscription.id);
        counts.gone += 1;
      } else {
        counts.failed += 1;
      }
    }
    return counts;
  }

  /**
   * One run's reminders: the signing key first, so a secret the Worker cannot use fails the
   * next quarter-hour run in the log rather than the first deadline.
   */
  async function remind(env) {
    const nowMs = now();
    const vapid = await vapidOf(env);
    return remindWith(env, vapid, await readDeadlines(), nowMs);
  }

  /** A JSON document the forwarder or the site answers, or null for any failure. */
  async function readJson(read, url) {
    try {
      const response = await read(url, {
        headers: { accept: "application/json" },
        signal: AbortSignal.timeout(SCHEDULE_TIMEOUT_MS),
      });
      return response.ok ? await response.json() : null;
    } catch {
      return null;
    }
  }

  /**
   * The squad news of one run (ADR 0013, amendment of 2026-12-23): for each subscription that
   * asked for it, every player of the member's squad of the gameweek standing now whose status,
   * chance or news line has changed since it was last told is told once, in a notification of
   * his own. Null where no subscription asked, so such a run reads nothing more.
   */
  async function tellNews(env, vapid, deadlines, nowMs) {
    const store = storeOf(env);
    const subscribers = await store.newsSubscribers(NEWS_SUBSCRIBERS);
    if (subscribers.length === 0) return null;
    const counts = { subscribers: subscribers.length, sent: 0, gone: 0, failed: 0, held: 0 };
    const gameweek = standingGameweek(deadlines, nowMs);
    const forwarder = forwarderOf(env);
    if (gameweek === null) return { ...counts, skipped: "no_gameweek" };
    if (forwarder === null) return { ...counts, skipped: "no_forwarder" };
    const [players, names] = await Promise.all([
      readJson(forwarder, FORWARDER_PLAYERS_URL).then((document) => playersFrom(document)),
      readJson(fetchImpl, PLAYERS_URL).then((document) => namesFrom(document)),
    ]);
    if (players === null || names === null) return { ...counts, skipped: "unreadable" };
    const entries = [...new Set(subscribers.map((subscription) => subscription.entry_id))];
    const squads = new Map();
    for (let start = 0; start < entries.length; start += MAX_SQUADS_PER_READ) {
      const chunk = entries.slice(start, start + MAX_SQUADS_PER_READ);
      for (const [entry, elements] of squadsFrom(
        await readJson(forwarder, squadsUrl(gameweek, chunk)),
      )) {
        squads.set(entry, elements);
      }
    }
    const told = await store.told(subscribers.map((subscription) => subscription.id));
    for (const subscription of subscribers) {
      const marks = told.get(subscription.id) ?? new Map();
      for (const element of squads.get(subscription.entry_id) ?? []) {
        const player = players.get(element);
        if (player === undefined) continue;
        const key = newsKey(player);
        const previous = marks.get(player.code);
        if (previous === key || isOlder(previous, player)) continue;
        if (isNews(previous, player)) {
          const named = names.get(player.code);
          // A player the site has no name for yet is told once it has.
          if (named === undefined) continue;
          if (counts.sent + counts.failed >= NEWS_BATCH) {
            counts.held += 1;
            continue;
          }
          const answer = await push(
            subscription,
            newsPayloadFor(subscription, player, named),
            vapid,
            nowMs,
            NEWS_TTL_SECONDS,
          );
          if (answer === "gone") {
            await store.removeById(subscription.id);
            counts.gone += 1;
            break;
          }
          if (answer === "failed") {
            counts.failed += 1;
            continue;
          }
          counts.sent += 1;
        }
        await store.setTold(subscription.id, player.code, key);
      }
    }
    return counts;
  }

  /**
   * One scheduled run: the reminders, then the squad news. A run that sent reminders leaves
   * the news to the next one, so one run never asks for more than the plan's subrequests.
   */
  async function run(env) {
    const nowMs = now();
    const vapid = await vapidOf(env);
    const deadlines = await readDeadlines();
    const counts = await remindWith(env, vapid, deadlines, nowMs);
    log("reminded", counts);
    if (counts.sent + counts.gone + counts.failed > 0) return;
    const news = await tellNews(env, vapid, deadlines, nowMs);
    if (news !== null) log("told_news", news);
  }

  return {
    async fetch(request, env = {}) {
      try {
        return await handle(request, env);
      } catch (error) {
        log("request_failed", failure(error));
        return refusal(500, "worker_failed");
      }
    },
    async scheduled(_event, env = {}, ctx) {
      const done = run(env).catch((error) => log("run_failed", failure(error)));
      if (ctx?.waitUntil) ctx.waitUntil(done);
      await done;
    },
    remind,
  };
}
