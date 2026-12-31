/**
 * A candidate's share of his club's minutes, written the reader's way: '%96' in Turkish,
 * '96%' in English. The figure is a count of minutes played, out of a hundred.
 */
export function minutesShare(outOfHundred: number, locale: string): string {
  return new Intl.NumberFormat(locale, { style: "percent", maximumFractionDigits: 0 }).format(
    outOfHundred / 100,
  );
}
