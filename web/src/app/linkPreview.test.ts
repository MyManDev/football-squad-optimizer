/**
 * What a shared link of the site shows: index.html names the site, a title and one line, and
 * the card is a file the site ships, at the size the page states. A link preview reads these
 * tags from the page as served, so each is in index.html itself, and the card's address is
 * absolute on the site's own origin.
 */
import { existsSync, readFileSync } from "node:fs";
import { join } from "node:path";

import { describe, expect, it } from "vitest";

const WEB = join(__dirname, "../..");
const PAGE = readFileSync(join(WEB, "index.html"), "utf-8");

/** The content of the one meta tag that names `key` as its property or name, else null. */
function meta(key: string): string | null {
  const tags = [...PAGE.matchAll(/<meta\b[^>]*>/g)].map(([tag]) => tag.replace(/\s+/g, " "));
  const found = tags.filter(
    (tag) => tag.includes(`property="${key}"`) || tag.includes(`name="${key}"`),
  );
  if (found.length !== 1) return null;
  return /content="([^"]*)"/.exec(found[0]!)?.[1] ?? null;
}

describe("the link preview", () => {
  it("names the site, a title and a line", () => {
    expect(meta("og:site_name")).toBe("SquadOpt");
    expect(meta("og:type")).toBe("website");
    expect(meta("og:title")).toMatch(/^SquadOpt/);
    expect(meta("og:description")?.length).toBeGreaterThan(20);
    expect(meta("twitter:card")).toBe("summary_large_image");
  });

  it("shows a card the site ships, at the size it states, by an absolute address", () => {
    const card = new URL(meta("og:image")!);
    expect(card.protocol).toBe("https:");
    expect(card.origin).toBe(new URL(meta("og:url")!).origin);
    const file = join(WEB, "public", card.pathname);
    expect(existsSync(file)).toBe(true);
    const bytes = readFileSync(file);
    // The PNG signature, then the width and height its header chunk states.
    expect(bytes.subarray(1, 4).toString("latin1")).toBe("PNG");
    expect(meta("og:image:type")).toBe("image/png");
    expect(bytes.readUInt32BE(16)).toBe(Number(meta("og:image:width")));
    expect(bytes.readUInt32BE(20)).toBe(Number(meta("og:image:height")));
    expect(meta("og:image:alt")?.length).toBeGreaterThan(10);
  });
});
