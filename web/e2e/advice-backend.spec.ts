import { execFileSync, spawnSync } from "node:child_process";
import { cp, readFile, rm } from "node:fs/promises";
import { expect, test } from "@playwright/test";
import AxeBuilder from "@axe-core/playwright";
import { atRest } from "./atRest";

import type { EntryAdvice, LeagueViewEnvelope } from "../src/features/league/types";
import { MESSAGES } from "../src/i18n/messages";
import { LLMOPT_COPY } from "../src/features/league/llmopt/copy";
import { pickMember, publishedMember } from "./identity";

const context = JSON.parse(process.env.SQUADOPT_BROWSER_CONTEXT ?? "null");

function windowsApiPids(apiPid: number, fixturePid: number, port: number): number[] {
  const processes: {
    ProcessId: number;
    ParentProcessId: number;
    Created: string;
    CommandLine: string | null;
  }[] = JSON.parse(
    execFileSync(
      "powershell.exe",
      [
        "-NoProfile",
        "-Command",
        "ConvertTo-Json -InputObject @(Get-CimInstance Win32_Process | " +
          "Select-Object ProcessId,ParentProcessId,CommandLine,@{Name='Created';" +
          "Expression={$_.CreationDate.ToUniversalTime().Ticks.ToString()}})",
      ],
      { encoding: "utf8", windowsHide: true, timeout: 10_000 },
    ),
  );
  const root = processes.find((row) => row.ProcessId === apiPid);
  if (!root) throw new Error("The fixture API process is missing.");
  expect(root.ParentProcessId).toBe(fixturePid);
  const selected = [root];
  for (const parent of selected) {
    selected.push(
      ...processes.filter(
        (row) =>
          row.ParentProcessId === parent.ProcessId &&
          !selected.includes(row) &&
          BigInt(row.Created) >= BigInt(parent.Created),
      ),
    );
  }
  // Windows retains stale parent PIDs on orphans. Only newer descendants belong here.
  const portArgument = new RegExp(`(?:^|\\s)--port\\s+"?${port}"?(?=\\s|$)`);
  expect(selected.some((row) => portArgument.test(row.CommandLine ?? ""))).toBe(true);
  return selected.reverse().map((row) => row.ProcessId);
}

async function publishedFixture() {
  // These are the Python fixture's captured squad and member documents. No route,
  // including the API, is intercepted; Chromium enforces the cross-origin request.
  const built = `node_modules/.cache/${context.buildName}/data`;
  await cp(context.siteRoot, built, { recursive: true });
  // The fixture publishes one league as the legacy tree, which is what its backend reads.
  // The build also carries the committed site, whose league directory would send the page
  // to another league's tree, so the page is left with the fixture's alone.
  await rm(`${built}/leagues.json`, { force: true });
  await rm(`${built}/leagues`, { recursive: true, force: true });
  return built;
}

test("LLMOPT confirms, polls and displays a three-week worker plan across reload", async ({
  page,
}) => {
  test.skip(context.workflow === "member");
  test.setTimeout(120_000);
  const built = await publishedFixture();
  const enabled = context.workflow === "vnext-on";
  const league = `${context.apiOrigin}/api/v1/leagues/${context.leagueId}`;
  const route = `${league}/entries/${context.entryId}/advice`;
  await page.goto(`/league/${context.leagueId}/members`);
  await pickMember(page, publishedMember(`${built}/league/members.json`, context.entryId));
  // The picker records the member inside the view transition before navigation.
  await expect(page.locator("[data-member-picker]")).toHaveCount(0);
  const capabilities = page.waitForResponse(
    (response) => response.url() === `${league}/capabilities`,
  );
  await page.goto(`/league/${context.leagueId}/members/${context.entryId}/decisionopt`);
  const grant = (await (await capabilities).json()) as Record<string, unknown>;
  expect(grant.llmopt_vnext === true).toBe(enabled);
  const words = LLMOPT_COPY.tr;
  await page.getByRole("combobox", { name: words.window, exact: true }).selectOption("3");
  const accepted = page.waitForResponse(
    (r) => r.url().startsWith(route) && r.request().method() === "POST",
    { timeout: 15_000 },
  );
  const completed = page.waitForResponse(
    (r) => r.url().startsWith(route) && r.request().method() === "GET" && r.status() === 200,
  );
  await page.getByRole("button", { name: words.compute, exact: true }).click();
  const post = await accepted;
  expect(post.status()).toBe(202);
  const body = post.request().postDataJSON();
  expect(body.window).toBe(3);
  if (enabled) expect(body.run).toMatchObject({ contract_version: "llmopt_run_v1", stage: "base" });
  else expect(body.run).toBeUndefined();
  const { job_id } = await post.json();
  const { payload: answer } = (await (await completed).json()) as LeagueViewEnvelope<EntryAdvice>;
  expect(answer.source_snapshot_id).toBe(context.snapshotId);
  expect(answer.plan_weeks).toHaveLength(3);
  if (enabled) {
    expect(grant.plan_data_id).toMatch(/^[0-9a-f]{64}$/);
    expect(answer.plan_data_id).toBe(grant.plan_data_id);
  } else {
    expect(grant).not.toHaveProperty("plan_data_id");
    expect(answer).not.toHaveProperty("plan_data_id");
  }
  const job = await page.request.get(`${context.apiOrigin}/api/v1/advice-jobs/${job_id}`);
  expect(await job.json()).toMatchObject({ job_id, status: "completed" });
  const card = page.locator("article[data-plan-ready]").first();
  await expect(card).toBeVisible();
  await expect(card).toContainText(answer.captain!.short_name);
  await page.reload();
  await expect(card).toBeVisible();
  await expect(card).toContainText(answer.captain!.short_name);
});

test("member selections compute, reload uses cache, and a stopped backend leaves the published plan", async ({
  page,
}) => {
  test.skip(context.workflow !== "member");
  test.setTimeout(120_000);
  const built = await publishedFixture();
  const route =
    `${context.apiOrigin}/api/v1/leagues/${context.leagueId}` +
    `/entries/${context.entryId}/advice`;
  const absent = await page.request.get(
    `${context.webOrigin}/data/league/advice/${context.entryId}/saf-puan/1.json`,
  );
  expect(await absent.text()).not.toContain('"contract_version"');

  // The page asks the service for what the member's own device cannot solve, so here the
  // member's document comes without the inputs a device solves from.
  await page.route(`**/data/league/entries/${context.entryId}.json*`, async (read) => {
    const response = await read.fetch();
    const squad = await response.json();
    squad.payload.device_plan = null;
    await read.fulfill({ response, json: squad });
  });

  const leagueRequests: string[] = [];
  page.on("request", (request) => {
    // The shell reads the fixture list on every page, whenever its chunk lands; it is not
    // a league lookup, and counting it made this assertion depend on timing.
    const path = new URL(request.url()).pathname;
    if (path === "/data/fixtures.json") return;
    // The directory's first read is the document's own preload (resource type "other"),
    // which the form's fetch then joins, so a published document counts by its address.
    if (["fetch", "xhr"].includes(request.resourceType()) || path.startsWith("/data/")) {
      leagueRequests.push(request.url());
    }
  });
  await page.goto("/optimizer");
  const leagueField = page.getByLabel("Lig numarası");
  const findLeague = page.getByRole("button", { name: "Ligi bul", exact: true });
  await leagueField.fill("123");
  await findLeague.click();
  // Not published: its members list, as for a published league, where the gate asks the FPL
  // forwarder (not the advice backend), which this preview does not run.
  await expect(page).toHaveURL("/league/123/members");
  await expect(page.getByRole("status")).toHaveText("123 numaralı lig şu anda açılamıyor.");
  // The directory (the absent list, then the legacy tree's record), read by the form and
  // again by the gate, then page 1 of league 123's standings; nothing of the backend.
  const directory = [
    `${context.webOrigin}/data/leagues.json`,
    `${context.webOrigin}/data/league/members.json`,
  ];
  expect(leagueRequests).toEqual([
    ...directory,
    ...directory,
    `${context.webOrigin}/api/v1/fpl/standings/123?page=1`,
  ]);
  await leagueField.fill(String(context.leagueId));
  await findLeague.click();
  await expect(page).toHaveURL("/league/352490/members");
  // After the number, "Sen kimsin?"; the member page then asks the service what it
  // computes, once, and offers what it computes.
  await expect(page.getByRole("heading", { level: 1, name: "Sen kimsin?" })).toBeVisible();
  const capabilities = page.waitForResponse(
    (response) =>
      response.url() === `${context.apiOrigin}/api/v1/leagues/${context.leagueId}/capabilities`,
  );
  await pickMember(page, publishedMember(`${built}/league/members.json`, context.entryId));
  expect(await (await capabilities).json()).toMatchObject({
    contract_version: "league_capabilities_v1",
    capture_snapshot_id: context.snapshotId,
    strategies: { "saf-puan": { windows: [1] } },
    chips: { strategy: { windows: [1] } },
  });
  // This capture only has one future deadline. Auto chip selection is unsupported even
  // for that week; fixed chips and ordinary plans cannot extend past the known calendar.
  const automatic = { strategy: "saf-puan", window: 1, chip: "auto" };
  const beyondCalendar = { strategy: "saf-puan", window: 3 };
  for (const refused of [
    await page.request.post(route, { data: automatic }),
    await page.request.get(route, { params: automatic }),
    await page.request.post(route, { data: beyondCalendar }),
    await page.request.post(route, { data: { ...beyondCalendar, chip: "wildcard" } }),
  ]) {
    expect(refused.status()).toBe(422);
    expect((await refused.json()).error.code).toBe("UNSUPPORTED_ADVICE_REQUEST");
  }
  // This publish solved no Top 100 setting: the page offers one once the service has said it
  // computes them.
  await expect(page.locator('input[name="top100"][value="20"]')).toBeEnabled();
  await expect(page).toHaveURL(`/league/352490/members/${context.entryId}`);
  await expect(page.locator("#sidebar").getByRole("button", { name: "Değiştir" })).toBeVisible();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Browser smoke team");
  await expect(page.getByRole("list", { name: "Pozisyona göre ilk on bir" })).toBeVisible();
  await expect(page.getByText("Bu öneri bulunamadı.")).toBeVisible();
  const compute = page.getByRole("button", { name: "Haftanın planını çıkar", exact: true });
  const accepted = page.waitForResponse(
    (response) => response.url().startsWith(route) && response.request().method() === "POST",
  );
  const served = page.waitForResponse(
    (response) =>
      response.url().startsWith(route) &&
      response.request().method() === "GET" &&
      response.status() === 200,
  );
  await compute.click();
  const post = await accepted;
  expect(post.status()).toBe(202);
  expect(post.request().postDataJSON()).toEqual({
    strategy: "saf-puan",
    window: 1,
    rival_entry_id: null,
  });
  expect(post.headers()["access-control-allow-origin"]).toBe(context.webOrigin);
  expect(post.request().headers()["idempotency-key"]).toMatch(
    /^[A-Za-z0-9][A-Za-z0-9._:/-]{0,127}$/,
  );
  const { job_id: jobId } = await post.json();
  expect(jobId).toBeTruthy();
  await expect(compute).toBeDisabled();

  const answer = (await (await served).json()) as LeagueViewEnvelope<EntryAdvice>;
  expect(answer.payload).toMatchObject({
    entry_id: context.entryId,
    league_id: context.leagueId,
    season: context.season,
    gameweek: context.gameweek,
    mode: "saf-puan",
    window: 1,
    source_snapshot_id: context.snapshotId,
  });
  const job = await page.request.get(`${context.apiOrigin}/api/v1/advice-jobs/${jobId}`);
  expect(await job.json()).toMatchObject({ job_id: jobId, status: "completed" });
  await expect(page.getByText("Plan hazır", { exact: true })).toBeVisible();
  await atRest(page);
  expect((await new AxeBuilder({ page }).analyze()).violations).toEqual([]);
  const advice = page.locator('[aria-labelledby="entry-advice-title"]');
  // The section also holds the member's own squad; a plan's armband is drawn only in here.
  const decision = advice.locator('[data-mark="decision"]');
  expect(["OPTIMAL", "FEASIBLE"]).toContain(answer.payload.solver_status);
  for (const move of answer.payload.moves) {
    if (move.player_in) await expect(advice).toContainText(move.player_in.name);
    if (move.player_out) await expect(advice).toContainText(move.player_out.name);
  }

  // Reload reads the stored answer without another job. Explicit POST is also a hit.
  const postsAfterReload: string[] = [];
  page.on("request", (request) => {
    if (request.url().startsWith(route) && request.method() === "POST") {
      postsAfterReload.push(request.url());
    }
  });
  const hit = page.waitForResponse(
    (response) => response.url().startsWith(route) && response.request().method() === "GET",
  );
  await page.reload();
  const cached = await hit;
  expect(cached.status()).toBe(200);
  expect(await cached.json()).toEqual(answer);
  await expect(page.getByText("Plan hazır", { exact: true })).toBeVisible();
  await expect(decision).toContainText(answer.payload.captain!.short_name);
  expect(postsAfterReload).toEqual([]);
  const postedCache = page.waitForResponse(
    (response) => response.url().startsWith(route) && response.request().method() === "POST",
  );
  await compute.click();
  const postedAnswer = await postedCache;
  expect(postedAnswer.status()).toBe(200);
  expect(await postedAnswer.json()).toEqual(answer);

  // Each setting the publish did not solve is computed as a job of its own: with the plain
  // plan above, the four jobs the fixture's worker runs and counts.
  const jobs = new Set([jobId]);
  for (const selection of [
    {
      query: "top100=20",
      body: { strategy: "saf-puan", window: 1, rival_entry_id: null, top100_weight: 20 },
      payload: { mode: "saf-puan", top100: { weight: 20 } },
    },
    {
      query: "top100=40",
      body: { strategy: "saf-puan", window: 1, rival_entry_id: null, top100_weight: 40 },
      payload: { mode: "saf-puan", top100: { weight: 40 } },
    },
    {
      query: "chip=bboost",
      body: { strategy: "saf-puan", window: 1, rival_entry_id: null, chip: "bboost" },
      payload: { mode: "saf-puan", chip_choice: { chip: "bboost" } },
    },
  ]) {
    await page.goto(`/league/352490/members/${context.entryId}?${selection.query}`);
    await expect(compute).toBeEnabled();
    const queued = page.waitForResponse(
      (response) => response.url().startsWith(route) && response.request().method() === "POST",
    );
    const completed = page.waitForResponse(
      (response) =>
        response.url().startsWith(route) &&
        response.request().method() === "GET" &&
        response.status() === 200,
    );
    await compute.click();
    const submitted = await queued;
    expect(submitted.request().postDataJSON()).toEqual(selection.body);
    expect(submitted.status()).toBe(202);
    const selectedJob = (await submitted.json()).job_id;
    expect(jobs.has(selectedJob)).toBe(false);
    jobs.add(selectedJob);
    const selectedAnswer = (await (await completed).json()) as LeagueViewEnvelope<EntryAdvice>;
    expect(selectedAnswer.payload).toMatchObject({
      ...selection.payload,
      entry_id: context.entryId,
      source_snapshot_id: context.snapshotId,
      window: 1,
    });
    await expect(page.getByText("Plan hazır", { exact: true })).toBeVisible();
    await expect(advice).toBeVisible();
    for (const move of selectedAnswer.payload.moves) {
      if (move.player_in) await expect(advice).toContainText(move.player_in.name);
    }
  }
  expect(jobs.size).toBe(4);

  // Last step only: restore the real published plan, then stop this fixture's API tree.
  const baseline = JSON.parse(await readFile(context.baselineCopy, "utf8"));
  await cp(
    context.baselineCopy,
    `node_modules/.cache/${context.buildName}/data/league/advice/${context.entryId}/saf-puan/1.json`,
  );
  const origin = new URL(context.apiOrigin);
  expect(origin.hostname).toBe("127.0.0.1");
  expect(Number(origin.port)).toBeGreaterThan(0);
  expect(Number(origin.port)).not.toBe(8000);
  for (const pid of [context.apiPid, context.fixturePid]) {
    expect(Number.isSafeInteger(pid) && pid > 0).toBe(true);
  }
  if (process.platform === "win32") {
    const pids = windowsApiPids(context.apiPid, context.fixturePid, Number(origin.port));
    const stopped = spawnSync("taskkill", [...pids.flatMap((pid) => ["/PID", String(pid)]), "/F"], {
      windowsHide: true,
      timeout: 10_000,
    });
    if (stopped.error) throw stopped.error;
    // A child can exit with its launcher before taskkill reaches it. Check /ready below.
  } else {
    const parent = execFileSync("ps", ["-o", "ppid=", "-p", String(context.apiPid)], {
      encoding: "utf8",
      timeout: 10_000,
    });
    expect(Number(parent.trim())).toBe(context.fixturePid);
    process.kill(context.apiPid, "SIGTERM");
  }
  await expect
    .poll(async () => {
      try {
        await page.request.get(`${context.apiOrigin}/ready`, {
          timeout: 1_000,
          headers: { Connection: "close" },
        });
        return false;
      } catch {
        return true;
      }
    })
    .toBe(true);
  await page.goto(`/league/352490/members/${context.entryId}`);
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("Browser smoke team");
  await expect(page.getByRole("list", { name: "Pozisyona göre ilk on bir" })).toBeVisible();
  await expect(advice).toBeVisible();
  await expect(advice).toContainText(baseline.payload.captain.name);
  await expect(decision).toContainText(baseline.payload.captain.short_name);
  await expect(page.getByText("Plan hazır", { exact: true })).toHaveCount(0);
  await expect(page.getByRole("alert")).toHaveCount(0);
  await page.getByRole("button", { name: "Haftanın planını çıkar", exact: true }).click();
  await expect(
    page.getByText(MESSAGES.tr.leagueMembers.computeStaticFallback, { exact: false }),
  ).toBeVisible();
  // A down service with nothing published says the same sentence; only there does the
  // decision's heading add that the computation could not be done.
  await expect(
    page.getByText(
      MESSAGES.tr.leagueMembers.computeEcho(
        MESSAGES.tr.leagueMembers.computeEchoStates.unavailable,
      ),
    ),
  ).toHaveCount(0);
  await expect(advice).toContainText(baseline.payload.captain.name);
  await expect(decision).toContainText(baseline.payload.captain.short_name);
  await expect(page.getByText("Plan hazır", { exact: true })).toHaveCount(0);
});
