/**
 * One member's first half, a poster a figure: where they stand, the road there, the best and
 * the hardest week, the captains, the transfers, the bench, the chips and the sum of it. The
 * posters stand in a strip that is swiped, scrolled or stepped through.
 */

import { useRef, type CSSProperties, type ReactNode } from "react";
import { Link } from "react-router";

import { useLanguage } from "../../../i18n/context";
import { HALF_TIME_ADDRESS } from "../../../lib/leagueAddresses";
import { signedPoints } from "../../../lib/format";
import { HALF_TIME_COPY } from "./copy";
import { posterLines } from "./lines";
import { PlaceChart } from "./PlaceChart";
import { PosterFigure, type PosterPose } from "./PosterFigure";
import type { HalfTimeMember, HalfTimeReport, HalfTimeTransfer } from "./report";
import { SharePoster } from "./SharePoster";
import styles from "./HalfTime.module.css";

const SCREENS = 8;

/** A name's letters, so a long one is set smaller and keeps to its line. */
const fit = (name: string) => ({ "--letters": Math.max(6, name.length) }) as CSSProperties;

function Poster({
  index,
  tone,
  pose,
  children,
}: {
  index: number;
  tone: string;
  pose: PosterPose;
  children: ReactNode;
}) {
  return (
    <li className={styles.poster} data-tone={tone}>
      <div className={styles.face}>
        <PosterFigure pose={pose} />
        <span className={styles.bars} aria-hidden="true">
          {Array.from({ length: SCREENS }, (_, bar) => (
            <span key={bar} data-past={bar <= index || undefined} />
          ))}
        </span>
        {children}
      </div>
    </li>
  );
}

function Transfer({
  title,
  transfer,
  note,
  worst = false,
}: {
  title: string;
  transfer: HalfTimeTransfer;
  note: string;
  worst?: boolean;
}) {
  const { locale } = useLanguage();
  return (
    <section className={worst ? styles.sold : styles.bought}>
      <h2 className={styles.heading}>{title}</h2>
      <p className={styles.big}>{signedPoints(transfer.points, 0, locale)}</p>
      <p className={styles.name} style={fit(transfer.bought)} lang="en">
        {transfer.bought}
      </p>
      <p className={styles.small}>{note}</p>
    </section>
  );
}

export function HalfTimePosters({
  member,
  report,
}: {
  member: HalfTimeMember;
  report: HalfTimeReport;
}) {
  const { language, locale, messages } = useLanguage();
  const copy = HALF_TIME_COPY[language];
  const lines = posterLines(member, report.gameweeks, language);
  const strip = useRef<HTMLOListElement>(null);
  const signed = (points: number) => signedPoints(points, 0, locale);
  const { captain, transfers, bench, chips, best_week: best, worst_week: hardest } = member;
  const places = member.places.filter((place) => place !== null);
  const counted = chips.flatMap((chip) => (chip.points === null ? [] : [chip.points]));
  const sum: [label: string, value: string][] = [
    [copy.sum.place, copy.place(member.place)],
    [copy.sum.points, String(member.total_points)],
    [copy.sum.best, String(best.points)],
    [copy.sum.captains, String(captain.points)],
    [copy.sum.transfer, transfers.best ? signed(transfers.best.points) : "-"],
    [copy.sum.chips, counted.length > 0 ? signed(counted.reduce((a, b) => a + b, 0)) : "-"],
  ];
  const step = (by: 1 | -1) => {
    const list = strip.current;
    const width = list?.firstElementChild?.getBoundingClientRect().width ?? 0;
    list?.scrollBy({ left: by * width });
  };

  return (
    <div className={styles.page}>
      {/* The strip takes focus so that the arrow keys scroll it. */}
      <ol
        className={styles.strip}
        ref={strip}
        // eslint-disable-next-line jsx-a11y/no-noninteractive-tabindex -- a scroller needs it
        tabIndex={0}
        aria-label={copy.posters(member.team_name)}
      >
        <Poster index={0} tone="board" pose="cheer">
          <h1 className={styles.cover}>
            <span className={styles.heading}>{copy.title}</span>
            <span className={styles.team} style={fit(member.team_name)}>
              {member.team_name}
            </span>
          </h1>
          <p className={styles.line}>{member.manager_name}</p>
          <p className={styles.standing}>
            <b>{copy.place(member.place)}</b>
            <span>
              <strong>{member.total_points}</strong>
              {copy.points}
            </span>
          </p>
        </Poster>
        <Poster index={1} tone="paper" pose="sprint">
          <h2 className={styles.heading}>{copy.road}</h2>
          <PlaceChart
            places={member.places}
            field={report.members.length}
            label={copy.roadText(places[0]!, places.at(-1)!, places.length)}
          />
          <p className={styles.shout}>{lines.road}</p>
        </Poster>
        <Poster index={2} tone="lime" pose="strike">
          <h2 className={styles.heading}>{copy.best(best.gameweek)}</h2>
          <p className={styles.giant}>{best.points}</p>
          <div className={styles.foot}>
            <p className={styles.line}>{lines.best}</p>
            <p className={styles.aside}>
              <b>{hardest.points}</b>
              <span>
                {copy.hardest(hardest.gameweek)} {lines.hardest}
              </span>
            </p>
          </div>
        </Poster>
        <Poster index={3} tone="gold" pose="header">
          <h2 className={styles.heading}>{copy.captains}</h2>
          <p className={styles.giant}>{captain.points}</p>
          <p className={styles.line}>{copy.brought}</p>
          <div className={styles.foot}>
            {captain.best ? (
              <>
                <p className={styles.name} style={fit(captain.best.name)} lang="en">
                  {captain.best.name}
                </p>
                <p className={styles.line}>
                  {copy.alone(captain.best.gameweek, captain.best.points)}
                </p>
              </>
            ) : null}
            <p className={styles.ruled}>{lines.captain}</p>
          </div>
        </Poster>
        <Poster index={4} tone="transfers" pose="overhead">
          {transfers.best && transfers.worst ? (
            <>
              <Transfer
                title={transfers.count === 1 ? copy.onlyTransfer : copy.bestTransfer}
                transfer={transfers.best}
                note={copy.stayed(transfers.best.sold, transfers.best.weeks)}
              />
              {transfers.count > 1 ? (
                <Transfer
                  title={copy.worstTransfer}
                  transfer={transfers.worst}
                  note={
                    transfers.worst.points > 0
                      ? copy.evenTheWorst
                      : copy.instead(transfers.worst.sold, transfers.worst.gameweek)
                  }
                  worst
                />
              ) : null}
            </>
          ) : (
            <section className={styles.bought}>
              <h2 className={styles.heading}>{copy.transfers}</h2>
              <p className={styles.big}>0</p>
              <p className={styles.line}>{copy.noTransfer}</p>
            </section>
          )}
        </Poster>
        <Poster index={5} tone="white" pose="dive">
          <h2 className={styles.heading}>{copy.bench}</h2>
          <p className={styles.giant}>{bench.points}</p>
          <p className={styles.line}>{copy.leftOver}</p>
          <div className={styles.foot}>
            <p className={styles.line}>{lines.bench}</p>
            {bench.most ? (
              <p className={styles.ruled}>{copy.most(bench.most.gameweek, bench.most.points)}</p>
            ) : null}
          </div>
        </Poster>
        <Poster index={6} tone="board" pose="sprint">
          <h2 className={styles.heading}>{copy.chips}</h2>
          {chips.length === 0 ? <p className={styles.shout}>{copy.noChip}</p> : null}
          <ul className={styles.rows}>
            {chips.map((chip) => (
              <li key={`${chip.name}-${chip.gameweek}`}>
                <span>
                  <b lang="en">{messages.leagueMembers.chipNames[chip.name] ?? chip.name}</b>
                  {copy.week(chip.gameweek)}
                </span>
                <strong data-loss={(chip.points ?? 0) < 0 || undefined}>
                  {chip.points === null ? "-" : signed(chip.points)}
                </strong>
              </li>
            ))}
          </ul>
        </Poster>
        <Poster index={7} tone="lime" pose="cheer">
          <h2 className={styles.cover}>
            <span className={styles.heading}>{copy.title}</span>
            <span className={styles.team} style={fit(member.team_name)}>
              {member.team_name}
            </span>
          </h2>
          <dl className={styles.sum}>
            {sum.map(([label, value]) => (
              <div key={label}>
                <dt>{label}</dt>
                <dd>{value}</dd>
              </div>
            ))}
          </dl>
          <SharePoster member={member} rows={sum} copy={copy} />
        </Poster>
      </ol>
      <div className={styles.steps}>
        <button type="button" onClick={() => step(-1)} aria-label={copy.previous}>
          <span aria-hidden="true">&lt;</span>
        </button>
        <button type="button" onClick={() => step(1)} aria-label={copy.next}>
          <span aria-hidden="true">&gt;</span>
        </button>
        <Link to={HALF_TIME_ADDRESS}>{copy.another}</Link>
        <Link to={`${HALF_TIME_ADDRESS}#awards`}>{copy.awards}</Link>
      </div>
    </div>
  );
}
