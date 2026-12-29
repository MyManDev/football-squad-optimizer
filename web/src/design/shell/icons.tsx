import type { ReactNode } from "react";

import type { NavKey } from "./nav";

/*
 * The shell's icons, drawn inline as in the approved artboards: 18 px strokes in the
 * current text colour, hidden from assistive technology because every control that shows
 * one also carries its words. No icon library.
 */

const STROKE = {
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.6,
  strokeLinecap: "round",
  strokeLinejoin: "round",
} as const;

const NAV_PATHS: Record<NavKey, ReactNode> = {
  vsSquadopt: <path d="M2 4.5l3.5 9 3.5-9M10.5 13.5h3.5a2 2 0 0 0 0-4h-1.5a2 2 0 0 1 0-4H16" />,
  findLeague: (
    <>
      <circle cx="7.5" cy="7.5" r="5" />
      <path d="M11.2 11.2l4.3 4.3" />
    </>
  ),
  thisWeek: <path d="M5.5 2.5v12M2.5 11.5l3 3 3-3M12.5 15.5v-12M9.5 6.5l3-3 3 3" />,
  // A dot with two arcs either side: the live broadcast.
  live: (
    <>
      <circle cx="9" cy="9" r="1.8" />
      <path d="M5.8 5.8a4.5 4.5 0 0 0 0 6.4M12.2 5.8a4.5 4.5 0 0 1 0 6.4" />
      <path d="M3.4 3.4a7.9 7.9 0 0 0 0 11.2M14.6 3.4a7.9 7.9 0 0 1 0 11.2" />
    </>
  ),
  league: <path d="M2 15.5h14M3 15.5v-5h4v5M7 15.5v-9h4v9M11 15.5V12h4v3.5" />,
  // A plate with a spine and three ribs: the league seen through.
  xray: (
    <>
      <rect x="3" y="2.5" width="12" height="13" rx="2" />
      <path d="M9 5v8M6.5 6.5h5M5.5 9h7M6.5 11.5h5" />
    </>
  ),
  // A player beside the lines of a list.
  players: (
    <>
      <circle cx="5.5" cy="6" r="2.5" />
      <path d="M1.5 14.5a4 4 0 0 1 8 0M12 5h4M12 9h4M12 13h4" />
    </>
  ),
  llmopt: (
    <>
      <path d="M14 3.5H4a1.5 1.5 0 0 0-1.5 1.5v6.5A1.5 1.5 0 0 0 4 13h1v2.5L8.5 13H14a1.5 1.5 0 0 0 1.5-1.5V5A1.5 1.5 0 0 0 14 3.5Z" />
      <path d="M6 7h6M6 9.5h4" />
    </>
  ),
  duel: (
    <>
      <circle cx="5.5" cy="9" r="3" />
      <circle cx="12.5" cy="9" r="3" />
    </>
  ),
  chips: (
    <>
      <circle cx="9" cy="9" r="6.5" />
      <circle cx="9" cy="9" r="2.5" />
    </>
  ),
  history: (
    <>
      <circle cx="9" cy="9" r="6.5" />
      <path d="M9 5.5V9l2.5 1.5" />
    </>
  ),
  fixtures: (
    <>
      <rect x="2.5" y="3.5" width="13" height="12" rx="1.5" />
      <path d="M2.5 7.5h13M6 2v3M12 2v3" />
    </>
  ),
  // A game controller: a direction pad on the left, two buttons on the right.
  games: (
    <>
      <rect x="1.5" y="5" width="15" height="8.5" rx="4" />
      <path d="M5.5 7.7v3.1M3.95 9.25h3.1M11.4 10.2h.01M13.6 8.3h.01" />
    </>
  ),
  contribute: (
    <>
      <path d="M3 15l.8-3.6 7.8-7.8a1.4 1.4 0 0 1 2 0l.8.8a1.4 1.4 0 0 1 0 2l-7.8 7.8z" />
      <path d="M10.2 5l2.8 2.8" />
    </>
  ),
};

export function NavIcon({ name, className }: { name: NavKey; className?: string }) {
  return (
    <svg
      className={className}
      width="18"
      height="18"
      viewBox="0 0 18 18"
      aria-hidden="true"
      focusable="false"
      {...STROKE}
    >
      {NAV_PATHS[name]}
    </svg>
  );
}

/** Two stacked bars, red over green, like the fourth official's board. */
export function BrandMark({ className, small }: { className?: string; small?: boolean }) {
  return small ? (
    <svg className={className} width="14" height="18" viewBox="0 0 14 18" aria-hidden="true">
      <rect x="0" y="0" width="14" height="8" rx="1.5" data-bar="out" />
      <rect x="0" y="10" width="14" height="8" rx="1.5" data-bar="in" />
    </svg>
  ) : (
    <svg className={className} width="16" height="20" viewBox="0 0 16 20" aria-hidden="true">
      <rect x="0" y="0" width="16" height="9" rx="2" data-bar="out" />
      <rect x="0" y="11" width="16" height="9" rx="2" data-bar="in" />
    </svg>
  );
}

export function ChevronIcon({ direction }: { direction: "left" | "right" }) {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 18 18"
      aria-hidden="true"
      focusable="false"
      {...STROKE}
    >
      <path
        strokeWidth={1.8}
        d={direction === "left" ? "M11 4.5L6.5 9l4.5 4.5" : "M7 4.5L11.5 9 7 13.5"}
      />
    </svg>
  );
}

export function MenuIcon() {
  return (
    <svg
      width="20"
      height="20"
      viewBox="0 0 20 20"
      aria-hidden="true"
      focusable="false"
      {...STROKE}
    >
      <path strokeWidth={1.8} d="M3 5.5h14M3 10h14M3 14.5h14" />
    </svg>
  );
}

export function CloseIcon() {
  return (
    <svg
      width="20"
      height="20"
      viewBox="0 0 20 20"
      aria-hidden="true"
      focusable="false"
      {...STROKE}
    >
      <path strokeWidth={1.8} d="M5 5l10 10M15 5L5 15" />
    </svg>
  );
}

/** A head and shoulders: who the visitor said they are. */
export function PersonIcon() {
  return (
    <svg
      width="18"
      height="18"
      viewBox="0 0 18 18"
      aria-hidden="true"
      focusable="false"
      {...STROKE}
    >
      <circle cx="9" cy="6" r="3" />
      <path d="M3 15.5c.8-3 3.2-4.5 6-4.5s5.2 1.5 6 4.5" />
    </svg>
  );
}

/** A calendar page: the phone bar's way to the fixtures. */
export function CalendarIcon() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 16 16"
      aria-hidden="true"
      focusable="false"
      {...STROKE}
    >
      <path strokeWidth={1.5} d="M2 6.5h12M5.5 1.5v3M10.5 1.5v3" />
      <rect strokeWidth={1.5} x="2" y="3" width="12" height="11" rx="1.5" />
    </svg>
  );
}

/** A sun: the day palette. */
export function SunIcon() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 16 16"
      aria-hidden="true"
      focusable="false"
      {...STROKE}
    >
      <circle strokeWidth={1.5} cx="8" cy="8" r="3" />
      <path
        strokeWidth={1.5}
        d="M8 1.5v1.5M8 13v1.5M1.5 8H3M13 8h1.5M3.4 3.4l1.1 1.1M11.5 11.5l1.1 1.1M3.4 12.6l1.1-1.1M11.5 4.5l1.1-1.1"
      />
    </svg>
  );
}

/** A crescent moon: the night palette. */
export function MoonIcon() {
  return (
    <svg
      width="16"
      height="16"
      viewBox="0 0 16 16"
      aria-hidden="true"
      focusable="false"
      {...STROKE}
    >
      <path strokeWidth={1.5} d="M13.5 9.5A5.5 5.5 0 1 1 6.5 2.5a4.5 4.5 0 0 0 7 7z" />
    </svg>
  );
}
