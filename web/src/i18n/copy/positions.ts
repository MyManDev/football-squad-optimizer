import type { MessageSchema } from "../messageSchema";

/** The position word for a published position code, lower case to sit inside a line. */
export const en = {
  GK: "goalkeeper",
  DEF: "defender",
  MID: "midfielder",
  FWD: "forward",
} as const;

export const tr: MessageSchema<typeof en> = {
  GK: "kaleci",
  DEF: "defans",
  MID: "orta saha",
  FWD: "forvet",
};
