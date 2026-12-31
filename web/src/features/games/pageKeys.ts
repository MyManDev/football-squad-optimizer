/** A key a game leaves alone: typed into a field, a browser shortcut, or a held key. */
export function leftAlone(event: KeyboardEvent): boolean {
  if (event.defaultPrevented || event.repeat) return true;
  if (event.ctrlKey || event.metaKey || event.altKey) return true;
  const target = event.target instanceof Element ? event.target : null;
  if (target === null) return false;
  if (target.closest("input, textarea, select, [contenteditable='true']") !== null) return true;
  // Enter on a button or a link is that control's own press.
  return event.key === "Enter" && target.closest("button, a[href], summary") !== null;
}
