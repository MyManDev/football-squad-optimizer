import { Link } from "react-router";

import { ChevronIcon, NavIcon } from "../../../design/shell/icons";
import { useLanguage } from "../../../i18n/context";
import { GAMES_ADDRESS } from "../../../lib/leagueAddresses";
import styles from "./GamesShortcut.module.css";

/**
 * The games, one tap from the two steps in front of a league. They ask for no league and no
 * member, and the sidebar that lists them is closed behind the menu button on a phone and
 * shows an icon alone on the rail, so a first visit would not meet them without this.
 *
 * `compact` is the door beside a heading: smaller and without its arrow, so it shares the
 * heading's line on a phone.
 */
export function GamesShortcut({
  className,
  compact = false,
}: {
  className?: string;
  compact?: boolean;
}) {
  const { messages } = useLanguage();
  return (
    <Link
      className={className === undefined ? styles.shortcut : `${styles.shortcut} ${className}`}
      to={GAMES_ADDRESS}
      data-games-shortcut=""
      data-compact={compact || undefined}
    >
      <NavIcon name="games" />
      <span>{messages.shell.games}</span>
      {compact ? null : <ChevronIcon direction="right" />}
    </Link>
  );
}
