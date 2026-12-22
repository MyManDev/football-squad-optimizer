import type { MessageSchema } from "../messageSchema";

export const en = {
  loading: "Loading…",
  gameweekShort: (gameweek: number) => `GW${gameweek}`,
  pageFailed: "This page could not be drawn.",
  pageFailedBody: "Reloading fetches the current version.",
  reload: "Reload",
} as const;

export const tr: MessageSchema<typeof en> = {
  loading: "Yükleniyor…",
  gameweekShort: (gameweek) => `OH${gameweek}`,
  pageFailed: "Bu sayfa çizilemedi.",
  pageFailedBody: "Yeniden yüklemek güncel sürümü getirir.",
  reload: "Yeniden yükle",
};
