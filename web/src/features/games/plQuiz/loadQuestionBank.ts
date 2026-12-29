import { readQuestionBank, type QuestionBank } from "./questionBank";

/**
 * The shipped bank, checked. The file is its own chunk, asked for only when the quiz opens:
 * the games page and every other page of the site load without it.
 */
export async function loadQuestionBank(): Promise<QuestionBank> {
  const file: { default: unknown } = await import("./questions.json");
  return readQuestionBank(file.default);
}
