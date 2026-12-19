/**
 * The sentence under each poster's figure. It praises, and it is always true: every line is
 * chosen by the member's own figures, from the best thing they allow to be said to one that
 * holds for anybody.
 */

import type { Language } from "../../../i18n/messages";
import type { HalfTimeMember, HalfTimeReport } from "./report";

/** A week this much over the league's average is worth a sentence. */
const CLEAR_OF_AVERAGE = 3;
/** The week after the hardest one is a comeback from this many more points on. */
const COMEBACK = 12;
/** Places named as a place of honour in a list of the whole league. */
const FRONT = 5;
/** A bench that left this many points has a half of its own. */
const FULL_BENCH = 120;

export interface PosterLines {
  road: string;
  best: string;
  hardest: string;
  captain: string;
  bench: string;
}

const nth = (n: number) => {
  const tens = n % 100;
  const suffix = tens > 10 && tens < 14 ? "th" : (["th", "st", "nd", "rd"][n % 10] ?? "th");
  return `${n}${suffix}`;
};

/** What each line can say, best first in the rules below. */
const SAY = {
  tr: {
    leader: "İlk yarının lideri sensin.",
    climbed: (from: number, to: number) => `${from}. başladın, ${to}. sıraya tırmandın.`,
    led: (weeks: number) => (weeks === 1 ? "Bir hafta liderdin." : `${weeks} hafta liderdin.`),
    podium: (weeks: number) =>
      weeks === 1 ? "Bir hafta ilk üçteydin." : `${weeks} hafta ilk üçteydin.`,
    reached: (place: number) => `${place}. sırayı gördün.`,
    topWeek: "O hafta ligin en iyisi sendin.",
    podiumWeek: "O hafta ligde ilk üçteydin.",
    overAverage: (points: number) => `Lig ortalamasını ${points} puan geçtin.`,
    ownBest: "İlk yarının en güzel haftan buydu.",
    stillLeader: "O hafta bile liderdin.",
    frontAnyway: (place: number) => `Bu puanla bile haftanın ${place}. sırasındaydın.`,
    comeback: (points: number) => `Sonraki hafta ${points} puanla döndün.`,
    behindYou: "Geride kaldı, önün açık.",
    topCaptain: "Ligde kaptanı en iyi seçen sensin.",
    frontCaptain: (place: number) => `Kaptan puanında ligde ${place}. sıradasın.`,
    bigCaptains: (weeks: number) => `${weeks} hafta kaptanın 20 puanı buldu.`,
    anyCaptain: "Kaptanın seni yarı yolda bırakmadı.",
    topBench: "Yedeğini ligde en iyi kullanan sensin.",
    frontBench: "Doğru on biri seçmeyi biliyorsun.",
    fullBench: "Yedeklerin bile puan topladı.",
    anyBench: "Kulüben de sağlamdı.",
  },
  en: {
    leader: "You lead at half-time.",
    climbed: (from: number, to: number) => `You started ${nth(from)} and climbed to ${nth(to)}.`,
    led: (weeks: number) => (weeks === 1 ? "You led for a week." : `You led for ${weeks} weeks.`),
    podium: (weeks: number) =>
      weeks === 1 ? "You had a week in the top three." : `You had ${weeks} weeks in the top three.`,
    reached: (place: number) => `You got as high as ${nth(place)}.`,
    topWeek: "Nobody in the league did better that week.",
    podiumWeek: "You were in the league's top three that week.",
    overAverage: (points: number) => `You beat the league average by ${points} points.`,
    ownBest: "It was the best week of your half.",
    stillLeader: "You led the league even then.",
    frontAnyway: (place: number) => `It was still the week's ${nth(place)} best score.`,
    comeback: (points: number) => `You came back with ${points} the week after.`,
    behindYou: "It is behind you now.",
    topCaptain: "Nobody in the league picked captains better.",
    frontCaptain: (place: number) => `You are ${nth(place)} in the league on captain points.`,
    bigCaptains: (weeks: number) => `Your captain reached 20 points in ${weeks} weeks.`,
    anyCaptain: "Your captains did not let you down.",
    topBench: "Nobody in the league used a bench better.",
    frontBench: "You know how to pick the right eleven.",
    fullBench: "Even your bench scored.",
    anyBench: "Your bench held up too.",
  },
} as const satisfies Record<Language, unknown>;

export function posterLines(
  member: HalfTimeMember,
  gameweeks: HalfTimeReport["gameweeks"],
  language: Language,
): PosterLines {
  const say = SAY[language];
  const places = member.places.filter((place) => place !== null);
  const [first, last] = [places[0]!, places.at(-1)!];
  const weeksIn = (place: number) => places.filter((each) => each <= place).length;
  const { best_week: best, worst_week: hardest, captain, bench } = member;
  const at = gameweeks.indexOf(hardest.gameweek);
  const next = member.points[at + 1] ?? null;

  const road =
    last === 1
      ? say.leader
      : last < first
        ? say.climbed(first, last)
        : weeksIn(1) > 0
          ? say.led(weeksIn(1))
          : weeksIn(3) > 0
            ? say.podium(weeksIn(3))
            : say.reached(Math.min(...places));
  const bestLine =
    best.place === 1
      ? say.topWeek
      : best.place <= 3
        ? say.podiumWeek
        : best.over_average >= CLEAR_OF_AVERAGE
          ? say.overAverage(best.over_average)
          : say.ownBest;
  const hardestLine =
    member.places[at] === 1
      ? say.stillLeader
      : hardest.place <= FRONT
        ? say.frontAnyway(hardest.place)
        : next !== null && next >= hardest.points + COMEBACK
          ? say.comeback(next)
          : say.behindYou;
  const captainLine =
    captain.place === 1
      ? say.topCaptain
      : captain.place <= FRONT
        ? say.frontCaptain(captain.place)
        : captain.big_weeks > 1
          ? say.bigCaptains(captain.big_weeks)
          : say.anyCaptain;
  const benchLine =
    bench.place === 1
      ? say.topBench
      : bench.place <= FRONT
        ? say.frontBench
        : bench.points >= FULL_BENCH
          ? say.fullBench
          : say.anyBench;
  return { road, best: bestLine, hardest: hardestLine, captain: captainLine, bench: benchLine };
}
