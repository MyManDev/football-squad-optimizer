/**
 * A figure's heading in a table whose headings order it: pressing it orders the rows by that
 * figure (`columnOrder.ts`). The heading in use says its way to assistive technology and
 * shows it as a mark; the others show the mark only on hover.
 */

import type { ReactNode } from "react";

import { pressedOrder, type ColumnOrder } from "./columnOrder";
import styles from "./SortHeading.module.css";

export function SortHeading<Column extends string>({
  column,
  order,
  onOrder,
  className,
  children,
}: {
  /** The figure the heading names. */
  column: Column;
  /** The order the rows stand in now. */
  order: ColumnOrder<Column>;
  onOrder: (next: ColumnOrder<Column>) => void;
  /** The column's own width and alignment. */
  className?: string;
  children: ReactNode;
}) {
  const active = order.column === column;
  return (
    <th
      scope="col"
      className={className}
      aria-sort={active ? (order.descending ? "descending" : "ascending") : undefined}
    >
      <button
        type="button"
        className={styles.sort}
        data-active={active || undefined}
        onClick={() => onOrder(pressedOrder(order, column))}
      >
        <svg
          className={styles.sortMark}
          data-way={active ? (order.descending ? "down" : "up") : undefined}
          viewBox="0 0 8 8"
          width="8"
          height="8"
          aria-hidden="true"
          focusable="false"
        >
          <path d="M1 2.5 4 5.5 7 2.5" />
        </svg>
        {children}
      </button>
    </th>
  );
}
