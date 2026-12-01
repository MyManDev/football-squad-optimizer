import { expect, test } from "@playwright/test";

import { installLeagueMocks } from "./leagueMocks";
import { sidewaysOverflow } from "./sidewaysOverflow";

/** Each line the reader gives, as the tag it names and its words. */
const named = (lines: string[]) =>
  lines.map((line) => `${line.split(" class=")[0]}: ${/ text="([^"]*)"/.exec(line)?.[1] ?? ""}`);

const LONG_LINE = "A line of words kept in one row, long enough to run past the edge of a phone";

test("a box and a line the shell cuts off are found where the page's scroll width shows nothing", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await installLeagueMocks(page);
  await page.goto("/privacy");
  await expect(page.getByRole("heading", { level: 1 })).toBeVisible();
  expect(await sidewaysOverflow(page)).toEqual([]);
  await page.locator("main").evaluate((main, line) => {
    const wide = document.createElement("div");
    wide.style.width = "600px";
    wide.textContent = "Wider than the screen";
    const left = document.createElement("p");
    left.style.margin = "0 0 0 -40px";
    left.style.paddingLeft = "40px";
    left.textContent = "Past the left edge";
    const row = document.createElement("p");
    row.style.whiteSpace = "nowrap";
    row.textContent = line;
    main.append(wide, left, row);
  }, LONG_LINE);
  // The document's own width cannot show any of it: the shell clips what runs past.
  expect(
    await page.evaluate(
      () => document.documentElement.scrollWidth <= document.documentElement.clientWidth,
    ),
  ).toBe(true);
  const found = await sidewaysOverflow(page);
  expect(named(found).sort()).toEqual(
    [
      "div: Wider than the screen",
      "p: Past the left edge",
      `text in p: ${LONG_LINE.slice(0, 39)}…`,
    ].sort(),
  );
  // Each line names the width it was read against, less any scrollbar an engine draws.
  const width = await page.evaluate(() => document.documentElement.clientWidth);
  expect(found.every((line) => line.endsWith(` viewport=${width}`))).toBe(true);
});

test("what can be scrolled to or is not drawn is passed over, and what leaves its scroller is read", async ({
  page,
}) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.setContent(`
    <body style="margin: 0">
      <div style="overflow-x: clip">
        <p>On the screen</p>
        <div style="overflow-x: auto"><p style="width: 900px">Scrolled to</p></div>
        <div style="overflow-x: auto; width: 500px"><p style="width: 900px">Too wide</p></div>
        <div style="overflow-x: auto">
          <p style="position: fixed; top: 0; left: 250px; width: 200px">Fixed</p>
        </div>
        <div style="position: relative">
          <div style="overflow-x: auto">
            <p style="position: absolute; left: 250px; width: 200px">Outside</p>
          </div>
        </div>
        <div style="position: relative; overflow-x: auto; height: 40px">
          <p style="position: absolute; left: 250px; width: 200px">Inside</p>
        </div>
        <p style="display: none; width: 900px">Not displayed</p>
        <p style="visibility: hidden; width: 900px">Hidden</p>
        <div style="width: 900px; height: 0"></div>
        <span style="position: absolute; left: 380px; width: 1px; height: 1px; overflow: hidden; clip: rect(0 0 0 0); white-space: nowrap">${LONG_LINE}</span>
        <details><summary>Closed</summary><p style="width: 900px">Folded away</p></details>
        <svg width="100" height="40" viewBox="0 0 100 40"><rect width="900" height="10" /></svg>
        <svg width="20" height="20" style="display: block; margin-left: 360px; overflow: visible">
          <circle cx="40" cy="10" r="10" />
        </svg>
        <p style="width: 200px; margin-left: 180px; overflow: hidden; text-overflow: ellipsis; white-space: nowrap">${LONG_LINE}</p>
        <div style="position: relative; height: 28px; overflow: hidden">
          <span data-live-lane style="position: absolute; inset: 0; transform: translateX(40%)">
            <span style="position: absolute; left: 50%; width: 24px; height: 24px">Ball</span>
          </span>
        </div>
      </div>
    </body>
  `);
  expect(named(await sidewaysOverflow(page)).sort()).toEqual(
    ["circle: ", "div: Too wide", "p: Too wide", "p: Fixed", "p: Outside"].sort(),
  );
});
