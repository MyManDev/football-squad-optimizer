import { utcShort } from "../../../../lib/format";
import { EVIDENCE_COPY } from "../../advice/evidenceCopy";
import { publishedPrice } from "../../advice/publishedPrice";
import { TOP100_COPY } from "../../advice/top100Copy";
import type { AdviceMove, EntryAdvice } from "../../types";

export function finiteNumber(value: unknown): value is number {
  return typeof value === "number" && Number.isFinite(value);
}

/**
 * The week whose squad this advice stands on, where the member's Free Hit makes that another
 * week than the last. Null where the squad document names no such basis, and where the advice
 * document names a different one: a wrong week is worse than no week.
 */
export function freeHitBasisWeek(entryBasis?: string, adviceBasis?: string): number | null {
  if (entryBasis === undefined) return null;
  if (adviceBasis !== undefined && adviceBasis !== entryBasis) return null;
  const week = /^pre_free_hit_gw(\d{2})$/.exec(entryBasis)?.[1];
  return week === undefined ? null : Number(week);
}

/**
 * Whether the board's numbers are shares of the plan's gain against holding. Only a document
 * that publishes that gain carries shares of it. A document from before the producer did
 * carries a different quantity on those rows, the raw difference between the two players' own
 * projections, so its numbers are not printed under this label.
 */
export function rowsAreShares(view: EntryAdvice): boolean {
  return view.expected_gain_vs_hold !== undefined;
}

/**
 * Whether the plan a document's price is measured against (the anchor: the member's own
 * pure-points plan) was found without a proof. A document without a control of its own
 * (the manager's word that binds nobody is the control's plan) is its own anchor.
 */
function anchorIsUnproven(view: EntryAdvice): boolean {
  return (view.control_solver_status ?? view.solver_status) === "FEASIBLE";
}

/**
 * The price this page prints for a document, or undefined when it prints none.
 *
 * A price tag is a difference between two solved plans: the anchor and the priced one. It
 * is the cost itself only where both proofs finished. Where only the priced plan's proof is
 * missing, the producer publishes `expected_points_cost_ceiling` and this page states that
 * (the most the switch can cost) instead of a figure it cannot stand behind. Where the
 * anchor's proof is missing, the solver's bound is on its objective and bounds no price, so
 * the producer publishes no ceiling and this page prints no price, even for an older
 * document that carries one. A document that is unproven and carries no ceiling has no
 * honest figure to print, so it prints none; and a price below zero is a giveaway no
 * constrained plan can hand out, so no producer's number is rendered as one.
 */
export function shownPrice(view: EntryAdvice): number | undefined {
  if (anchorIsUnproven(view)) return undefined;
  return publishedPrice({
    // The pure-points plan has no price of its own; switched on, the manager's word does,
    // and a Top 100 weight is priced the same way.
    word: view.mode === "saf-puan" && view.evidence !== undefined,
    top100: view.top100 !== undefined,
    unproven: view.solver_status === "FEASIBLE" || view.control_solver_status === "FEASIBLE",
    expected_points_cost: view.expected_points_cost,
    expected_points_cost_ceiling: view.expected_points_cost_ceiling,
  });
}

/**
 * The caption under a move, for the two reasons that name something the member switched
 * on (the manager's word, the Top 100 influence). Any other move carries none: the board's
 * own figure and the settings named beside the heading already say why it is there.
 */
export function reasonFor(language: "tr" | "en", code: AdviceMove["reason_code"]): string | null {
  if (code === "manager_word") return EVIDENCE_COPY[language].moveReason;
  if (code === "top100_preference") return TOP100_COPY[language].moveReason;
  return null;
}

/** A source link only for a web address: a capture's final URL is data, not markup. */
export function webAddress(url: string | null): string | null {
  return url && /^https?:\/\//i.test(url) ? url : null;
}

/** The source's own dateline, to the day when that is all the source said. */
export function dateline(
  iso: string | null,
  precision: string | null,
  locale: string,
): string | null {
  if (!iso) return null;
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return null;
  if (precision === "day") {
    return date.toLocaleDateString(locale, {
      day: "2-digit",
      month: "short",
      year: "numeric",
      timeZone: "UTC",
    });
  }
  return utcShort(iso, locale);
}
