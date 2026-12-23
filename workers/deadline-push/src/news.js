// The squad news alert's rules, as plain functions with no I/O: what is told of a player, when a
// change of his is worth a notification, and what the notification says. worker.js applies them
// over the forwarder's players and squads and the site's own list of names; the tests hold them.
//
// See docs/architecture/decisions/0013-deadline-reminders.md (amendment of 2026-12-23).

import { SITE_ORIGIN, targetPath } from "./rules.js";

/** The site's list of the season's players: each one's name and club, by FPL's player code. */
export const PLAYERS_URL = `${SITE_ORIGIN}/data/players.json`;

/** The forwarder's players: status, FPL's chance and its news line, read through the binding. */
export const FORWARDER_PLAYERS_URL = `${SITE_ORIGIN}/api/v1/fpl/players`;

/** The forwarder answers up to this many entries' squads of one week in one read. */
export const MAX_SQUADS_PER_READ = 10;

/** One week's squads of `entries`, as the forwarder answers them. */
export function squadsUrl(gameweek, entries) {
  return `${SITE_ORIGIN}/api/v1/fpl/squads?gw=${gameweek}&entries=${entries.join(",")}`;
}

/** At most this many squad news notifications go out in one run; the next run sends the rest. */
export const NEWS_BATCH = 20;

/** At most this many subscribers' squads are read in one run. */
export const NEWS_SUBSCRIBERS = 50;

/** A news notification the push service may hold undelivered for this long. */
export const NEWS_TTL_SECONDS = 12 * 60 * 60;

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

/** What is told of a player: his status, FPL's chance and when FPL wrote its news line. */
export function newsKey(player) {
  return `${player.status}|${player.chance_of_playing_next_round ?? ""}|${player.news_added ?? ""}`;
}

/**
 * Whether a player's state `now` comes from an older copy of FPL's news than what was last told
 * of him: the forwarder keeps a copy per data centre, and a run in another may read an older
 * one. Such a state is neither news nor kept in place of what was told.
 */
export function isOlder(told, now) {
  if (told === undefined) return false;
  const toldAt = told.split("|")[2] ?? "";
  const nowAt = now.news_added ?? "";
  return toldAt !== "" && nowAt !== "" && Date.parse(nowAt) < Date.parse(toldAt);
}

/**
 * Whether a player's state `now` is news against what was last told of him (`told`, a
 * `newsKey`). Nothing told yet is the start of the record, not news: a member who switches the
 * alert on hears of changes from then on. A new status or chance is news; so is a rewritten news
 * line of a player still flagged, and a flagged player cleared to play.
 */
export function isNews(told, now) {
  if (told === undefined) return false;
  const [status, chance] = told.split("|");
  if (status !== now.status) return true;
  if (chance !== String(now.chance_of_playing_next_round ?? "")) return true;
  return now.status !== "a" && told !== newsKey(now);
}

/** The Turkish detail of a news line: FPL's percentage, the expected return or the ban's end. */
function turkishDetail(player) {
  const chance = player.chance_of_playing_next_round;
  if (player.status === "d" && Number.isSafeInteger(chance)) return `FPL oynama yüzdesi: %${chance}`;
  const news = typeof player.news === "string" ? player.news : "";
  const back = /Expected back (\d{1,2}) ([A-Z][a-z]{2})/.exec(news);
  if (back !== null && Object.hasOwn(MONTHS, back[2])) {
    return `Dönüş: ${Number(back[1])} ${MONTHS[back[2]][0]}`;
  }
  const until = /Suspended until (\d{1,2}) ([A-Z][a-z]{2})/.exec(news);
  if (until !== null && Object.hasOwn(MONTHS, until[2])) {
    const [month, vowel] = MONTHS[until[2]];
    return `${Number(until[1])} ${month}'${vowel} kadar`;
  }
  if (/unknown return date/i.test(news)) return "Dönüş tarihi belli değil";
  return null;
}

/** The English detail: FPL's percentage for a doubt, its own news line otherwise. */
function englishDetail(player) {
  const chance = player.chance_of_playing_next_round;
  if (player.status === "d" && Number.isSafeInteger(chance)) {
    return `FPL Playing Percentage: ${chance}%`;
  }
  return typeof player.news === "string" && player.news !== "" ? player.news : null;
}

/**
 * What the notification says of a player, in the subscriber's language: his name and status,
 * then his club and the news line's detail. A cleared player is told as one who can play.
 */
export function newsMessage(player, named, language) {
  const words = STATUS_WORDS[language] ?? STATUS_WORDS.tr;
  const status = Object.hasOwn(words, player.status) ? words[player.status] : words.n;
  const detail =
    player.status === "a" ? null : language === "en" ? englishDetail(player) : turkishDetail(player);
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

/** The forwarder's players by element id: each one's code and the state the alert tells. */
export function playersFrom(document) {
  if (!isObject(document) || document.contract_version !== "fpl_players_v1") return null;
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
      code: row.code,
      status: row.status,
      chance_of_playing_next_round: row.chance_of_playing_next_round,
      news: row.news,
      news_added: typeof row.news_added === "string" ? row.news_added : null,
    });
  }
  return players;
}

/** The site's names and clubs by FPL code, from its players.json. */
export function namesFrom(document) {
  const players = isObject(document) && isObject(document.payload) ? document.payload.players : null;
  if (!Array.isArray(players)) return null;
  const names = new Map();
  for (const row of players) {
    if (!isObject(row) || !Number.isSafeInteger(row.id)) continue;
    const name = typeof row.short_name === "string" && row.short_name !== "" ? row.short_name : row.name;
    if (typeof name !== "string" || typeof row.team !== "string") continue;
    names.set(row.id, { name, club: row.team });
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
