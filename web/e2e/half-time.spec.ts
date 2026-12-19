import { readFile } from "node:fs/promises";

import AxeBuilder from "@axe-core/playwright";
import { expect, test, type Page } from "@playwright/test";

import example from "../src/fixtures/half-time.json" with { type: "json" };
import { HALF_TIME_COPY } from "../src/features/league/halfTime/copy";
import { atRest } from "./atRest";
import { dismissOpening } from "./dismissOpening";
import { expectNoSidewaysOverflow } from "./sidewaysOverflow";

const COPY = HALF_TIME_COPY.tr;
const ADDRESS = "/devre-arasi";
const LEAGUE = example.payload.league_id;

/** The report is written once a season, so the page is walked on the builder's example. */
async function withReport(page: Page) {
  await page.route(`**/data/leagues/${LEAGUE}/half-time.json*`, (route) =>
    route.fulfill({ json: example }),
  );
}

for (const width of [390, 1280]) {
  test(`anybody opens anybody's half and steps through it at ${width}px`, async ({ page }) => {
    await page.setViewportSize({ width, height: 844 });
    await withReport(page);
    await page.goto(ADDRESS);
    await dismissOpening(page);
    await expect(page.getByRole("heading", { level: 1, name: COPY.whose })).toBeVisible();
    await atRest(page);
    await expectNoSidewaysOverflow(page);
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);

    await page.getByRole("link", { name: /Team 2/ }).click();
    await expect(page).toHaveURL(`${ADDRESS}/2`);
    const strip = page.getByRole("list", { name: COPY.posters("Team 2") });
    const posters = strip.locator(":scope > li");
    await expect(posters).toHaveCount(8);
    await atRest(page);
    await expectNoSidewaysOverflow(page);
    expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
    // A poster is a sheet of one shape, and nothing on it runs out of it.
    for (const poster of await posters.all()) {
      const { wide, high, spills } = await poster.evaluate((sheet) => {
        const box = sheet.getBoundingClientRect();
        const texts = [...sheet.querySelectorAll("h1,h2,p,b,strong,dt,dd,button")];
        return {
          wide: box.width,
          high: box.height,
          spills: texts
            .filter((text) => {
              const own = text.getBoundingClientRect();
              return own.right > box.right + 1 || own.bottom > box.bottom + 1;
            })
            .map((text) => text.textContent),
        };
      });
      expect(high / wide).toBeCloseTo(16 / 9, 1);
      expect(spills).toEqual([]);
    }

    const first = posters.first();
    const left = async () => (await first.boundingBox())!.x;
    const start = await left();
    await page.getByRole("button", { name: COPY.next }).click();
    await expect.poll(left).toBeLessThan(start - 200);
    await page.getByRole("button", { name: COPY.previous }).click();
    await expect.poll(async () => Math.round(await left())).toBe(Math.round(start));
  });
}

test("the summary is saved as a picture of a phone's screen", async ({ page }) => {
  await page.setViewportSize({ width: 1280, height: 900 });
  await withReport(page);
  await page.goto(`${ADDRESS}/1`);
  await dismissOpening(page);
  const saved = page.waitForEvent("download");
  await page.getByRole("button", { name: COPY.save }).click();
  const image = await readFile((await (await saved).path())!);
  // A PNG states its size in its first chunk.
  expect(image.subarray(1, 4).toString()).toBe("PNG");
  expect([image.readUInt32BE(16), image.readUInt32BE(20)]).toEqual([1080, 1920]);
});

test("before there is a report its address says so", async ({ page }) => {
  await page.route(`**/data/leagues/${LEAGUE}/half-time.json*`, (route) =>
    route.fulfill({ status: 404 }),
  );
  await page.goto(ADDRESS);
  await dismissOpening(page);
  await expect(page.getByText(COPY.none)).toBeVisible();
});
