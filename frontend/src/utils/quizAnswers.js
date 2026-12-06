/**
 * Every option key that scores on an Australia Merged quiz card.
 *
 * A card names all its right answers in `answers` (a dead heat has more than
 * one); `answer` is the first of them, kept for anything older that reads it.
 */
export function rightAnswers(card) {
  return card.answers?.length ? card.answers : [card.answer];
}
