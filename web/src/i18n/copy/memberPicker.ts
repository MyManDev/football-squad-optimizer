import type { MessageSchema } from "../messageSchema";

export const en = {
  title: "Who are you?",
  legend: "Pick Your Name",
  search: "Team Name, Manager Name or ID",
  find: "Find",
  noMatch: "No Matching Member",
  otherLeague: "Enter a Different League Number",
  findInTable: "Find Yourself in the Table",
  empty: "This league's member list is empty.",
} as const;

export const tr: MessageSchema<typeof en> = {
  title: "Sen kimsin?",
  legend: "Adını seç",
  search: "Takım adı, menajer adı ya da ID",
  find: "Bul",
  noMatch: "Eşleşen üye yok",
  otherLeague: "Başka bir lig numarası gir",
  findInTable: "Tabloda kendini bul",
  empty: "Bu ligin üye listesi boş.",
};
