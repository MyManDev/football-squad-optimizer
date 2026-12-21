import { Navigate, useParams } from "react-router";

import { memberAddress } from "../lib/leagueAddresses";

/**
 * VS SQUADOPT and the weekly suggestion history read the suggestions the site recorded for a
 * member, and a league the site does not publish has none. Their addresses under such a
 * league open the member's own page instead, with nothing else of the address kept.
 */
export function OwnPageAddress() {
  const { leagueId, entryId } = useParams();
  return <Navigate replace to={memberAddress(Number(leagueId), entryId ?? "")} />;
}
