// The squad news alert's rules, as plain functions with no I/O: what a player's notification
// says, what of it marks a change, and how the forwarder's players and squads and the site's own
// names are read. worker.js applies them; the tests hold them.
//
// See docs/architecture/decisions/0013-deadline-reminders.md (amendment of 2026-12-23).

import { SITE_ORIGIN, targetPath } from "./rules.js";

/** The forwarder's players: status, FPL's chance and its news line, read through the binding. */
export const FORWARDER_PLAYERS_URL = `${SITE_ORIGIN}/api/v1/fpl/players`;

/** The site's league directory: it names the capture's player table, refreshed each day. */
export const DIRECTORY_URL = `${SITE_ORIGIN}/data/leagues.json`;

/** The site's player catalog, read for names only where the capture's table cannot be. */
export const CATALOG_URL = `${SITE_ORIGIN}/data/players.json`;

/** The forwarder answers up to this many entries' squads of one week in one read. */
export const MAX_SQUADS_PER_READ = 10;

/** One week's squads of `entries`, as the forwarder answers them. */
export function squadsUrl(gameweek, entries) {
  return `${SITE_ORIGIN}/api/v1/fpl/squads?gw=${gameweek}&entries=${entries.join(",")}`;
}

/** At most this many squad news notifications go out in one run; the next run sends the rest. */
export const NEWS_BATCH = 20;

/** At most this many subscribers' squads are read in one run. */
export const NEWS_SUBSCRIBERS = 30;

/** A news notification the push service may hold undelivered for this long. */
export const NEWS_TTL_SECONDS = 12 * 60 * 60;

/** The plan's subrequests and database queries a run may spend, kept below its limit of 50. */
export const RUN_BUDGET = 45;

/** A player's status in each language, as the notification names it. */
const STATUS_WORDS = {
  tr: { a: "oynayabilir", d: "şüpheli", i: "sakat", s: "cezalı", u: "kadro dışı", n: "oynayamaz" },
  en: {
    a: "available",
    d: "doubtful",
    i: "injured",
    s: "suspended",
    u: "unavailable",
    n: "not eligible",
  },
};

/** FPL's month abbreviations, with the Turkish month and the vowel of its dative ending. */
const MONTHS = {
  Jan: ["Ocak", "a"],
  Feb: ["Şubat", "a"],
  Mar: ["Mart", "a"],
  Apr: ["Nisan", "a"],
  May: ["Mayıs", "a"],
  Jun: ["Haziran", "a"],
  Jul: ["Temmuz", "a"],
  Aug: ["Ağustos", "a"],
  Sep: ["Eylül", "e"],
  Oct: ["Ekim", "e"],
  Nov: ["Kasım", "a"],
  Dec: ["Aralık", "a"],
};

const language = (subscriber) => (subscriber === "en" ? "en" : "tr");

/** FPL's way of giving a percentage in its news line. */
const CHANCE_IN_LINE = /(\d{1,3})% chance of playing/i;

/** FPL's chance for a player: its own field, or else the percentage its news line gives. */
function chanceOf(player) {
  const chance = player.chance_of_playing_next_round;
  if (Number.isSafeInteger(chance)) return chance;
  const inLine = CHANCE_IN_LINE.exec(player.news);
  return inLine === null ? null : Number(inLine[1]);
}

/** The Turkish detail of a news line: FPL's percentage, the expected return or the ban's end. */
function turkishDetail(player) {
  const chance = chanceOf(player);
  if (player.status === "d" && chance !== null) return `FPL oynama yüzdesi: %${chance}`;
  const back = /Expected back (\d{1,2}) ([A-Z][a-z]{2})/.exec(player.news);
  if (back !== null && Object.hasOwn(MONTHS, back[2])) {
    return `Dönüş: ${Number(back[1])} ${MONTHS[back[2]][0]}`;
  }
  const until = /Suspended until (\d{1,2}) ([A-Z][a-z]{2})/.exec(player.news);
  if (until !== null && Object.hasOwn(MONTHS, until[2])) {
    const [month, vowel] = MONTHS[until[2]];
    return `${Number(until[1])} ${month}'${vowel} kadar`;
  }
  if (/unknown return date/i.test(player.news)) return "Dönüş tarihi belli değil";
  return null;
}

/**
 * The English detail: FPL's percentage for a doubt, its own news line otherwise, a percentage in
 * the line under the one label the site gives it.
 */
function englishDetail(player) {
  const chance = chanceOf(player);
  if (player.status === "d" && chance !== null) return `FPL Playing Percentage: ${chance}%`;
  if (player.news === "") return null;
  return player.news.replace(new RegExp(CHANCE_IN_LINE.source, "gi"), "FPL Playing Percentage: $1%");
}

/** A player's status word and detail in `subscriber`'s language; no detail for a cleared one. */
function said(player, subscriber) {
  const words = STATUS_WORDS[language(subscriber)];
  const status = Object.hasOwn(words, player.status) ? words[player.status] : words.n;
  const detail =
    player.status === "a"
      ? null
      : language(subscriber) === "en"
        ? englishDetail(player)
        : turkishDetail(player);
  return { status, detail };
}

/**
 * What of a player's notification marks a change: the language, then its status and its detail
 * as they read in it. A rewritten line that reads the same is no news; a return date moved, a
 * chance changed, a ban, a doubt cleared are. Names and clubs are left out, so a change is found
 * without them.
 */
export function newsMark(player, subscriber) {
  const { status, detail } = said(player, subscriber);
  return `${language(subscriber)}|${status}|${detail ?? ""}`;
}

/**
 * Whether a player's mark `now` is news against what was last told of him (`told`). Nothing told
 * yet is the start of the record, not news: a member who switches the alert on, or a player
 * newly in the squad, is heard of from the next change on. A mark in the other language is the
 * member's change of language, not news of the player, so the record starts again silently.
 */
export function isNews(told, now) {
  if (told === undefined || told === now) return false;
  return told.slice(0, 3) === now.slice(0, 3);
}

/** What the notification says of a player: his name and status, then his club and the detail. */
export function newsMessage(player, named, subscriber) {
  const { status, detail } = said(player, subscriber);
  return {
    title: `${named.name} ${status}`,
    body: detail === null ? named.club : `${named.club} · ${detail}`,
  };
}

/** The notification's payload, as sw.js reads it: one per player, a later one replacing it. */
export function newsPayloadFor(subscription, player, named) {
  return {
    ...newsMessage(player, named, subscription.language),
    url: `${SITE_ORIGIN}${targetPath(subscription)}`,
    tag: `squad-news-${player.code}`,
  };
}

/**
 * The gameweek whose squads stand now: the last one whose deadline has passed. Before the
 * season's first deadline there is none, and no squad to read.
 */
export function standingGameweek(deadlines, nowMs) {
  let standing = null;
  for (const { gameweek, deadlineMs } of deadlines) {
    if (deadlineMs <= nowMs && (standing === null || gameweek > standing)) standing = gameweek;
  }
  return standing;
}

const isObject = (value) => value !== null && typeof value === "object" && !Array.isArray(value);

/**
 * The forwarder's players by element id, each with its code and the state the alert tells, and
 * the copy's source time; null for a document that is not `fpl_players_v1`.
 */
export function playersFrom(document) {
  if (!isObject(document) || document.contract_version !== "fpl_players_v1") return null;
  if (typeof document.source_time !== "string" || !Number.isFinite(Date.parse(document.source_time))) {
    return null;
  }
  if (!Array.isArray(document.players)) return null;
  const players = new Map();
  for (const row of document.players) {
    if (
      !isObject(row) ||
      !Number.isSafeInteger(row.id) ||
      !Number.isSafeInteger(row.code) ||
      typeof row.status !== "string" ||
      !(row.chance_of_playing_next_round === null || Number.isSafeInteger(row.chance_of_playing_next_round)) ||
      typeof row.news !== "string"
    ) {
      return null;
    }
    players.set(row.id, {
      id: row.id,
      code: row.code,
      status: row.status,
      chance_of_playing_next_round: row.chance_of_playing_next_round,
      news: row.news,
    });
  }
  return { sourceTime: document.source_time, players };
}

/** The capture's table the directory names, as its path under the site's `data/`. */
export function tablePathFrom(directory) {
  const leagues = isObject(directory) && isObject(directory.payload) ? directory.payload.leagues : null;
  for (const line of Array.isArray(leagues) ? leagues : []) {
    const path = isObject(line) ? line.device_plan : null;
    if (typeof path === "string" && /^device\/[A-Za-z0-9._-]+\/device-plan\.json$/.test(path)) {
      return path;
    }
  }
  return null;
}

/** A name a notification gives a player: the game's short name, or the full one. */
function named(row) {
  const name = typeof row.short_name === "string" && row.short_name !== "" ? row.short_name : row.name;
  return typeof name === "string" && typeof row.team === "string" ? { name, club: row.team } : null;
}

/** The names and clubs of the capture's table, by FPL code. */
export function namesFromTable(document) {
  const players = isObject(document) && isObject(document.payload) ? document.payload.players : null;
  if (!Array.isArray(players)) return null;
  const names = new Map();
  for (const row of players) {
    if (!isObject(row) || !Number.isSafeInteger(row.id)) continue;
    const name = named(row);
    if (name !== null) names.set(row.id, name);
  }
  return names;
}

/** The names and clubs of the site's player catalog (`player_catalog_v1`), by FPL code. */
export function namesFromCatalog(document) {
  if (!isObject(document) || document.contract_version !== "player_catalog_v1") return null;
  if (!Array.isArray(document.players)) return null;
  const names = new Map();
  for (const row of document.players) {
    if (!isObject(row) || !Number.isSafeInteger(row.id)) continue;
    const name = named(row);
    if (name !== null) names.set(row.id, name);
  }
  return names;
}

/** Each answered entry's fifteen element ids, from one squads read; a missing one has none. */
export function squadsFrom(document) {
  const squads = new Map();
  if (!isObject(document) || document.contract_version !== "fpl_week_squads_v1") return squads;
  for (const row of Array.isArray(document.squads) ? document.squads : []) {
    if (!isObject(row) || row.status !== "ok" || !Number.isSafeInteger(row.entry)) continue;
    const picks = isObject(row.picks) && Array.isArray(row.picks.picks) ? row.picks.picks : [];
    const elements = picks.map((pick) => pick?.element).filter(Number.isSafeInteger);
    if (elements.length > 0) squads.set(row.entry, elements);
  }
  return squads;
}
