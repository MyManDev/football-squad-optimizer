import { memo, useLayoutEffect, useRef } from "react";
import { useLanguage } from "../../../../i18n/context";
import { BoardArrow } from "../../components/memberIcons";
import { type LiveBoard } from "../liveBoard";
import { clockTime, signedWhole, wholePoints } from "../liveFormat";
import { lookKey, type MotionGate, type MotionPlan } from "../liveMotion";
import { LiveNumber } from "../LiveNumber";
import styles from "../LivePage.module.css";

/**
 * The score's head, from its top to Canlı puan: the GOL board stands clear of it while it is
 * in view, and its points run into the total (`data-live-total`), which counts to each value it
 * is given. Opening the page again on a newer read, it counts from the total last seen, once
 * the opening cover has gone, as the rows count from theirs.
 */
function ScoreCardPart({
  board,
  net,
  plan,
  gate,
}: {
  board: LiveBoard;
  net: number;
  plan: MotionPlan | null;
  gate: MotionGate;
}) {
  const { locale, messages } = useLanguage();
  const copy = messages.live;
  const chip = board.chip === null ? null : (messages.leagueMembers.chipNames[board.chip] ?? null);
  const start =
    plan !== null && plan.reopen
      ? { from: plan.netFrom, key: `${plan.token}:total`, ready: gate === "open" }
      : null;
  return (
    <section
      className={styles.score}
      aria-label={board.pointsFinal ? copy.weekPoints : copy.livePoints}
      data-live-head
      data-zone="live-score"
    >
      <dl className={styles.scoreGrid}>
        <div className={styles.total}>
          <dt>{board.pointsFinal ? copy.weekPoints : copy.livePoints}</dt>
          <dd>
            <span className={styles.totalFigure} data-live-total>
              <LiveNumber
                key={lookKey(board)}
                follow
                value={net}
                start={start}
                format={(value) => wholePoints(value, locale)}
              />
            </span>
          </dd>
        </div>
        <div className={styles.cell}>
          <dt>{copy.matches}</dt>
          <dd>
            {wholePoints(board.matchesOver, locale)}/{wholePoints(board.matchesTotal, locale)}
          </dd>
        </div>
        <div className={styles.cell}>
          <dt>{copy.transferHit}</dt>
          <dd>{signedWhole(-board.transferCost, locale)}</dd>
        </div>
        {chip !== null ? (
          <div className={styles.cell}>
            <dt>{messages.leagueMembers.chipLabel}</dt>
            <dd>{chip}</dd>
          </div>
        ) : null}
      </dl>
      <p className={styles.counts}>
        <span className={styles.count} data-state="up">
          <BoardArrow direction="up" />
          <span>
            {wholePoints(board.doingWell, locale)} {copy.doingWell}
          </span>
        </span>
        <span className={styles.count} data-state="down">
          <BoardArrow direction="down" />
          <span>
            {wholePoints(board.struggling, locale)} {copy.struggling}
          </span>
        </span>
      </p>
    </section>
  );
}

function FreshnessPart({
  board,
  refreshing,
  onRefresh,
}: {
  board: LiveBoard;
  refreshing: boolean;
  onRefresh: () => void;
}) {
  const { locale, messages } = useLanguage();
  const copy = messages.live;
  return (
    <div className={styles.fresh} data-zone="live-refresh">
      <div className={styles.freshEnd}>
        <p className={styles.updated}>
          {copy.updated}{" "}
          <time dateTime={board.sourceTime}>{clockTime(board.sourceTime, locale)}</time>
        </p>
        {/* Nothing is left to read once every match is finished. */}
        {board.final ? null : (
          <Refresh
            refreshing={refreshing}
            onRefresh={onRefresh}
            label={refreshing ? copy.refreshing : copy.refresh}
          />
        )}
      </div>
    </div>
  );
}

/**
 * Yenile. Kept focusable while it reads, so keyboard focus and a screen reader keep their place:
 * a press then does nothing. When it goes with focus on it (the week's last read), focus goes to
 * LIVE's heading, as the GOL board gives it back there, never to the page's body.
 */
function Refresh({
  refreshing,
  onRefresh,
  label,
}: {
  refreshing: boolean;
  onRefresh: () => void;
  label: string;
}) {
  const button = useRef<HTMLButtonElement>(null);
  useLayoutEffect(
    () => () => {
      const element = button.current;
      if (element === null || document.activeElement !== element) return;
      const heading = element.closest("[data-live-page]")?.querySelector<HTMLElement>("h1");
      if (heading === null || heading === undefined) return;
      if (!heading.hasAttribute("tabindex")) heading.setAttribute("tabindex", "-1");
      heading.focus({ preventScroll: true });
    },
    [],
  );
  return (
    <button
      ref={button}
      type="button"
      className={styles.refresh}
      onClick={() => {
        if (!refreshing) onRefresh();
      }}
      aria-disabled={refreshing || undefined}
      data-live-refresh
    >
      {label}
    </button>
  );
}

// Each part is drawn again only when what it shows changes: a GOL board's landing changes
// Canlı puan alone, so the rows, the recap and the rival's side are not drawn again for it.
export const ScoreCard = memo(ScoreCardPart);

export const Freshness = memo(FreshnessPart);
