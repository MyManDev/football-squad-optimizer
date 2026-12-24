/**
 * The order a list of figures stands in once a figure's heading is pressed: the pressed
 * figure's own, highest first, and pressed again, lowest first. The headings are drawn by
 * `SortHeading.tsx`; each list keeps its first order and sorts its own rows.
 */

/** A list's order: the figure, and whether the highest comes first. */
export interface ColumnOrder<Column extends string> {
  column: Column;
  descending: boolean;
}

/** The order after a figure's heading is pressed: highest first, and pressed again, lowest. */
export function pressedOrder<Column extends string>(
  order: ColumnOrder<Column>,
  column: Column,
): ColumnOrder<Column> {
  return order.column === column
    ? { column, descending: !order.descending }
    : { column, descending: true };
}
