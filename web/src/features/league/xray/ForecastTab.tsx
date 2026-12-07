/**
 * Tahmin: what the season's forecasts expected of every player of the game beside what he
 * scored. A picture of the season (expected across, scored up), a picture of each gameweek's
 * two totals, then the list: the viewer's own team as a row of its own, and under it every
 * player, the one who scored the most first, with the difference as a coloured number.
 * Pressing a figure's heading orders the list by it, highest first, and pressed again lowest
 * first; the viewer's own team stays on top.
 * Pressing a player, in the picture or in the list, opens his gameweeks one by one. On a
 * phone each player is a card, and on a tablet too, as in the page's ownership list.
 */

import { Fragment, useState, type ReactNode } from "react";

import { EmptyState } from "../../../design/components/EmptyState";
import { useShellLayout } from "../../../design/shell/layout";
import { useLanguage } from "../../../i18n/context";
import { clubCode, type ClubCodes } from "../../../lib/clubs";
import { points, signedPoints } from "../../../lib/format";
import { FixtureChoice } from "../../fixtures/FixtureChoice";
import type { Position } from "../../liveScore/weekLive";
import { DisclosureIcon } from "../components/memberIcons";
import { useOpenRows } from "../components/useOpenRows";
import { foldedName } from "../pages/memberSearch";
import { SeasonScatter, WeekLines } from "./ForecastCharts";
import {
  differenceTenths,
  expectedTenths,
  FIRST_ORDER,
  FORECAST_ROWS,
  listedSeasons,
  orderedSeasons,
  pressedOrder,
  type Compared,
  type ComparedWeek,
  type ForecastColumn,
} from "./forecastModel";
import type { ForecastPlayer } from "./forecastRecord";
import own from "./ForecastTab.module.css";
import { useForecast, type Forecast } from "./useForecast";
import type { XrayDependencies } from "./useXrayWeek";
import { XRAY_COPY } from "./xrayCopy";
import { POSITIONS } from "./xrayModel";
import styles from "./XrayPage.module.css";

type PositionChoice = Position | "all";

/** The row of the viewer's own team among the rows that open, which are players' codes. */
const SQUAD_ROW = 0;

export function ForecastTab({
  viewer,
  dependencies,
}: {
  /** The viewer's entry id, or null. */
  viewer: number | null;
  dependencies?: XrayDependencies;
}) {
  const { language, messages } = useLanguage();
  const copy = XRAY_COPY[language];
  const forecast = useForecast(viewer, dependencies);
  if (forecast.status === "loading") return <EmptyState title={messages.common.loading} />;
  if (forecast.status === "unreadable") {
    return (
      <EmptyState title={copy.forecastUnreadable}>
        <button type="button" onClick={forecast.retry}>
          {messages.leagueMembers.retryPublishedRead}
        </button>
      </EmptyState>
    );
  }
  return <ForecastView forecast={forecast} />;
}

/** One row of the list: a player, or the viewer's own team. */
interface Row extends Compared {
  key: number;
  name: ReactNode;
  /** The row's name in words, for the table of its gameweeks. */
  label: string;
  weeks: readonly ComparedWeek[];
  squad: boolean;
}

function ForecastView({ forecast }: { forecast: Forecast }) {
  const { language, locale, messages } = useLanguage();
  const copy = XRAY_COPY[language];
  const cards = useShellLayout() !== "desktop";
  const { scale, clubCodes: codes } = forecast;
  const [position, setPosition] = useState<PositionChoice>("all");
  const [sought, setSought] = useState("");
  const [shown, setShown] = useState(FORECAST_ROWS);
  const [chosen, setChosen] = useState<number | null>(null);
  const [order, setOrder] = useState(FIRST_ORDER);
  const fold = useOpenRows();

  const whole = (value: number) => value.toLocaleString(locale);
  const expected = (row: Compared) => points(expectedTenths(row, scale) / 10, 1, locale);
  const weekName = messages.common.gameweekShort;

  const figures = (row: Compared): [label: string, figure: ReactNode][] => [
    [copy.expected, expected(row)],
    [copy.actual, whole(row.actual)],
    [copy.difference, <Difference key="difference" row={row} scale={scale} />],
  ];

  const listed = listedSeasons(
    orderedSeasons(forecast.players, order, scale),
    position === "all" ? null : position,
    sought,
    foldedName,
    shown,
  );
  const rows: Row[] = [
    ...(forecast.squad === null
      ? []
      : [
          {
            key: SQUAD_ROW,
            name: <span className={own.squadName}>{copy.mySquad}</span>,
            label: copy.mySquad,
            ...forecast.squad,
            squad: true,
          },
        ]),
    ...listed.rows.map((season) => ({
      key: season.player.id,
      name: <PlayerLine player={season.player} codes={codes} />,
      label: season.player.name,
      ...season,
      squad: false,
    })),
  ];
  const picked =
    chosen === null ? null : (forecast.players.find((row) => row.player.id === chosen) ?? null);

  const opener = (row: Row, detailsId: string) => {
    const open = fold.isOpen(row.key);
    return (
      <button
        type="button"
        className={styles.opener}
        aria-expanded={open}
        aria-controls={open ? detailsId : undefined}
        onClick={() => fold.toggle(row.key)}
      >
        {row.name}
        <span className="visually-hidden">, {copy.byGameweek}</span>
        <DisclosureIcon className={styles.chevron} />
      </button>
    );
  };
  /** A figure's heading: pressing it orders the list by that figure. */
  const heading = (column: ForecastColumn) => {
    const active = order.column === column;
    return (
      <th
        scope="col"
        className={own.figureColumn}
        aria-sort={active ? (order.descending ? "descending" : "ascending") : undefined}
      >
        <button
          type="button"
          className={own.sort}
          data-active={active || undefined}
          onClick={() => {
            setOrder(pressedOrder(order, column));
            setShown(FORECAST_ROWS);
          }}
        >
          <svg
            className={own.sortMark}
            data-way={active ? (order.descending ? "down" : "up") : undefined}
            viewBox="0 0 8 8"
            width="8"
            height="8"
            aria-hidden="true"
            focusable="false"
          >
            <path d="M1 2.5 4 5.5 7 2.5" />
          </svg>
          {copy[column]}
        </button>
      </th>
    );
  };

  const weeks = (row: { label: string; weeks: readonly ComparedWeek[] }) => (
    <table className={own.weeks}>
      <caption className="visually-hidden">{`${row.label}, ${copy.byGameweek}`}</caption>
      <thead>
        <tr>
          <th scope="col">{copy.gameweek}</th>
          <th scope="col">{copy.expected}</th>
          <th scope="col">{copy.actual}</th>
          <th scope="col">{copy.difference}</th>
        </tr>
      </thead>
      <tbody>
        {row.weeks.map((week) => (
          <tr key={week.gameweek}>
            <td>{weekName(week.gameweek)}</td>
            <td className="num">{expected(week)}</td>
            <td className="num">{whole(week.actual)}</td>
            <td className="num">
              <Difference row={week} scale={scale} />
            </td>
          </tr>
        ))}
      </tbody>
    </table>
  );

  return (
    <section className={styles.tab} aria-label={copy.forecast} data-zone="xray-forecast">
      <div className={own.layout}>
        <div className={own.pictures}>
          <div className={styles.block}>
            <h2 className={styles.heading}>{copy.seasonTotal}</h2>
            <SeasonScatter
              players={forecast.players}
              scale={scale}
              chosen={chosen}
              onChoose={setChosen}
              labels={{
                name: `${copy.seasonTotal}: ${copy.expected}, ${copy.actual}. ${copy.playersDrawn(forecast.players.length)}`,
                expected: copy.expected,
                actual: copy.actual,
              }}
              format={whole}
            />
            <div aria-live="polite">
              {picked !== null ? (
                <div className={own.chosen} data-testid="forecast-chosen">
                  <PlayerLine player={picked.player} codes={codes} />
                  <FigureList figures={figures(picked)} />
                  {weeks({ label: picked.player.name, weeks: picked.weeks })}
                </div>
              ) : null}
            </div>
          </div>
          <div className={styles.block}>
            <h2 className={styles.heading}>{copy.gameweekTotals}</h2>
            <WeekLines
              weeks={forecast.totals}
              scale={scale}
              labels={{
                name: copy.gameweekTotals,
                expected: copy.expected,
                actual: copy.actual,
                gameweek: copy.gameweek,
              }}
              weekName={weekName}
              format={whole}
              formatExpected={expected}
            />
          </div>
        </div>

        <div className={own.list}>
          <div className={styles.controls}>
            <FixtureChoice<PositionChoice>
              legend={copy.positionLegend}
              name="xray-forecast-position"
              options={[
                { value: "all", label: copy.allPositions },
                ...POSITIONS.map((code) => ({
                  value: code,
                  label: messages.positionCodes[code],
                  title: messages.positions[code],
                })),
              ]}
              value={position}
              onChange={(next) => {
                setPosition(next);
                setShown(FORECAST_ROWS);
              }}
            />
            <input
              type="search"
              className={styles.search}
              aria-label={copy.search}
              placeholder={copy.search}
              autoComplete="off"
              autoCapitalize="off"
              autoCorrect="off"
              spellCheck={false}
              enterKeyHint="search"
              value={sought}
              onChange={(event) => {
                setSought(event.target.value);
                setShown(FORECAST_ROWS);
              }}
            />
          </div>

          {cards ? (
            <ul className={styles.cards}>
              {rows.map((row) => {
                const detailsId = `xray-forecast-${row.key}`;
                return (
                  <li
                    key={row.key}
                    className={`${styles.card}${row.squad ? ` ${own.squad}` : ""}`}
                    data-squad={row.squad || undefined}
                  >
                    {opener(row, detailsId)}
                    <FigureList figures={figures(row)} />
                    {fold.isOpen(row.key) ? <div id={detailsId}>{weeks(row)}</div> : null}
                  </li>
                );
              })}
            </ul>
          ) : (
            <table className={own.rows}>
              <caption className="visually-hidden">{`${copy.forecast}, ${copy.seasonTotal}`}</caption>
              <thead>
                <tr>
                  <th scope="col">{copy.player}</th>
                  {heading("expected")}
                  {heading("actual")}
                  {heading("difference")}
                </tr>
              </thead>
              <tbody>
                {rows.map((row) => {
                  const detailsId = `xray-forecast-${row.key}`;
                  return (
                    <Fragment key={row.key}>
                      <tr
                        className={row.squad ? own.squad : undefined}
                        data-squad={row.squad || undefined}
                      >
                        <td>{opener(row, detailsId)}</td>
                        <td className={`${own.figureColumn} num`}>{expected(row)}</td>
                        <td className={`${own.figureColumn} num`}>{whole(row.actual)}</td>
                        <td className={`${own.figureColumn} num`}>
                          <Difference row={row} scale={scale} />
                        </td>
                      </tr>
                      {fold.isOpen(row.key) ? (
                        <tr id={detailsId} className={own.detail}>
                          <td colSpan={4}>{weeks(row)}</td>
                        </tr>
                      ) : null}
                    </Fragment>
                  );
                })}
              </tbody>
            </table>
          )}

          {listed.more ? (
            <button
              type="button"
              className={own.more}
              onClick={() => setShown((count) => count + FORECAST_ROWS)}
            >
              {copy.more}
            </button>
          ) : null}
        </div>
      </div>
    </section>
  );
}

/** The name as the game prints it, the club's code and the position's code. */
function PlayerLine({ player, codes }: { player: ForecastPlayer; codes: ClubCodes }) {
  const { messages } = useLanguage();
  return (
    <span className={styles.player}>
      <span className={styles.playerName}>{player.name}</span>{" "}
      <span className={styles.club}>{clubCode(player.team, codes) ?? player.team}</span>{" "}
      <span className={own.position} title={messages.positions[player.position]}>
        {messages.positionCodes[player.position]}
      </span>
    </span>
  );
}

/** Scored less expected, signed, in the page's good or bad. */
function Difference({ row, scale }: { row: Compared; scale: number }) {
  const { locale } = useLanguage();
  const tenths = differenceTenths(row, scale);
  return (
    <span
      className={own.difference}
      data-sign={tenths > 0 ? "up" : tenths < 0 ? "down" : undefined}
    >
      {signedPoints(tenths / 10, 1, locale)}
    </span>
  );
}

function FigureList({ figures }: { figures: readonly [label: string, figure: ReactNode][] }) {
  return (
    <dl className={own.figures}>
      {figures.map(([label, figure]) => (
        <div key={label}>
          <dt>{label}</dt>
          <dd className="num">{figure}</dd>
        </div>
      ))}
    </dl>
  );
}
