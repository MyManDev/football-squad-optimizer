/**
 * How notifications are received: the page with the switch, its status word and the three
 * steps with their pictures, in both languages and in each state of the browser.
 */

import { cleanup, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router";
import { afterEach, describe, expect, it } from "vitest";

import { LanguageProvider } from "../../i18n/LanguageProvider";
import { MESSAGES } from "../../i18n/messages";
import { AS_A_CHANCE } from "../../testSupport/honesty";
import type { ReminderBrowser } from "./deadlineReminder";
import { ReminderPage } from "./ReminderPage";
import { ReminderSwitch } from "./ReminderSwitch";
import { fakeBrowser } from "./fakeBrowser";

afterEach(cleanup);

const open = (
  browser: ReminderBrowser,
  language: "tr" | "en" = "tr",
  address = "/league/352490/members/35249001/reminder",
  claimed: number | null = 35249001,
) =>
  render(
    <LanguageProvider initialLanguage={language}>
      <MemoryRouter initialEntries={[address]}>
        <Routes>
          <Route
            path="/league/:leagueId/members/:entryId/reminder"
            element={<ReminderPage browser={browser} claimed={claimed} />}
          />
        </Routes>
      </MemoryRouter>
    </LanguageProvider>,
  );

describe.each(["tr", "en"] as const)("the how-to page in %s", (language) => {
  const copy = MESSAGES[language].reminder;

  it("shows the switch off with its status, and the three steps with a picture each", async () => {
    const { container } = open(fakeBrowser(), language);
    expect(screen.getByRole("heading", { level: 1, name: copy.title })).toBeInTheDocument();
    expect(await screen.findByRole("switch", { name: copy.label })).toHaveAttribute(
      "aria-checked",
      "false",
    );
    expect(screen.getByRole("status")).toHaveTextContent(copy.statusOff);
    const steps = screen.getAllByRole("listitem");
    expect(steps).toHaveLength(3);
    expect(steps.map((step) => step.querySelector("h2")?.textContent)).toEqual([
      copy.step1Title,
      copy.step2Title,
      copy.step3Title,
    ]);
    expect(container.querySelectorAll("svg")).toHaveLength(3);
    expect(container.textContent).toContain(copy.allowWord);
    expect(container.textContent).toContain(copy.sampleTitle);
    expect(screen.getByRole("link", { name: copy.back })).toHaveAttribute(
      "href",
      "/league/352490/members/35249001",
    );
    expect(container.textContent).not.toMatch(AS_A_CHANCE);
  });

  it("says the reminder is on where the browser holds one", async () => {
    open(fakeBrowser({ held: true }), language);
    expect(await screen.findByRole("switch", { name: copy.on })).toHaveAttribute(
      "aria-checked",
      "true",
    );
    expect(screen.getByRole("status")).toHaveTextContent(copy.statusOn);
  });

  it("says what to do where the browser cannot show notifications, or has refused", async () => {
    open(fakeBrowser({ pushManager: false }), language);
    expect(await screen.findByRole("status")).toHaveTextContent(copy.statusUnsupported);
    cleanup();
    open(fakeBrowser({ permission: "denied" }), language);
    expect(await screen.findByRole("status")).toHaveTextContent(copy.statusDenied);
  });
});

/** The shell's switch beside the page, as a member sees them: one browser, two switches. */
const openWithSidebar = (
  browser: ReminderBrowser,
  language: "tr" | "en",
  address = "/league/352490/members/35249001",
) =>
  render(
    <LanguageProvider initialLanguage={language}>
      <MemoryRouter initialEntries={[address]}>
        <aside>
          <ReminderSwitch
            target={{ leagueId: 352490, entryId: 35249001, language }}
            browser={browser}
          />
        </aside>
        <Routes>
          <Route
            path="/league/:leagueId/members/:entryId/reminder"
            element={<ReminderPage browser={browser} />}
          />
          <Route path="*" element={null} />
        </Routes>
      </MemoryRouter>
    </LanguageProvider>,
  );

describe.each(["tr", "en"] as const)("the page beside the sidebar's switch in %s", (language) => {
  const copy = MESSAGES[language].reminder;

  it("opens showing on, switch and status, once the sidebar's switch has turned it on", async () => {
    const browser = fakeBrowser();
    openWithSidebar(browser, language);
    await userEvent.click(await screen.findByRole("switch", { name: copy.label }));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(copy.statusOn));
    const switches = screen.getAllByRole("switch", { name: copy.on });
    expect(switches).toHaveLength(2);
    for (const control of switches) expect(control).toHaveAttribute("aria-checked", "true");
    expect(browser.requests).toEqual(["GET /api/v1/push/key", "PUT /api/v1/push/subscriptions"]);
  });

  it("turns both switches off from the page's own", async () => {
    const browser = fakeBrowser({ held: true });
    // The sidebar's switch is on from an earlier visit; a flip there would turn it off, so
    // the page is opened by its address.
    openWithSidebar(browser, language, "/league/352490/members/35249001/reminder");
    const on = await screen.findAllByRole("switch", { name: copy.on });
    expect(on).toHaveLength(2);
    await userEvent.click(on[1]!);
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(copy.statusOff));
    const off = screen.getAllByRole("switch", { name: copy.label });
    expect(off).toHaveLength(2);
    for (const control of off) expect(control).toHaveAttribute("aria-checked", "false");
    expect(browser.requests).toEqual(["DELETE /api/v1/push/subscriptions"]);
  });

  it("shows on when the page comes back into view with a subscription made meanwhile", async () => {
    const browser = fakeBrowser();
    open(browser, language);
    expect(await screen.findByRole("switch", { name: copy.label })).toHaveAttribute(
      "aria-checked",
      "false",
    );
    const registration = await browser.serviceWorker!.register("/sw.js");
    await registration.pushManager.subscribe();
    document.dispatchEvent(new Event("visibilitychange"));
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(copy.statusOn));
    expect(screen.getByRole("switch", { name: copy.on })).toHaveAttribute("aria-checked", "true");
  });
});

describe("the address", () => {
  it("refuses a team number that is not one", () => {
    open(fakeBrowser(), "tr", "/league/352490/members/abc/reminder");
    expect(screen.getByText(MESSAGES.tr.leagueMembers.invalidEntry)).toBeInTheDocument();
  });
});

describe.each(["tr", "en"] as const)("the squad news on the page in %s", (language) => {
  const copy = MESSAGES[language].reminder;

  it("is offered only once the reminder is on", async () => {
    open(fakeBrowser(), language);
    await screen.findByRole("switch", { name: copy.label });
    expect(screen.queryByRole("switch", { name: copy.newsLabel })).toBeNull();
    expect(screen.getAllByRole("listitem")).toHaveLength(3);
  });

  it("is not offered on another member's page, a shared link say, nor before a team is claimed", async () => {
    for (const claimed of [35249002, null]) {
      open(fakeBrowser({ held: true }), language, undefined, claimed);
      await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(copy.statusOn));
      expect(screen.queryByRole("switch", { name: copy.newsLabel })).toBeNull();
      expect(screen.getAllByRole("listitem")).toHaveLength(3);
      cleanup();
    }
  });

  it("is asked for from its own switch, says so, and shows what a news notification looks like", async () => {
    const browser = fakeBrowser({ held: true });
    const { container } = open(browser, language);
    const news = await screen.findByRole("switch", { name: copy.newsLabel });
    expect(news).toHaveAttribute("aria-checked", "false");
    expect(news).toHaveAccessibleDescription(copy.newsOff);
    await userEvent.click(news);
    await waitFor(() => expect(news).toHaveAttribute("aria-checked", "true"));
    expect(news).toHaveAccessibleDescription(copy.newsOn);
    expect(browser.bodies.at(-1)).toMatchObject({ squad_news: true, entry_id: 35249001 });
    // The reminder's own status stays the page's one status line.
    expect(screen.getByRole("status")).toHaveTextContent(copy.statusOn);
    const steps = screen.getAllByRole("listitem");
    expect(steps.map((step) => step.querySelector("h2")?.textContent)).toEqual([
      copy.step1Title,
      copy.step2Title,
      copy.step3Title,
      copy.newsExampleTitle,
    ]);
    expect(steps[2]).toHaveTextContent(copy.step3WithNews);
    expect(container.textContent).toContain(copy.newsSampleTitle);
    expect(container.textContent).not.toMatch(AS_A_CHANCE);
    // Off again: the next request asks for none.
    await userEvent.click(news);
    await waitFor(() => expect(news).toHaveAttribute("aria-checked", "false"));
    expect(browser.bodies.at(-1)).toMatchObject({ squad_news: false });
  });
});
