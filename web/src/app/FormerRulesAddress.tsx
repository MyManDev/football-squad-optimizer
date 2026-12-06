import { Navigate, useLocation } from "react-router";

import { formerRulesAddress } from "../lib/leagueAddresses";

/**
 * The rules page's address before the page was named DecisionOPT. A link kept from then
 * opens the page under its address of today, with whatever followed the address.
 */
export function FormerRulesAddress() {
  const { pathname, search, hash, state } = useLocation();
  const today = formerRulesAddress(pathname) ?? "/";
  return <Navigate replace to={{ pathname: today, search, hash }} state={state} />;
}
