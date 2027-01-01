import type { CSSProperties, Ref } from "react";

import { kitOf, type Kit } from "./kits";
import { isTopScorer, shownPoints } from "./scoring";
import type { Squad } from "./squadBank";
import type { SquadPointsCopy } from "./squadPointsCopy";
import styles from "./Pitch.module.css";
import { POSITIONS } from "./squadRules";

/** A shirt in a club's colours: the body, its stripes where the club wears them, the sleeves. */
function Shirt({ kit }: { kit: Kit }) {
  return (
    <svg className={styles.kit} viewBox="0 0 48 44" aria-hidden="true" focusable="false">
      <path d="M14 2 4 8 0 19l8 4 3-6v25h26V17l3 6 8-4L44 8 34 2c-2 5-18 5-20 0Z" fill={kit.body} />
      {kit.stripe !== undefined ? (
        <path d="M14 7h4v35h-4ZM22 7h4v35h-4ZM30 7h4v35h-4Z" fill={kit.stripe} />
      ) : null}
      <path d="M4 8 0 19l8 4 3-6ZM44 8l4 11-8 4-3-6Z" fill={kit.sleeve} />
      <path d="M14 2c2 5 18 5 20 0" fill="none" stroke="rgba(255,255,255,.75)" strokeWidth="2" />
      <path
        d="M14 2 4 8 0 19l8 4 3-6v25h26V17l3 6 8-4L44 8 34 2c-2 5-18 5-20 0Z"
        fill="none"
        stroke="rgba(0,0,0,.35)"
        strokeWidth="1.2"
      />
    </svg>
  );
}

/** Where a match was played, as a picture: a house for home, a plane for away. */
function Venue({ home }: { home: boolean }) {
  return (
    <svg className={styles.venue} viewBox="0 0 24 24" aria-hidden="true" focusable="false">
      {home ? (
        <path d="M12 3 2 12h3v9h5v-6h4v6h5v-9h3Z" />
      ) : (
        <path d="M21 16v-2l-8-5V3.5a1.5 1.5 0 0 0-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5Z" />
      )}
    </svg>
  );
}

/**
 * A squad on its pitch: the gameweek and the formation at the top, then the eleven in their
 * rows, forwards first and the goalkeeper last, each as a shirt with his name under it, the
 * club his club met that gameweek under the name (after a house where the match was at home
 * and a plane where it was away), and the captain marked. Once the guess is locked every shirt carries its points, the captain's doubled, and
 * the squad's most is lit. A name too long for its place is cut on the page and whole to
 * assistive technology, which also hears each player's club.
 */
export function Pitch({
  squad,
  open,
  number,
  total,
  head,
  copy,
}: {
  squad: Squad;
  /** The guess is locked: the points show. */
  open: boolean;
  /** The squad's number in the round, and the round's size. */
  number: number;
  total: number;
  /** The pitch's first line, which takes focus when the squad is shown. */
  head: Ref<HTMLParagraphElement>;
  copy: SquadPointsCopy;
}) {
  return (
    <section className={styles.grass} aria-label={copy.squadLabel}>
      <span className={styles.half} aria-hidden="true" />
      <span className={styles.circle} aria-hidden="true" />
      <span className={styles.area} aria-hidden="true" />
      <span className={styles.goalArea} aria-hidden="true" />
      <p ref={head} tabIndex={-1} className={styles.phead} data-squad={squad.id}>
        <span className="visually-hidden">{copy.squadOf(number, total)}. </span>
        <span className={styles.weekTag}>{copy.gameweek(squad.gw)}</span>
        <span className={styles.chip}>
          <span className="visually-hidden">{copy.formation(squad.formation)}</span>
          <span aria-hidden="true">{squad.formation}</span>
        </span>
      </p>
      {POSITIONS.map((pos) => (
        <ul key={pos} className={styles.row} aria-label={copy.rows[pos]}>
          {squad.players.map((player, place) => {
            if (player.pos !== pos) return null;
            const captain = place === squad.captain;
            const points = shownPoints(squad, place);
            return (
              <li
                key={place}
                data-player={place}
                data-top={open && isTopScorer(squad, place) ? "" : undefined}
              >
                <span className={styles.wear}>
                  <Shirt kit={kitOf(player.club, pos === "GK")} />
                  {captain ? <em aria-hidden="true">{copy.captainLetter}</em> : null}
                  {open ? (
                    <strong aria-hidden="true" style={{ "--i": place } as CSSProperties}>
                      {points}
                    </strong>
                  ) : null}
                </span>
                <b className={styles.plate}>{player.name}</b>
                <span className={styles.opponent} aria-hidden="true" data-versus="">
                  {player.opponents.map(({ club, home }, match) => (
                    <span key={match} data-venue={home ? "home" : "away"}>
                      <Venue home={home} />
                      {club}
                    </span>
                  ))}
                </span>
                <span className="visually-hidden">
                  {`, ${player.club}`}
                  {player.opponents.map(({ club, home }) => `, ${copy.versusSaid(club, home)}`)}
                  {captain ? `, ${copy.captain}` : ""}
                  {open ? `, ${copy.playerPoints(points)}` : ""}
                </span>
              </li>
            );
          })}
        </ul>
      ))}
    </section>
  );
}
