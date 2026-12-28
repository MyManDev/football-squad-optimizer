/** What became of a result the visitor asked to share. */
export type ShareOutcome = "shared" | "copied" | "none";

/** The parts of the browser sharing uses, so a test can stand in for them. */
export interface ShareBrowser {
  share?: (data: { text: string }) => Promise<void>;
  clipboard?: { writeText: (text: string) => Promise<void> };
}

/**
 * Hands the text to the device's share sheet where there is one, and otherwise copies it.
 * A sheet the visitor closes is left at that; a sheet that fails for any other reason falls
 * back to the copy. Never throws.
 */
export async function shareResult(
  text: string,
  browser: ShareBrowser = navigator,
): Promise<ShareOutcome> {
  if (typeof browser.share === "function") {
    try {
      await browser.share({ text });
      return "shared";
    } catch (error) {
      if ((error as { name?: unknown } | null)?.name === "AbortError") return "none";
    }
  }
  try {
    if (browser.clipboard === undefined) return "none";
    await browser.clipboard.writeText(text);
    return "copied";
  } catch {
    return "none";
  }
}
