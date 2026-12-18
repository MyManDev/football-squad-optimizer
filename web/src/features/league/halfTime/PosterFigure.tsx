import { figurePaths, POSES } from "../../../design/scene/matchFigures";
import styles from "./HalfTime.module.css";

/** Where each player stands on a sheet of 360 by 640, partly off its edge. */
const PLACES = {
  cheer: "translate(237 329) scale(1.215)",
  strike: "translate(172 297) scale(1.424)",
  header: "translate(228 300) scale(1.446)",
  sprint: "translate(286 482) scale(1.597)",
  overhead: "translate(233 182) scale(1.363)",
  dive: "translate(166 488) scale(1.283)",
} as const;

export type PosterPose = keyof typeof PLACES;

/** One of the site's match players behind a poster's figures: decoration only. */
export function PosterFigure({ pose }: { pose: PosterPose }) {
  const { near, far, seams } = figurePaths(POSES[pose]);
  return (
    <svg
      className={styles.figure}
      viewBox="0 0 360 640"
      preserveAspectRatio="xMidYMid slice"
      aria-hidden="true"
    >
      <g transform={PLACES[pose]}>
        <path className={styles.far} d={far} />
        <path d={near} />
        <path className={styles.seams} d={seams} />
      </g>
    </svg>
  );
}
