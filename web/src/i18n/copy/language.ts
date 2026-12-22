import type { MessageSchema } from "../messageSchema";

export const en = {
  label: "Language",
  tr: "Türkçe",
  en: "English",
} as const;

export const tr: MessageSchema<typeof en> = { label: "Dil", tr: "Türkçe", en: "English" };
