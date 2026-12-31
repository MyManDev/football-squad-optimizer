import type { QuizMemory } from "./quizStorage";

/**
 * What a quiz game hands a round that the round itself does not know: the game's name, the
 * words for its categories, where it keeps its memory, and the line a shared result is. The
 * questions, the clock, the keys, the marking and the titles are the same in every game.
 */
export interface RoundSetting<Category extends string> {
  /** The game's name, in the top row. */
  name: string;
  /** The tag on a question's board. */
  categoryName: (category: Category) => string;
  /** What this game keeps on the device: the questions seen and the best score. */
  memory: QuizMemory;
  shareText: (score: number, total: number, rank: string) => string;
  /** A line on the result's board, such as the category the round was played in. */
  resultNote?: string;
  /** A second way on from the result, such as back to the categories. */
  leave?: { label: string; onLeave: () => void };
}
