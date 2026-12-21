/** The plan page's advice jobs, one per slot: the hook over the plain slot rules of `planSlots.ts`. */

import { useMemo } from "react";
import type { AdviceClient } from "../advice/adviceClient";
import { useAdviceJob } from "../advice/useAdviceJob";
import { type AdviceJob } from "../advice/adviceJob";
import type { JobControls, PlanJobs } from "./planSlots";

function useControls({ compute, resume, readCached, reset }: AdviceJob): JobControls {
  return useMemo(
    () => ({ compute, resume, readCached, reset }),
    [compute, resume, readCached, reset],
  );
}

/**
 * One advice job per named slot, mounted in a fixed order: base, the alternatives, then the
 * plan with all preferences.
 */
export function usePlanJobs(client: AdviceClient, snapshotId: string | null | undefined): PlanJobs {
  const base = useAdviceJob(client, false, snapshotId, true);
  const first = useAdviceJob(client, false, snapshotId, true);
  const second = useAdviceJob(client, false, snapshotId, true);
  const combined = useAdviceJob(client, false, snapshotId, true);
  const baseControls = useControls(base);
  const firstControls = useControls(first);
  const secondControls = useControls(second);
  const combinedControls = useControls(combined);
  const controls = useMemo(
    () => ({
      base: baseControls,
      first: firstControls,
      second: secondControls,
      combined: combinedControls,
    }),
    [baseControls, firstControls, secondControls, combinedControls],
  );
  return {
    states: {
      base: base.state,
      first: first.state,
      second: second.state,
      combined: combined.state,
    },
    controls,
  };
}
