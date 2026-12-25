/**
 * Oyuncular at the address of a league the site does not publish, behind the member step as
 * Lig Röntgeni is there (`ForwardedXrayPage`). The players are the capture's table, which the
 * league's tree carries; without a tree there is none to list, and the page says so and offers
 * to read again.
 */

import type { ReactNode } from "react";

import { useLanguage } from "../../../i18n/context";
import { ForwardedLeagueStep } from "../forwarded/ForwardedLeagueStep";
import { TableUnread } from "../forwarded/TableUnread";
import { PLAYERS_COPY } from "./playersCopy";

export function ForwardedPlayersPage({ children }: { children: ReactNode }) {
  const { language } = useLanguage();
  return (
    <ForwardedLeagueStep withoutTree={<TableUnread title={PLAYERS_COPY[language].unreadable} />}>
      {children}
    </ForwardedLeagueStep>
  );
}
