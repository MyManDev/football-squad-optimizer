import { quizMemory } from "../plQuiz/quizStorage";

/**
 * What PL TARİHİ keeps on this device: the questions already seen and the best score, under
 * its own keys, apart from PL QUIZ's.
 */
export const HISTORY_MEMORY = quizMemory("squadopt.plHistory");

export const SEEN_STORAGE_KEY = HISTORY_MEMORY.seenKey;
export const BEST_STORAGE_KEY = HISTORY_MEMORY.bestKey;
