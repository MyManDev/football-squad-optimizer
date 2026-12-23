// Where the subscriptions live: a D1 database in production, a Map in the tests. Both keep
// the same four operations, so worker.js never speaks SQL and the tests never need D1.
//
// A row is one browser's push subscription: its endpoint and the two keys the Push API gives,
// the language and the page to open, the chip the member's calendar plays and its gameweek, the
// last gameweek it was reminded of, and whether it asked for squad news. For a subscription that
// did, what was last told of each player of the squad is kept beside it, by player. Nothing else
// about the visitor is kept (docs/architecture/decisions/0013-deadline-reminders.md).

/** The row's id: the endpoint's SHA-256 as hex, so one endpoint is one row however often it is sent. */
export async function subscriptionId(endpoint) {
  const digest = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(endpoint));
  return Array.from(new Uint8Array(digest), (byte) => byte.toString(16).padStart(2, "0")).join("");
}

/** The store over a D1 binding. */
export function d1Store(db) {
  return {
    async upsert(subscription, nowIso) {
      const id = await subscriptionId(subscription.endpoint);
      await db
        .prepare(
          `INSERT INTO subscriptions (id, endpoint, p256dh, auth, language, league_id, entry_id,
             chip_gameweek, chip_name, created_at, squad_news)
           VALUES (?1, ?2, ?3, ?4, ?5, ?6, ?7, ?8, ?9, ?10, ?11)
           ON CONFLICT(id) DO UPDATE SET
             p256dh = excluded.p256dh, auth = excluded.auth, language = excluded.language,
             league_id = excluded.league_id, entry_id = excluded.entry_id,
             chip_gameweek = excluded.chip_gameweek, chip_name = excluded.chip_name,
             squad_news = excluded.squad_news`,
        )
        .bind(
          id,
          subscription.endpoint,
          subscription.p256dh,
          subscription.auth,
          subscription.language,
          subscription.league_id,
          subscription.entry_id,
          subscription.chip_gameweek,
          subscription.chip_name,
          nowIso,
          subscription.squad_news ? 1 : 0,
        )
        .run();
      // A subscription that no longer asks for squad news keeps nothing told of its squad.
      if (!subscription.squad_news) {
        await db.prepare("DELETE FROM squad_news_told WHERE subscription_id = ?1").bind(id).run();
      }
    },
    async remove(endpoint) {
      const id = await subscriptionId(endpoint);
      await db.prepare("DELETE FROM squad_news_told WHERE subscription_id = ?1").bind(id).run();
      const result = await db.prepare("DELETE FROM subscriptions WHERE id = ?1").bind(id).run();
      return (result.meta?.changes ?? 0) > 0;
    },
    /** The rows not yet reminded of `gameweek`, oldest first, at most `limit`. */
    async due(gameweek, limit) {
      const { results } = await db
        .prepare(
          `SELECT id, endpoint, p256dh, auth, language, league_id, entry_id, chip_gameweek, chip_name
           FROM subscriptions
           WHERE last_sent_gameweek IS NULL OR last_sent_gameweek < ?1
           ORDER BY created_at
           LIMIT ?2`,
        )
        .bind(gameweek, limit)
        .all();
      return results ?? [];
    },
    async markSent(id, gameweek) {
      await db
        .prepare("UPDATE subscriptions SET last_sent_gameweek = ?2 WHERE id = ?1")
        .bind(id, gameweek)
        .run();
    },
    async removeById(id) {
      await db.prepare("DELETE FROM squad_news_told WHERE subscription_id = ?1").bind(id).run();
      await db.prepare("DELETE FROM subscriptions WHERE id = ?1").bind(id).run();
    },
    async count() {
      const row = await db.prepare("SELECT COUNT(*) AS n FROM subscriptions").first();
      return row?.n ?? 0;
    },
    /** The rows that asked for squad news, oldest first, at most `limit`. */
    async newsSubscribers(limit) {
      const { results } = await db
        .prepare(
          `SELECT id, endpoint, p256dh, auth, language, league_id, entry_id
           FROM subscriptions
           WHERE squad_news = 1
           ORDER BY created_at
           LIMIT ?1`,
        )
        .bind(limit)
        .all();
      return results ?? [];
    },
    /** What was last told of each player, by subscription id and then player code: one query. */
    async told(ids) {
      const told = new Map(ids.map((id) => [id, new Map()]));
      if (ids.length === 0) return told;
      const marks = ids.map((_, index) => `?${index + 1}`).join(", ");
      const { results } = await db
        .prepare(`SELECT subscription_id, told FROM squad_news_told WHERE subscription_id IN (${marks})`)
        .bind(...ids)
        .all();
      for (const row of results ?? []) {
        try {
          told.set(row.subscription_id, new Map(Object.entries(JSON.parse(row.told)).map(([code, mark]) => [Number(code), mark])));
        } catch {
          // An unreadable record starts again, silently, as a first look does.
        }
      }
      return told;
    },
    /** What is now told of a subscription's squad, written whole: one query. */
    async setTold(id, marks) {
      await db
        .prepare(
          `INSERT INTO squad_news_told (subscription_id, told) VALUES (?1, ?2)
           ON CONFLICT(subscription_id) DO UPDATE SET told = excluded.told`,
        )
        .bind(id, JSON.stringify(Object.fromEntries(marks)))
        .run();
    },
    /** The source time of the newest players copy a run has read, or null. */
    async newsSource() {
      const row = await db.prepare("SELECT source_time FROM squad_news_source WHERE id = 1").first();
      return row?.source_time ?? null;
    },
    async setNewsSource(sourceTime) {
      await db
        .prepare(
          `INSERT INTO squad_news_source (id, source_time) VALUES (1, ?1)
           ON CONFLICT(id) DO UPDATE SET source_time = excluded.source_time`,
        )
        .bind(sourceTime)
        .run();
    },
  };
}

/** The same store in memory, for the tests. */
export function memoryStore() {
  const rows = new Map();
  /** What was told, by subscription id, then player code. */
  const toldRows = new Map();
  const source = { time: null };
  return {
    rows,
    toldRows,
    source,
    async upsert(subscription, nowIso) {
      const id = await subscriptionId(subscription.endpoint);
      const before = rows.get(id);
      rows.set(id, {
        id,
        ...subscription,
        created_at: before?.created_at ?? nowIso,
        last_sent_gameweek: before?.last_sent_gameweek ?? null,
      });
      if (!subscription.squad_news) toldRows.delete(id);
    },
    async remove(endpoint) {
      const id = await subscriptionId(endpoint);
      toldRows.delete(id);
      return rows.delete(id);
    },
    async due(gameweek, limit) {
      return [...rows.values()]
        .filter((row) => row.last_sent_gameweek === null || row.last_sent_gameweek < gameweek)
        .sort((a, b) => a.created_at.localeCompare(b.created_at))
        .slice(0, limit)
        .map(({ created_at, last_sent_gameweek, ...row }) => row);
    },
    async markSent(id, gameweek) {
      const row = rows.get(id);
      if (row) row.last_sent_gameweek = gameweek;
    },
    async removeById(id) {
      toldRows.delete(id);
      rows.delete(id);
    },
    async count() {
      return rows.size;
    },
    async newsSubscribers(limit) {
      return [...rows.values()]
        .filter((row) => row.squad_news)
        .sort((a, b) => a.created_at.localeCompare(b.created_at))
        .slice(0, limit)
        .map(({ id, endpoint, p256dh, auth, language, league_id, entry_id }) => ({
          id,
          endpoint,
          p256dh,
          auth,
          language,
          league_id,
          entry_id,
        }));
    },
    async told(ids) {
      return new Map(ids.map((id) => [id, new Map(toldRows.get(id) ?? [])]));
    },
    async setTold(id, marks) {
      toldRows.set(id, new Map(marks));
    },
    async newsSource() {
      return source.time;
    },
    async setNewsSource(sourceTime) {
      source.time = sourceTime;
    },
  };
}
