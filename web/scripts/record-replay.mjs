// Records a replay set for the end-to-end tests: every document the site asks for while a
// visitor walks every page of each named league, read from the live site through the built
// site served from disk, so the set holds exactly what the pages read. Before anything is
// written, every manager's and team's name and every league's and team's number is rewritten
// to a made-up one, and the set is refused if any original name or number is left in it.
//
//   node scripts/record-replay.mjs <out dir> <scenarios.json> [site origin]
//
// scenarios.json: [{ "name": "head-to-head", "league": <the league's number>, "pick": 0 }, ...]
// `pick` is the index, in the picker's order, of the member the walk says it is. The file names
// real leagues, so it stays outside the repository, as the set's own record of the walk does
// (RAW, below); only the made-up set, `<out dir>/replay.json`, is copied to `e2e/replay/`.
// Build the site first with the production origins (VITE_ADVICE_API_ORIGIN, VITE_USAGE_ORIGIN).
//
// Reads go to /data/ and GET /api/v1/fpl/ only, under the project's own client name and at
// most 30 in any 10 s; everything else the page asks for is refused, so no usage record is
// written and the advice service is never asked anything.
import { createRequire } from "node:module";
import { createServer } from "node:http";
import { existsSync, mkdirSync, readFileSync, statSync, writeFileSync } from "node:fs";
import { extname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const require = createRequire(import.meta.url);
const { chromium } = require("@playwright/test");
const WEB = resolve(fileURLToPath(new URL("..", import.meta.url)));
const [OUT, SCENARIOS, SITE = "https://squadopt.mymandev.com"] = process.argv.slice(2);
if (!OUT || !SCENARIOS)
  throw new Error("usage: record-replay.mjs <out dir> <scenarios.json> [site]");
const DIST = join(WEB, "dist");
const UA = { "User-Agent": "squadopt-verify/1.0" };
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));

const stamps = [];
async function slot() {
  for (;;) {
    const now = Date.now();
    while (stamps.length && now - stamps[0] > 10_000) stamps.shift();
    if (stamps.length < 30) return void stamps.push(now);
    await sleep(10_050 - (now - stamps[0]));
  }
}

const TYPES = {
  ".html": "text/html",
  ".js": "text/javascript",
  ".css": "text/css",
  ".svg": "image/svg+xml",
  ".json": "application/json",
  ".woff2": "font/woff2",
  ".webp": "image/webp",
  ".png": "image/png",
  ".wasm": "application/wasm",
  ".webmanifest": "application/manifest+json",
};
function serve() {
  return new Promise((ready) => {
    const server = createServer((request, response) => {
      const { pathname } = new URL(request.url, "http://x");
      let file = join(DIST, pathname);
      if (!existsSync(file) || statSync(file).isDirectory()) file = join(DIST, "index.html");
      response.writeHead(200, {
        "content-type": TYPES[extname(file)] ?? "application/octet-stream",
      });
      response.end(readFileSync(file));
    });
    server.listen(0, "127.0.0.1", () =>
      ready({ server, origin: `http://127.0.0.1:${server.address().port}` }),
    );
  });
}

/** Every document read, by its path and query on the site: status, kind and body. */
const recorded = new Map();
/** Who each walk said it was: the member's number and the names its button showed. */
const picks = new Map();
async function read(key) {
  if (!recorded.has(key)) {
    await slot();
    const response = await fetch(`${SITE}${key}`, {
      headers: { ...UA, accept: "application/json" },
    });
    recorded.set(key, {
      status: response.status,
      contentType: response.headers.get("content-type") ?? "application/json",
      marked: response.headers.get("x-squadopt-fpl") === "1",
      body: await response.text(),
    });
  }
  return recorded.get(key);
}

async function walk(browser, origin, scenario) {
  const context = await browser.newContext({ viewport: { width: 1280, height: 900 } });
  await context.addInitScript(() => {
    sessionStorage.setItem("squadopt.openingShown", "1");
    localStorage.setItem("squadopt.language", "tr");
  });
  const page = await context.newPage();
  let inflight = 0;
  let quiet = Date.now();
  page.on("request", () => (inflight += 1));
  const done = () => ((inflight = Math.max(0, inflight - 1)), (quiet = Date.now()));
  page.on("requestfinished", done);
  page.on("requestfailed", done);
  await page.route(
    (url) => url.origin !== origin,
    (route) => route.abort(),
  );
  await page.route(
    (url) =>
      url.origin === origin &&
      (url.pathname.startsWith("/data/") || url.pathname.startsWith("/api/")),
    async (route) => {
      const url = new URL(route.request().url());
      const fpl = url.pathname.startsWith("/api/v1/fpl/");
      if ((!fpl && !url.pathname.startsWith("/data/")) || route.request().method() !== "GET")
        return route.abort();
      const document = await read(`${url.pathname}${url.search}`);
      const headers = {
        "content-type": document.contentType,
        ...(document.marked ? { "x-squadopt-fpl": "1" } : {}),
      };
      await route
        .fulfill({ status: document.status, headers, body: document.body })
        .catch(() => {});
    },
  );
  const settle = async () => {
    const start = Date.now();
    await sleep(400);
    while (Date.now() - start < 60_000 && (inflight > 0 || Date.now() - quiet < 2_000))
      await sleep(200);
  };
  await page.goto(`${origin}/`, { waitUntil: "domcontentloaded" });
  await page.getByLabel("Lig numarası", { exact: true }).fill(String(scenario.league));
  await page.getByRole("button", { name: "Ligi bul", exact: true }).click();
  const names = page.locator("[data-member-picker] ul li button");
  await settle();
  if ((await names.count()) === 0) {
    console.log(`${scenario.name}: no names to pick; the step alone is recorded`);
    return context.close();
  }
  // Who the walk says it is, as the picker shows it: the names are sorted, and once they are made
  // up the order changes, so the replay finds the member by its made-up names, not its place.
  const chosen = names.nth(scenario.pick ?? 0);
  const [manager, , team] = await chosen.evaluate((button) =>
    [...button.querySelectorAll(":scope > span > span")].map((span) => span.textContent),
  );
  await chosen.click();
  await page.waitForURL(/\/members\/\d+$/, { timeout: 30_000 });
  picks.set(scenario.name, { member: Number(page.url().split("/").pop()), manager, team });
  await settle();
  const links = await page.locator("#sidebar nav a").allInnerTexts();
  for (const name of links) {
    await page.locator("#sidebar nav").getByRole("link", { name, exact: true }).click();
    await settle();
  }
  console.log(`${scenario.name}: walked ${links.length} pages, ${recorded.size} documents so far`);
  await context.close();
}

// --- the made-up names and numbers ---------------------------------------------------------

const leagues = new Map(); // real league id -> made-up
const entries = new Map(); // real entry id -> made-up
const names = new Map(); // real name -> made-up
const ENTRY_KEYS = new Set([
  "entry",
  "entry_id",
  "entryId",
  "rival_entry_id",
  "rival",
  "highest_scoring_entry",
]);
/** A key that names one team's number by its ending: `default_rival_entry_id`, `rivalEntryId`. */
const isEntryKey = (key) => ENTRY_KEYS.has(key) || /(_entry_id|EntryId)$/.test(key);
const LEAGUE_KEYS = new Set(["league_id", "leagueId"]);
/** Keys whose value is a list of team numbers. */
const ENTRY_LIST_KEYS = new Set(["rival_entry_ids", "entry_ids", "entryIds"]);
const PERSON_KEYS = new Set(["player_name", "manager_name", "managerName"]);
const TEAM_KEYS = new Set(["entry_name", "team_name", "teamName"]);
const LEAGUE_NAME_KEYS = new Set(["league_name", "leagueName"]);

/** FPL's own numbers for a head-to-head match or a table's row: unique, so made up as well. */
const rows = new Map();
const madeUpRow = (real) => {
  if (!rows.has(real)) rows.set(real, 8_100_000 + rows.size + 1);
  return rows.get(real);
};
// A rank over the whole game (overall, or in one week) finds the manager in FPL's own tables, so
// every one is scaled by a factor drawn here and kept nowhere; the order of the ranks holds.
const RANK_SCALE = 0.6 + Math.random() * 0.8;
const isGameRank = (key, parent) =>
  key === "overall_rank" ||
  key === "summary_overall_rank" ||
  key === "summary_event_rank" ||
  (key === "rank" && (parent === "weeks" || parent === "current"));

const madeUpName = (real, label) => {
  if (typeof real !== "string" || real.length === 0) return real;
  if (!names.has(real)) names.set(real, `${label} ${names.size + 1}`);
  return names.get(real);
};

/** First pass: who is in the set. Every number under an entry key, every league id. */
function collect(value, parent = "") {
  if (Array.isArray(value)) return value.forEach((item) => collect(item, parent));
  if (value === null || typeof value !== "object") return;
  for (const [key, inner] of Object.entries(value)) {
    if (isEntryKey(key) && Number.isSafeInteger(inner) && inner > 0 && !entries.has(inner)) {
      entries.set(inner, 9_100_000 + entries.size + 1);
    }
    if (
      key === "id" &&
      (parent === "entry" || parent === "entry_1" || parent === "entry_2") &&
      Number.isSafeInteger(inner)
    ) {
      if (!entries.has(inner)) entries.set(inner, 9_100_000 + entries.size + 1);
    }
    if (
      (LEAGUE_KEYS.has(key) || key === "league" || (key === "id" && parent === "league")) &&
      Number.isSafeInteger(inner) &&
      inner > 0
    ) {
      if (!leagues.has(inner)) leagues.set(inner, 7_100_000 + leagues.size + 1);
    }
    if (ENTRY_LIST_KEYS.has(key) && Array.isArray(inner)) {
      for (const item of inner) {
        if (Number.isSafeInteger(item) && item > 0 && !entries.has(item))
          entries.set(item, 9_100_000 + entries.size + 1);
      }
    }
    collect(inner, key);
  }
}

const mapNumbersIn = (text) =>
  text.replace(/\b\d{3,10}\b/g, (match) => {
    const n = Number(match);
    return String(entries.get(n) ?? leagues.get(n) ?? match);
  });

/** Second pass: every number and name rewritten. */
function rewrite(value, parent = "") {
  if (Array.isArray(value)) return value.map((item) => rewrite(item, parent));
  if (value === null || typeof value !== "object") return value;
  const out = {};
  for (const [key, inner] of Object.entries(value)) {
    if (isEntryKey(key) && entries.has(inner)) out[key] = entries.get(inner);
    else if (key === "id" && ["entry", "entry_1", "entry_2"].includes(parent) && entries.has(inner))
      out[key] = entries.get(inner);
    else if (
      (LEAGUE_KEYS.has(key) || key === "league" || (key === "id" && parent === "league")) &&
      leagues.has(inner)
    )
      out[key] = leagues.get(inner);
    else if (ENTRY_LIST_KEYS.has(key) && Array.isArray(inner))
      out[key] = inner.map((item) => entries.get(item) ?? item);
    else if (key === "id" && parent === "results" && Number.isSafeInteger(inner))
      out[key] = madeUpRow(inner);
    else if (isGameRank(key, parent) && Number.isSafeInteger(inner) && inner > 0)
      out[key] = Math.max(1, Math.round(inner * RANK_SCALE));
    else if (PERSON_KEYS.has(key)) out[key] = madeUpName(inner, "Menajer");
    else if (
      TEAM_KEYS.has(key) ||
      (key === "name" && ["entry", "entry_1", "entry_2"].includes(parent))
    )
      out[key] = madeUpName(inner, "Takım");
    else if (LEAGUE_NAME_KEYS.has(key) || (key === "name" && parent === "league"))
      out[key] = madeUpName(inner, "Lig");
    else if (typeof inner === "string" && /\d{3,10}/.test(inner)) out[key] = mapNumbersIn(inner);
    else out[key] = rewrite(inner, key);
  }
  return out;
}

// --- the walk -------------------------------------------------------------------------------

const scenarios = JSON.parse(readFileSync(SCENARIOS, "utf8"));
// RAW names a file outside the repository to keep the walk's documents in, unrenamed: once it
// exists the walk is not taken again, so the renaming can be worked on without reading the
// live site each time. It holds real names: it never goes in the repository.
const RAW = process.env.RAW;
let startedAt;
if (RAW && existsSync(RAW)) {
  const raw = JSON.parse(readFileSync(RAW, "utf8"));
  startedAt = raw.recorded_at;
  for (const [key, document] of Object.entries(raw.documents)) recorded.set(key, document);
  for (const [name, pick] of Object.entries(raw.picks ?? {})) picks.set(name, pick);
} else {
  const browser = await chromium.launch();
  const site = await serve();
  startedAt = new Date().toISOString();
  for (const scenario of scenarios) {
    await walk(browser, site.origin, scenario);
    await sleep(3_000);
  }
  await browser.close();
  site.server.close();
  if (RAW)
    writeFileSync(
      RAW,
      JSON.stringify({
        recorded_at: startedAt,
        picks: Object.fromEntries(picks),
        documents: Object.fromEntries(recorded),
      }),
    );
}

for (const scenario of scenarios) {
  if (!leagues.has(scenario.league)) leagues.set(scenario.league, 7_100_000 + leagues.size + 1);
}
const parsed = new Map();
for (const [key, document] of recorded) {
  try {
    parsed.set(key, JSON.parse(document.body));
  } catch {
    parsed.set(key, undefined);
  }
}
for (const value of parsed.values()) collect(value);
// Numbers in the addresses themselves: /entry/<id>/..., ?entries=<ids>, /leagues/<id>/...
for (const key of recorded.keys()) {
  for (const match of key.matchAll(/\/entry\/(\d+)\//g)) {
    const id = Number(match[1]);
    if (!entries.has(id)) entries.set(id, 9_100_000 + entries.size + 1);
  }
}

const documents = {};
for (const [key, document] of recorded) {
  const value = parsed.get(key);
  // A document with nothing to rename keeps its bytes: the capture's table is held to the digest
  // the directory states, and a document written again would no longer match it.
  const renamed = value === undefined ? undefined : JSON.stringify(rewrite(value));
  const body = renamed === undefined || renamed === JSON.stringify(value) ? document.body : renamed;
  documents[mapNumbersIn(key)] = { ...document, body };
}

// The refusal: nothing of a real person may be left.
const leftover = [];
const everything = JSON.stringify(documents);
for (const real of names.keys()) {
  if (real.length >= 3 && everything.includes(JSON.stringify(real).slice(1, -1)))
    leftover.push(`name #${names.get(real)}`);
}
// A short number is any player's id or points as well, so only numbers of five digits and more
// are held to it; a league or team with a shorter one is not recorded.
for (const real of rows.keys()) {
  if (real >= 10_000 && new RegExp(`(?<![\\d])${real}(?![\\d])`).test(everything))
    leftover.push(`row number for ${rows.get(real)}`);
}
for (const real of [...entries.keys(), ...leagues.keys()]) {
  if (real < 10_000)
    throw new Error(`refused: number ${real} is too short to tell from other figures`);
  if (new RegExp(`(?<![\\d])${real}(?![\\d])`).test(everything))
    leftover.push(`number for ${entries.get(real) ?? leagues.get(real)}`);
}
if (leftover.length > 0) {
  // Where each one is left, with every digit masked, so the rule that missed it can be named.
  for (const real of [...entries.keys(), ...leagues.keys()]) {
    for (const [key, document] of Object.entries(documents)) {
      const at = document.body.search(new RegExp(`(?<![\\d])${real}(?![\\d])`));
      if (at >= 0) {
        const around = document.body.slice(Math.max(0, at - 70), at).replace(/\d/g, "#");
        console.error(`left in ${key.replace(/\d/g, "#")}: ...${around}<here>`);
        break;
      }
    }
  }
  throw new Error(
    `refused: ${leftover.length} originals left, e.g. ${leftover.slice(0, 5).join(", ")}`,
  );
}

mkdirSync(OUT, { recursive: true });
writeFileSync(
  join(OUT, "replay.json"),
  `${JSON.stringify(
    {
      recorded_at: startedAt,
      scenarios: scenarios.map((scenario) => {
        const pick = picks.get(scenario.name);
        return {
          name: scenario.name,
          league: leagues.get(scenario.league),
          ...(pick === undefined
            ? {}
            : {
                member: entries.get(pick.member),
                manager: names.get(pick.manager) ?? null,
                team: names.get(pick.team) ?? null,
              }),
        };
      }),
      documents,
    },
    null,
    0,
  )}\n`,
);
console.log(
  `wrote ${Object.keys(documents).length} documents, ${entries.size} teams and ${leagues.size} leagues renamed`,
);
