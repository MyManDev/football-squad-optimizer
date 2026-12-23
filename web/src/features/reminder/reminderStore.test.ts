/**
 * The one state of the reminder that every switch reads: what the browser holds, a change
 * heard by every reader, and a read that began before a change not undoing it.
 */

import { describe, expect, it, vi } from "vitest";

import type { ReminderBrowser } from "./deadlineReminder";
import { fakeBrowser } from "./fakeBrowser";
import { reminderStore } from "./reminderStore";

const TARGET = { leagueId: 352490, entryId: 35249001, language: "tr" as const };
const settled = () => new Promise((resolve) => setTimeout(resolve, 0));

describe("what the browser holds", () => {
  it("is not known before the first read, then on where a subscription is held", async () => {
    const store = reminderStore(fakeBrowser({ held: true }));
    expect(store.held()).toBeNull();
    store.read();
    await settled();
    expect(store.held()).toBe("on");
  });

  it("is off where none is held, and off where the browser cannot be read", async () => {
    const none = reminderStore(fakeBrowser());
    none.read();
    await settled();
    expect(none.held()).toBe("off");

    const broken: ReminderBrowser = {
      ...fakeBrowser({ held: true }),
      serviceWorker: {
        register: async () => {
          throw new Error("no worker");
        },
        getRegistration: async () => {
          throw new Error("no worker");
        },
      } as unknown as ReminderBrowser["serviceWorker"],
    };
    const store = reminderStore(broken);
    store.read();
    await settled();
    expect(store.held()).toBe("off");
  });

  it("is one store for one browser", () => {
    const browser = fakeBrowser();
    expect(reminderStore(browser)).toBe(reminderStore(browser));
    expect(reminderStore(fakeBrowser())).not.toBe(reminderStore(browser));
  });
});

describe("a change", () => {
  it("is heard by every reader, on and off again", async () => {
    const browser = fakeBrowser();
    const store = reminderStore(browser);
    const first = vi.fn();
    const second = vi.fn();
    store.subscribe(first);
    const leave = store.subscribe(second);
    store.read();
    await settled();
    store.enable(TARGET);
    expect(store.held()).toBe("busy");
    await settled();
    expect(store.held()).toBe("on");
    // off, busy, on
    expect(first).toHaveBeenCalledTimes(3);
    expect(second).toHaveBeenCalledTimes(3);
    leave();
    store.disable();
    await settled();
    expect(store.held()).toBe("off");
    expect(first).toHaveBeenCalledTimes(5);
    expect(second).toHaveBeenCalledTimes(3);
    expect(browser.requests).toEqual([
      "GET /api/v1/push/key",
      "PUT /api/v1/push/subscriptions",
      "DELETE /api/v1/push/subscriptions",
    ]);
  });

  it("is not undone by a read that began before it", async () => {
    const browser = fakeBrowser();
    const live = browser.serviceWorker!.getRegistration.bind(browser.serviceWorker);
    let answerStale: (value: null) => void = () => undefined;
    const stale = {
      pushManager: { getSubscription: () => new Promise((resolve) => (answerStale = resolve)) },
    } as unknown as ServiceWorkerRegistration;
    const store = reminderStore(browser);
    store.read();
    await settled();
    expect(store.held()).toBe("off");

    // A second reader looks while the browser is slow, and the member turns the reminder on.
    browser.serviceWorker!.getRegistration = async () => stale;
    store.read();
    await settled();
    browser.serviceWorker!.getRegistration = live;
    store.enable(TARGET);
    await settled();
    expect(store.held()).toBe("on");
    answerStale(null);
    await settled();
    expect(store.held()).toBe("on");

    // The next read is the browser's own answer again.
    store.read();
    await settled();
    expect(store.held()).toBe("on");
  });

  it("asks nothing while the state is not off, or not on", async () => {
    const browser = fakeBrowser({ held: true });
    const store = reminderStore(browser);
    store.enable(TARGET);
    store.disable();
    expect(store.held()).toBeNull();
    store.read();
    await settled();
    store.enable(TARGET);
    expect(store.held()).toBe("on");
    expect(browser.requests).toEqual([]);
  });
});

describe("the chip of the week", () => {
  const chip = { gameweek: 17, name: "freehit" as const };
  const chips = (browser: ReturnType<typeof fakeBrowser>) =>
    browser.bodies.map((body) => (body as { chip?: unknown }).chip ?? null);

  it("is told once while the reminder is on, and again when it changes", async () => {
    const browser = fakeBrowser({ held: true });
    const store = reminderStore(browser);
    store.read();
    await settled();
    store.tell(TARGET, chip);
    store.tell(TARGET, { ...chip });
    await settled();
    expect(chips(browser)).toEqual([chip]);
    expect(browser.bodies[0]).toMatchObject({ league_id: 352490, entry_id: 35249001 });
    // The calendar plays nothing this week after all.
    store.tell(TARGET, null);
    await settled();
    expect(chips(browser)).toEqual([chip, null]);
  });

  it("stays on the page with the reminder off, and goes with it once it is on", async () => {
    const browser = fakeBrowser();
    const store = reminderStore(browser);
    store.read();
    await settled();
    store.tell(TARGET, chip);
    await settled();
    expect(browser.requests).toEqual([]);
    store.enable(TARGET);
    await settled();
    expect(chips(browser)).toEqual([null, chip]);
  });

  it("is told again after an answer that did not keep it", async () => {
    const browser = fakeBrowser({ held: true });
    const store = reminderStore(browser);
    store.read();
    await settled();
    vi.mocked(browser.fetch).mockResolvedValueOnce(new Response(null, { status: 503 }));
    store.tell(TARGET, chip);
    await settled();
    expect(browser.bodies).toEqual([]);
    store.tell(TARGET, chip);
    await settled();
    expect(chips(browser)).toEqual([chip]);
  });
});

describe("the squad news", () => {
  const chip = { gameweek: 17, name: "freehit" as const };
  const asked = (browser: ReturnType<typeof fakeBrowser>) =>
    browser.bodies.map((body) => (body as { squad_news?: unknown }).squad_news ?? false);

  it("is asked for while the reminder is on, with the chip told for the member, and kept", async () => {
    const browser = fakeBrowser({ held: true });
    const store = reminderStore(browser);
    store.read();
    await settled();
    store.tell(TARGET, chip);
    await settled();
    store.setNews(TARGET, true);
    expect(store.news()).toBe("busy");
    await settled();
    expect(store.news()).toBe("on");
    expect(browser.bodies.at(-1)).toMatchObject({ chip, squad_news: true, entry_id: 35249001 });
    expect(browser.kept.get("squadopt.squadNews")).toBe("1");
    // The same chip told again sends nothing more; a new one carries the news with it.
    store.tell(TARGET, chip);
    store.tell(TARGET, { ...chip, gameweek: 18 });
    await settled();
    expect(asked(browser)).toEqual([false, true, true]);
  });

  it("asks nothing while the reminder is off", async () => {
    const browser = fakeBrowser();
    const store = reminderStore(browser);
    store.read();
    await settled();
    store.setNews(TARGET, true);
    await settled();
    expect(browser.requests).toEqual([]);
    expect(store.news()).toBe("off");
  });

  it("stays off after an answer that did not keep it", async () => {
    const browser = fakeBrowser({ held: true });
    const store = reminderStore(browser);
    store.read();
    await settled();
    vi.mocked(browser.fetch).mockResolvedValueOnce(new Response(null, { status: 503 }));
    store.setNews(TARGET, true);
    await settled();
    expect(store.news()).toBe("off");
    expect(browser.kept.has("squadopt.squadNews")).toBe(false);
  });

  it("goes with the reminder when it is turned off", async () => {
    const browser = fakeBrowser({ held: true, news: true });
    const store = reminderStore(browser);
    store.read();
    await settled();
    expect(store.news()).toBe("on");
    store.disable();
    await settled();
    expect(store.news()).toBe("off");
    expect(browser.kept.has("squadopt.squadNews")).toBe(false);
  });

  it("rides on the next visit's chip, as this browser kept it", async () => {
    const browser = fakeBrowser({ held: true, news: true });
    const store = reminderStore(browser);
    store.read();
    await settled();
    store.tell(TARGET, chip);
    await settled();
    expect(browser.bodies).toEqual([expect.objectContaining({ chip, squad_news: true })]);
  });
});
