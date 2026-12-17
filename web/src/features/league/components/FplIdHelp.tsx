import { useLanguage } from "../../../i18n/context";
import { DisclosureIcon, ExternalIcon } from "./memberIcons";
import styles from "./FplIdHelp.module.css";

/** The game's own site, where the number is read from the address bar. */
const FPL_SITE = "https://fantasy.premierleague.com/";

/**
 * The address each number is read from, as the browser shows it on the FPL site: the host,
 * the path before the number, the number, and the rest. The number is an example, not a
 * league this site publishes, so one typed in by mistake is refused instead of opening
 * somebody else's league.
 */
const ADDRESS = {
  league: ["fantasy.premierleague.com/", "leagues/", "123456", "/standings/c"],
  entry: ["fantasy.premierleague.com/", "entry/", "123456", "/event/16"],
} as const;

/**
 * "FPL ID'm nerede?": where the number the field asks for, a league's or a team's, is found
 * on the FPL site, folded under that field until the visitor asks.
 *
 * The field is not described by it (no `aria-describedby`): the summary is the next stop
 * after the field, and describing the field by the whole help would read the example
 * address out every time the field is focused.
 */
export function FplIdHelp({ kind = "league" }: { kind?: keyof typeof ADDRESS }) {
  const copy = useLanguage().messages.fplIdHelp;
  const [host, path, number, rest] = ADDRESS[kind];
  return (
    <details className={styles.help} data-fpl-id-help={kind} data-zone="fpl-id-help">
      <summary className={styles.summary}>
        <DisclosureIcon className={styles.icon} />
        {copy.title}
      </summary>
      <div className={styles.body}>
        <p>{copy[kind]}</p>
        {/* On a narrow column the address breaks between its parts, never inside the
            number. */}
        <code className={styles.address}>
          {host}
          <wbr />
          {path}
          <wbr />
          <strong>{number}</strong>
          <wbr />
          {rest}
        </code>
        <a className={styles.site} href={FPL_SITE} target="_blank" rel="noopener noreferrer">
          fantasy.premierleague.com <span className="visually-hidden">({copy.newTab})</span>
          <ExternalIcon />
        </a>
      </div>
    </details>
  );
}
