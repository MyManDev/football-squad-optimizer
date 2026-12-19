import { createContext, useContext } from "react";

/**
 * What the app shell shares with the page inside it: `focusPage` moves focus to the page
 * once a step in front of it is done.
 */
export interface ShellContextValue {
  /**
   * Focus the page: main at once, then the page's heading once it is drawn, unless the
   * visitor has moved focus elsewhere by then.
   */
  focusPage: () => void;
}

export const ShellContext = createContext<ShellContextValue | null>(null);

/** The shell around this page, or null when the page renders on its own (unit tests). */
export function useShell(): ShellContextValue | null {
  return useContext(ShellContext);
}
