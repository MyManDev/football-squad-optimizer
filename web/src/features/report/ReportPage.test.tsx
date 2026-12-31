/**
 * The bug report page: two ways to tell the team, in both languages, and nothing about the
 * visitor written into either link.
 */
import { cleanup, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";

import { LanguageProvider } from "../../i18n/LanguageProvider";
import type { Language } from "../../i18n/messages";
import { REPORT_COPY } from "./reportCopy";
import {
  REPORT_ISSUE_ADDRESS,
  REPORT_MAIL,
  REPORT_MAIL_TEXT,
  reportMailAddress,
} from "./reportLinks";
import { ReportPage } from "./ReportPage";

afterEach(cleanup);

function renderPage(language: Language) {
  render(
    <LanguageProvider initialLanguage={language}>
      <ReportPage />
    </LanguageProvider>,
  );
}

describe.each(["tr", "en"] as const)("the bug report page in %s", (language) => {
  const copy = REPORT_COPY[language];

  it("names the page and both ways", () => {
    renderPage(language);
    expect(screen.getByRole("heading", { level: 1, name: copy.title })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: copy.issueName })).toBeInTheDocument();
    expect(screen.getByRole("heading", { level: 2, name: copy.mailName })).toBeInTheDocument();
    expect(screen.getByText(REPORT_MAIL)).toBeInTheDocument();
  });

  it("opens the repository's bug form in a new tab, with no way back to this page", () => {
    renderPage(language);
    const link = screen.getByRole("link", { name: copy.issueAction });
    expect(link).toHaveAttribute("href", REPORT_ISSUE_ADDRESS);
    expect(link).toHaveAttribute("target", "_blank");
    expect(link.getAttribute("rel")).toContain("noopener");
    expect(link.getAttribute("rel")).toContain("noreferrer");
  });

  it("starts an email to the team with the subject and the headings of its language", () => {
    renderPage(language);
    const link = screen.getByRole("link", { name: copy.mailAction });
    const address = new URL(link.getAttribute("href")!);
    expect(address.protocol).toBe("mailto:");
    expect(address.pathname).toBe(REPORT_MAIL);
    expect(address.searchParams.get("subject")).toBe(REPORT_MAIL_TEXT[language].subject);
    expect(address.searchParams.get("body")).toBe(REPORT_MAIL_TEXT[language].body);
  });
});

describe("a report's links", () => {
  it("write nothing about the visitor: no number, no page address", () => {
    for (const language of ["tr", "en"] as const) {
      const mail = decodeURIComponent(reportMailAddress(language));
      expect(mail).not.toMatch(/\d/);
      expect(mail).not.toMatch(/https?:/);
    }
    expect(new URL(REPORT_ISSUE_ADDRESS).search).toBe("?template=bug_report.yml");
  });

  it("point at the form the repository holds", async () => {
    const { existsSync } = await import("node:fs");
    const { resolve } = await import("node:path");
    expect(existsSync(resolve(process.cwd(), "../.github/ISSUE_TEMPLATE/bug_report.yml"))).toBe(
      true,
    );
  });
});
