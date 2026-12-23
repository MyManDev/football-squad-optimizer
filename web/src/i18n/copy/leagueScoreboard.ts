import type { MessageSchema } from "../messageSchema";

export const en = {
  title: "Weekly Scoreboard",
  loading: "Loading the scoreboard…",
  notPublished: "The scoreboard is not published yet.",
  notAvailable: "The scoreboard could not be read.",
  /** The table's name, from what its columns show (`figures`). */
  caption: (figures: readonly string[]) =>
    figures.length === 0 ? "Finished gameweeks" : `Per finished gameweek: ${figures.join(", ")}`,
  figures: {
    members: "the league members' mean net",
    top100: "the Top-100 mean",
    average: "the FPL average",
    highest: "the highest score",
  },
  gameweek: "GW",
  members: "League Members · Mean Net",
  top100: "Top-100 · Mean",
  average: "FPL Average",
  highest: "Highest",
  /** A screen reader's word for a cell the table leaves empty. */
  noFigure: "no figure",
  noGameweek: "No gameweek has finished yet.",
  cumulative: (gameweek: number) => `cumulative through GW${gameweek}`,
} as const;

export const tr: MessageSchema<typeof en> = {
  title: "Haftalık skor tablosu",
  loading: "Skor tablosu yükleniyor…",
  notPublished: "Skor tablosu henüz yayımlanmadı.",
  notAvailable: "Skor tablosu okunamadı.",
  caption: (figures) =>
    figures.length === 0
      ? "Biten oyun haftaları"
      : `Biten her oyun haftası için: ${figures.join(", ")}`,
  figures: {
    members: "lig üyelerinin ortalama neti",
    top100: "Top-100 ortalaması",
    average: "FPL ortalaması",
    highest: "en yüksek puan",
  },
  gameweek: "OH",
  members: "Lig üyeleri · ortalama net",
  top100: "Top-100 · ortalama",
  average: "FPL ortalaması",
  highest: "En yüksek",
  noFigure: "veri yok",
  noGameweek: "Henüz biten oyun haftası yok.",
  cumulative: (gameweek) => `OH${gameweek} sonuna kadar kümülatif`,
};
