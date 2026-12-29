/**
 * What a free transfer kept for next week is worth: the member's own choice.
 *
 * The one-week plan spends a free transfer only on a move that gains more than a kept one
 * is worth, so the value decides how readily a transfer is advised. The choice is a number
 * of points for each kept transfer, or the model's table, which values the second kept
 * transfer highest and each one after it less. It lives in the URL (`banked`) like every
 * other control on the member page; absent is the default. Only the member's own device
 * solves another value, from the table the capture publishes.
 */

export const CARRIED_CHOICES = ["model", 0, 1, 2, 3] as const;
export type CarriedChoice = (typeof CARRIED_CHOICES)[number];

/** The value a link with no choice plans on. */
export const DEFAULT_CARRIED_CHOICE: CarriedChoice = 1;

/** The URL parameter carrying the choice; absent means the default. */
export const CARRIED_PARAMETER = "banked";

/**
 * The choice the URL asks for. A value the menu does not offer is reported as such
 * (`offered: false`) and read as the default.
 */
export function parseCarried(params: URLSearchParams): {
  choice: CarriedChoice;
  offered: boolean;
} {
  const raw = params.get(CARRIED_PARAMETER);
  if (raw === null) return { choice: DEFAULT_CARRIED_CHOICE, offered: true };
  const choice = CARRIED_CHOICES.find((candidate) => String(candidate) === raw);
  return choice === undefined
    ? { choice: DEFAULT_CARRIED_CHOICE, offered: false }
    : { choice, offered: true };
}

/** The parameter's value for a choice: null, so absent, for the default. */
export function carriedParameter(choice: CarriedChoice): string | null {
  return choice === DEFAULT_CARRIED_CHOICE ? null : String(choice);
}
