import { expect, type Locator, type Page } from "@playwright/test";

/** At most this many crossings are listed; a count stands for the rest. */
const LISTED = 20;

/**
 * The only boxes not read themselves, though everything in them is, each with why:
 * - `[data-live-lane]`: the duel's lane on LIVE, an empty layer as wide as its bar that slides
 *   along it to carry the ball, and that the bar cuts; the bar and the ball are read.
 */
const UNREAD = "[data-live-lane]";

/**
 * The scroller a box is held in, by its start edge where scrolling stops: its left edge, or its
 * right edge when it runs right to left, moved by how far it is scrolled; null when none holds it.
 */
type Hold = { start: number; rtl: boolean } | null;

/**
 * Read in the page: every box, and every run of text, that crosses the screen's left or right
 * edge, or a scroller's start edge, one line each with its tag, class, data-zone, words, left
 * and right edges and the screen's width. `words` false leaves the words out.
 *
 * The page shell clips what overflows it sideways (`.shell { overflow-x: clip }`), so the
 * document's scroll width never exceeds the screen, even while a line runs past the edge and
 * is cut off: only the boxes themselves show it.
 *
 * A sideways scroller (overflow-x auto or scroll) that fits the screen, or sits in one that
 * does, holds what it lays out: what runs past its end is scrolled into view and passed over,
 * and what lies before its start edge, where no scroll reaches, is cut off and read against
 * that edge, its line naming it as `start`. A box placed fixed, or absolutely against a box
 * outside the scroller, does not move with it and is read against the screen.
 *
 * Not read: what is not drawn: no box (display none, or skipped as a closed details'
 * content), visibility hidden, no width or height, or a clip with no area (the visually-hidden
 * pattern); and nothing a ::before or ::after rule draws, neither its box nor its words. Two
 * kinds of box are read at their own edges and not by what they cut, each for its reason:
 * - `svg` (overflow not visible): its shapes are a drawing, cut at the picture's box;
 * - `text-overflow: ellipsis` (overflow-x not visible): its words are cut short on purpose.
 * The boxes `unread` names are not read themselves (UNREAD says why).
 *
 * A box that scrolls only up and down computes overflow-x auto as well, so it holds what it
 * lays out like a sideways scroller: what runs past its right edge shows only to its own scroll
 * width, which `expectNothingScrollsSidewaysInside` reads.
 */
function edgeCrossings({ words, unread }: { words: boolean; unread: string }): string[] {
  const width = document.documentElement.clientWidth;
  const crosses = (box: DOMRect) => box.left < -0.5 || box.right > width + 0.5;
  /** Past the screen's edge, or, for a held box, before its scroller's start edge. */
  const cut = (box: DOMRect, hold: Hold) => {
    if (hold === null) return crosses(box);
    return hold.rtl ? box.right > hold.start + 0.5 : box.left < hold.start - 0.5;
  };
  const drawn = (box: DOMRect) => box.width > 0 && box.height > 0;
  const tenths = (edge: number) => Math.round(edge * 10) / 10;
  const found: string[] = [];
  const note = (element: Element, box: DOMRect, text: string, kind: string, hold: Hold) => {
    const zone = element.closest("[data-zone]")?.getAttribute("data-zone");
    const said = text.replace(/\s+/g, " ").trim();
    found.push(
      [
        `${kind}${element.tagName.toLowerCase()}`,
        `class="${element.getAttribute("class") ?? ""}"`,
        ...(zone ? [`zone="${zone}"`] : []),
        ...(words ? [`text="${said.length > 40 ? `${said.slice(0, 39)}…` : said}"`] : []),
        `left=${tenths(box.left)}`,
        `right=${tenths(box.right)}`,
        ...(hold ? [`start=${tenths(hold.start)}`] : []),
        `viewport=${width}`,
      ].join(" "),
    );
  };
  const clippedAway = (style: CSSStyleDeclaration) => {
    if (style.position !== "absolute" && style.position !== "fixed") return false;
    if (/^inset\(50%/.test(style.clipPath)) return true;
    const clip = /^rect\((.*)\)$/.exec(style.clip);
    if (clip === null) return false;
    const [top = NaN, right = NaN, bottom = NaN, left = NaN] = clip[1]!
      .split(/[\s,]+/)
      .map(parseFloat);
    return right <= left || bottom <= top;
  };
  const cutsItsContent = (element: Element, style: CSSStyleDeclaration) =>
    (element instanceof SVGSVGElement && style.overflow !== "visible") ||
    (style.textOverflow === "ellipsis" && style.overflowX !== "visible");
  /** `hold`: the scroller that holds the box; `anchored`: a positioned box since that scroller. */
  const visit = (element: Element, hold: Hold, anchored: boolean): void => {
    const style = getComputedStyle(element);
    if (style.display === "none" || clippedAway(style)) return;
    if (style.display !== "contents" && element.checkVisibility?.() === false) return;
    if (style.position === "fixed" || (style.position === "absolute" && !anchored)) hold = null;
    const shown = style.visibility === "visible";
    const box = element.getBoundingClientRect();
    if (shown && drawn(box) && cut(box, hold) && !element.matches(unread))
      note(element, box, element.textContent ?? "", "", hold);
    if (cutsItsContent(element, style)) return;
    const scroller = style.overflowX === "auto" || style.overflowX === "scroll";
    const rtl = style.direction === "rtl";
    const holds: Hold =
      scroller && (hold !== null || !crosses(box))
        ? {
            start:
              box.left + element.clientLeft + (rtl ? element.clientWidth : 0) - element.scrollLeft,
            rtl,
          }
        : hold;
    const positioned = style.position !== "static";
    for (const child of element.children)
      visit(child, holds, scroller ? positioned : anchored || positioned);
    if (!shown) return;
    for (const node of element.childNodes) {
      if (node.nodeType !== Node.TEXT_NODE || !node.textContent?.trim()) continue;
      const range = document.createRange();
      range.selectNodeContents(node);
      const run = range.getBoundingClientRect();
      if (drawn(run) && cut(run, holds)) note(element, run, node.textContent, "text in ", holds);
    }
  };
  visit(document.body, null, true);
  return found;
}

/**
 * Every box and run of text on the page that crosses the screen's left or right edge, or a
 * scroller's start edge, read once (`edgeCrossings`), one line each; empty when everything is
 * on the screen or can be scrolled to.
 */
export async function sidewaysOverflow(
  page: Page,
  { words = true }: { words?: boolean } = {},
): Promise<string[]> {
  const found = await page.evaluate(edgeCrossings, { words, unread: UNREAD });
  if (found.length <= LISTED) return found;
  return [...found.slice(0, LISTED), `and ${found.length - LISTED} more`];
}

/**
 * Nothing on the page crosses the screen's left or right edge, or a scroller's start edge.
 * Read until it holds, so a layout still answering a resize or a load settles first; a failure
 * lists what crosses.
 */
export async function expectNoSidewaysOverflow(
  page: Page,
  message = "nothing crosses the screen's left or right edge, or a scroller's start edge",
): Promise<void> {
  await expect.poll(() => sidewaysOverflow(page), { message }).toEqual([]);
}

/**
 * Read in the page: every box in `region`, itself included, that scrolls sideways (overflow-x
 * auto or scroll, and a scroll width past its client width), one line each with its tag, class,
 * data-zone and both widths.
 */
function sidewaysScrollers(region: Element): string[] {
  return [region, ...region.querySelectorAll("*")].flatMap((box) => {
    if (!/^(auto|scroll)$/.test(getComputedStyle(box).overflowX)) return [];
    if (box.scrollWidth <= box.clientWidth) return [];
    const zone = box.closest("[data-zone]")?.getAttribute("data-zone");
    return [
      [
        box.tagName.toLowerCase(),
        `class="${box.getAttribute("class") ?? ""}"`,
        ...(zone ? [`zone="${zone}"`] : []),
        `scrollWidth=${box.scrollWidth}`,
        `clientWidth=${box.clientWidth}`,
      ].join(" "),
    ];
  });
}

/** Every box in `region`, itself included, that scrolls sideways, read once (`sidewaysScrollers`). */
export async function sidewaysScrollsInside(region: Locator): Promise<string[]> {
  return region.evaluate(sidewaysScrollers);
}

/**
 * Nothing in `region`, a box that scrolls only up and down, scrolls sideways: the edge reader
 * passes over what such a box holds past its right edge. Read until it holds; a failure lists
 * each box that scrolls sideways with both widths.
 */
export async function expectNothingScrollsSidewaysInside(
  region: Locator,
  message = "nothing in it scrolls sideways",
): Promise<void> {
  await expect.poll(() => sidewaysScrollsInside(region), { message }).toEqual([]);
}
