import type { MessageSchema } from "../messageSchema";

export const en = {
  pitchLabel: "Starting Eleven by Position",
  captainLabel: "captain",
  viceCaptainLabel: "vice-captain",
} as const;

export const tr: MessageSchema<typeof en> = {
  pitchLabel: "Pozisyona göre ilk on bir",
  captainLabel: "kaptan",
  viceCaptainLabel: "yedek kaptan",
};
