/**
 * The shirts the pitch draws: each club's body colour and sleeve colour by its three
 * letters, with a stripe colour for the clubs known by their stripes. The twenty clubs are
 * the 2026-27 season's. A goalkeeper wears yellow whatever his club, so the keeper reads at a
 * glance. The shirts are decoration: every player's name is printed under his, and his club
 * is said to assistive technology.
 */
export interface Kit {
  body: string;
  sleeve: string;
  /** Vertical stripes over the body, for the clubs that wear them. */
  stripe?: string;
}

export const KITS: Readonly<Record<string, Kit>> = {
  ARS: { body: "#e2001a", sleeve: "#ffffff" },
  AVL: { body: "#670e36", sleeve: "#95bfe5" },
  BOU: { body: "#d71920", sleeve: "#111111", stripe: "#111111" },
  BRE: { body: "#e30613", sleeve: "#e30613", stripe: "#ffffff" },
  BHA: { body: "#0057b8", sleeve: "#0057b8", stripe: "#ffffff" },
  CHE: { body: "#1746a2", sleeve: "#1746a2" },
  COV: { body: "#6cbfe8", sleeve: "#ffffff" },
  CRY: { body: "#1b458f", sleeve: "#1b458f", stripe: "#c4122e" },
  EVE: { body: "#003399", sleeve: "#003399" },
  FUL: { body: "#ffffff", sleeve: "#111111" },
  HUL: { body: "#f5a12d", sleeve: "#111111", stripe: "#111111" },
  IPS: { body: "#3a64a3", sleeve: "#ffffff" },
  LEE: { body: "#ffffff", sleeve: "#ffcd00" },
  LIV: { body: "#c8102e", sleeve: "#c8102e" },
  MCI: { body: "#6cabdd", sleeve: "#6cabdd" },
  MUN: { body: "#da291c", sleeve: "#da291c" },
  NEW: { body: "#ffffff", sleeve: "#241f20", stripe: "#241f20" },
  NFO: { body: "#dd0000", sleeve: "#dd0000" },
  TOT: { body: "#ffffff", sleeve: "#132257" },
  SUN: { body: "#eb172b", sleeve: "#eb172b", stripe: "#ffffff" },
};

/** What every goalkeeper wears. */
export const KEEPER_KIT: Kit = { body: "#f2c400", sleeve: "#f2c400" };

/** A club the table does not know is drawn in a plain grey shirt. */
export const PLAIN_KIT: Kit = { body: "#8a8f8c", sleeve: "#8a8f8c" };

/** The shirt a player wears: the keeper's yellow in goal, his club's otherwise. */
export function kitOf(club: string, keeper: boolean): Kit {
  if (keeper) return KEEPER_KIT;
  return KITS[club] ?? PLAIN_KIT;
}
