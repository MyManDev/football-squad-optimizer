import { memo, type Ref } from "react";
import { useLanguage } from "../../../../i18n/context";
import { DisclosureIcon } from "../../components/memberIcons";
import { type LiveDuel } from "../liveDuel";
import { wholePoints } from "../liveFormat";
import styles from "../LivePage.module.css";
import type { LiveRivalView } from "../LiveView";
import { SwingList } from "./RivalBlock";

/**
 * Farklar, open or closed as the member last left it (the page keeps that choice across a
 * rival's change); while the next rival is read, the last one's lists hold their place out
 * of sight.
 */
function DifferentialsPart({
  duel,
  pending,
  own,
  team,
  rival,
  open,
  onToggle,
  ref,
}: {
  duel: LiveDuel;
  pending: boolean;
  own: boolean;
  team: string;
  rival: LiveRivalView;
  open: boolean;
  onToggle: (open: boolean) => void;
  ref?: Ref<HTMLDetailsElement>;
}) {
  const { locale, messages } = useLanguage();
  const copy = messages.live;
  return (
    <details
      ref={ref}
      className={styles.differentials}
      open={open}
      onToggle={(event) => {
        if (event.currentTarget.open !== open) onToggle(event.currentTarget.open);
      }}
      data-live-differentials
      data-zone="live-differentials"
    >
      <summary className={styles.summary}>
        <DisclosureIcon className={styles.disclosure} />
        {/* A heading of its own, so its two lists are not read as the last group's. */}
        <h2 className={styles.summaryTitle}>{copy.differentials}</h2>
        {pending ? null : (
          <span className={styles.groupCount}>
            {wholePoints(duel.yours.length + duel.theirs.length, locale)}
          </span>
        )}
      </summary>
      <div
        className={styles.swingBody}
        data-pending={pending || undefined}
        aria-hidden={pending || undefined}
      >
        <div className={styles.swingColumns}>
          <SwingList title={own ? copy.yours : team} swings={duel.yours} side="member" />
          <SwingList
            title={own ? copy.theirs : (rival.name ?? copy.rival)}
            swings={duel.theirs}
            side="rival"
          />
        </div>
        <p className={styles.shared}>
          {copy.shared} · {copy.players(duel.shared)}
        </p>
      </div>
    </details>
  );
}

export const Differentials = memo(DifferentialsPart);
