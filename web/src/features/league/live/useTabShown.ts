/** Whether the page's tab is on screen, as a hook over the document's visibility. */

import { useSyncExternalStore } from "react";
import { onVisibility, tabShown } from "./liveTold";

/** Whether the tab is in view. */
export function useTabShown(): boolean {
  return useSyncExternalStore(onVisibility, tabShown, () => true);
}
