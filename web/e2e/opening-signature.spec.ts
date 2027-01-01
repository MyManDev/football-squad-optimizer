import { expect, test, type Page } from "@playwright/test";

import { installLeagueMocks } from "./leagueMocks";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";

async function freezeOpeningClock(page: Page) {
  const time = new Date("2026-11-06T00:00:00Z");
  await page.clock.install({ time });
  await page.clock.pauseAt(new Date(time.getTime() + 1000));
}

for (const { width, touch } of [
  { width: 375, touch: true },
  { width: 1280, touch: false },
]) {
  test.describe(`first interaction at ${width}px`, () => {
    test.use({ viewport: { width, height: 844 }, hasTouch: touch, reducedMotion: "no-preference" });
    // A control the visitor can reach at this width: the sidebar's Fikstür beside the page,
    // the phone bar's menu on a phone (the bar has no Fikstür).
    const control = (page: Page) =>
      touch
        ? page.getByRole("button", { name: "Menüyü aç" })
        : page.getByRole("link", { name: "Fikstür", exact: true });
    const activated = async (page: Page) => {
      if (touch) await expect(page.getByRole("dialog", { name: "Menü" })).toBeVisible();
      else await expect(page).toHaveURL("/fixtures");
    };

    test("dismisses the opening without clicking the covered control", async ({ page }) => {
      await freezeOpeningClock(page);
      await installLeagueMocks(page, { opening: true });
      await page.goto("/");
      const opening = page.locator("[data-opening-mark]");
      await expect(opening).toBeAttached();
      await opening.evaluate((node) => {
        node.getAnimations({ subtree: true }).forEach((animation) => {
          animation.pause();
          animation.currentTime = 2000;
        });
      });
      const covered = control(page);
      const box = (await covered.boundingBox())!;
      const x = box.x + box.width / 2;
      const y = box.y + box.height / 2;
      if (touch) await page.touchscreen.tap(x, y);
      else await page.mouse.click(x, y);
      await expect(opening).toHaveCount(0);
      await expect(page).toHaveURL("/");
      await expect(page.getByRole("dialog")).toHaveCount(0);
      await expect(covered).not.toBeFocused();
      await covered.click();
      await activated(page);
      await expectNoSidewaysOverflow(page);
    });

    test("Tab reveals the page and keeps normal keyboard navigation", async ({ page }) => {
      await freezeOpeningClock(page);
      await installLeagueMocks(page, { opening: true });
      await page.goto("/");
      await expect(page.locator("[data-opening-mark]")).toBeAttached();
      await page.keyboard.press("Tab");
      await expect(page.locator("[data-opening-mark]")).toHaveCount(0);
      await expect(page.locator(":focus")).toBeVisible();
      expect(await page.locator(":focus").evaluate((node) => node.tagName)).not.toBe("BODY");
    });

    test("Enter activates an already focused control while dismissing the opening", async ({
      page,
    }) => {
      await freezeOpeningClock(page);
      await installLeagueMocks(page, { opening: true });
      await page.goto("/");
      const opening = page.locator("[data-opening-mark]");
      await expect(opening).toBeAttached();
      await control(page).focus();
      await page.keyboard.press("Enter");
      await expect(opening).toHaveCount(0);
      await activated(page);
    });

    test("filling a field reveals it and Enter submits the value", async ({ page }) => {
      await freezeOpeningClock(page);
      await installLeagueMocks(page, { opening: true });
      await page.goto("/optimizer");
      await page.clock.runFor(500);
      const field = page.getByLabel("Lig numarası", { exact: true });
      await expect(field).toBeVisible();
      await expect(page.locator("[data-opening-mark]")).toBeAttached();
      await field.fill("123");
      await expect(page.locator("[data-opening-mark]")).toHaveCount(0);
      await field.press("Enter");
      // Any league number opens its members list, where the member step stands.
      await expect(page).toHaveURL("/league/123/members");
    });
  });
}

for (const width of [320, 1280]) {
  test(`the opening signature fits at ${width}px and leaves the page usable`, async ({
    page,
  }, testInfo) => {
    await page.setViewportSize({ width, height: 844 });
    await freezeOpeningClock(page);
    await installLeagueMocks(page, { opening: true });
    await page.goto("/");
    const opening = page.locator("[data-opening-mark]");
    await expect(opening).toBeAttached();
    const duration = await opening.evaluate((node) => {
      const duration = Number(node.getAnimations()[0]?.effect?.getTiming().duration);
      node.getAnimations({ subtree: true }).forEach((animation) => {
        animation.pause();
        animation.currentTime = duration * 0.75;
      });
      return duration;
    });
    await page.evaluate(() => document.fonts.ready);
    const signature = opening.getByText("MyManDev", { exact: true });
    const box = await signature.boundingBox();
    expect(box!.x).toBeGreaterThanOrEqual(0);
    expect(box!.x + box!.width).toBeLessThanOrEqual(width);
    expect(box!.x + box!.width).toBeGreaterThan(width - 50);
    expect(box!.y).toBeGreaterThan(720);
    const brand = await opening.getByText("SquadOpt", { exact: true }).locator("..").boundingBox();
    expect(Math.abs(brand!.x + brand!.width / 2 - width / 2)).toBeLessThan(2);
    expect(Math.abs(brand!.y + brand!.height / 2 - 422)).toBeLessThan(2);
    await expect(opening.getByText("Still Building", { exact: true })).toBeVisible();
    await expect(opening).toHaveCSS("pointer-events", "auto");
    await page.screenshot({ path: testInfo.outputPath(`signature-${width}.png`) });
    await page.clock.runFor(duration + 300);
    await expect(opening).toHaveCount(0);
    // The first page's two doors are there to take, the optimizer's first.
    await expect(page.locator("main a[data-door]")).toHaveCount(2);
    await expect(page.locator("main a[data-door='optimizer']")).toBeVisible();
  });
}
