import { useLanguage } from "../../../i18n/context";
import styles from "../pages/LeagueMemberPage.module.css";

export function PlayedWeekMark({ compact = false }: { compact?: boolean }) {
  const { messages } = useLanguage();
  const light = <span className={styles.liveLight} aria-hidden="true" />;
  if (compact) return light;
  return (
    <span className={styles.decisionTitle} data-live>
      {light}
      {messages.leagueMembers.liveWeek}
    </span>
  );
}
