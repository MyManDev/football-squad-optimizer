import styles from "./HalfTime.module.css";

const [WIDTH, HEIGHT, EDGE] = [312, 320, 24];

/** The member's place after each gameweek, the first on top; `label` says the same in words. */
export function PlaceChart({
  places,
  field,
  label,
}: {
  places: readonly (number | null)[];
  /** How many members the league has. */
  field: number;
  label: string;
}) {
  const lowest = Math.max(field, 2);
  const x = (index: number) => EDGE + (index * (WIDTH - 2 * EDGE)) / Math.max(1, places.length - 1);
  const y = (place: number) => EDGE + ((place - 1) * (HEIGHT - 2 * EDGE)) / (lowest - 1);
  const points = places.flatMap((place, index) =>
    place === null ? [] : [{ place, at: [x(index), y(place)] as const }],
  );
  const [start, end] = [points[0]!, points.at(-1)!];
  return (
    <svg className={styles.chart} viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={label}>
      <g className={styles.grid}>
        {[1, Math.ceil(lowest / 3), Math.ceil((2 * lowest) / 3), lowest].map((place) => (
          <path key={place} d={`M0 ${y(place)}H${WIDTH}`} />
        ))}
      </g>
      <polyline className={styles.road} points={points.map(({ at }) => at.join()).join(" ")} />
      <circle className={styles.start} cx={start.at[0]} cy={start.at[1]} r="8" />
      <circle className={styles.end} cx={end.at[0]} cy={end.at[1]} r="22" />
      <text className={styles.endPlace} x={end.at[0]} y={end.at[1] + 9}>
        {end.place}
      </text>
    </svg>
  );
}
