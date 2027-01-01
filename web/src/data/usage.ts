/**
 * One step of a visit, told to the usage record (ADR 0014). The event names the kind of page
 * and the tool, never the address; the language; a class of device; and a random token that
 * joins one tab's steps and goes when the tab closes. No league or entry number, no name, no
 * cookie and no measurement of the device leave the browser.
 *
 * Nothing here can reach a page: every failure is swallowed, the beacon is queued by the
 * browser. A page sends only when `VITE_USAGE_ORIGIN` names its own origin: an empty value
 * (the default) sends nothing, and neither does a build with the variable set served from
 * anywhere else, such as a preview address or the end-to-end suite's local server.
 */
import { LANGUAGE_STORAGE_KEY } from "../i18n/languageStorage";
import { CHIP_FINDER_ADDRESS, isMemberTool, OPTIMIZER_ADDRESS } from "../lib/leagueAddresses";
import { isUsageAdmin } from "./usageAdminFlag";

export type UsageStep = "open" | "tool" | "picker_shown" | "picker_claimed" | "device_solve";

/** The event's kind of page and tool, as `workers/usage/src/rules.js` lists them. */
export interface UsagePlace {
  page: string;
  tool: string;
}

/**
 * Page words no address has any more, kept in the Worker's list so an older tab's events are
 * still taken and the record's rows still read. On 2027-01-01 `contribute` went with the
 * contribute page.
 */
export const RETIRED_USAGE_PAGES: readonly string[] = ["contribute"];

const SESSION_KEY = "squadopt.usage.session";
const SESSION_SHAPE = /^[0-9a-f]{16}$/;

/** A touch screen whose short side is below this is a phone, in CSS pixels. */
const PHONE_SHORT_SIDE = 600;

const LEAGUE_ADDRESS = /^\/league(?:\/\d+)?(\/members(?:\/([^/]+)(?:\/([^/]+))?)?)?$/;

/** The kind of page and tool an address is, with the numbers in it left behind. */
export function usagePlace(pathname: string): UsagePlace {
  const path = pathname.replace(/\/+$/, "") || "/";
  // The league number form keeps the word its counts began under at its new address; the
  // front door, which asks for nothing, is one of the other pages.
  if (path === OPTIMIZER_ADDRESS) return { page: "entry", tool: "" };
  if (path === CHIP_FINDER_ADDRESS) return { page: "entry", tool: "chips" };
  if (path === "/fixtures") return { page: "fixtures", tool: "fixtures" };
  if (/^\/entry\/[^/]+$/.test(path)) return { page: "team", tool: "week" };
  if (/^\/entry\/[^/]+\/live$/.test(path)) return { page: "team", tool: "live" };
  if (/^\/entry\/[^/]+\/chips$/.test(path)) return { page: "team", tool: "chips" };
  if (/^\/entry\/[^/]+\/(?:decisionopt|llmopt)$/.test(path)) {
    return { page: "llmopt", tool: "llmopt" };
  }
  if (/^\/league\/\d+\/xray$/.test(path)) return { page: "xray", tool: "" };
  if (/^\/league\/\d+\/players$/.test(path)) return { page: "players", tool: "" };
  const league = LEAGUE_ADDRESS.exec(path);
  if (league === null) return { page: "other", tool: "" };
  const [, members, entry, last] = league;
  if (members === undefined) return { page: "league", tool: "" };
  if (entry === undefined) return { page: "members", tool: "" };
  if (last === undefined) return { page: "member", tool: "week" };
  // The rules page keeps the word its counts began under, whichever address opened it.
  if (last === "decisionopt" || last === "llmopt") return { page: "llmopt", tool: "llmopt" };
  if (last === "history" || last === "vs" || last === "live") {
    return { page: last, tool: last };
  }
  if (last === "reminder") return { page: "reminder", tool: "" };
  return isMemberTool(last) ? { page: "member", tool: last } : { page: "other", tool: "" };
}

/** The address under the site's base path. */
function currentAddress(): string {
  const base = import.meta.env.BASE_URL.replace(/\/+$/, "");
  const { pathname } = window.location;
  return base !== "" && pathname.startsWith(base) ? pathname.slice(base.length) : pathname;
}

/** The kind of page and tool the current address is. */
export function currentUsagePlace(): UsagePlace {
  return usagePlace(currentAddress());
}

/**
 * The language the provider starts from. Read from storage rather than the document, whose
 * `lang` the provider sets in an effect that runs after this first page's own.
 */
export function usageLanguage(): "tr" | "en" {
  try {
    return window.localStorage.getItem(LANGUAGE_STORAGE_KEY) === "en" ? "en" : "tr";
  } catch {
    return "tr";
  }
}

/** A phone or a tablet has a coarse main pointer; the screen's short side tells them apart. */
export function deviceClass(): "phone" | "tablet" | "desktop" | "unknown" {
  if (typeof window.matchMedia !== "function") return "unknown";
  if (!window.matchMedia("(pointer: coarse)").matches) return "desktop";
  return Math.min(window.screen.width, window.screen.height) < PHONE_SHORT_SIDE
    ? "phone"
    : "tablet";
}

function randomToken(): string {
  const bytes = crypto.getRandomValues(new Uint8Array(8));
  return Array.from(bytes, (byte) => byte.toString(16).padStart(2, "0")).join("");
}

// For a tab whose storage refuses: the token then lasts as long as the page does.
let unstoredToken: string | null = null;

/** This tab's token, made on its first step. */
export function sessionToken(): string {
  try {
    const kept = window.sessionStorage.getItem(SESSION_KEY);
    if (kept !== null && SESSION_SHAPE.test(kept)) return kept;
    const made = randomToken();
    window.sessionStorage.setItem(SESSION_KEY, made);
    return made;
  } catch {
    unstoredToken ??= randomToken();
    return unstoredToken;
  }
}

/** A request body larger than this is refused by the Worker before it is parsed. */
const MAX_EVENT_BYTES = 512;

/**
 * The origin the build names, when it is this page's own; null otherwise. The Worker refuses
 * every other origin, so a beacon from one could only log a failure.
 */
export function usageOrigin(): string | null {
  try {
    const origin = ((import.meta.env.VITE_USAGE_ORIGIN as string | undefined) ?? "").replace(
      /\/+$/,
      "",
    );
    return origin !== "" && origin === window.location.origin ? origin : null;
  } catch {
    return null;
  }
}

/**
 * Sends one event of either version. The event is built only once the origin has passed, so
 * a page that may not send makes no session token either. A browser that reads the record
 * (ADR 0016) sends nothing. Never throws.
 */
export function sendUsage(event: () => Record<string, unknown>): void {
  try {
    if (isUsageAdmin()) return;
    const origin = usageOrigin();
    if (origin === null) return;
    const body = JSON.stringify(event());
    // Every word and number is ASCII, so the string's length is its size in bytes.
    if (body.length > MAX_EVENT_BYTES) return;
    // A string goes as text/plain, which a browser sends without asking a preflight first.
    navigator.sendBeacon(`${origin}/api/v1/usage/events`, body);
  } catch {
    // An event that cannot be told is an event not counted.
  }
}

/** Tells the record a step was taken at the current address. Never throws. */
export function recordUsage({ step }: { step: UsageStep }): void {
  sendUsage(() => ({
    ...currentUsagePlace(),
    step,
    lang: usageLanguage(),
    device: deviceClass(),
    session: sessionToken(),
    v: 1,
  }));
}
