import { Badge } from "../../../../design/components/Badge";
import { useLanguage } from "../../../../i18n/context";
import { EVIDENCE_COPY, QUOTE_WITHHELD } from "../../advice/evidenceCopy";
import { TOP100_COPY } from "../../advice/top100Copy";
import type { EntryAdvice } from "../../types";
import styles from "../LeagueMemberPage.module.css";
import { dateline, webAddress } from "./adviceFacts";

/**
 * What the club's own page said, as the producer applied it. The words are the source's,
 * cut from the captured bytes; the category is the model's; the role is the declared
 * rule's. A quote that was withheld or could not be resolved leaves the name and the role.
 */
export function EvidenceSection({ view }: { view: EntryAdvice }) {
  const { language, locale } = useLanguage();
  const copy = EVIDENCE_COPY[language];
  const evidence = view.evidence;
  if (!evidence) return null;
  return (
    <section className={styles.adviceSection} data-testid="managers-word">
      <h3 className={styles.lineupTitle}>{copy.title}</h3>
      {evidence.clubs_covered.length > 0 ? (
        <div>
          <p className={styles.muted}>{copy.coveredClubs}</p>
          <ul className={styles.assumptionList} aria-label={copy.coveredClubs}>
            {evidence.clubs_covered.map((club) => (
              <li key={club}>{club}</li>
            ))}
          </ul>
        </div>
      ) : null}
      {evidence.binding === undefined ? null : (
        <p className={styles.muted}>{evidence.binding ? copy.changed : copy.unchanged}</p>
      )}
      {evidence.applied.length > 0 ? (
        <ul className={styles.assumptionList}>
          {evidence.applied.map((item) => {
            const words =
              (item.words_status ?? "shown") === "shown" &&
              item.words &&
              !QUOTE_WITHHELD.test(item.words)
                ? item.words
                : null;
            const href = webAddress(item.source_url);
            const speaker = item.speaker
              ? (copy.speakers[item.speaker] ?? copy.speakerUnknown)
              : copy.speakerUnknown;
            return (
              <li key={item.player_id}>
                <strong>{item.name ?? `#${item.player_id}`}</strong>{" "}
                {item.role && copy.roles[item.role] ? (
                  <Badge tone="neutral">{copy.roles[item.role]}</Badge>
                ) : null}
                {words ? <blockquote>{words}</blockquote> : null}
                <p className={styles.muted}>
                  {copy.said(
                    speaker,
                    dateline(item.published_at_utc, item.published_precision, locale),
                  )}{" "}
                  {href ? (
                    <a href={href} rel="noopener noreferrer">
                      {copy.source}
                    </a>
                  ) : null}
                </p>
              </li>
            );
          })}
        </ul>
      ) : null}
    </section>
  );
}

/** A Top 100 weighted plan: whether the setting moved it. Rendered only on a weighted document. */
export function Top100Section({ view }: { view: EntryAdvice }) {
  const { language } = useLanguage();
  const copy = TOP100_COPY[language];
  const top100 = view.top100;
  if (!top100) return null;
  return (
    <section className={styles.adviceSection} data-testid="top100-influence">
      <h3 className={styles.lineupTitle}>{copy.title}</h3>
      <p className={styles.muted}>{top100.changed ? copy.changed : copy.unchanged}</p>
    </section>
  );
}
