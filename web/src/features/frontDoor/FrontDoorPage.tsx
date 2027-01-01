import { Link } from "react-router";

import { ChevronIcon } from "../../design/shell/icons";
import { useLanguage } from "../../i18n/context";
import { GAMES_ADDRESS, OPTIMIZER_ADDRESS } from "../../lib/leagueAddresses";
import { GAMES_COPY } from "../games/gamesCopy";
import { FRONT_DOOR_COPY, GAMES_NAME, OPTIMIZER_NAME } from "./frontDoorCopy";
import styles from "./FrontDoorPage.module.css";

/**
 * The words both doors carry above their name, the same in both languages. They are written
 * in capitals and not raised by the stylesheet, which in Turkish would dot every I.
 */
const LEAGUE_NAME = "FANTASY PREMIER LEAGUE";

/**
 * A starting eleven on the optimizer's pitch, attacking to the right: the keeper, four at
 * the back, three in the middle and three up front, in the drawing's own units.
 */
const ELEVEN: readonly (readonly [x: number, y: number])[] = [
  [24, 60],
  [84, 18],
  [84, 46],
  [84, 74],
  [84, 102],
  [158, 28],
  [158, 60],
  [158, 92],
  [236, 24],
  [236, 96],
];

/** The captain, the eleventh, who leads the line and wears the badge. */
const CAPTAIN = [236, 60] as const;

/** The optimizer door's picture: a pitch seen from above with an eleven on it. */
function PitchArt() {
  return (
    <svg className={styles.pitch} viewBox="0 0 320 120" aria-hidden="true" focusable="false">
      <g className={styles.lines}>
        <rect x="4" y="4" width="312" height="112" rx="2" />
        <path d="M160 4v112" />
        <circle cx="160" cy="60" r="24" />
        <rect x="4" y="28" width="38" height="64" />
        <rect x="278" y="28" width="38" height="64" />
      </g>
      {/* The pass that finds the captain. */}
      <path className={styles.pass} d="M158 92 Q200 96 228 66" />
      {ELEVEN.map(([x, y]) => (
        <circle key={`${x}-${y}`} className={styles.player} cx={x} cy={y} r="7" />
      ))}
      <g className={styles.captain}>
        <circle cx={CAPTAIN[0]} cy={CAPTAIN[1]} r="11" />
        <text x={CAPTAIN[0]} y={CAPTAIN[1] + 5} textAnchor="middle">
          C
        </text>
      </g>
    </svg>
  );
}

/**
 * The site's first page: two doors, and nothing else to decide. The first opens the
 * optimizer at its league number, the second the games, which ask for no league. Each door
 * is one link, so a tap anywhere on it goes through; the link is named after the door's
 * button and its full name, and described by its sentence.
 */
export function FrontDoorPage() {
  const { language } = useLanguage();
  const copy = FRONT_DOOR_COPY[language];
  const games = GAMES_COPY[language];
  const tiles: readonly (readonly [mark: string, name: string])[] = [
    ["?", games.quizName],
    ["C", games.captainName],
    ["92", games.historyName],
    ["11", games.pointsName],
  ];
  return (
    <section className={styles.page} aria-labelledby="front-door-title" data-no-match-scene="">
      <h1 id="front-door-title" className="visually-hidden">
        {copy.title}
      </h1>
      <div className={styles.doors}>
        <Link
          to={OPTIMIZER_ADDRESS}
          className={`${styles.door} ${styles.optimizer}`}
          aria-label={`${copy.optimizerGo}: ${OPTIMIZER_NAME}`}
          aria-describedby="front-door-optimizer-line"
          data-door="optimizer"
        >
          <PitchArt />
          <span className={styles.words}>
            <span className={styles.kicker}>{LEAGUE_NAME}</span>
            <span className={styles.name}>OPTIMIZER</span>
            <span id="front-door-optimizer-line" className={styles.line}>
              {copy.optimizerLine}
            </span>
            <span className={styles.go}>
              {copy.optimizerGo}
              <ChevronIcon direction="right" />
            </span>
          </span>
        </Link>
        <span className={styles.pick} aria-hidden="true">
          {copy.pick}
        </span>
        <Link
          to={GAMES_ADDRESS}
          className={`${styles.door} ${styles.games}`}
          aria-label={`${copy.gamesGo}: ${GAMES_NAME}`}
          aria-describedby="front-door-games-line"
          data-door="games"
        >
          <span className={styles.tiles} aria-hidden="true">
            {tiles.map(([mark, name]) => (
              <span key={mark} className={styles.tile}>
                <b>{mark}</b>
                {name}
              </span>
            ))}
          </span>
          <span className={styles.words}>
            <span className={styles.kicker}>{LEAGUE_NAME}</span>
            <span className={styles.name}>GAMES</span>
            <span id="front-door-games-line" className={styles.line}>
              {copy.gamesLine}
            </span>
            <span className={styles.go}>
              {copy.gamesGo}
              <ChevronIcon direction="right" />
            </span>
          </span>
        </Link>
      </div>
    </section>
  );
}
