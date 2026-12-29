import { expect, test } from "@playwright/test";

import { REPORT_COPY } from "../src/features/report/reportCopy";
import { REPORT_ISSUE_ADDRESS, REPORT_MAIL } from "../src/features/report/reportLinks";
import { MESSAGES } from "../src/i18n/messages";
import { axeViolations } from "./axeViolations";
import { NO_LEAGUE } from "./leagueState";

/**
 * The bug report page as a first visitor meets it: from the link at the sidebar's foot to the
 * page, whose two links lead to the repository's bug form and to an email to the team.
 */
test.use({ storageState: NO_LEAGUE });

const copy = REPORT_COPY.tr;

test.beforeEach(async ({ page }) => {
  await page.addInitScript(() => {
    sessionStorage.setItem("squadopt.openingShown", "1");
    localStorage.setItem("squadopt.language", "tr");
  });
});

test("the sidebar's foot leads to the bug report page and its two ways", async ({ page }) => {
  await page.goto("/");
  await page.locator("#sidebar").getByRole("link", { name: MESSAGES.tr.shell.reportBug }).click();
  await expect(page).toHaveURL(/\/report$/);
  await expect(page.getByRole("heading", { level: 1, name: copy.title })).toBeVisible();
  const issue = page.getByRole("link", { name: copy.issueAction });
  await expect(issue).toHaveAttribute("href", REPORT_ISSUE_ADDRESS);
  await expect(issue).toHaveAttribute("target", "_blank");
  const mail = page.getByRole("link", { name: copy.mailAction });
  expect(await mail.getAttribute("href")).toMatch(new RegExp(`^mailto:${REPORT_MAIL}\\?subject=`));
  await expect(page.getByText(REPORT_MAIL)).toBeVisible();
  expect(await axeViolations(page)).toEqual([]);
});

test("the bug report page fits a 320 px phone, and its link stands in the drawer", async ({
  page,
}) => {
  await page.setViewportSize({ width: 320, height: 640 });
  await page.goto("/report");
  await expect(page.getByRole("heading", { level: 1, name: copy.title })).toBeVisible();
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth - window.innerWidth),
  ).toBeLessThanOrEqual(0);
  await page.getByRole("button", { name: MESSAGES.tr.shell.openMenu }).click();
  await expect(
    page.locator("#sidebar").getByRole("link", { name: MESSAGES.tr.shell.reportBug }),
  ).toBeVisible();
});
