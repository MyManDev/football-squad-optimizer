import { useLanguage } from "../../../i18n/context";
import styles from "../pages/LeagueMemberPage.module.css";

export function HistoryLiveMark() {
  const { messages } = useLanguage();
  return (
    <span className={styles.decisionTitle} data-live>
      <span className={styles.liveLight} aria-hidden="true" />
      {messages.leagueMembers.liveWeek}
    </span>
  );
}
