import type { MessageSchema } from "../messageSchema";

export const en = {
  label: "Colours",
  light: "Day",
  dark: "Night",
} as const;

export const tr: MessageSchema<typeof en> = { label: "Renkler", light: "Gündüz", dark: "Gece" };
