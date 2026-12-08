import { useLayoutEffect, useState, type RefObject } from "react";

/**
 * The inner width of the element the ref points at, in CSS pixels, kept current as it
 * resizes. It is read before the browser first paints the element, so a drawing sized from
 * it is never seen at another size first. Null until it is read, and where the browser
 * cannot watch an element resize: the caller keeps a size of its own there.
 */
export function useInnerWidth(element: RefObject<HTMLElement | null>): number | null {
  const [width, setWidth] = useState<number | null>(null);
  useLayoutEffect(() => {
    const node = element.current;
    if (!node || typeof ResizeObserver === "undefined") return;
    const measure = () => setWidth(node.clientWidth || null);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(node);
    return () => observer.disconnect();
  }, [element]);
  return width;
}
