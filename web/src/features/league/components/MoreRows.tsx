/** The control under a list drawn in parts: pressing it draws the next part. */

import styles from "./MoreRows.module.css";

export function MoreRows({ label, onPress }: { label: string; onPress: () => void }) {
  return (
    <button type="button" className={styles.more} onClick={onPress}>
      {label}
    </button>
  );
}
