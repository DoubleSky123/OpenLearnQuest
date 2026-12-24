/**
 * The text of an ordering block. A block from the lesson page (teaching/LessonBoards)
 * carries its own text (`label`, the server's public block); the game's blocks are
 * indexes into the question's pseudocode and distractors.
 */
export function blockText(item, currentLevel) {
  if (item.label != null) return item.label;
  return item.isDistractor
    ? currentLevel.distractors[item.index]
    : currentLevel.pseudocode[item.index];
}
