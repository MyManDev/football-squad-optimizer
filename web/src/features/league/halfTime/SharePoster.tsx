/**
 * The last poster's two buttons: its image, handed to the phone's own share sheet or saved,
 * and the address of the member's report.
 */

import { useRef, useState } from "react";

import { useShellLayout } from "../../../design/shell/layout";
import { halfTimeAddress } from "../../../lib/leagueAddresses";
import type { HalfTimeCopy } from "./copy";
import { summaryImage } from "./posterImage";
import type { HalfTimeMember } from "./report";
import styles from "./HalfTime.module.css";

function save(file: File) {
  const url = URL.createObjectURL(file);
  const link = document.createElement("a");
  link.href = url;
  link.download = file.name;
  link.click();
  // The download has taken the file by the next turn.
  setTimeout(() => URL.revokeObjectURL(url));
}

export function SharePoster({
  member,
  rows,
  copy,
}: {
  member: HalfTimeMember;
  rows: readonly (readonly [label: string, value: string])[];
  copy: HalfTimeCopy;
}) {
  const buttons = useRef<HTMLDivElement>(null);
  const phone = useShellLayout() === "phone";
  const [said, setSaid] = useState<"copied" | "noImage" | null>(null);
  const address = new URL(halfTimeAddress(member.entry_id), location.origin).href;

  async function image() {
    setSaid(null);
    try {
      const face = buttons.current!.parentElement!;
      const blob = await summaryImage(face, {
        title: copy.title,
        team: member.team_name,
        manager: member.manager_name,
        rows,
        address: address.replace(/^https?:\/\//, "").replace(/\/\d+$/, ""),
      });
      const file = new File([blob], `${copy.title} ${member.team_name}.png`, { type: blob.type });
      if (phone && navigator.canShare?.({ files: [file] }))
        await navigator.share({ files: [file] });
      else save(file);
    } catch (error) {
      // A share sheet closed without a choice is an answer, not a failure.
      if (!(error instanceof DOMException && error.name === "AbortError")) setSaid("noImage");
    }
  }

  async function copyLink() {
    try {
      await navigator.clipboard.writeText(address);
      setSaid("copied");
    } catch {
      setSaid(null);
    }
  }

  return (
    <div className={styles.share} ref={buttons}>
      <button type="button" onClick={() => void image()}>
        {phone ? copy.share : copy.save}
      </button>
      <button type="button" data-quiet onClick={() => void copyLink()}>
        {said === "copied" ? copy.copied : copy.link}
      </button>
      <p role="status">{said === "noImage" ? copy.noImage : ""}</p>
      <span className="visually-hidden" role="status">
        {said === "copied" ? copy.copied : ""}
      </span>
    </div>
  );
}
