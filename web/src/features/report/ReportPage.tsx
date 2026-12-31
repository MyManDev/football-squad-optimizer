import { useLanguage } from "../../i18n/context";
import { REPORT_COPY } from "./reportCopy";
import { REPORT_ISSUE_ADDRESS, REPORT_MAIL, reportMailAddress } from "./reportLinks";
import styles from "./ReportPage.module.css";

/**
 * The bug report page: two ways to tell the team, each a card with one link. The GitHub way
 * opens the repository's bug form in a new tab; the email way opens the visitor's own mail
 * with the subject and the headings written. The page reads and sends nothing itself.
 */
export function ReportPage() {
  const { language } = useLanguage();
  const copy = REPORT_COPY[language];
  return (
    <section className={styles.page}>
      <header className={styles.head}>
        <h1 className={styles.title}>{copy.title}</h1>
        <p className={styles.lede}>{copy.lede}</p>
      </header>
      <section className={styles.way} aria-labelledby="report-issue">
        <h2 id="report-issue" className={styles.name}>
          {copy.issueName}
        </h2>
        <p className={styles.line}>{copy.issueLine}</p>
        <a
          className={`${styles.action} tap-target`}
          href={REPORT_ISSUE_ADDRESS}
          target="_blank"
          rel="noopener noreferrer"
          data-report="issue"
        >
          {copy.issueAction}
        </a>
      </section>
      <section className={styles.way} aria-labelledby="report-mail">
        <h2 id="report-mail" className={styles.name}>
          {copy.mailName}
        </h2>
        <p className={`${styles.line} ${styles.address}`}>{REPORT_MAIL}</p>
        <a
          className={`${styles.action} tap-target`}
          href={reportMailAddress(language)}
          data-report="mail"
        >
          {copy.mailAction}
        </a>
      </section>
    </section>
  );
}
