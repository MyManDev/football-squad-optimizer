/**
 * What a LIVE row says in words: the line under the player's name, and the name a screen
 * reader gives the row. Display only: every number comes scored from the board.
 */

import type { Messages } from "../../../i18n/messages";
import { rowPoints, type LiveRow, type LiveScore } from "./liveBoard";
import { kickoffShort, wholePoints } from "./liveFormat";

/**
 * The opponent, then the kickoff before the match or the minutes once it has started. A
 * double week read without event detail has no minutes per match, and the week's minutes are
 * not one match's, so its fixture shows its kickoff before it and no minutes after.
 */
export function subLine(row: LiveRow, copy: Messages["live"], locale: string): string {
  if (row.fact === "noMatch" || row.fixture === null) return copy.noMatch;
  const line = scoreLine(row, copy, locale);
  if (line !== null) {
    return [scoreText(line.score, locale), line.minute ?? line.tail]
      .filter((part): part is string => part !== null)
      .join(" · ");
  }
  const time = row.fact === "didNotPlay" ? copy.didNotPlay : when(row, copy, locale);
  return [row.fixture.opponent, time].filter((part): part is string => part !== null).join(" · ");
}

/**
 * A started match as its row names it: the score, then the match minute while it is played,
 * or after the final whistle what the line said before (his minutes, or Oynamadı). Null where
 * the read named no matches or the match has not started: the line is then as it was.
 */
export interface ScoreLine {
  score: LiveScore;
  minute: string | null;
  tail: string | null;
}

export function scoreLine(row: LiveRow, copy: Messages["live"], locale: string): ScoreLine | null {
  const score = row.fact === "noMatch" ? null : (row.fixture?.score ?? null);
  if (score === null) return null;
  if (score.minute !== null) {
    return { score, minute: copy.matchMinute(wholePoints(score.minute, locale)), tail: null };
  }
  return {
    score,
    minute: null,
    tail: row.fact === "didNotPlay" ? copy.didNotPlay : when(row, copy, locale),
  };
}

/** Both clubs and the score, home first: "CHE 0-1 AVL". */
export function scoreText(score: LiveScore, locale: string): string {
  const home = wholePoints(score.homeGoals, locale);
  const away = wholePoints(score.awayGoals, locale);
  return `${score.home} ${home}-${away} ${score.away}`;
}

/** The kickoff before the match, or the minutes once it has started; null where neither is known. */
function when(row: LiveRow, copy: Messages["live"], locale: string): string | null {
  const fixture = row.fixture;
  if (fixture === null) return null;
  const minutes = fixture.minutes ?? (row.fixtures.length === 1 ? row.minutes : null);
  if (fixture.phase === "upcoming" && (minutes ?? 0) === 0) {
    return fixture.kickoff === null ? null : kickoffShort(fixture.kickoff, locale);
  }
  return minutes === null ? null : copy.minutes(wholePoints(minutes, locale));
}

/**
 * What a pick's row says to a screen reader: name, role, group, its match (the opponent, the
 * kickoff or the minutes, as the line under the name shows), points, events and state.
 */
export function rowLabel(row: LiveRow, copy: Messages, locale: string): string {
  const live = copy.live;
  const roles: string[] = [];
  if (row.armband === "captain") {
    roles.push(
      row.multiplier >= 2
        ? `${copy.leagueMembers.captainLabel} ×${row.multiplier}`
        : copy.leagueMembers.captainLabel,
    );
  } else if (row.armband === "vice") {
    roles.push(copy.leagueMembers.viceCaptainLabel);
  }
  if (row.autosub !== null) {
    roles.push(row.autosub === "in" ? copy.leagueMembers.in : copy.leagueMembers.out);
  }
  // A pick the scorer does not count brings the member nothing: none of its events or its
  // state is told (the owner's word of 2026-11-11); under the bench boost the bench counts.
  const events = row.counted
    ? [
        row.goals > 0 ? `${live.goal} ${wholePoints(row.goals, locale)}` : null,
        row.assists > 0 ? `${live.assist} ${wholePoints(row.assists, locale)}` : null,
        row.card ? live.card : null,
      ]
    : [];
  const state =
    row.fact === "noMatch"
      ? live.noMatch
      : row.fact === "didNotPlay"
        ? live.didNotPlay
        : !row.counted
          ? null
          : row.state === "up"
            ? live.doingWell
            : row.state === "down"
              ? live.struggling
              : null;
  // Oynamadı and Maç yok are the row's state, said below, not its match.
  const line = scoreLine(row, live, locale);
  const match =
    row.fact === "noMatch" || row.fixture === null
      ? []
      : line !== null
        ? [
            row.fixture.opponent,
            scoreText(line.score, locale),
            line.score.minute !== null
              ? live.matchMinuteSpoken(wholePoints(line.score.minute, locale))
              : row.fact === "didNotPlay"
                ? null
                : when(row, live, locale),
          ]
        : [row.fixture.opponent, row.fact === "didNotPlay" ? null : when(row, live, locale)];
  return [
    row.name,
    ...roles,
    live.groups[row.group],
    ...match,
    row.started ? live.points(wholePoints(rowPoints(row), locale)) : null,
    ...events,
    state,
  ]
    .filter((part): part is string => part !== null)
    .join(", ");
}
