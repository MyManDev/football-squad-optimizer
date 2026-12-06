/**
 * Lig Röntgeni at the address of a league the site does not publish. The forwarded league
 * gate has read page 1 of the league's table and, where the directory names a capture's
 * table, stands the league's tree above this page. With the tree, the page is drawn behind
 * the member step, as a published league's is: its teams are the table's first page and the
 * visitor. Without one there are no players to name the squads by, and the page says the
 * squads could not be read.
 */

import { useContext, type ReactNode } from "react";

import { EmptyState } from "../../../design/components/EmptyState";
import { useLanguage } from "../../../i18n/context";
import { newestDeviceTable, useCaptureTable, useDirectory } from "../forwarded/reads";
import { LeagueContext } from "../LeagueContext";
import { MemberGate } from "../pages/MemberGate";
import { XRAY_COPY } from "./xrayCopy";

export function ForwardedXrayPage({ children }: { children: ReactNode }) {
  const { language, messages } = useLanguage();
  const tree = useContext(LeagueContext);
  // The gate's own two reads, under the same keys: asked here only to tell a table still on
  // its way from one the directory does not name.
  const directory = useDirectory();
  const tableRef = directory.data ? newestDeviceTable(directory.data) : null;
  const table = useCaptureTable(tableRef);
  if (tree !== null) return <MemberGate>{children}</MemberGate>;
  if (directory.isPending || (tableRef !== null && table.isPending)) {
    return <EmptyState title={messages.common.loading} />;
  }
  return <EmptyState page title={XRAY_COPY[language].unreadable} />;
}
