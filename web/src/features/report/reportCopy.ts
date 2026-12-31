import type { Language } from "../../i18n/messages";

export interface ReportCopy {
  title: string;
  lede: string;
  /** The GitHub way: its name, one line and the link's words. */
  issueName: string;
  issueLine: string;
  issueAction: string;
  /** The email way: its name and the link's words; its line is the address itself. */
  mailName: string;
  mailAction: string;
}

/** The bug report page's words. */
export const REPORT_COPY: Record<Language, ReportCopy> = {
  en: {
    title: "Report a Bug",
    lede: "If something looks wrong or broken, tell us.",
    issueName: "Report on GitHub",
    issueLine: "Fill in the ready form with your GitHub account.",
    issueAction: "Open the Form",
    mailName: "Send an Email",
    mailAction: "Write an Email",
  },
  tr: {
    title: "Hata bildir",
    lede: "Bir şey yanlış ya da bozuk görünüyorsa bize yaz.",
    issueName: "GitHub'da bildir",
    issueLine: "GitHub hesabınla hazır formu doldur.",
    issueAction: "Formu aç",
    mailName: "Mail gönder",
    mailAction: "Mail yaz",
  },
};
