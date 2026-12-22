import type { MessageSchema } from "../messageSchema";

export const en = {
  week: (count: number) => `${count} week${count === 1 ? "" : "s"}`,
} as const;

export const tr: MessageSchema<typeof en> = {
  week: (count) => `${count} hafta`,
};
