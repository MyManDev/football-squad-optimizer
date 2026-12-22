import { Navigate, useLocation } from "react-router";

import { useLeagueId } from "../features/league/useLeague";
import { membersAddress } from "../lib/leagueAddresses";

/**
 * A published league's own address, which was its League Analysis page: the weekly scoreboard
 * that page showed now stands at the bottom of the League page, so a link kept from then opens
 * the League page. Whatever followed the address goes with it, and so does the router's state,
 * which the member step reads.
 */
export function FormerAnalysisAddress() {
  const { search, hash, state } = useLocation();
  const today = membersAddress(useLeagueId());
  return <Navigate replace to={{ pathname: today, search, hash }} state={state} />;
}
