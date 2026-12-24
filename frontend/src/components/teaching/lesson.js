// The lesson page (LessonSession) as pure functions: what the game's boards draw from
// the server's public view, and what Mira says. Nothing here judges an answer: a pick
// is right or wrong only when the server's view says so (TA6.5, "server-confirmed
// results"). Pure, so Vitest pins it (lesson.test.js).
import { fillBlankState } from '../../services/tutorOpener';
import { questionInstruction } from '../../services/questionText';
import { getCurrentPattern } from '../../utils/helpers';

// ── the boards ────────────────────────────────────────────────────────────────

/** The question as the game's helpers read it (operation + the public board). */
export function boardQuestion(task) {
  return { operation: task.operation, title: task.title, ...(task.board || {}) };
}

/** The task line under the title ("Insert 13 at the head"), or null. */
export function instructionOf(task) {
  return task ? questionInstruction(boardQuestion(task)) : null;
}

/**
 * The fill-in board: its blanks (options by the server's opaque ids), the open
 * blank's line, the line whose last pick the server judged wrong, and the list after
 * the solved lines (the game's step oracle, fillBlankSteps, on the confirmed picks).
 */
export function fillBoard(task, result) {
  const slots = task.slots || [];
  const blanks = Object.fromEntries(slots.map(s => [s.line, {
    options: (s.options || []).map(o => ({ key: o.id, label: o.label })),
    filled: s.filled ?? null,
  }]));
  const open = slots.find(s => s.slot_id === task.active_slot) ?? null;
  const wrong = !!open && result?.outcome === 'wrong' && result.target === open.slot_id;
  const question = { ...boardQuestion(task), pseudocode: task.pseudocode || [], blanks: slots.map(s => ({ line: s.line })) };
  let execution = null;
  try {
    execution = fillBlankState(question, slots.map(s => s.filled ?? null), null).execution;
  } catch {
    execution = null;                       // an operation the oracle doesn't draw: the list alone
  }
  return {
    blanks,
    activeLine: open ? open.line : null,
    errorLine: wrong ? open.line : null,
    done: !open,
    execution,
    slotAt: line => slots.find(s => s.line === line) ?? null,
  };
}

/** The find-the-bug board, from the server's phase and the last judged pick. */
export function bugBoard(task, result) {
  const phase = task.phase === 'line' ? 'identify' : task.phase;      // 'identify' | 'fix' | 'done'
  const wrong = result?.outcome === 'wrong';
  const fixOptions = (task.fix_options || []).map(o => ({ key: o.id, label: o.label }));
  return {
    phase,
    foundLine: task.found_line ?? null,
    wrongLine: wrong && result.target === 'line' && phase === 'identify' ? result.line ?? null : null,
    fixOptions,
    wrongFix: wrong && result.target === 'fix' && phase === 'fix'
      ? fixOptions.find(o => o.label === result.choice)?.key ?? null : null,
    fixedText: task.fixed_text ?? null,
    explanation: task.explanation ?? null,
  };
}

/** The list drawn under the find-the-bug code: the goal once the server says it is fixed. */
export function bugListValues(task, done) {
  const board = task.board || {};
  if (done && task.operation !== 'detectCycle' && Array.isArray(board.goalPattern)) return board.goalPattern;
  return getCurrentPattern(board.initialNodes || []);     // a cycle is drawn from cycleTo, not from next
}

/**
 * The ordering board: the blocks placed (in order) and the ones left in the pool.
 * `placed` = block ids the student put down (the page's selection). On the result
 * screen the selection is spent: the order shown is the one the server accepted
 * (`result.choice`, one line per block).
 */
export function orderBoard(task, placed, result) {
  const blocks = task.blocks || [];
  const byId = Object.fromEntries(blocks.map(b => [b.id, b]));
  const slots = task.slots ?? 0;
  if (result?.outcome === 'correct' && result.complete && typeof result.choice === 'string') {
    const lines = result.choice.split('\n');
    const left = [...blocks];
    for (const line of lines) {
      const i = left.findIndex(b => b.label === line);
      if (i >= 0) left.splice(i, 1);
    }
    return { placed: lines.map((label, i) => ({ id: 'accepted' + i, label })), pool: left, full: true,
      wrong: false, correct: true };
  }
  const ids = (placed || []).filter(id => byId[id]);
  const full = slots > 0 && ids.length === slots;
  const text = ids.map(id => byId[id].label).join('\n');
  return {
    placed: ids.map(id => byId[id]),
    pool: blocks.filter(b => !ids.includes(b.id)),
    full,
    // the server judged exactly this order wrong: the board says so until a block moves
    wrong: full && result?.outcome === 'wrong' && result.target === 'order' && result.choice === text,
    correct: false,
  };
}

/** The order to send now, or null: the board is full and this order was not just sent. */
export function orderToSend(task, placed, lastSent) {
  const ids = placed || [];
  if (!task.slots || ids.length !== task.slots) return null;
  return ids.join(',') === lastSent ? null : ids;
}

// ── Mira ──────────────────────────────────────────────────────────────────────

// Predictions and checks never come up in a lesson; a new question's intro stays calm.
const POSE = { greet: 'wave', praise: 'happy', feedback: 'question', explain: 'explain',
  offer: 'question', ask: 'question' };

/**
 * What Mira says now, as GameMira takes it: the server's teacher turn for the screen
 * on view (a reviewed line, never the page's own), its buttons = actions the screen
 * accepts. None (a resumed question with nothing new to say): Mira is quiet.
 */
/** The page's label for `next`: the last question's leads to the recap. Mira's own
 * Next button says the same (found in the walk: "Next" beside "Finish the lesson"). */
function nextLabel(view) {
  const last = view.progress && view.progress.done >= view.progress.planned;
  return last ? 'Finish the lesson →' : 'Next question →';
}

export function lessonTurn(view) {
  const t = view.teacher_turn;
  if (!t?.text || (t.instance_id ?? null) !== (view.task?.instance_id ?? null)) return null;
  const key = String(t.turn_id || '').replace(/^tt\d+-/, '');
  const buttons = (t.buttons || []).filter(b => (view.actions || []).includes(b.action));
  return {
    id: t.turn_id,
    rev: t.revision ?? null,
    title: t.title ?? '',
    text: t.text,
    // Group B's one question, on a line of its own under her words
    note: t.question ?? null,
    pose: POSE[t.intent] ?? '',
    kind: key === 'game_step' ? 'step' : key,
    actions: buttons.map((b, i) => ({
      id: b.action, label: b.action === 'next' ? nextLabel(view).replace(' →', '') : b.label, primary: i === 0,
    })),
    helpId: t.help_id ?? null,
    answersQuestion: !!t.answers_question,
    praise: t.intent === 'praise',
    source: 'server',
  };
}

// Praise is said once per turn (TA6.5 §8: dedupe praise by the turn's stable identity
// across a resume). The server keeps a turn's id when the page is reloaded or the
// lesson reopened; the tab remembers which praise turns of a run Mira already said, and
// one on screen again then stays quiet (a tap shows it). Only praise: a hint or a
// question is said again, it may not have been read.
const PRAISED = 'ta-mira-praised:';
function tabStore() {
  try { return globalThis.sessionStorage ?? null; } catch { return null; }
}
function praisedIds(store, runId) {
  try { return JSON.parse(store.getItem(PRAISED + runId)) || []; } catch { return []; }
}
/** The turn's id when it is praise (the only kind said once), else null. */
export const praiseId = turn => (turn?.praise && turn.id) || null;
export function praisedBefore(runId, id, store = tabStore()) {
  return !!store && !!runId && !!id && praisedIds(store, runId).includes(id);
}
export function rememberPraise(runId, id, store = tabStore()) {
  if (!store || !runId || !id) return;
  const ids = praisedIds(store, runId).filter(x => x !== id);
  try {
    store.setItem(PRAISED + runId, JSON.stringify([...ids, id].slice(-20)));
  } catch { /* a full or closed store: the praise may be said again, nothing else changes */ }
}

/** What Mira is doing while the page waits for her (Group B writes her own line on a
 * lesson question: `pending.about` = the wrong answer, the help asked for, a question). */
const PENDING_LINE = {
  wrong_answer: 'Mira is looking at what your answer does. You can keep working.',
  help: 'Mira is choosing how to help. You can keep working.',
  question: 'Mira is thinking about your question. You can keep working.',
};
const THINKING_LINE = {
  wrong_answer: 'Looking at what your answer does…',
  help: 'Choosing how to help…',
  question: 'Thinking about your question…',
};

export function pendingLine(view) {
  return PENDING_LINE[view.pending?.about] ?? 'Mira is choosing what comes next. You can keep working.';
}

export function thinkingLine(view) {
  return THINKING_LINE[view.pending?.about] ?? THINKING_LINE.wrong_answer;
}

/** The question the student typed, shown above Mira while she thinks about it and above
 * her answer when it comes (Group B answers in her next turn, never in the reply box).
 * `asked` = useLessonConvo's record of it ({question, inTurn, rev}). A move in between
 * drops the decision: the turn that follows answers that move, not the question. */
export function askedAbove(asked, view, turn) {
  if (!asked?.inTurn || !asked.question) return null;
  if (view.pending?.about === 'question' && (view.revision ?? -1) === asked.rev) return asked.question;
  if (turn?.answersQuestion && turn.rev != null && asked.rev != null && turn.rev > asked.rev) return asked.question;
  return null;
}

/** The button the page shows for an action (the teacher's label when Mira offers it). */
export function labelFor(view, action, fallback) {
  return view.teacher_turn?.buttons?.find(b => b.action === action)?.label ?? fallback;
}

/** The moves that end a question's result screen: next, or the unlock's choice. */
export function resultMoves(view) {
  if (view.screen !== 'result') return [];
  const out = [];
  if (view.actions.includes('advance')) out.push({ action: 'advance', label: labelFor(view, 'advance', 'Try the new type now'), primary: true });
  if (view.actions.includes('stay')) out.push({ action: 'stay', label: labelFor(view, 'stay', 'Keep practising'), primary: false });
  if (view.actions.includes('next')) out.push({ action: 'next', label: nextLabel(view), primary: true });
  return out;
}

// The banners of the game (AgenticSession): why this question comes now.
export const BANNER_ICON = { review: '🔁', detour: '🔀', remediate: '🎯' };
export const BANNER_STYLE = {
  review: 'text-emerald-700 bg-emerald-50 border-emerald-200',
  detour: 'text-sky-700 bg-sky-50 border-sky-200',
  remediate: 'text-amber-800 bg-amber-50 border-amber-200',
};

/** What the page confirms it showed (POST /shown), each once it was visible. */
export function lessonShownIds(view, { animationOpen = false, miraSeen = false } = {}) {
  const out = {};
  if (view.screen === 'task' && view.task?.instance_id) out.task = view.task.instance_id;
  if (view.screen === 'help' && view.help?.help_id) out.help = view.help.help_id;      // the warm-up's example
  if (miraSeen && view.teacher_turn?.help_id && (view.teacher_turn.instance_id ?? null) === (view.task?.instance_id ?? null)) {
    out.mira = view.teacher_turn.help_id;
  }
  if (animationOpen && view.effect?.help_id) out.animation = view.effect.help_id;
  if (view.final_hint?.answer && view.final_hint.help_id) out.finalHint = view.final_hint.help_id;
  return out;
}

/** Did the last move take the keyboard focus away? Nothing focused, the page itself, or
 * a control the move removed or disabled. A focused button that becomes disabled keeps
 * the focus until the browser's next frame (the ordering board after its last block), so
 * waiting for "the page has the focus" is too late: the focus then drops to the page. */
export function focusLost(doc = document) {
  const active = doc.activeElement;
  return !active || active === doc.body || active.disabled === true || active.isConnected === false;
}

/** Can the student type a question to Mira now? On a lesson's questions (practice or
 * review, as the server allows), not on the welcome, a pause or the recap. */
// The path's suggested entry (LessonEntry, TA6.5 phase D): the lesson left unfinished,
// else the unit the course says is next (its next operation, as its card would open).
// null = nothing to suggest: the Tutor Agent closed, the status not read, no open unit left.
export function lessonEntry(teaching, units, currentIdx) {
  if (!teaching?.open || !Array.isArray(units)) return null;
  const active = teaching.active_run?.lesson;
  const unfinished = active?.operation ? units.find(u => u.id === active.unit) : null;
  if (unfinished) {
    return {
      operation: active.operation,
      title: 'Welcome back!',
      text: teaching.active_run?.resume?.text || `Your lesson on ${unfinished.title} is saved.`,
      button: `Continue: ${unfinished.title}`,
    };
  }
  const next = currentIdx >= 0 ? units[currentIdx] : null;
  if (!next?.unlocked || !next.next_op) return null;
  return {
    operation: next.next_op,
    title: 'Ready when you are',
    text: `Next on your path: ${next.title}. I’ll be beside the board if you need me.`,
    button: `Start: ${next.title}`,
  };
}

/** The first screen's moves, in the server's words (placement.labels): before the first
 * lesson's warm-up (TA6.5 phase D) start it, see an example first, or skip it; once it
 * ended, the first question; a lesson with no warm-up, Start. */
export function welcomeMoves(view) {
  if (view.screen !== 'welcome') return [];
  const labels = view.placement?.labels ?? {};
  const fallback = { start: 'Start →', help: 'See an example first', skip: 'Skip the warm-up' };
  return ['start', 'help', 'skip'].filter(a => view.actions.includes(a))
    .map(a => ({ action: a, label: labels[a] ?? fallback[a], primary: a === 'start' }));
}

/** A warm-up question on screen (a diagram question of the lab, purpose diagnose): which
 * one, the most there can be, and the words of its moves. Null on anything else. */
export function warmUpOf(view) {
  if (view.screen !== 'task' || view.task?.kind !== 'lab' || view.task?.purpose !== 'diagnose') return null;
  const p = view.placement ?? {};
  return {
    n: (p.asked ?? 0) + 1,
    most: p.most ?? 4,
    submit: p.labels?.submit ?? 'Save my answer',
    skip: view.actions.includes('skip') ? (p.labels?.skip ?? 'Skip the warm-up') : null,
  };
}

/** Is a pick on a diagram question complete enough to send? (a link needs both ends) */
export function labReady(answer) {
  return !!answer && (answer.kind !== 'link' || !!answer.target);
}

/** The warm-up's example (the lab's own demo, help before the warm-up), or null. */
export function exampleOf(view) {
  if (view.screen !== 'help' || view.help?.kind !== 'demo' || !view.help?.demo) return null;
  return { demo: view.help.demo, helpId: view.help.help_id ?? null,
    back: view.actions.includes('continue') ? (view.placement?.labels?.continue ?? 'Back') : null };
}

export function canAskLesson(view) {
  if (view.status !== 'active' || view.pending || view.side) return false;
  if (!['task', 'result'].includes(view.screen)) return false;
  return ['practice', 'review'].includes(view.task?.purpose);
}
