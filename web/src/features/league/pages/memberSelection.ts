/**
 * The member page's one resolver: which advice a link selects, with the device's statement
 * beside the publish and the service. The page's reads (`useLeagueMemberData`) and its view
 * (`useMemberAdviceView`) both resolve through here from the same inputs, so the selection
 * the page reads is the selection the view shows, never one resolved without the device
 * in one place and with it in the other.
 */

import type { AdviceCapabilities } from "../advice/adviceCapabilities";
import type { AdviceRequest } from "../advice/adviceClient";
import { DEFAULT_CARRIED_CHOICE } from "../advice/carriedValue";
import {
  resolvePublishedAdvice,
  type DeviceComputable,
  type PublishedAdviceSelection,
} from "../advice/adviceSelection";
import { deviceComputable } from "../device/computable";
import type { EntryAdviceIndex, EntrySquad } from "../types";

export interface MemberSelectionInputs {
  squad: EntrySquad;
  index: EntryAdviceIndex | null;
  capabilities: AdviceCapabilities | null;
}

export interface MemberSelection {
  onDevice: DeviceComputable | undefined;
  resolve: (params: URLSearchParams) => PublishedAdviceSelection;
}

export function memberSelection({
  squad,
  index,
  capabilities,
}: MemberSelectionInputs): MemberSelection {
  const onDevice = deviceComputable(squad);
  const resolve = (params: URLSearchParams) =>
    resolvePublishedAdvice(
      params,
      squad.league_id,
      squad.entry.entry_id,
      index,
      { season: squad.season, gameweek: squad.gameweek },
      capabilities,
      onDevice,
    );
  return { onDevice, resolve };
}

/**
 * What the device is asked for: the selection's request with the chip, the Top 100 weight
 * and the manager's word the page shows, and the value of a kept transfer, which is the
 * default where the link names none. Without the service's capabilities the request
 * carries none of them, and a word left out would have the device solve the plain plan
 * in its place.
 */
export function deviceRequestFor(selection: PublishedAdviceSelection): AdviceRequest {
  const { request } = selection;
  return {
    ...request,
    chip: request.chip ?? selection.chip.chip,
    top100Weight: request.top100Weight ?? selection.top100.weight,
    carriedValue: request.carriedValue ?? DEFAULT_CARRIED_CHOICE,
    managersWord: (request.managersWord ?? false) || selection.evidence.on,
  };
}
