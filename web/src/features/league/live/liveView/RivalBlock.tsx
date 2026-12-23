import { memo, useId, useLayoutEffect, useRef, type Ref } from "react";
import { useLanguage } from "../../../../i18n/context";
import { MODEL_POP } from "../../advice/modelSwitch";
import { ClubShirt } from "../../components/ClubShirt";
import { duelStatus, type DuelSwing } from "../liveDuel";
import { countedWhole, signedWhole, wholePoints } from "../liveFormat";
import {
  LIVE_EASE,
  ballOffset,
  claimMotion,
  countLive,
  fillScales,
  laneTransform,
  motionTimes,
  playDuel,
  type MotionGate,
  type MotionPlan,
} from "../liveMotion";
import { LiveNumber } from "../LiveNumber";
import styles from "../LivePage.module.css";
import type { LiveRivalView } from "../LiveView";
import { pageClear } from "./flowGeometry";
import { BallIcon } from "./Rows";

/**
 * Where the duel stands, drawn: the track's middle is level, and the ball rests on the side
 * of the one ahead, further the more they lead, never at the end; each side's fill runs from
 * the middle to the ball. Decoration only; the words beside it say the same.
 */
function DuelBar({ margin, ref }: { margin: number; ref?: Ref<HTMLDivElement> }) {
  const offset = ballOffset(margin);
  const fills = fillScales(offset);
  return (
    <div ref={ref} className={styles.bar} aria-hidden="true">
      <span className={styles.track} />
      <span
        className={styles.fill}
        data-live-fill="member"
        style={{ transform: `scaleX(${fills.member})` }}
      />
      <span
        className={styles.fill}
        data-live-fill="rival"
        style={{ transform: `scaleX(${fills.rival})` }}
      />
      <span className={styles.centre} />
      <span className={styles.lane} data-live-lane="" style={{ transform: laneTransform(offset) }}>
        <span className={styles.barBall} data-live-ball="">
          <BallIcon className={styles.barBallIcon} />
        </span>
      </span>
    </div>
  );
}

function RivalBlockPart({
  rival,
  own,
  net,
  team,
  plan,
  gate,
}: {
  rival: LiveRivalView;
  own: boolean;
  /** The member's net in the read the duel comes from. */
  net: number;
  team: string;
  plan: MotionPlan | null;
  gate: MotionGate;
}) {
  const { locale, messages } = useLanguage();
  const copy = messages.live;
  const id = useId();
  // The new rival's duel, or the last one kept out of sight while it is read.
  const pending = rival.duel === null ? rival.pending : null;
  const duel = rival.duel ?? pending?.duel ?? null;
  const rivalNet = rival.board?.net ?? pending?.rivalNet ?? null;
  const margin = duel?.margin ?? 0;
  const totalGap = duel?.totalGap ?? null;
  // The week's opponent is named so; any other member, in any league, is a rival.
  const label = rival.opponent ? copy.opponent : copy.rival;
  const whole = (value: number) => countedWhole(value, locale);
  const word = copy.status[duelStatus(margin)];
  const gapText = signedWhole(margin, locale);
  // The line's place: drawn only beside a duel, so it is written again each time it is drawn.
  const drawn = duel !== null && rivalNet !== null;
  const bar = useRef<HTMLDivElement>(null);
  const status = useRef<HTMLElement>(null);
  const points = useRef<HTMLSpanElement>(null);
  const ends = useRef<HTMLParagraphElement>(null);
  const gap = useRef<HTMLSpanElement>(null);
  const rolling = useRef<Animation[]>([]);
  /** The roll is held at its first frame while the page waits. */
  const held = useRef(false);
  const played = useRef<string | null>(null);
  // The line above the bar, Önde, Berabere or Geride and Fark, written here: while the figures
  // count to a read that changed the margin, it says the duel they show, the read before's,
  // until they land (`spoken.held`).
  const spoken = useRef({ word, gap: gapText, held: false, turn: 0, from: 0 });
  const motion = plan?.duel ?? null;
  const token = plan?.token ?? null;
  // The duel moves for a read drawn with the same rival it was drawn with before, once.
  const shown = rival.duel !== null && rival.board !== null ? rival.entryId : null;
  /** Writes the line: the word and Fark. */
  const say = (said: string, fark: string) => {
    if (status.current !== null) status.current.textContent = said;
    if (gap.current !== null) gap.current.textContent = fark;
  };
  useLayoutEffect(() => {
    spoken.current.word = word;
    spoken.current.gap = gapText;
    const { held, from } = spoken.current;
    // Held, it says the read before's duel, in the language shown now.
    if (held) say(copy.status[duelStatus(from)], signedWhole(from, locale));
    else say(word, gapText);
  }, [word, gapText, drawn, copy, locale]);
  useLayoutEffect(() => {
    /** The line as the duel drawn says it, held no longer. */
    const speak = () => {
      spoken.current.turn += 1;
      spoken.current.held = false;
      say(spoken.current.word, spoken.current.gap);
    };
    if (motion === null || shown !== motion.rivalId) {
      // Another rival drawn while the duel rolled: its roll stops, never to play again.
      for (const animation of rolling.current) animation.cancel();
      rolling.current = [];
      held.current = false;
      if (spoken.current.held) speak();
    }
    if (motion === null || token === null || shown !== motion.rivalId) return;
    const key = `${token}:duel`;
    if (played.current === key) {
      // Held at its first frame while the page waited: it plays now the page is seen.
      if (gate === "open" && held.current) {
        held.current = false;
        const clear = pageClear();
        for (const animation of rolling.current) {
          if (animation.playState !== "paused") continue;
          if (clear) animation.play();
          else animation.finish();
        }
      }
      return;
    }
    // Once, by whichever part takes the plan first: its own remount (React's strict check)
    // finds it rolling, and a remount after the 1024 px turn plays nothing again.
    if (!claimMotion(key)) return;
    played.current = key;
    // A roll an earlier plan still holds, never played (two reads in one wait), gives way.
    for (const animation of rolling.current) {
      if (animation.playState === "paused") animation.cancel();
    }
    held.current = false;
    const element = bar.current;
    const times = motionTimes(element);
    if (times === null || element === null || (gate === "open" && !pageClear())) return;
    if (spoken.current.held) speak();
    const running = playDuel(element, motion.marginFrom, margin, times);
    const count = (target: HTMLElement | null | undefined, from: number) => {
      if (target === null || target === undefined) return null;
      const counted = countLive(target, from, Number(target.dataset.value), whole, times.uiFast);
      if (counted !== null) running.push(counted);
      return counted;
    };
    const figure = (side: string) =>
      ends.current?.querySelector<HTMLElement>(`[data-live-end='${side}'] [data-live-number]`);
    const counts = [
      count(points.current?.querySelector<HTMLElement>("[data-live-number]"), motion.rivalNetFrom),
      count(figure("member"), motion.memberNetFrom),
      count(figure("rival"), motion.rivalNetFrom),
    ].filter((counted) => counted !== null);
    if (motion.marginFrom !== margin) {
      // The line changes as the figures land; the word pops where it changed.
      const turn = (spoken.current.turn += 1);
      spoken.current.held = true;
      spoken.current.from = motion.marginFrom;
      say(copy.status[duelStatus(motion.marginFrom)], signedWhole(motion.marginFrom, locale));
      const land = (pop: boolean) => {
        if (spoken.current.turn !== turn) return;
        speak();
        const target = status.current;
        if (!pop || !motion.statusChanged || target === null || !pageClear()) return;
        rolling.current.push(
          target.animate(MODEL_POP, { duration: times.data, easing: LIVE_EASE }),
        );
      };
      // Landed when every figure has; one stopped (another read, another rival) stops it.
      Promise.all(counts.map((counted) => counted.finished)).then(
        () => land(true),
        () => land(false),
      );
    }
    if (gate === "wait") {
      for (const animation of running) animation.pause();
      held.current = true;
    }
    rolling.current = running;
    // Played once per plan; the figures and the margin are read as they stand then.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [token, gate, shown]);
  // A roll held for a page that never showed it ends with the part.
  useLayoutEffect(
    () => () => {
      if (!held.current) return;
      for (const animation of rolling.current) animation.cancel();
    },
    [],
  );
  return (
    <section
      className={styles.rival}
      aria-labelledby={`${id}-label`}
      data-live-rival
      data-zone="live-rival"
    >
      <div className={styles.rivalHead}>
        <label className={styles.rivalLabel} id={`${id}-label`} htmlFor={`${id}-select`}>
          {label}
        </label>
        {rival.opponent ? <span className={styles.badge}>{copy.h2h}</span> : null}
        <select
          id={`${id}-select`}
          className={styles.select}
          value={rival.entryId ?? ""}
          onChange={(event) => rival.onSelect(Number(event.currentTarget.value))}
        >
          {rival.entryId === null ? <option value="" disabled /> : null}
          {rival.choices.map((choice) => (
            <option key={choice.entryId} value={choice.entryId}>
              {choice.name}
            </option>
          ))}
        </select>
        {/* While the next rival is read, the last one's points keep their room, out of sight. */}
        {rival.board !== null || rivalNet !== null ? (
          <span
            ref={points}
            className={styles.rivalPoints}
            data-live-rival-net
            data-pending={rival.board === null || undefined}
            aria-hidden={rival.board === null || undefined}
          >
            <LiveNumber value={rival.board?.net ?? rivalNet ?? 0} format={whole} />
          </span>
        ) : null}
      </div>
      {duel !== null && rivalNet !== null ? (
        <div
          className={styles.duel}
          data-pending={pending !== null || undefined}
          aria-hidden={pending !== null || undefined}
        >
          <p className={styles.status}>
            <strong ref={status} data-live-status="" />
            {" · "}
            {copy.margin} <span ref={gap} className={styles.figure} data-live-margin="" />
          </p>
          <DuelBar ref={bar} margin={margin} />
          <p ref={ends} className={styles.ends}>
            <span className={styles.endMember} data-live-end="member">
              {own ? copy.you : team} <LiveNumber value={net} format={whole} />
            </span>
            <span className={styles.endRival} data-live-end="rival">
              <LiveNumber value={rivalNet} format={whole} /> {rival.name}
            </span>
          </p>
          <dl className={styles.duelCells}>
            <div>
              <dt>{copy.playersLeft}</dt>
              <dd>
                {wholePoints(duel.left.member, locale)} · {wholePoints(duel.left.rival, locale)}
              </dd>
            </div>
            {totalGap !== null ? (
              <div>
                <dt>{copy.totalGap}</dt>
                <dd>{signedWhole(totalGap, locale)}</dd>
              </div>
            ) : null}
          </dl>
        </div>
      ) : null}
    </section>
  );
}

export function SwingList({
  title,
  swings,
  side,
}: {
  title: string;
  swings: readonly DuelSwing[];
  side: "member" | "rival";
}) {
  const { locale, messages } = useLanguage();
  const id = useId();
  return (
    <section className={styles.swings} aria-labelledby={id}>
      <h3 className={styles.swingsTitle} id={id}>
        {title}
      </h3>
      {swings.length === 0 ? <p className={styles.none}>–</p> : null}
      <ul className={styles.swingList}>
        {swings.map((swing) => {
          const gain = side === "member" ? swing.swing : -swing.swing;
          const multiplier = side === "member" ? swing.member : swing.rival;
          return (
            <li key={swing.elementId} className={styles.swing}>
              <ClubShirt
                code={swing.row.code}
                name={swing.row.fullName}
                keeper={swing.row.position === "GK"}
                size="small"
              />
              <span className={styles.name}>{swing.row.name}</span>
              {multiplier >= 2 ? (
                <span className={styles.armband}>
                  {messages.leagueMembers.captainMark}
                  <span className={styles.times}> ×{multiplier}</span>
                </span>
              ) : null}
              <span className={styles.swingValue}>{signedWhole(gain, locale)}</span>
            </li>
          );
        })}
      </ul>
    </section>
  );
}

export const RivalBlock = memo(RivalBlockPart);
