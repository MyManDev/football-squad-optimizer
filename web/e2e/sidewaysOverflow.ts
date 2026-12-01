import { expect, type Page } from "@playwright/test";

/** At most this many crossings are listed; a count stands for the rest. */
const LISTED = 20;

/**
 * The only boxes not read themselves, though everything in them is, each with why:
 * - `[data-live-lane]`: the duel's lane on LIVE, an empty layer as wide as its bar that slides
 *   along it to carry the ball, and that the bar cuts; the bar and the ball are read.
 */
const UNREAD = "[data-live-lane]";

/**
 * Read in the page: every box, and every run of text, that crosses the screen's left or right
 * edge, one line each with its tag, class, data-zone, words, left and right edges and the
 * screen's width. `words` false leaves the words out.
 *
 * The page shell clips what overflows it sideways (`.shell { overflow-x: clip }`), so the
 * document's scroll width never exceeds the screen, even while a line runs past the edge and
 * is cut off: only the boxes themselves show it.
 *
 * Not read: what lies inside a sideways scroller (overflow-x auto or scroll) that itself fits
 * the screen, since the reader scrolls it into view, though a box placed fixed, or absolutely
 * against a box outside the scroller, does not move with it and is read; and what is not
 * drawn: no box (display none, or skipped as a closed details' content), visibility hidden,
 * no width or height, or a clip with no area (the visually-hidden pattern). Two kinds of box
 * are read at their own edges and not by what they cut, each for its reason:
 * - `svg` (overflow not visible): its shapes are a drawing, cut at the picture's box;
 * - `text-overflow: ellipsis` (overflow-x not visible): its words are cut short on purpose.
 * The boxes `unread` names are not read themselves (UNREAD says why).
 *
 * A box that scrolls only up and down computes overflow-x auto as well, so it counts as a
 * sideways scroller here: what the sidebar, the fixture rail and its sheet and the player
 * dialog hold is passed over, and a sideways scroll inside one of them shows only to a check
 * of that box's own scroll width. Words a ::before or ::after rule draws are not read either.
 */
function edgeCrossings({ words, unread }: { words: boolean; unread: string }): string[] {
  const width = document.documentElement.clientWidth;
  const crosses = (box: DOMRect) => box.left < -0.5 || box.right > width + 0.5;
  const drawn = (box: DOMRect) => box.width > 0 && box.height > 0;
  const found: string[] = [];
  const note = (element: Element, box: DOMRect, text: string, kind: string) => {
    const zone = element.closest("[data-zone]")?.getAttribute("data-zone");
    const said = text.replace(/\s+/g, " ").trim();
    found.push(
      [
        `${kind}${element.tagName.toLowerCase()}`,
        `class="${element.getAttribute("class") ?? ""}"`,
        ...(zone ? [`zone="${zone}"`] : []),
        ...(words ? [`text="${said.length > 40 ? `${said.slice(0, 39)}…` : said}"`] : []),
        `left=${Math.round(box.left * 10) / 10}`,
        `right=${Math.round(box.right * 10) / 10}`,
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
  /** `held`: inside a scroller that fits; `anchored`: a positioned box since that scroller. */
  const visit = (element: Element, held: boolean, anchored: boolean): void => {
    const style = getComputedStyle(element);
    if (style.display === "none" || clippedAway(style)) return;
    if (style.display !== "contents" && element.checkVisibility?.() === false) return;
    if (style.position === "fixed" || (style.position === "absolute" && !anchored)) held = false;
    const shown = style.visibility === "visible";
    const box = element.getBoundingClientRect();
    if (!held && shown && drawn(box) && crosses(box) && !element.matches(unread))
      note(element, box, element.textContent ?? "", "");
    if (cutsItsContent(element, style)) return;
    const scroller = style.overflowX === "auto" || style.overflowX === "scroll";
    const inside = held || (scroller && !crosses(box));
    const positioned = style.position !== "static";
    for (const child of element.children)
      visit(child, inside, scroller ? positioned : anchored || positioned);
    if (inside || !shown) return;
    for (const node of element.childNodes) {
      if (node.nodeType !== Node.TEXT_NODE || !node.textContent?.trim()) continue;
      const range = document.createRange();
      range.selectNodeContents(node);
      const run = range.getBoundingClientRect();
      if (drawn(run) && crosses(run)) note(element, run, node.textContent, "text in ");
    }
  };
  visit(document.body, false, true);
  return found;
}

/**
 * Every box and run of text on the page that crosses the screen's left or right edge, read
 * once (`edgeCrossings`), one line each; empty when everything is on the screen.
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
 * Nothing on the page crosses the screen's left or right edge. Read until it holds, so a
 * layout still answering a resize or a load settles first; a failure lists what crosses.
 */
export async function expectNoSidewaysOverflow(
  page: Page,
  message = "nothing crosses the screen's left or right edge",
): Promise<void> {
  await expect.poll(() => sidewaysOverflow(page), { message }).toEqual([]);
}
