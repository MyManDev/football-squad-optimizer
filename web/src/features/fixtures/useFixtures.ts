/** The fixture calendar as a page reads it, through the loader's query (`data.ts`). */

import { useQuery, type UseQueryResult } from "@tanstack/react-query";
import { FIXTURES_QUERY } from "./data";
import type { FixturesPayload } from "./types";

export function useFixtures(): UseQueryResult<FixturesPayload | null> {
  return useQuery(FIXTURES_QUERY);
}
