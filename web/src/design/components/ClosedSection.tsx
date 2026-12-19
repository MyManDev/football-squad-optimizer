import type { ReactNode } from "react";

import styles from "./ClosedSection.module.css";

/**
 * A part of a page that stands closed under its name and opens on a tap, and closes on the
 * next: the browser's own details element, so a keyboard and a screen reader open it as they
 * open any other. The name is a thumb's height. Every closed part of the history and VS
 * SQUADOPT pages is one of these, so they open and close one way. `zone` names it for the
 * usage record's clicks (ADR 0015).
 */
export function ClosedSection({
  title,
  zone,
  children,
}: {
  title: string;
  zone?: string;
  children: ReactNode;
}) {
  return (
    <details className={styles.section} data-zone={zone}>
      <summary className={styles.summary}>{title}</summary>
      <div className={styles.body}>{children}</div>
    </details>
  );
}
