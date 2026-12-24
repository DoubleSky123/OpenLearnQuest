/**
 * The task line under a question's title: which value goes where, in the words
 * the pseudocode uses. Shared by the regular game (AgenticSession) and the lesson
 * page (teaching/lesson.js), which reads the same fields from the server's public
 * board.
 *
 * Professor feedback: "Insert at Position" alone doesn't tell the student WHICH
 * index/value. "index" (not "position") matches the pseudocode variable and the
 * 0-based labels shown under the nodes.
 */
export function questionInstruction(q) {
  const v = q.operationValue, p = q.operationPosition;
  switch (q.operation) {
    case 'insertAtHead':     return v != null ? `Insert ${v} at the head` : null;
    case 'insertAtTail':     return v != null ? `Insert ${v} at the tail` : null;
    case 'insertIntoEmpty':  return v != null ? `Insert ${v} into the empty list` : null;
    case 'insertAtPosition': return `Insert ${v ?? '?'} at index ${p ?? '?'}`;
    case 'removeAtPosition': return `Remove the node at index ${p ?? '?'}`;
    case 'removeAtHead':     return 'Remove the head node';
    case 'removeAtTail':     return 'Remove the last node';
    case 'deleteEntireList': return 'Delete every node in the list';
    default:                 return null;   // reverse/merge/cycle/sort — title + goal state suffice
  }
}
