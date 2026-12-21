/**
 * The LIVE page as it is drawn (the synthesis of 2026-11-11, section 3.2): the heading, then
 * the member's live score and counts, one rival beside it, when the week was read, what the
 * reads since the last look changed, the fifteen grouped by their match, and the players the
 * duel turns on.
 *
 * The heading stands above everything in every state, so the one the shell focuses after a
 * move to the page is never taken away when the board arrives. A phone reads one column: the
 * score, the rival, the read, the recap, the groups and Farklar, closed. From 1024 px the
 * rival and Farklar, open, stand in a column of their own beside the rest, in that order in
 * the document as on the screen. Every number comes scored from the page; a read's motion
 * (`liveMotion.ts`) plays on what is drawn here, once, after the read is drawn.
 */

import { useSyncExternalStore, type ReactNode, type Ref } from "react";
import { useLanguage } from "../../../i18n/context";
import { fixtureDay, fixtureTime } from "../../fixtures/kickoff";
import { type LiveBoard, type RecapItem } from "./liveBoard";
import { type LiveDuel } from "./liveDuel";
import type { LiveLight } from "./liveLight";
import { type MotionGate, type MotionPlan } from "./liveMotion";
import styles from "./LivePage.module.css";
import type { RivalChoice } from "./liveRival";
import { Differentials } from "./liveView/Differentials";
import { LiveFlow } from "./liveView/LiveFlow";
import { RivalBlock } from "./liveView/RivalBlock";
import { Groups, Recap } from "./liveView/Rows";
import { Freshness, ScoreCard } from "./liveView/ScoreCard";

/** The duel of the rival chosen before, kept out of sight while the next one is read. */
export interface HeldDuel {
  duel: LiveDuel;
  rivalNet: number;
}

/** The rival side as the page has it: who, the choices, and the duel once both are scored. */
export interface LiveRivalView {
  choices: readonly RivalChoice[];
  /** The chosen rival, or null while none is chosen yet. */
  entryId: number | null;
  name: string | null;
  board: LiveBoard | null;
  duel: LiveDuel | null;
  /** The previous rival's duel while this one's is read, so nothing below it jumps. */
  pending: HeldDuel | null;
  /** The rival is the member's head-to-head opponent of the live week. */
  opponent: boolean;
  onSelect: (entryId: number) => void;
}

/**
 * LIVE's heading: the page's one h1, its light while one of the member's matches is on. The
 * light breathes three times when a newer read is drawn (`breath`), then stands still; only
 * the light is drawn again for it, never the heading the shell focuses.
 */
export function LiveHeader({
  team,
  gameweek,
  entryId,
  light,
  weekHeading,
}: {
  team: string;
  gameweek: number | null;
  entryId: number;
  light: LiveLight;
  weekHeading?: ReactNode;
}) {
  const { messages } = useLanguage();
  const copy = messages.live;
  const lit = useSyncExternalStore(light.subscribe, light.get, light.get);
  const playing = lit !== null && lit.entryId === entryId && lit.playing;
  const breath = playing ? lit.breath : null;
  return (
    <header className={styles.header} data-zone="live-header">
      <h1 className={styles.title}>
        {copy.title}
        {playing ? (
          <span
            key={breath ?? "still"}
            className={styles.light}
            role="img"
            aria-label={copy.matchInProgress}
            data-breath={breath ?? undefined}
          />
        ) : null}
      </h1>
      {weekHeading}
      {team === "" ? null : (
        <p className={styles.subtitle}>
          {gameweek === null ? team : `${team} · ${messages.suggestionHistory.gameweek(gameweek)}`}
        </p>
      )}
    </header>
  );
}

/** The page before its board: while it is read, or when there is none. */
export function LiveState({ kind }: { kind: "loading" | "empty" }) {
  const { messages } = useLanguage();
  return (
    <p className={styles.state} role="status">
      {kind === "loading" ? messages.common.loading : messages.leagueMembers.toolEmpty}
    </p>
  );
}

/** Outside a played week: the week LIVE waits for and its first kickoff. */
export function LiveWaiting({
  gameweek,
  kickoff,
}: {
  gameweek: number | null;
  kickoff: number | null;
}) {
  const { locale, messages } = useLanguage();
  const copy = messages.live;
  const iso = kickoff === null ? null : new Date(kickoff).toISOString();
  return (
    <section className={styles.waiting} role="status" data-live-waiting>
      <p className={styles.waitingTitle}>{copy.notStarted(gameweek)}</p>
      {iso === null ? null : (
        <p className={styles.waitingWhen}>
          {copy.firstMatch}:{" "}
          <time dateTime={iso}>
            {fixtureDay(iso, locale)} {fixtureTime(iso, locale)}
          </time>
        </p>
      )}
    </section>
  );
}

export interface LiveViewProps {
  /** The member's team. */
  team: string;
  board: LiveBoard;
  /** Canlı puan as shown: the board's net plus what the GOL board's landed moments brought. */
  net: number;
  recap: readonly RecapItem[];
  /** The page is the visitor's own: its side reads "Sen". */
  own: boolean;
  rival: LiveRivalView | null;
  refreshing: boolean;
  onRefresh: () => void;
  /** Two columns, from 1024 px. */
  wide: boolean;
  differentialsOpen: boolean;
  onDifferentialsToggle: (open: boolean) => void;
  /** What the read drawn moves, or null. */
  plan: MotionPlan | null;
  /** Whether the opening cover still stands: a plan waits for it to go. */
  gate: MotionGate;
}

/** The board itself, under the heading. */
export function LiveView(props: LiveViewProps) {
  const { board, rival, wide, plan, gate } = props;
  const { locale } = useLanguage();
  const score = <ScoreCard board={board} net={props.net} plan={plan} gate={gate} />;
  const fresh = (
    <Freshness board={board} refreshing={props.refreshing} onRefresh={props.onRefresh} />
  );
  const sides =
    rival === null ? null : (
      <RivalBlock
        rival={rival}
        own={props.own}
        net={board.net}
        team={props.team}
        plan={plan}
        gate={gate}
      />
    );
  const shownDuel = rival?.duel ?? rival?.pending?.duel ?? null;
  const differentials = (ref?: Ref<HTMLDetailsElement>) =>
    rival !== null && shownDuel !== null ? (
      <Differentials
        ref={ref}
        duel={shownDuel}
        pending={rival.duel === null}
        own={props.own}
        team={props.team}
        rival={rival}
        open={props.differentialsOpen}
        onToggle={props.onDifferentialsToggle}
      />
    ) : null;
  const recapKey = props.recap.map((item) => item.elementId).join(",");
  const flow = (after: boolean) => (
    <LiveFlow plan={plan} gate={gate} locale={locale} recapKey={recapKey}>
      {(refs) => (
        <>
          {props.recap.length > 0 ? <Recap ref={refs.recap} items={props.recap} /> : null}
          <Groups ref={refs.groups} board={board} />
          {after ? differentials(refs.after) : null}
        </>
      )}
    </LiveFlow>
  );
  return wide ? (
    <div className={styles.columns}>
      <div className={styles.column}>
        {score}
        {fresh}
        {flow(false)}
      </div>
      {sides || shownDuel ? (
        <div className={styles.side}>
          {sides}
          {differentials()}
        </div>
      ) : null}
    </div>
  ) : (
    <>
      {score}
      {sides}
      {fresh}
      {flow(true)}
    </>
  );
}
