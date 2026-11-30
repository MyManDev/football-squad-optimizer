import { Card } from "../../design/components/Card";
import { CountingNumber } from "../../design/CountingNumber";
import { Stat, StatRow } from "../../design/components/Stat";
import { useLanguage } from "../../i18n/context";
import type { LiveWeekScore } from "./officialScoring";
import { LivePlayerActivity } from "./LivePlayerActivity";
import type { PlayerActivity } from "./playerActivity";
import styles from "./MemberLiveScoreCard.module.css";

const COPY = {
  tr: {
    title: (week: number) => `${week}. hafta puanın`,
    forecast: "Tahmin",
    net: "Canlı puan",
    hit: "Transfer cezası",
    matches: "Maçlar",
    bonusDone: "Bonus eklendi",
    bonusPending: "Bonus bekleniyor",
    captain: "Kaptan",
    none: "Yok",
    substitutions: "Otomatik değişiklikler",
    out: "Çıkan",
    incoming: "Giren",
    updated: "Güncellendi",
    refresh: "Yenile",
    refreshing: "Yenileniyor",
  },
  en: {
    title: (week: number) => `Your gameweek ${week} score`,
    forecast: "Forecast",
    net: "Live Points",
    hit: "Transfer Hit",
    matches: "Matches",
    bonusDone: "Bonus Added",
    bonusPending: "Bonus Pending",
    captain: "Captain",
    none: "None",
    substitutions: "Automatic Substitutions",
    out: "Out",
    incoming: "In",
    updated: "Updated",
    refresh: "Refresh",
    refreshing: "Refreshing",
  },
};

/** Display only. The source adapter owns loading; neither score nor refresh is recorded here. */
export function MemberLiveScoreCard({
  entryId = 0,
  brought = 0,
  gameweek,
  score,
  forecast = null,
  names,
  onRefresh,
  refreshing = false,
  activity = null,
  matchesOver,
  pointsFinal = false,
}: {
  /** Whose score it is: each member's figure counts from its own last value. */
  entryId?: number;
  /** What the GOL board's moments that have landed brought to this read's score, while it waits. */
  brought?: number;
  gameweek: number;
  score: LiveWeekScore | null;
  /** What was forecast for the eleven fielded, on the live score's net basis; null unstated. */
  forecast?: number | null;
  /** Names resolved from the same season's element ids. */
  names: ReadonlyMap<number, string>;
  onRefresh?: () => void;
  refreshing?: boolean;
  activity?: PlayerActivity[] | null;
  /**
   * The week's matches that are over at the read's time, by the LIVE page's rule. FPL's
   * `finished` (the score's `fixtures_finished`) waits for the bonus check, so without this
   * the count would stay at zero through a whole match day.
   */
  matchesOver?: number;
  /**
   * FPL has finished every match of the member's clubs this week, their bonus checked: the
   * points are the week's own, no longer live, so the figure takes the plain points label and
   * the bonus reads as added, though another club's match may still be on.
   */
  pointsFinal?: boolean;
}) {
  const { language, locale, messages } = useLanguage();
  const copy = COPY[language];
  if (
    score === null ||
    score.refused ||
    !Number.isInteger(gameweek) ||
    gameweek < 1 ||
    gameweek > 38
  )
    return null;
  const shown = [...score.autosubs.flat(), ...(score.captain === null ? [] : [score.captain])];
  if (shown.some((id) => !names.get(id)?.trim())) return null;
  const time = new Date(score.source_time);
  if (!Number.isFinite(time.valueOf())) return null;
  const integer = (value: number) => value.toLocaleString(locale);
  return (
    <div data-member-live-score>
      <Card
        title={copy.title(gameweek)}
        aside={
          onRefresh && (
            <button
              className={styles.refresh}
              data-live-refresh
              type="button"
              // Kept focusable while it reads, so keyboard focus and a screen reader keep their
              // place: a press then does nothing.
              onClick={() => {
                if (!refreshing) onRefresh();
              }}
              aria-disabled={refreshing || undefined}
            >
              {refreshing ? copy.refreshing : copy.refresh}
            </button>
          )
        }
      >
        <StatRow>
          {forecast === null ? null : (
            <Stat
              label={copy.forecast}
              value={forecast.toLocaleString(locale, { maximumFractionDigits: 1 })}
            />
          )}
          <Stat
            label={pointsFinal ? messages.live.weekPoints : copy.net}
            value={
              // The GOL moment's points run here; the figure counts to each new score.
              <span className={styles.total} data-live-total>
                <CountingNumber
                  countKey={`live-net:${entryId}:${gameweek}`}
                  value={score.net + brought}
                  format={(value) => integer(Math.round(value))}
                />
              </span>
            }
            tone="accent"
          />
          <Stat label={copy.hit} value={integer(score.transfer_cost)} />
          <Stat
            label={copy.matches}
            value={`${integer(matchesOver ?? score.fixtures_finished)} / ${integer(score.fixtures_total)}`}
          />
        </StatRow>
        <p className={styles.bonus}>
          {score.bonus_confirmed || pointsFinal ? copy.bonusDone : copy.bonusPending}
        </p>
        <LivePlayerActivity
          identity={String(gameweek)}
          sourceTime={score.source_time}
          players={activity}
          names={names}
          counted={new Set(score.counted)}
        />
        <dl className={styles.details}>
          <div>
            <dt>{copy.captain}</dt>
            <dd>{score.captain === null ? copy.none : names.get(score.captain)}</dd>
          </div>
          <div>
            <dt>{copy.updated}</dt>
            <dd>
              <time dateTime={score.source_time}>
                {time.toLocaleString(locale, {
                  day: "numeric",
                  month: "short",
                  hour: "2-digit",
                  minute: "2-digit",
                  timeZoneName: "short",
                })}
              </time>
            </dd>
          </div>
        </dl>
        <div className={styles.substitutions}>
          <h3>{copy.substitutions}</h3>
          {score.autosubs.length === 0 ? (
            <p>{copy.none}</p>
          ) : (
            <ul>
              {score.autosubs.map(([out, incoming]) => (
                <li key={`${out}:${incoming}`}>
                  <span>
                    <small>{copy.out}</small> {names.get(out)}
                  </span>
                  <span aria-hidden="true">→</span>
                  <span>
                    <small>{copy.incoming}</small> {names.get(incoming)}
                  </span>
                </li>
              ))}
            </ul>
          )}
        </div>
      </Card>
    </div>
  );
}

/**
 * The card's place while the member's first live read is on its way: its parts as quiet
 * blocks in the card's own layout (the heading row, the four figures, the bonus line, room for
 * `players` players in the players' own grid, the captain and the time, the substitutions with
 * none to name), so the card arrives where the page already left room for it instead of
 * pushing everything under it down. Nothing in it is read to a screen reader, and nothing in
 * it moves.
 */
export function MemberLiveScoreHold({ players = 1 }: { players?: number }) {
  return (
    <div className={styles.hold} aria-hidden="true" data-member-live-hold>
      <span className={styles.holdHeader}>
        <span className={`${styles.bone} ${styles.holdTitle}`} />
        <span className={`${styles.bone} ${styles.holdRefresh}`} />
      </span>
      <span className={styles.holdFigures}>
        {Array.from({ length: 4 }, (_, cell) => (
          <span key={cell} className={`${styles.bone} ${styles.holdFigure}`} />
        ))}
      </span>
      <span className={`${styles.bone} ${styles.holdBonus}`} />
      {players > 0 ? (
        <span className={styles.holdPlayers} data-hold-players={players}>
          {Array.from({ length: players }, (_, cell) => (
            <span key={cell} className={`${styles.bone} ${styles.holdPlayer}`} />
          ))}
        </span>
      ) : null}
      <span className={styles.holdDetails}>
        <span className={`${styles.bone} ${styles.holdDetail}`} />
        <span className={`${styles.bone} ${styles.holdDetail}`} />
      </span>
      <span className={`${styles.bone} ${styles.holdSubstitutions}`} />
    </div>
  );
}
