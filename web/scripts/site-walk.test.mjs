// Execute the site walk workflow's real issue script with an in-memory GitHub and report.
import { readFileSync } from "node:fs";
import { resolve } from "node:path";
import { describe, expect, it } from "vitest";

const workflow = readFileSync(
  resolve(process.cwd(), "../.github/workflows/site-walk.yml"),
  "utf8",
).replace(/\r\n/g, "\n");
const script = workflow
  .split("          script: |\n")[1]
  ?.split("\n")
  .map((line) => line.replace(/^ {12}/, ""))
  .join("\n");
const AsyncFunction = Object.getPrototypeOf(async function () {}).constructor;
const REPORT = "web/test-results/site-walk.json";
const red = (line) => `\u001b[31m${line}\u001b[39m`;

/** One test of the walk's JSON report, as Playwright writes it: every diff line coloured. */
function test(projectName, status, issues = [], first = "Error: page health") {
  const message = issues.length
    ? [
        first,
        "",
        "\u001b[2mexpect(\u001b[22mreceived).toEqual(expected)",
        red("+ Array ["),
        ...issues.flatMap(([check, reason]) => [
          red("+   Object {"),
          red(`+     "check": "${check}",`),
          red(`+     "reason": "${reason}",`),
          red("+   },"),
        ]),
        red("+ ]"),
      ].join("\n")
    : status === "unexpected"
      ? first
      : "";
  return { projectName, status, results: [{ error: message ? { message } : undefined }] };
}

function report(tests) {
  return {
    suites: [
      {
        title: "site-walk.spec.ts",
        specs: [],
        suites: [
          {
            title: "forwarded league A",
            specs: tests.map(([title, ...rest]) => ({ title, tests: [test(...rest)] })),
            suites: [],
          },
        ],
      },
    ],
  };
}

async function run({
  walk = report([["members: the page has content", "walk-desktop-tr", "expected"]]),
  outcome = "success",
  dryRun = "false",
  open = [],
  assignee = "",
  unassignable = false,
  missingLabel = false,
} = {}) {
  const issues = new Map(open.map((issue) => [issue.number, { state: "open", ...issue }]));
  const calls = [];
  const logs = [];
  const failures = [];
  const api = {
    listForRepo: "listForRepo",
    getLabel: async (args) => {
      calls.push(["getLabel", args]);
      if (missingLabel) throw Object.assign(new Error("missing"), { status: 404 });
    },
    createLabel: async (args) => calls.push(["createLabel", args]),
    create: async (args) => {
      calls.push(["create", args]);
      if (unassignable && args.assignees)
        throw Object.assign(new Error("Validation Failed"), { status: 422 });
      issues.set(99, { ...args, number: 99, state: "open" });
      return { data: issues.get(99) };
    },
    createComment: async (args) => calls.push(["comment", args]),
    update: async (args) => {
      calls.push(["update", args]);
      const changed = Object.fromEntries(
        Object.entries(args).filter(([key]) => ["state", "body"].includes(key)),
      );
      Object.assign(issues.get(args.issue_number), changed);
    },
  };
  const github = {
    rest: { issues: api },
    paginate: async (method, args) => {
      expect(method).toBe("listForRepo");
      calls.push(["list", args]);
      return [...issues.values()].filter(
        (issue) =>
          issue.state === "open" &&
          (issue.labels ?? []).some(
            (label) => (typeof label === "string" ? label : label.name) === args.labels,
          ),
      );
    },
  };
  const fs = {
    readFileSync: (path) => {
      expect(path).toBe(REPORT);
      if (walk === null) throw Object.assign(new Error("no such file"), { code: "ENOENT" });
      return JSON.stringify(walk);
    },
  };
  let error;
  try {
    await new AsyncFunction("require", "process", "context", "github", "core", script)(
      (name) => {
        expect(name).toBe("node:fs");
        return fs;
      },
      { env: { DRY_RUN: dryRun, WALK_OUTCOME: outcome, ALERT_ASSIGNEE: assignee } },
      {
        repo: { owner: "fixture", repo: "fixture" },
        runId: 123,
        serverUrl: "https://example.test",
      },
      github,
      { info: (line) => logs.push(line), setFailed: (line) => failures.push(line) },
    );
  } catch (caught) {
    error = caught;
  }
  return { issues, calls, logs, failures, error };
}

const MEMBERS = "walk-desktop-tr > forwarded league A > members: the page has content";
const BROKEN = report([
  [
    "members: the page has content",
    "walk-desktop-tr",
    "unexpected",
    [
      ["request", "HTTP 500 /league/<league>"],
      ["browser", "console error at /league/<league>"],
    ],
  ],
  ["xray: the page has content", "walk-phone-en", "expected"],
]);
const FAILING = `Failing: ${MEMBERS}: browser, request`;

describe("the site walk's issue", () => {
  it("runs after a production deploy only, and keeps its leagues a masked secret", () => {
    expect(workflow).toContain("workflows: [Deploy Pages]");
    expect(workflow).toContain("branches: [develop]");
    expect(workflow).toContain("github.event.workflow_run.event == 'workflow_dispatch'");
    expect(workflow).toContain("github.event.workflow_run.conclusion == 'success'");
    expect(workflow).toMatch(/dry_run:\s+description:[^\n]+\n\s+type: boolean\n\s+default: true/);
    expect(workflow).toContain("SITE_WALK_LEAGUES: ${{ secrets.SITE_WALK_LEAGUES }}");
    expect(workflow).not.toContain("vars.SITE_WALK_LEAGUES");
    expect(workflow).toContain('echo "::add-mask::$id"');
  });

  it("stays quiet while every page passes and no issue is open", async () => {
    const result = await run();
    expect(result.error).toBeUndefined();
    expect(result.failures).toEqual([]);
    expect(result.calls.map(([kind]) => kind)).toEqual(["list"]);
    expect(result.logs[0]).toBe("Walk: no change; 1 pages, 0 failing.");
  });

  it("opens one assigned issue for a failing page and fails the run once", async () => {
    const result = await run({ walk: BROKEN, missingLabel: true, assignee: "owner-login" });
    expect(result.error).toBeUndefined();
    expect(result.calls.map(([kind]) => kind)).toEqual([
      "list",
      "getLabel",
      "createLabel",
      "create",
    ]);
    const created = result.issues.get(99);
    expect(created.assignees).toEqual(["owner-login"]);
    expect(created.labels).toEqual(["site-walk"]);
    const lines = created.body.split("\n");
    expect(lines[0]).toContain("/actions/runs/123");
    expect(lines[2]).toBe(FAILING);
    expect(lines.slice(4)).toEqual([
      `- ${MEMBERS}: HTTP 500 /league/<league>; console error at /league/<league>`,
    ]);
    expect(result.failures).toEqual(["The site walk found 1 failing page(s)."]);
  });

  it("opens the issue unassigned when GitHub refuses the assignee", async () => {
    const result = await run({ walk: BROKEN, assignee: "gone", unassignable: true });
    expect(result.error).toBeUndefined();
    expect(result.calls.filter(([kind]) => kind === "create")).toHaveLength(2);
    expect(result.issues.get(99).assignees).toBeUndefined();
  });

  it("stays silent while the same pages fail the same checks, whatever their numbers", async () => {
    const open = [{ number: 7, labels: ["site-walk"], body: `Opened.\n\n${FAILING}\n\n- old` }];
    const moved = report([
      [
        "members: the page has content",
        "walk-desktop-tr",
        "unexpected",
        [
          ["request", "HTTP 503 /league/<league>"],
          ["browser", "console error at /league/<league>/members"],
        ],
      ],
    ]);
    const same = await run({ walk: moved, open });
    expect(same.calls.map(([kind]) => kind)).toEqual(["list"]);
    expect(same.failures).toEqual([]);
  });

  it("records a change of what fails in a comment and the body", async () => {
    const open = [{ number: 7, labels: ["site-walk"], body: `Opened.\n\n${FAILING}\n\n- old` }];
    const changed = report([
      [
        "players: the page has content",
        "walk-phone-en",
        "unexpected",
        [["browser", "page error: TypeError"]],
      ],
    ]);
    const result = await run({ walk: changed, open });
    expect(result.calls.map(([kind]) => kind)).toEqual(["list", "comment", "update"]);
    expect(result.issues.get(7).body).toBe(
      [
        "Opened.",
        "",
        "Failing: walk-phone-en > forwarded league A > players: the page has content: browser",
        "",
        "- walk-phone-en > forwarded league A > players: the page has content: page error: TypeError",
      ].join("\n"),
    );
    expect(result.failures).toHaveLength(1);
  });

  it("closes the issue once every page passes", async () => {
    const open = [{ number: 7, labels: [{ name: "site-walk" }], body: FAILING }];
    const result = await run({ open });
    expect(result.calls.map(([kind]) => kind)).toEqual(["list", "comment", "update"]);
    expect(result.issues.get(7).state).toBe("closed");
    expect(result.failures).toEqual([]);
  });

  it("counts a page that passed on its second look as passing", async () => {
    const flaky = report([["members: the page has content", "walk-desktop-tr", "flaky"]]);
    const result = await run({ walk: flaky, outcome: "success" });
    expect(result.calls.map(([kind]) => kind)).toEqual(["list"]);
  });

  it("tells a league whose member could not be read by its sentence, not its status", async () => {
    const pick = (status) =>
      report([
        [
          "the walk reads a member of the league",
          "walk-desktop-tr",
          "unexpected",
          [],
          `Error: forwarded league A: the forwarder's first page names no member (HTTP ${status})`,
        ],
      ]);
    const opened = await run({ walk: pick(503) });
    const failing = opened.issues.get(99).body.split("\n")[2];
    expect(failing).toBe(
      "Failing: walk-desktop-tr > forwarded league A > the walk reads a member of the league: forwarded league A: the forwarder's first page names no member",
    );
    const open = [{ number: 7, labels: ["site-walk"], body: `Opened.\n\n${failing}` }];
    const again = await run({ walk: pick(429), open });
    expect(again.calls.map(([kind]) => kind)).toEqual(["list"]);
  });

  it("keeps long numbers out and lists at most twenty failures", async () => {
    const many = report(
      Array.from({ length: 23 }, (_, index) => [
        `page ${String(index).padStart(2, "0")}`,
        "walk-desktop-tr",
        "unexpected",
        [["request", "HTTP 500 /entry/2199732/bundle and league 352490"]],
      ]),
    );
    const result = await run({ walk: many });
    const lines = result.issues.get(99).body.split("\n").slice(2);
    for (const line of lines) expect(line).not.toMatch(/\d{4,}/);
    expect(lines.join("\n")).toContain("/entry/<n>/bundle and league <n>");
    expect(lines[0].endsWith(" | and 3 more")).toBe(true);
    expect(lines.at(-1)).toBe("- and 3 more");
  });

  it("reports a walk that left no report, or failed with no failing page", async () => {
    const missing = await run({ walk: null, outcome: "failure" });
    expect(missing.issues.get(99).body.split("\n")[2]).toBe(
      "Failing: the walk left no readable report",
    );
    const silent = await run({ walk: report([]), outcome: "failure" });
    expect(silent.issues.get(99).body.split("\n")[2]).toBe(
      "Failing: the walk failed and named no page",
    );
  });

  it("changes nothing in a dry run", async () => {
    const result = await run({ walk: BROKEN, dryRun: "true" });
    expect(result.calls.map(([kind]) => kind)).toEqual(["list"]);
    expect(result.logs[0]).toBe("Dry run: would open the issue; 2 pages, 1 failing.");
    expect(result.failures).toEqual([]);
  });

  it("refuses to choose between several open issues", async () => {
    const open = [
      { number: 7, labels: ["site-walk"], body: FAILING },
      { number: 8, labels: ["site-walk"], body: FAILING },
    ];
    const result = await run({ walk: BROKEN, open });
    expect(result.calls.map(([kind]) => kind)).toEqual(["list"]);
    expect(result.failures[0]).toMatch(/^Several site-walk issues are open/);
  });
});
