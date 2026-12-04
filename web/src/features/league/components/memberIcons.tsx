/*
 * The member page's few icons, inline as in the approved artboards. Every one is hidden
 * from assistive technology: the words beside it (ÇIKAN, GİREN, the disclosure) carry the
 * meaning, so colour and shape are never the only signal.
 */

const STROKE = {
  fill: "none",
  stroke: "currentColor",
  strokeLinecap: "round",
  strokeLinejoin: "round",
} as const;

/** The board's arrow: down for the player going out, up for the one coming in. */
export function BoardArrow({ direction }: { direction: "up" | "down" }) {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 14 14"
      aria-hidden="true"
      focusable="false"
      strokeWidth={2}
      {...STROKE}
    >
      {direction === "down" ? (
        <path d="M7 1.5v11M2.5 8l4.5 4.5L11.5 8" />
      ) : (
        <path d="M7 12.5v-11M2.5 6L7 1.5 11.5 6" />
      )}
    </svg>
  );
}

/** A disclosure's chevron, turned by the stylesheet when the section opens. */
export function DisclosureIcon({ className }: { className?: string }) {
  return (
    <svg
      className={className}
      width="14"
      height="14"
      viewBox="0 0 14 14"
      aria-hidden="true"
      focusable="false"
      strokeWidth={1.6}
      {...STROKE}
    >
      <path d="M5 2.5L9.5 7 5 11.5" />
    </svg>
  );
}

/** A move up or down: the league table's rank arrow, and Lig Röntgeni's change in a count. */
export function MoveArrow({ direction }: { direction: "up" | "down" }) {
  return (
    <svg
      width="12"
      height="12"
      viewBox="0 0 12 12"
      fill="none"
      stroke="currentColor"
      strokeWidth={1.8}
      strokeLinecap="square"
      aria-hidden="true"
      focusable="false"
    >
      <path
        d={direction === "up" ? "M6 10.5V2M2.5 5.5L6 2l3.5 3.5" : "M6 1.5V10M2.5 6.5L6 10l3.5-3.5"}
      />
    </svg>
  );
}

/** An arrow out of the page, beside a link that opens the game in a new tab. */
export function ExternalIcon() {
  return (
    <svg
      width="14"
      height="14"
      viewBox="0 0 14 14"
      aria-hidden="true"
      focusable="false"
      strokeWidth={1.8}
      {...STROKE}
    >
      <path d="M5.5 2.5h6v6M11.5 2.5L3 11" />
    </svg>
  );
}
