import { type BoardMoment } from "../boardMoments";
import { ASSIST_SHOUT, GOAL_SHOUT } from "../goalMomentTiming";
import type { LiveMoment } from "../liveMoments";
import type { Position } from "../weekLive";

export const COPY = {
  tr: {
    shout: { goal: GOAL_SHOUT.tr, assist: ASSIST_SHOUT.tr },
    goal: "Gol",
    assist: "Asist",
    card: "Kart",
    substitution: "Değişiklik",
    out: "Çıkan",
    in: "Giren",
    bench: "Yedekte",
    close: "Kapat",
    positions: { GK: "Kaleci", DEF: "Defans", MID: "Orta saha", FWD: "Forvet" },
    points: (value: string) => `${value} puan`,
  },
  en: {
    shout: { goal: GOAL_SHOUT.en, assist: ASSIST_SHOUT.en },
    goal: "Goal",
    assist: "Assist",
    card: "Card",
    substitution: "Substitution",
    out: "Out",
    in: "In",
    bench: "On Bench",
    close: "Close",
    positions: { GK: "Goalkeeper", DEF: "Defender", MID: "Midfielder", FWD: "Forward" },
    points: (value: string) => `${value} points`,
  },
} satisfies Record<
  "tr" | "en",
  {
    shout: { goal: string; assist: string };
    goal: string;
    assist: string;
    card: string;
    substitution: string;
    out: string;
    in: string;
    bench: string;
    close: string;
    positions: Record<Position, string>;
    points: (value: string) => string;
  }
>;

export type Copy = (typeof COPY)["tr"];

export const signed = (value: number, locale: string) =>
  `${value > 0 ? "+" : ""}${value.toLocaleString(locale)}`;

export function word(moment: LiveMoment, copy: Copy): string {
  const name =
    moment.kind === "goal" ? copy.goal : moment.kind === "assist" ? copy.assist : copy.card;
  // Two goals of one player in one read are one moment: "Gol ×2".
  return moment.count > 1 ? `${name} ×${moment.count}` : name;
}

/** A big goal's or assist's shout; nothing for any other moment. */
export function shouted(moment: LiveMoment, copy: Copy): string | null {
  if (moment.size !== "big" || moment.kind === "card") return null;
  return copy.shout[moment.kind];
}

export function announcement(moment: BoardMoment, copy: Copy, locale: string): string {
  if (moment.kind === "substitution") {
    return `${copy.substitution}: ${copy.out} ${moment.out}, ${copy.in} ${moment.in}`;
  }
  const parts = [`${word(moment, copy)}: ${moment.name}`];
  if (moment.multiplier === 0) parts.push(copy.bench);
  else if (moment.points !== null) parts.push(copy.points(signed(moment.points, locale)));
  return parts.join(", ");
}

export function lineText(moment: LiveMoment, copy: Copy, locale: string): string {
  const parts = [word(moment, copy), moment.name];
  if (moment.multiplier !== 0 && moment.points !== null) parts.push(signed(moment.points, locale));
  return parts.join(" · ");
}
