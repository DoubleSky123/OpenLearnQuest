// Finding a starting point (TA6.6 C) as pure functions: which of its screens a view is, and
// the few words the server leaves to the page. An answer is never marked right or wrong here,
// and nothing on these screens may look as if it were.

const OWN_LABEL = { submit: 'Save my answer', skip: 'Skip this question', finish: 'End the questions', pause: 'Pause',
  resume: 'Resume', start: 'Find my starting point', help: 'See an example', continue: 'Back' };

/** What this view shows: `lesson` when another window chose a unit meanwhile, `unavailable`
 * when the server no longer has these questions, `placed` when it is over. */
export function placementScreen(view) {
  if (view.lesson) return 'lesson';
  if (view.placement?.status === 'unavailable') return 'unavailable';
  if (view.screen === 'help') return view.help?.demo ? 'example' : 'other';
  if (view.screen === 'task') return view.task?.kind === 'lab' ? 'question' : 'other';
  return ['welcome', 'paused', 'placed'].includes(view.screen) ? view.screen : 'other';
}

/** A move's words: the server's, else the page's own. */
export function placementLabel(view, action) {
  return view.placement?.labels?.[action] ?? OWN_LABEL[action];
}

/** The moves of the first screen, in reading order, the primary one first. */
export function firstMoves(view) {
  return ['start', 'help', 'skip'].filter(a => view.actions.includes(a))
    .map(a => ({ action: a, label: placementLabel(view, a), primary: a === 'start' }));
}

/** Words, never a bar: it usually ends sooner, and a bar would read as a score. */
export function questionCount(view) {
  const { asked = 0, most } = view.placement ?? {};
  return `Question ${asked + 1}${most ? ` of up to ${most}` : ''}`;
}

/** The line above the board. Some questions have none: with code under it, the diagram shows
 * the moment before that code runs. A question about the diagram alone needs no line. */
export function captionOf(task) {
  if (task.caption) return task.caption;
  const lines = task.code?.length ?? 0;
  return ['', 'Before the line runs', 'Before the two lines run'][lines] ?? 'Before the lines run';
}

/** Mira's line for this screen (lesson.lessonTurn), without what the card beside her holds:
 * the title of the first screen is its heading, and the moves are its buttons. */
export function besideTheCard(turn) {
  return turn && { ...turn, title: '', actions: [] };
}

// ── the learning profile ─────────────────────────────────────────────────────────────

/** Items that have the same reason, with the reason said once: [{ why, names }], in order.
 * For what was not assessed: up to ten names, and mostly two reasons. */
export function byReason(items) {
  const out = [];
  for (const { name, why } of items) {
    const same = out.find(r => r.why === why);
    if (same) same.names.push(name);
    else out.push({ why, names: [name] });
  }
  return out;
}
