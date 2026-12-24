/**
 * What this browser holds of the deadline reminder (ADR 0013), kept once for the whole page.
 * The sidebar's switch, the how-to page's switch and its status line all read this one store,
 * so a reminder turned on in one of them shows as on in the others. The browser's own
 * subscription is what counts: the store reads it, and turning the reminder on or off writes
 * the answer back. Nothing here is React; the hook in useDeadlineReminder.ts reads it.
 *
 * The squad news choice (ADR 0013, amendment of 2026-12-23) rides on the reminder: it can be
 * changed only while the reminder is on, every request to the Worker carries it, this browser
 * keeps it, and turning the reminder off turns it off. The kept choice is read afresh for every
 * request, so a tab opened before a change in another tab never sends the old one. The chip last
 * told is kept too, so a request from a tab that has told none still carries it.
 */

import {
  currentSubscription,
  disableReminder,
  enableReminder,
  nameChip,
  pageBrowser,
  type ReminderBrowser,
  type ReminderChip,
  type ReminderTarget,
} from "./deadlineReminder";

/** Off, on, or changing; null until the browser's subscription has been read. */
export type Held = "off" | "on" | "busy";

/** The squad news: off, on, or changing. */
export type News = "off" | "on" | "busy";

/** Where the browser keeps the member's squad news choice. */
export const NEWS_KEY = "squadopt.squadNews";

/** Where the browser keeps the chip last told, with the member it was told for. */
export const CHIP_KEY = "squadopt.reminderChip";

const CHIP_NAMES: readonly ReminderChip["name"][] = ["wildcard", "freehit", "bboost", "3xc"];

export interface ReminderStore {
  subscribe(listener: () => void): () => void;
  held(): Held | null;
  /** Reads the browser's subscription again; an answer older than a change is dropped. */
  read(): void;
  enable(target: ReminderTarget): void;
  disable(): void;
  /**
   * The chip the member's calendar plays this week, null for none. It is sent once, while the
   * reminder is on or as soon as it is; with the reminder off nothing leaves the page.
   */
  tell(target: ReminderTarget, chip: ReminderChip | null): void;
  /** Whether the member asked for squad news. */
  news(): News;
  /** Asks for squad news, or stops it; only while the reminder is on. */
  setNews(target: ReminderTarget, on: boolean): void;
}

/** The kept choice; null where the browser keeps nothing that can be read. */
function readNews(browser: ReminderBrowser): boolean | null {
  if (browser.storage === undefined) return null;
  try {
    return browser.storage.getItem(NEWS_KEY) === "1";
  } catch {
    return null;
  }
}

function writeNews(browser: ReminderBrowser, on: boolean): void {
  try {
    if (on) browser.storage?.setItem(NEWS_KEY, "1");
    else browser.storage?.removeItem(NEWS_KEY);
  } catch {
    // A browser that refuses storage asks again on its next visit.
  }
}

/** The chip last told for `target`: null for none, undefined where none is kept for it. */
function readChip(
  browser: ReminderBrowser,
  target: ReminderTarget,
): ReminderChip | null | undefined {
  try {
    const raw = browser.storage?.getItem(CHIP_KEY);
    if (raw === null || raw === undefined) return undefined;
    const kept: unknown = JSON.parse(raw);
    if (typeof kept !== "object" || kept === null) return undefined;
    const { leagueId, entryId, chip } = kept as Record<string, unknown>;
    if (leagueId !== target.leagueId || entryId !== target.entryId) return undefined;
    if (chip === null) return null;
    if (typeof chip !== "object" || chip === undefined) return undefined;
    const { gameweek, name } = chip as Record<string, unknown>;
    return Number.isSafeInteger(gameweek) && CHIP_NAMES.includes(name as ReminderChip["name"])
      ? { gameweek: gameweek as number, name: name as ReminderChip["name"] }
      : undefined;
  } catch {
    return undefined;
  }
}

function writeChip(
  browser: ReminderBrowser,
  target: ReminderTarget,
  chip: ReminderChip | null,
): void {
  try {
    browser.storage?.setItem(
      CHIP_KEY,
      JSON.stringify({ leagueId: target.leagueId, entryId: target.entryId, chip }),
    );
  } catch {
    // Without storage, a tab that has told no chip sends none.
  }
}

function createStore(browser: ReminderBrowser): ReminderStore {
  const listeners = new Set<() => void>();
  let held: Held | null = null;
  let reading = false;
  // Counts the changes made here, so a read that began before one cannot overwrite its result.
  let turn = 0;
  let told: { target: ReminderTarget; chip: ReminderChip | null } | null = null;
  // The member's squad news choice: as this browser keeps it, read afresh each time, or as this
  // page last knew it where nothing can be kept; and a change on its way.
  let known = readNews(browser) ?? false;
  const newsNow = () => {
    const kept = readNews(browser);
    if (kept !== null) known = kept;
    return known;
  };
  const keepNews = (on: boolean) => {
    known = on;
    writeNews(browser, on);
  };
  let newsBusy = false;
  // What the Worker was told last, so the same answer is not sent on every page.
  let sent = "";
  const notify = () => {
    for (const listener of listeners) listener();
  };
  const send = () => {
    if (held !== "on" || told === null) return;
    const news = newsNow();
    const words = JSON.stringify({ ...told, news });
    if (words === sent) return;
    const before = sent;
    sent = words;
    nameChip(browser, told.target, told.chip, news).then(
      (kept) => {
        if (!kept && sent === words) sent = before;
      },
      () => {
        if (sent === words) sent = before;
      },
    );
  };
  const set = (next: Held) => {
    if (next === held) return;
    held = next;
    notify();
    send();
  };
  return {
    subscribe(listener) {
      listeners.add(listener);
      return () => {
        listeners.delete(listener);
      };
    },
    held: () => held,
    read() {
      if (reading || held === "busy") return;
      reading = true;
      const began = turn;
      currentSubscription(browser)
        .then((subscription) => {
          if (began !== turn) return;
          // A subscription gone without this page turning it off, a permission reset say,
          // takes the squad news with it, as turning the reminder off does.
          if (subscription === null) keepNews(false);
          set(subscription === null ? "off" : "on");
        })
        .catch(() => {
          // A read that fails leaves what is known; a first read that fails shows off.
          if (began === turn && held === null) set("off");
        })
        .finally(() => {
          reading = false;
        });
    },
    enable(target) {
      if (held !== "off") return;
      turn += 1;
      set("busy");
      // A fresh row names no chip yet.
      sent = "";
      enableReminder(browser, target, newsNow()).then(
        (kept) => set(kept === null ? "off" : "on"),
        () => set("off"),
      );
    },
    disable() {
      if (held !== "on") return;
      turn += 1;
      set("busy");
      disableReminder(browser).then(
        () => {
          // The row is gone at the Worker, and the squad news with it.
          keepNews(false);
          set("off");
        },
        () => set("on"),
      );
    },
    tell(target, chip) {
      told = { target, chip };
      writeChip(browser, target, chip);
      send();
    },
    news: () => (newsBusy ? "busy" : newsNow() ? "on" : "off"),
    setNews(target, on) {
      if (held !== "on" || newsBusy || on === newsNow()) return;
      newsBusy = true;
      notify();
      // The row is sent whole: the chip last told for this member goes with the choice, as the
      // browser keeps it (any tab's latest), or else as this tab told it.
      const same =
        told !== null &&
        told.target.leagueId === target.leagueId &&
        told.target.entryId === target.entryId;
      const kept = readChip(browser, target);
      const chip = kept !== undefined ? kept : same ? told!.chip : null;
      nameChip(browser, target, chip, on).then(
        (kept) => {
          newsBusy = false;
          if (kept) {
            keepNews(on);
            told = { target, chip };
            sent = JSON.stringify({ ...told, news: on });
          }
          notify();
        },
        () => {
          newsBusy = false;
          notify();
        },
      );
    },
  };
}

const stores = new WeakMap<ReminderBrowser, ReminderStore>();

/** The one store of a browser; a test's own browser gets its own. */
export function reminderStore(browser: ReminderBrowser): ReminderStore {
  let store = stores.get(browser);
  if (store === undefined) {
    store = createStore(browser);
    stores.set(browser, store);
  }
  return store;
}

let page: ReminderBrowser | undefined;

/** The page's browser, the same object for every reader so that they share its store. */
export function sharedPageBrowser(): ReminderBrowser {
  page ??= pageBrowser();
  return page;
}
