/**
 * Where a bug report goes: the repository's bug form on GitHub, or an email to the team. Both
 * open empty of anything about the visitor: the repository's issues are public, so no league,
 * team or page address is written into either for them.
 */

import type { Language } from "../../i18n/messages";

/** The team's address for bug reports. */
export const REPORT_MAIL = "team@mymandev.com";

/** The repository's bug form (`.github/ISSUE_TEMPLATE/bug_report.yml`). */
export const REPORT_ISSUE_ADDRESS =
  "https://github.com/MyManDev/football-squad-optimizer/issues/new?template=bug_report.yml";

/** The email a visitor starts from: its subject and the three things to say. */
export const REPORT_MAIL_TEXT: Record<Language, { subject: string; body: string }> = {
  en: {
    subject: "SquadOpt bug report",
    body: "What happened?\n\n\nOn which page?\n\n\nDevice and browser:\n",
  },
  tr: {
    subject: "SquadOpt hata bildirimi",
    body: "Ne oldu?\n\n\nHangi sayfada?\n\n\nCihaz ve tarayıcı:\n",
  },
};

/** A `mailto:` address with the subject and the body's headings filled in. */
export function reportMailAddress(language: Language): string {
  const { subject, body } = REPORT_MAIL_TEXT[language];
  return `mailto:${REPORT_MAIL}?subject=${encodeURIComponent(subject)}&body=${encodeURIComponent(body)}`;
}
