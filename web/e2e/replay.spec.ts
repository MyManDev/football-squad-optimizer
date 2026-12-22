import { expect, test } from "@playwright/test";

import { installReplay, readReplay } from "./replay";

const SET = readReplay("2026-12-21");

test("the replay answers a week's live document from that week's activity view", async ({
  page,
}) => {
  const { missed } = await installReplay(page, SET);
  // A file of the site's own: the page stands on the site's address without running the app.
  await page.goto("/favicon.svg");
  const { plain, view } = await page.evaluate(async () => {
    const read = async (path: string) => {
      const response = await fetch(path);
      return { status: response.status, body: await response.json() };
    };
    return {
      plain: await read("/api/v1/fpl/live/16"),
      view: await read("/api/v1/fpl/live/16?view=activity"),
    };
  });
  expect(view.status).toBe(200);
  expect(plain.status).toBe(200);
  expect(plain.body.gameweek).toBe(16);
  expect(plain.body).toEqual(view.body.week);
  expect(missed).toEqual([]);
});
