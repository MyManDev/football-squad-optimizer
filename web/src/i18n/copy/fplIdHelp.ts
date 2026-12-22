import type { MessageSchema } from "../messageSchema";

// Where the league ID is read from on the FPL site, folded under the entry page's field.
export const en = {
  title: "Where is my FPL ID?",
  league:
    "Sign in on the FPL site and open your league under Leagues & Cups. Your league ID is the number after /leagues/ in the address:",
  entry:
    "Sign in on the FPL site and open Points. Your team's number is the one after /entry/ in the address:",
  newTab: "opens in a new tab",
} as const;

export const tr: MessageSchema<typeof en> = {
  title: "FPL ID'm nerede?",
  league:
    "FPL sitesine giriş yap ve Leagues & Cups bölümünden ligini aç. Lig numaran, adreste /leagues/ kısmından sonraki sayıdır:",
  entry:
    "FPL sitesine giriş yap ve Points sayfasını aç. Takım numaran, adreste /entry/ kısmından sonraki sayıdır:",
  newTab: "yeni sekmede açılır",
};
