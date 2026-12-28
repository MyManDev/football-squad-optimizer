import { createServer } from "node:http";

import { expect, test as base } from "@playwright/test";

import { type Language } from "../src/i18n/messages";
import {
  assertVisitHealthy,
  fenceWrites,
  type Issue,
  PAGES,
  type Publication,
  READ_METHODS,
  visit,
  watchServiceTransport,
} from "./liveVisit";

// This check reads the current publication only, never a historical season store.
const LIVE_SEASON = "2026-27";
const baseURL = process.env.LIVE_BASE_URL;

const test = base.extend<object, { publication: Publication }>({
  publication: [
    async ({ playwright }, provide) => {
      const request = await playwright.request.newContext({ baseURL });
      try {
        const directory = await request.get("/data/leagues.json");
        expect(directory.status(), "published league directory").toBe(200);
        const tree = (await directory.json()).payload.leagues[0]?.path as string | undefined;
        expect(tree, "a published league is required").toMatch(/^leagues\/\d+$/);
        const membersResponse = await request.get(`/data/${tree}/members.json`);
        expect(membersResponse.status(), "published member list").toBe(200);
        const members = (await membersResponse.json()).payload;
        expect(members.season, "only the named live season is read").toBe(LIVE_SEASON);
        const member = members.members.find(
          (row: { member_kind: string }) => row.member_kind === "human",
        );
        expect(Boolean(member), "a published human member is required").toBe(true);
        const squadResponse = await request.get(`/data/${tree}/entries/${member.entry_id}.json`);
        expect(squadResponse.status(), "published human squad").toBe(200);
        const squad = (await squadResponse.json()).payload;
        expect(squad.season, "only the named live season is read").toBe(LIVE_SEASON);
        const calendarResponse = await request.get("/data/fixtures.json");
        expect(calendarResponse.status(), "live calendar").toBe(200);
        const calendar = (await calendarResponse.json()).payload;
        expect(calendar.season, "calendar belongs to the named live season").toBe(LIVE_SEASON);
        const deadline = calendar.gameweeks.find(
          (week: { gameweek: number }) => week.gameweek === squad.gameweek,
        )?.deadline_utc;
        expect(Number.isFinite(Date.parse(deadline)), "published week has a deadline").toBe(true);
        await provide({
          leagueId: members.league_id,
          entryId: member.entry_id,
          leagueName: members.league_name,
          managerName: member.manager_name,
          teamName: member.team_name,
          weekOpen: Date.now() < Date.parse(deadline),
        });
      } finally {
        await request.dispose();
      }
    },
    { scope: "worker" },
  ],
});

test.skip(!baseURL || Boolean(process.env.CI), "Manual live release check only.");
test.describe.configure({ retries: 1 });

test("site assets, runtime failures and forbidden writes stay gated while backend errors do not", async ({
  page,
}) => {
  let receivedWrites = 0;
  const server = createServer((request, response) => {
    if (!READ_METHODS.has(request.method ?? "")) receivedWrites += 1;
    if (request.url === "/assets/broken.js") {
      response.writeHead(503, { "Content-Type": "text/javascript" });
      response.end("");
    } else if (request.url?.startsWith("/api/v1/")) {
      response.writeHead(request.url.endsWith("new-route") ? 404 : 503, {
        "Content-Type": "application/json",
      });
      response.end("{}");
    } else {
      response.writeHead(200, { "Content-Type": "text/html" });
      response.end(`<!doctype html><main>Local static content</main>
        <script src="/assets/broken.js"></script><script>
        fetch('/api/v1/new-route'); fetch('/api/v1/unavailable');
        fetch('/outside-api', {method:'POST'}).catch(() => {});
        setTimeout(() => { throw new Error('synthetic runtime failure'); }, 0);
        </script>`);
    }
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    const address = server.address();
    if (!address || typeof address === "string")
      throw new Error("No local negative-check listener");
    const result = await visit(
      page,
      {
        leagueId: 1,
        entryId: 2,
        leagueName: "Local",
        managerName: "Local",
        teamName: "Local",
        weekOpen: false,
      },
      "en",
      "local-negative",
      `http://127.0.0.1:${address.port}`,
    );
    await page.close();
    expect(result.diagnostics).toHaveLength(2);
    expect(result.issues.some((issue) => issue.reason.includes("/api/v1/"))).toBe(false);
    expect(
      result.issues.some(
        (issue) =>
          issue.check === "request" &&
          issue.reason.includes("HTTP 503") &&
          issue.reason.includes("/assets/broken.js"),
      ),
    ).toBe(true);
    expect(
      result.issues.some(
        (issue) => issue.check === "browser" && issue.reason === "page error: Error",
      ),
    ).toBe(true);
    expect(result.writes).toHaveLength(1);
    expect(() =>
      assertVisitHealthy({ writes: result.writes, issues: [] }, "local write gate"),
    ).toThrow();
    for (const reason of ["HTTP 503", "page error: Error"]) {
      const issues = result.issues.filter((issue) => issue.reason.includes(reason));
      expect(issues.length).toBeGreaterThan(0);
      expect(() => assertVisitHealthy({ writes: [], issues }, "local site-health gate")).toThrow();
    }
    expect(receivedWrites).toBe(0);
  } finally {
    if (!page.isClosed()) await page.close();
    await new Promise<void>((resolve, reject) =>
      server.close((error) => (error ? reject(error) : resolve())),
    );
  }
});

test("read-only fence answers beacons and blocks every other write", async ({ page }) => {
  const received: string[] = [];
  const server = createServer((request, response) => {
    received.push(`${request.method} ${request.url}`);
    response.setHeader("Content-Type", "text/html");
    response.end("<!doctype html><title>Read-only fence</title>");
  });
  await new Promise<void>((resolve) => server.listen(0, "127.0.0.1", resolve));
  try {
    const address = server.address();
    if (!address || typeof address === "string") throw new Error("No local fence listener");
    const origin = `http://127.0.0.1:${address.port}`;
    const writes: string[] = [];
    const beacons: string[] = [];
    await fenceWrites(page, origin, writes, beacons);
    await page.goto(origin);
    const status = await page.evaluate(async () => {
      const read = await fetch("/read");
      const beacon = await fetch("/api/v1/usage/events", { method: "POST", body: "{}" });
      navigator.sendBeacon("/api/v1/usage/events", "{}");
      const solve = await fetch("/api/v1/solve", { method: "POST" }).catch(() => null);
      const other = await fetch("/outside-api", { method: "PUT" }).catch(() => null);
      return { read: read.status, beacon: beacon.status, solve, other };
    });
    await expect.poll(() => beacons.length).toBe(2);
    expect(status).toEqual({ read: 200, beacon: 204, solve: null, other: null });
    expect(writes).toHaveLength(2);
    expect(received).toEqual(["GET /", "GET /read"]);
  } finally {
    await new Promise<void>((resolve, reject) =>
      server.close((error) => (error ? reject(error) : resolve())),
    );
  }
});

for (const name of ["decision", "entry"] as const) {
  test(`${name}: backend transport and old routes are diagnostic while site failures stay gated`, async ({
    page,
  }) => {
    let siteWrites = 0;
    const apiReads: string[] = [];
    const site = createServer((request, response) => {
      if (!READ_METHODS.has(request.method ?? "")) siteWrites += 1;
      response.setHeader("Content-Type", "text/html");
      response.end("<!doctype html><title>Transport check</title><main>Local page</main>");
    });
    const api = createServer((request, response) => {
      apiReads.push(request.method ?? "unknown");
      response.setHeader("Access-Control-Allow-Origin", "*");
      response.statusCode = request.url === "/api/v1/new-route" ? 404 : 503;
      response.end("{}");
    });
    await Promise.all([
      new Promise<void>((resolve) => site.listen(0, "127.0.0.1", resolve)),
      new Promise<void>((resolve) => api.listen(0, "127.0.0.1", resolve)),
    ]);
    try {
      const siteAddress = site.address();
      const apiAddress = api.address();
      if (
        !siteAddress ||
        typeof siteAddress === "string" ||
        !apiAddress ||
        typeof apiAddress === "string"
      )
        throw new Error("No local transport listeners");
      const origin = `http://127.0.0.1:${siteAddress.port}`;
      const apiOrigin = `http://127.0.0.1:${apiAddress.port}`;
      const issues: Issue[] = [];
      const writes: string[] = [];
      const beacons: string[] = [];
      const telemetry: string[] = [];
      const allowedAbsence = new Set<string>();
      const diagnostics: string[] = [];
      const { serviceOrigins } = watchServiceTransport(
        page,
        origin,
        { leagueId: 1, entryId: 2 },
        name,
        issues,
        allowedAbsence,
        diagnostics,
      );
      await fenceWrites(page, origin, writes, beacons, telemetry);
      await page.route(`${apiOrigin}/**`, (route) =>
        ["/api/v1/new-route", "/api/v1/unavailable"].includes(
          new URL(route.request().url()).pathname,
        )
          ? route.continue()
          : route.abort("connectionfailed"),
      );
      await page.route(`${origin}/cdn-cgi/rum`, (route) =>
        route.request().method() === "GET" ? route.abort("connectionfailed") : route.fallback(),
      );
      await page.goto(origin);
      const prefix = name === "entry" ? "/api/v1/public/leagues/0/entries/2" : "/api/v1/leagues/1";
      await page.evaluate(
        async ({ apiOrigin, prefix, name }) => {
          await fetch(`${apiOrigin}${prefix}/capabilities`).catch(() => null);
          const advice = name === "entry" ? `${prefix}/advice` : `${prefix}/entries/2/advice`;
          await fetch(`${apiOrigin}${advice}`).catch(() => null);
          await fetch(`${apiOrigin}/api/v1/new-route`);
          await fetch(`${apiOrigin}/api/v1/unavailable`);
          await fetch("/cdn-cgi/rum", { method: "POST", body: "{}" }).catch(() => null);
          await fetch("/cdn-cgi/rum").catch(() => null);
        },
        { apiOrigin, prefix, name },
      );
      await expect.poll(() => diagnostics.length).toBe(4);
      await expect.poll(() => issues.length).toBe(1);
      await page.close();
      expect(serviceOrigins.has(apiOrigin)).toBe(true);
      expect(issues.every((issue) => issue.check === "request")).toBe(true);
      expect(issues.filter((issue) => issue.reason.includes(apiOrigin))).toHaveLength(0);
      expect(diagnostics.filter((line) => line.startsWith("transport "))).toHaveLength(2);
      expect(diagnostics.some((line) => line.startsWith("HTTP 503 "))).toBe(true);
      expect(diagnostics.some((line) => line.startsWith("HTTP 404 "))).toBe(true);
      expect(issues.filter((issue) => issue.reason.includes(`${origin}/cdn-cgi/rum`))).toHaveLength(
        1,
      );
      expect(allowedAbsence.has(`${origin}/cdn-cgi/rum`)).toBe(true);
      expect(telemetry).toEqual(["POST /cdn-cgi/rum"]);
      expect(writes).toEqual([]);
      expect(siteWrites).toBe(0);
      expect(apiReads, "only the two status probes reach the local API listener").toEqual([
        "GET",
        "GET",
      ]);
    } finally {
      if (!page.isClosed()) await page.close();
      await Promise.all(
        [site, api].map(
          (server) =>
            new Promise<void>((resolve, reject) =>
              server.close((error) => (error ? reject(error) : resolve())),
            ),
        ),
      );
    }
  });
}

for (const target of PAGES) {
  test(`${target.name}: published page has content without service writes`, async ({
    page,
    publication,
  }, testInfo) => {
    const language = testInfo.project.metadata.language as Language;
    const result = await visit(
      page,
      publication,
      language,
      target.name,
      target.address(publication),
    );
    // Do not let the runner attach an unredacted DOM snapshot on a later assertion.
    await page.close();
    await testInfo.attach("journey.txt", {
      body: result.journey.join("\n"),
      contentType: "text/plain",
    });
    assertVisitHealthy(result, `${target.name}: page health`);
  });
}

// The pages repaired in the live publication also retain ordinary open-week
// regression checks. Their symptoms are never filtered from the general page checks.
for (const target of PAGES.filter(({ name }) => ["decision", "entry"].includes(name))) {
  test(`${target.name}: repaired open-week content is available`, async ({
    page,
    publication,
  }, testInfo) => {
    test.skip(!publication.weekOpen, "An empty open-week plan is not a closed-week fault.");
    const result = await visit(
      page,
      publication,
      testInfo.project.metadata.language as Language,
      target.name,
      target.address(publication),
    );
    await page.close();
    await testInfo.attach("journey.txt", {
      body: result.journey.join("\n"),
      contentType: "text/plain",
    });
    assertVisitHealthy(result, `${target.name}: repaired open-week content`);
  });
}
