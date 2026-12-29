/**
 * The table a one-week plan is solved on, with the member's own value for a kept transfer.
 *
 * `rules.banked_values_scaled` is what the k-th free transfer carried into next week is
 * worth on the objective's scale (`lp/memberWeek.ts`); the first is earned whatever the
 * week does and is worth nothing. A number of points replaces every value after the first.
 * The model's table is the one the capture publishes beside it, and on a capture from
 * before the two were published apart, the published values themselves.
 *
 * A week whose published values are all zero keeps them: the season's last decision carries
 * nothing into a week that is not played.
 */

import type { CarriedChoice } from "../advice/carriedValue";
import type { DevicePlanDocument } from "./types";

export function withCarriedValue(
  document: DevicePlanDocument,
  choice: CarriedChoice,
): DevicePlanDocument {
  const published = document.rules.banked_values_scaled ?? [];
  if (!published.some((value) => value > 0)) return document;
  const values =
    choice === "model"
      ? (document.rules.banked_values_model_scaled ?? published)
      : published.map((_, index) =>
          index === 0 ? 0 : choice * document.rules.expected_points_scale,
        );
  // The published table itself where the choice is what it already carries.
  if (values.length === published.length && values.every((value, k) => value === published[k]))
    return document;
  return { ...document, rules: { ...document.rules, banked_values_scaled: values } };
}
