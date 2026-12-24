const labNames = { node: 'Follow a pointer', link: 'Change a link', order: 'Arrange the lines', option: 'Choose an answer' };
const boardNames = { fill_blank: 'Fill in the blank', find_bug: 'Find the bug', ordering: 'Arrange the lines' };

export function taskName(task) {
  return task.kind === 'lab' ? labNames[task.pick] : boardNames[task.kind];
}

// The recap in groups (design doc 8.2): what went how, and why some still need a
// check. A check without feedback is never sorted by right or wrong: its group says
// only that the answer is saved.
const RECAP = [
  { key: 'own', title: 'On your own', note: 'Right on the first try, with no help.', hows: ['independent'] },
  { key: 'fixed', title: 'Fixed it yourself', note: 'Right after another try, still without help.', hows: ['corrected'] },
  { key: 'helped', title: 'Done with help', note: 'An exercise like these, done on your own later, will check them.', hows: ['assisted'] },
  { key: 'check', title: 'Still to check', note: 'Not yet done on your own. They can come back in a later plan.', hows: ['missed', 'skipped'] },
  { key: 'saved', title: 'Answers saved', note: 'Checks without feedback. Your answers are kept.', hows: ['recorded', 'saved'] },
];

export function recapGroups(summary) {
  const groups = RECAP.map(g => ({ key: g.key, title: g.title, note: g.note, items: [] }));
  const at = Object.fromEntries(RECAP.flatMap((g, i) => g.hows.map(h => [h, i])));
  for (const item of summary || []) {
    // "corrected" also means right on the first try on one seen before: no other try then
    const how = recordedOnly(item) && item.how !== 'skipped' ? 'saved'
      : item.how === 'corrected' && item.retried === false ? 'independent' : item.how;
    const g = groups[at[how] ?? at.saved];
    g.items.push(item);
  }
  return groups.filter(g => g.items.length > 0);
}

// The kind of exercise a recap line was, for the course's exercises: Insert at Tail
// as a fill-in and as an ordering have the same title.
export function recapKind(item) {
  const [source, , type] = String(item?.item_key ?? '').split(':');
  return source === 'op' ? boardNames[type] ?? null : null;
}

// A line of the progress view's "Independent work": the exercise and its kind (a
// lesson's fill-in, bug hunt and ordering of one operation share a title). The day
// goes after it, kept on one line (a narrow screen broke 2026-12-23 at a hyphen).
/** A decision's estimated model cost in the teacher's words (teaching/cost.py's estimate). */
export function costWords(c) {
  if (!c) return 'none (no model call)';
  if (c.usd == null) return c.why === 'no_rate' ? 'no estimate (no rate for this model)' : 'no estimate (no token counts)';
  const note = c.billed === false ? ' (not billed: a fake model)' : c.billed == null ? ' (client not recorded)' : '';
  return `$${c.usd.toFixed(6)}${note}`;
}

export function sourceName(source) {
  return [source?.exercise, boardNames[source?.kind]].filter(Boolean).join(' · ');
}

export function recordedOnly(task) {
  return ['diagnose', 'probe', 'assessment'].includes(task?.purpose);
}

export function canAsk(view) {
  return view.screen === 'task' && ['practice', 'review'].includes(view.task.purpose)
    && view.actions.includes('help');
}

export function instructions(task) {
  if (task.prompt) return task.prompt;
  if (task.kind === 'find_bug') {
    if (task.phase === 'line') return 'Select the first incorrect line.';
    if (task.phase === 'fix') return 'Choose a replacement for line ' + (task.found_line + 1) + '.';
    return 'The replacement is shown in the code.';
  }
  if (task.kind === 'fill_blank') {
    const slot = task.slots.find(s => s.slot_id === task.active_slot);
    return slot ? 'Complete the blank on line ' + (slot.line + 1) + '.' : 'All blanks completed.';
  }
  if (task.kind === 'ordering') return 'Choose ' + task.slots + ' lines in execution order. Leave the extra lines out.';
  return '';
}

export function boardLines(task) {
  if (task.kind === 'lab') return task.code;
  return task.pseudocode?.map((line, i) => {
    if (task.kind === 'find_bug' && task.found_line === i && task.fixed_text) return task.fixed_text;
    if (task.kind !== 'fill_blank') return line;
    const slot = task.slots.find(s => s.line === i);
    return slot?.filled ? line.replace('___', () => slot.filled) : line;
  });
}

// Only describe outcomes the public view explicitly reveals. Completion also
// covers a failed one-shot check and an ungraded prediction.
export function teacherTurn(view, afterDemo = false) {
  const { screen, task, result, help, message } = view;
  if (screen === 'welcome') return { pose: 'wave', title: 'Hi, I’m Mira!', text: 'We’ll practise linked lists together. Try each step on the board. Tap me to review what I said.' };
  if (screen === 'paused') return { title: 'Take your time', text: 'We can pick up at the same step when you’re ready.' };
  if (screen === 'summary' || screen === 'ended') {
    return { title: 'Let’s look back', text: 'Your recap shows which tasks you did independently and where you used help.' };
  }
  if (task.purpose === 'assessment') return { title: result ? 'Answer recorded' : 'Independent check', text: result ? 'Continue when you’re ready.' : 'Take your time. Choose your answer without hints.' };
  if (recordedOnly(task)) return { title: result ? 'Prediction recorded' : 'What do you predict?', text: result ? 'Let’s move on when you’re ready.' : 'Take your time and make a prediction on the board.' };
  if (screen === 'help') {
    if (help.demo) return {
      pose: 'explain',
      title: afterDemo ? 'What stayed the same?' : 'Let’s run one line',
      text: afterDemo ? 'Compare the label that moved with the arrows on the nodes. Where can you still walk from head?' : 'Watch the pointer labels and the arrows as you run this step.',
    };
    return { pose: 'question', title: 'Let’s look at one step', text: help.text };
  }
  if (['transfer', 'challenge'].includes(task.purpose)) {
    if (!result) return { title: 'Your turn', text: 'Try this one independently. You have one attempt, without hints.' };
    return { title: result.outcome === 'correct' ? 'You did it on your own!' : 'Check complete', text: message, pose: result.outcome === 'correct' ? 'happy' : '' };
  }
  if (result?.outcome === 'correct') {
    const line = result.target === 'line';
    const text = line ? 'You located the bug. Now choose how to repair that line.'
      : !result.complete ? 'That blank is right. Let’s try the next one.'
      : task.item_key === 'lab:tail' ? 'You connected the new node without losing any of the original nodes.'
      : task.kind === 'find_bug' ? 'You found the line and fixed it.'
      : task.kind === 'ordering' ? 'Your lines run in a valid order.'
      : 'You completed “' + task.title + '”.';
    return { pose: 'happy', title: result.complete ? 'Nice work!' : 'That step is right', text };
  }
  if (result?.outcome === 'wrong' && message && task.item_key === 'lab:tail' && !view.offer && result.attempt === 1 && canAsk(view)) {
    return { pose: 'question', title: 'What changed on line 4?', text: 'You chose “' + result.choice + '”. Want to trace that line on the diagram together?' };
  }
  if (result?.outcome === 'wrong' && message) {
    return { pose: 'question', title: view.offer ? 'Want to work through it?' : 'Let’s look again', text: message };
  }
  if (!message && task.item_key === 'lab:tail') {
    return { title: 'Let’s connect one node', text: 'The walk to the tail is written for you. What should change so the walk reaches the new node?' };
  }
  return { title: taskName(task), text: message || instructions(task) };
}

export function turnKey(view) {
  return [view.run_id, view.task?.instance_id, view.screen, view.revision].join('/');
}

export function shownId(view) {
  if (view.screen === 'help') return view.help.help_id;
  if (view.screen === 'task') return view.task.instance_id;
  return null;
}

// ── the server's teacher turn (TA5): reviewed lines, never model text ─────────

// A turn's intent picks Mira's pose. Predictions and checks keep one calm pose
// (UI doc 4.1: no animation hints at an answer).
const POSE = {
  greet: 'wave', praise: 'happy', offer: 'question', ask: 'question', feedback: 'question',
  demonstrate: 'explain', explain: 'explain',
};

function turnTitle(view, turn, base, afterDemo) {
  const { screen, task, help } = view;
  if (turn.intent === 'think') return 'One moment';
  if (screen === 'help') {
    if (help?.compare) return 'Two programs, one list';
    if (help?.video) return 'A short video';
    if (help?.demo) return afterDemo ? 'What changed?' : 'Let’s run one line';
    return 'One step to think about';
  }
  if (task?.purpose === 'explain') return 'Why does it work?';
  if (task?.purpose === 'guided') return 'Change one arrow';
  if (turn.intent === 'offer') return 'Want to work through it?';
  if (turn.intent === 'praise' && !['summary', 'ended'].includes(screen)
      && !['transfer', 'challenge'].includes(task?.purpose)) return 'Nice work!';
  return base.title;
}

// What Mira says now: the server's turn when it sent one for this screen, else the
// page's own fallback (teacherTurn). Buttons are only actions the screen accepts.
export function teacherUI(view, afterDemo = false) {
  const base = teacherTurn(view, afterDemo);
  const turn = view.teacher_turn;
  if (!turn?.text || (turn.instance_id ?? null) !== (view.task?.instance_id ?? null)) {
    return { ...base, buttons: [], anchor: null };
  }
  const neutral = recordedOnly(view.task) && view.screen !== 'help';
  const buttons = (turn.buttons || []).filter(b => view.actions.includes(b.action));
  return {
    pose: neutral ? undefined : POSE[turn.intent] ?? base.pose,
    title: neutral ? base.title : turnTitle(view, turn, base, afterDemo),
    text: turn.text,
    buttons,
    anchor: turn.anchor ?? null,
    turnId: turn.turn_id,
  };
}

// The label the teacher gave an action on this screen, else the page's own.
export function buttonLabel(view, action, fallback) {
  return view.teacher_turn?.buttons?.find(b => b.action === action)?.label ?? fallback;
}

// Typing a question to the teacher (UI doc 4.3): practice and review only. A prediction,
// a check, a side question or a decision still coming has rules, not answers.
export function canQuestion(view) {
  if (view.status !== 'active' || view.pending || view.side) return false;
  if (!['task', 'result', 'help'].includes(view.screen)) return false;
  return ['practice', 'review'].includes(view.task?.purpose);
}

// Milestones speak between exercises, never over an open task or a help (UI doc 4.3.5).
export function milestonesToShow(view) {
  if (!['result', 'summary', 'ended', 'welcome'].includes(view.screen)) return [];
  return (view.milestones || []).filter(m => m?.event_id && m.says);
}

// What the student picked before on this step (the server sends only the step on
// screen). Not for an order: the board keeps the lines they placed.
export function earlierPicks(task) {
  if (!task || recordedOnly(task) || task.kind === 'ordering' || task.pick === 'order') return [];
  return [...new Set((task.earlier || []).map(p => p?.choice).filter(c => typeof c === 'string' && c))];
}

// A video link the page may open: https only.
export function videoLink(video) {
  try {
    const url = new URL(video?.url);
    return url.protocol === 'https:' ? url.href : null;
  } catch {
    return null;
  }
}
