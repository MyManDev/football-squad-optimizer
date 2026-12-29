import type { Language } from "../../../i18n/messages";

/**
 * The kept-transfer value copy, in both languages. It lives beside the controls that read
 * it, like the Top 100 copy, and the honesty sweep walks it entry by entry.
 */
export interface CarriedValueCopy {
  legend: string;
  model: string;
  help: string;
  /** The choice as the plan's summary line names it. */
  summary: (choice: string) => string;
}

const en: CarriedValueCopy = {
  legend: "Value of a kept transfer",
  model: "Automatic",
  help: "A transfer you do not use carries over to next week. A transfer is advised only when it gains more points than this.",
  summary: (choice) => `Kept transfer ${choice}`,
};

const tr: CarriedValueCopy = {
  legend: "Elde kalan transferin değeri",
  model: "Otomatik",
  help: "Kullanmadığın transfer haftaya devreder. Bir transfer, ancak bundan fazla puan kazandırıyorsa önerilir.",
  summary: (choice) => `Elde kalan transfer ${choice}`,
};

export const CARRIED_VALUE_COPY: Record<Language, CarriedValueCopy> = { en, tr };
