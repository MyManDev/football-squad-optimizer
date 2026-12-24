/**
 * Lig Röntgeni at the address of a league the site does not publish. The forwarded league
 * gate has read page 1 of the league's table and, where the directory names a capture's
 * table, stands the league's tree above this page. With the tree, the page is drawn behind
 * the member step, as a published league's is: its teams are the table's first page and the
 * visitor. Without one there are no players to name the squads by, and the page says the
 * squads could not be read and offers to read again.
 */

import type { ReactNode } from "react";

import { useLanguage } from "../../../i18n/context";
import { ForwardedLeagueStep } from "../forwarded/ForwardedLeagueStep";
import { TableUnread } from "../forwarded/TableUnread";
import { XRAY_COPY } from "./xrayCopy";

export function ForwardedXrayPage({ children }: { children: ReactNode }) {
  const { language } = useLanguage();
  return (
    <ForwardedLeagueStep withoutTree={<TableUnread title={XRAY_COPY[language].unreadable} />}>
      {children}
    </ForwardedLeagueStep>
  );
}
