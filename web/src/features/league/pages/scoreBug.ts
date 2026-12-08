import type { Messages } from "../../../i18n/messages";
import { money } from "../../../lib/format";
import type { FplSeasonWeek } from "../forwarder/documents";
import { netWeekPoints } from "../standing";
import type { EntrySquad, EntryView } from "../types";

export interface ScoreCell {
  key: string;
  label: string;
  value: string;
}

/**
 * The label of a week's figure beside a top bar that names `barWeek`: last week while the
 * figure's week is the one before the bar's, and otherwise the figure's own week, so a bar that
 * has moved on never calls an older week the last one. A figure whose week is not stated keeps
 * the plain label.
 */
export function weekFigureLabel(
  scored: number | null,
  barWeek: number,
  labels: { lastWeek: string; gameweekShort: (gameweek: number) => string },
): string {
  return scored === null || scored === barWeek - 1 ? labels.lastWeek : labels.gameweekShort(scored);
}

/**
 * The score bug's cells for one member: the rank among the league's members, the season
 * total, the scored week net of the hits taken (as the member list nets it) under
 * `weekLabel`, and, when the member's squad document is at hand, the bank and the free
 * transfers. A cell whose number is absent is left out, never shown as 0. A page whose
 * deadline has passed hands the played week's bank and value from the member's season.
 */
export function scoreBugCells(
  entry: EntryView,
  humans: number,
  squad: Pick<EntrySquad, "bank_tenths" | "free_transfers" | "free_transfers_known"> | null,
  locale: string,
  copy: Pick<
    Messages["leagueMembers"],
    "rankLabel" | "pointsLabel" | "bankLabel" | "teamValueLabel" | "freeTransfersLabel"
  >,
  weekLabel: string,
  played?: Pick<FplSeasonWeek, "bank" | "value">,
): ScoreCell[] {
  const count = (value: number) => new Intl.NumberFormat(locale).format(value);
  const net = netWeekPoints(entry);
  const bank = played ? played.bank : squad?.bank_tenths;
  return [
    Number.isSafeInteger(entry.rank) && entry.rank > 0
      ? {
          key: "rank",
          label: copy.rankLabel,
          value: humans >= entry.rank ? `${entry.rank}/${humans}` : String(entry.rank),
        }
      : null,
    typeof entry.total_points === "number" && Number.isFinite(entry.total_points)
      ? { key: "points", label: copy.pointsLabel, value: count(entry.total_points) }
      : null,
    net !== null && Number.isFinite(net)
      ? { key: "week", label: weekLabel, value: count(net) }
      : null,
    bank != null && Number.isFinite(bank)
      ? { key: "bank", label: copy.bankLabel, value: money(bank, locale) }
      : null,
    played?.value != null && Number.isFinite(played.value)
      ? { key: "value", label: copy.teamValueLabel, value: money(played.value, locale) }
      : null,
    squad !== null &&
    squad.free_transfers_known === true &&
    Number.isSafeInteger(squad.free_transfers) &&
    squad.free_transfers >= 0
      ? { key: "free", label: copy.freeTransfersLabel, value: count(squad.free_transfers) }
      : null,
  ].filter((cell) => cell !== null);
}
