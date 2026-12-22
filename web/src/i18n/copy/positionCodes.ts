import type { MessageSchema } from "../messageSchema";

/** The position as the week's list leads a row with it: a short code, not a word. */
export const en = {
  GK: "GK",
  DEF: "DEF",
  MID: "MID",
  FWD: "FWD",
} as const;

export const tr: MessageSchema<typeof en> = {
  GK: "K",
  DEF: "D",
  MID: "OS",
  FWD: "F",
};
