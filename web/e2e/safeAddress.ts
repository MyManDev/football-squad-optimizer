/**
 * An address for a log line that names no member and no league: the release's tour and the
 * walk after a deploy print these, and the walk's log is public.
 */
export function safeAddress(raw: string): string {
  const url = new URL(raw);
  // Network logs never disclose any other entry, including a private comparison cohort, nor
  // a league: the walk after a deploy may be given private ones, and its log is public.
  const path = url.pathname
    .replace(/\/(entries|entry|members|advice)\/\d+/g, "/$1/<member>")
    .replace(/\/history\/(requested\/)?\d+/g, "/history/$1<member>")
    .replace(/\/(league|leagues|public|standings|h2h)\/\d+/g, "/$1/<league>")
    .replace(/\bvs-\d+/g, "vs-<member>");
  return `${url.origin}${path}`;
}
