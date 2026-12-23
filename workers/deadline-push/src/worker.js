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
  SITE_ORIGIN,
  deadlinesFrom,
  endpointFrom,
  payloadFor,
  subscriptionFrom,
  subscriptionGone,
  windowGameweek,
} from "./rules.js";
import {
  CATALOG_URL,
  DIRECTORY_URL,
  FORWARDER_PLAYERS_URL,
  MAX_SQUADS_PER_READ,
  NEWS_BATCH,
  NEWS_SUBSCRIBERS,
  NEWS_TTL_SECONDS,
  RUN_BUDGET,
  isNews,
  namesFromCatalog,
  namesFromTable,
  newsMark,
  newsPayloadFor,
  playersFrom,
  squadsFrom,
  squadsUrl,
  standingGameweek,
  tablePathFrom,
} from "./news.js";
import { d1Store } from "./store.js";
import { importVapidKey, pushRequest } from "./webpush.js";

const JSON_HEADERS = {
  "content-type": "application/json; charset=utf-8",
  "cache-control": "no-store",
  "x-content-type-options": "nosniff",
  [MARKER_HEADER]: MARKER_VALUE,
};

/**
 * What one run may spend on reminders of the plan's subrequests and database queries: the
 * budget less the fixture list and the due rows. A reminder spends a push and its mark, or a
 * push and two deletes when its subscription is gone; the run stops while it still has room
 * for the dearest, and the next run, a quarter hour later, takes the rest.
 */
export const REMINDER_ROOM = RUN_BUDGET - 2;

/** At most this many due rows are read in one run: as many as could all be sent. */
export const REMINDERS_PER_RUN = Math.floor(REMINDER_ROOM / 2);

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
    let left = REMINDER_ROOM;
    let deferred = 0;
    for (const subscription of await store.due(due.gameweek, REMINDERS_PER_RUN)) {
      if (left < 3) {
        deferred += 1;
        continue;
      }
      left -= 1;
      const answer = await push(
        subscription,
        payloadFor(due.gameweek, subscription),
        vapid,
        nowMs,
        PUSH_TTL_SECONDS,
      );
      if (answer === "sent") {
        await store.markSent(subscription.id, due.gameweek);
        left -= 1;
        counts.sent += 1;
      } else if (answer === "gone") {
        await store.removeById(subscription.id);
        left -= 2;
        counts.gone += 1;
      } else {
        counts.failed += 1;
      }
    }
    return deferred > 0 ? { ...counts, deferred } : counts;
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
   * The players' names and clubs: from the capture's table the site's directory names, which the
   * weekly run writes each day, or from the site's catalog where the table cannot be read. Null
   * where neither can; `reads` is the requests it took.
   */
  async function readNames() {
    const path = tablePathFrom(await readJson(fetchImpl, DIRECTORY_URL));
    if (path !== null) {
      const table = namesFromTable(await readJson(fetchImpl, `${SITE_ORIGIN}/data/${path}`));
      if (table !== null && table.size > 0) return { names: table, reads: 2 };
    }
    const catalog = namesFromCatalog(await readJson(fetchImpl, CATALOG_URL));
    return { names: catalog, reads: path === null ? 2 : 3 };
  }

  /**
   * The squad news of one run (ADR 0013, amendment of 2026-12-23): for each subscription that
   * asked for it, every player of the member's squad of the gameweek standing now whose
   * notification would now read otherwise than it last did is told once, in a notification of
   * his own. A copy of the forwarder's players older than one a run has read is not read at all,
   * and a copy's time is kept before anything is told, so a run cut short leaves no way back to
   * an older one. What is told is written before it is sent, so nothing is told twice. Each run
   * starts after the subscription the last one stopped at, so every member has a turn.
   * `budget` is what the run may still spend of the plan's subrequests and database queries.
   * Null where no subscription asked, so such a run reads nothing more.
   */
  async function tellNews(env, vapid, deadlines, nowMs, budget) {
    const store = storeOf(env);
    const kept = await store.newsSource();
    const subscribers = await store.newsSubscribers(NEWS_SUBSCRIBERS, kept.cursor);
    let left = budget - 2;
    if (subscribers.length === 0) return null;
    const counts = { subscribers: subscribers.length, sent: 0, gone: 0, failed: 0, held: 0, deferred: 0 };
    const gameweek = standingGameweek(deadlines, nowMs);
    const forwarder = forwarderOf(env);
    if (gameweek === null) return { ...counts, skipped: "no_gameweek" };
    if (forwarder === null) return { ...counts, skipped: "no_forwarder" };
    const read = playersFrom(await readJson(forwarder, FORWARDER_PLAYERS_URL));
    left -= 1;
    if (read === null) return { ...counts, skipped: "unreadable" };
    if (kept.sourceTime !== null && Date.parse(read.sourceTime) < Date.parse(kept.sourceTime)) {
      return { ...counts, skipped: "older_copy" };
    }
    await store.setNewsSource(read.sourceTime);
    left -= 1;
    const entries = [...new Set(subscribers.map((subscription) => subscription.entry_id))];
    const squads = new Map();
    for (let start = 0; start < entries.length; start += MAX_SQUADS_PER_READ) {
      const chunk = entries.slice(start, start + MAX_SQUADS_PER_READ);
      for (const [entry, elements] of squadsFrom(
        await readJson(forwarder, squadsUrl(gameweek, chunk)),
      )) {
        squads.set(entry, elements);
      }
      left -= 1;
    }
    const told = await store.told(subscribers.map((subscription) => subscription.id));
    left -= 1;
    let named;
    const nameOf = async (player) => {
      if (named === undefined) {
        named = await readNames();
        left -= named.reads;
      }
      return named.names?.get(player.code) ?? null;
    };
    /** One member's squad: what changed is recorded, then told, as far as the run has room. */
    const tellSquad = async (subscription) => {
      const squad = squads.get(subscription.entry_id);
      // A squad the forwarder did not answer is read again next run; its record stays as it is.
      if (squad === undefined) return;
      const before = told.get(subscription.id) ?? new Map();
      // The record holds the squad's players only: one who left it is heard of afresh if he returns.
      const marks = new Map();
      const payloads = [];
      let changed = false;
      for (const element of squad) {
        const player = read.players.get(element);
        if (player === undefined) continue;
        const mark = newsMark(player, subscription.language);
        const previous = before.get(player.code);
        if (previous === mark) {
          marks.set(player.code, mark);
          continue;
        }
        if (!isNews(previous, mark)) {
          marks.set(player.code, mark);
          changed = true;
          continue;
        }
        // Room for this push, the names if not yet read, the record's write, the closing write
        // and a gone subscription's two deletes.
        const names = named === undefined ? 3 : 0;
        if (counts.sent + counts.failed + payloads.length >= NEWS_BATCH || left - payloads.length - names < 6) {
          marks.set(player.code, previous);
          counts.held += 1;
          continue;
        }
        const name = await nameOf(player);
        // A player with no name yet keeps his old mark, and is told once he has one.
        if (name === null) {
          marks.set(player.code, previous);
          continue;
        }
        marks.set(player.code, mark);
        changed = true;
        payloads.push(newsPayloadFor(subscription, player, name));
      }
      if (!changed && [...before.keys()].every((code) => marks.has(code))) return;
      await store.setTold(subscription.id, marks);
      left -= 1;
      for (const payload of payloads) {
        const answer = await push(subscription, payload, vapid, nowMs, NEWS_TTL_SECONDS);
        left -= 1;
        if (answer === "gone") {
          await store.removeById(subscription.id);
          left -= 2;
          counts.gone += 1;
          break;
        }
        if (answer === "failed") counts.failed += 1;
        else counts.sent += 1;
      }
    };
    // Room is kept for the closing write of where this run stopped. A member whose news had to
    // be held waits at the head of the next run, and so does everyone after.
    let last = null;
    let stopped = false;
    for (const subscription of subscribers) {
      if (stopped || left < 4) {
        stopped = true;
        counts.deferred += 1;
        continue;
      }
      const held = counts.held;
      await tellSquad(subscription);
      if (counts.held > held) stopped = true;
      else last = subscription;
    }
    if (last !== null) await store.setNewsCursor({ createdAt: last.created_at, id: last.id });
    return counts;
  }

  /**
   * One scheduled run: the reminders, then the squad news with what the reminders left of the
   * plan's subrequests and queries: the fixture list and the due rows, then a push and its mark
   * for each reminder sent, a push and two deletes for each gone, a push for each refused.
   */
  async function run(env) {
    const nowMs = now();
    const vapid = await vapidOf(env);
    const deadlines = await readDeadlines();
    const counts = await remindWith(env, vapid, deadlines, nowMs);
    log("reminded", counts);
    const budget = RUN_BUDGET - 2 - (2 * counts.sent + 3 * counts.gone + counts.failed);
    if (budget < 12) return;
    const news = await tellNews(env, vapid, deadlines, nowMs, budget);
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
