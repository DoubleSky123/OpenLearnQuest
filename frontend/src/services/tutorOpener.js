/**
 * The tutor panel's opening turn, and the board state it is built from.
 *
 * This file is pure (no React): the boards, TutorChat, tutorOpener.test.js and
 * backend/opener_matrix.py (which runs it with node) use the same helpers.
 * Mira's lesson turns follow the separate server teaching contract.
 *
 * Every board reports { lines, note, focus, run } to AgenticSession:
 *   lines  the code as the student sees it right now (the tutor's "current attempt")
 *   note   for the tutor: where the student is right now, and the lists on the board
 *   focus  the structured form the opening turn is keyed on
 *   run    their wrong answer as a whole program + their board, or null: the server
 *          runs it and tells the tutor what it does ([WHAT THEIR ANSWER DOES],
 *          answer_run.py), so the tutor never explains a wrong pick wrongly
 *
 * Opening the tutor asks the MODEL for the first message (openingMessage: a
 * [PROACTIVE_INIT] turn; what to do with it is the server's [OPENING TURN] note).
 * 2026-12-20, professor: a fixed opener that bounces the question back ("What are
 * you thinking for this blank?", "What did you expect it to do?") leaves a
 * student who opened the chat because they are stuck more frustrated; a teacher
 * explains first (what this step has to do, or why their pick goes wrong), then
 * asks one question. buildGreeting is now only the fallback when the model
 * can't be reached (error, rate limit).
 */

import { computeStepStates, describeStep, initialStep } from './fillBlankSteps.js';

// ── board state ──────────────────────────────────────────────────────────────

const chain = (name, values) =>
  values?.length ? `${name} → ${values.join(' → ')} → NULL` : `${name} → NULL (an empty list)`;

/**
 * The lists on the board, for the tutor: without them it could not say what a
 * line does "on your list" — it never saw the values (2026-12-20).
 */
export function boardPicture(q, execution = null) {
  const values = (q.initialNodes ?? []).map(n => n.value);
  let now;
  if (q.isMerge) {
    now = `${chain('l1', q.l1Values)}; ${chain('l2', q.l2Values)}`;
  } else if (q.cycleTo != null && values.length) {
    now = `head → ${values.join(' → ')} → back to the ${values[q.cycleTo]} (index ${q.cycleTo}), a loop`;
  } else {
    now = chain('head', values);
  }
  const goal = q.operation === 'detectCycle'
    ? (q.cycleTo != null ? 'return true (there is a loop)' : 'return false (the list ends at NULL)')
    : chain('head', q.goalPattern);
  const extra = [];
  if (typeof q.operationValue === 'number') extra.push(`the new value is ${q.operationValue}`);
  if (q.operationPosition != null) extra.push(`index = ${q.operationPosition} (0-based, as labelled under the nodes)`);
  const current = execution ? `"Initial state": ${now}. "Current state": ${describeStep(execution)}` : `"Current state": ${now}`;
  return `On their board, ${current}. "Goal state": ${goal}.`
    + (extra.length ? ` In this question ${extra.join(' and ')}.` : '');
}

const withPicture = (note, q) => `${note} ${boardPicture(q)}`;

/** The board as the server's executor reads it (pseudo_exec.Instance JSON). */
export function boardOf(q) {
  if (q.isMerge) {
    return { values: q.l1Values ?? [], value: null, index: null, l2: q.l2Values ?? [], cycle_to: null };
  }
  return {
    values:   (q.initialNodes ?? []).map(n => n.value),
    value:    typeof q.operationValue === 'number' ? q.operationValue : null,
    index:    Number.isInteger(q.operationPosition) ? q.operationPosition : null,
    l2:       null,
    cycle_to: Number.isInteger(q.cycleTo) ? q.cycleTo : null,
  };
}

/** A wrong answer to run: the whole program, the board, and which line is theirs. */
const answerRun = (q, lines, step = null) => ({ lines, board: boardOf(q), step });

/**
 * Fill in the blank. `filled[i]` is the token placed in blank i (null = still
 * open); `lastWrong` = { lineIdx, word } of the last wrong pick, or null.
 * question.pseudocode arrives PRE-BLANKED ("___" in the line), so resolved lines
 * put the filled answer back in.
 */
export function fillBlankState(question, filled, lastWrong = null) {
  const blankByLine = {};
  question.blanks.forEach((b, idx) => { blankByLine[b.line ?? idx] = { ...b, idx }; });
  const lines = question.pseudocode.map((line, i) => {
    const b = blankByLine[i];
    if (!b || filled[b.idx] === null) return line;          // pre-given, or still blank
    return line.replace('___', filled[b.idx]);              // resolved
  });
  const activeIdx = filled.findIndex(f => f === null);
  // Only the solved prefix (including pre-given lines) has executed on screen.
  // A wrong pick is never part of this snapshot, even if a hypothetical run
  // of that pick is available to the tutor.
  const activeLine = activeIdx === -1 ? lines.length : question.blanks[activeIdx]?.line ?? activeIdx;
  const values = (question.initialNodes ?? []).map(n => n.value);
  const steps = computeStepStates(question.operation, values, question.operationValue, question.operationPosition);
  const execution = steps?.length === lines.length
    ? (activeLine > 0 ? steps[activeLine - 1] : initialStep(values)) : null;
  if (activeIdx === -1) return { lines, note: null, focus: null, run: null, execution };
  // Carry the LINE TEXT, not just the number: "step 2" alone forces the model to
  // map a 1-based step onto the 0-based attempt array, and it gets it wrong.
  const focus = {
    kind:   'blank',
    stepNo: activeLine + 1,
    total:  question.pseudocode.length,
    line:   question.pseudocode[activeLine],
    hint:   question.step_hints?.[activeLine] ?? null,
    solved: filled.filter(f => f !== null).length,
    lastWrong: lastWrong?.lineIdx === activeLine ? lastWrong.word : null,
  };
  let note = `Student is on step ${focus.stepNo} of ${focus.total}: "${focus.line}"`;
  if (focus.solved > 0) note += `; the ${focus.solved} blank(s) before it are already filled in correctly`;
  if (focus.lastWrong) note += `; last tried '${focus.lastWrong}' in this blank — wrong`;
  note += '.';
  if (execution) note += activeLine > 0
    ? ` Only steps 1 through ${activeLine} have run on screen. The open line has not run.`
    : ' No steps have run on screen.';
  if (focus.hint) note += ` The board's hint for this step is a question for the student to answer (lead them to it, don't answer it for them): ${focus.hint}`;
  // their wrong pick in this blank, every other blank with its answer: the
  // program they would have written
  const run = focus.lastWrong ? answerRun(question, question.pseudocode.map((line, i) => {
    const b = blankByLine[i];
    if (!b) return line;
    return line.replace('___', i === activeLine ? focus.lastWrong : b.answer);
  }), activeLine) : null;
  return { lines, note: `${note} ${boardPicture(question, execution)}`, focus, run, execution };
}

/**
 * Find the bug. phase 'identify' (hunting for the line) | 'fix' (choosing its
 * fix) | 'done'; wrongLine = 0-based line last clicked that is fine; wrongFix =
 * last wrong fix option; selectedLine = the found bug line.
 */
export function findBugState(question, { phase, selectedLine = null, wrongLine = null, wrongFix = null }) {
  const lines = question.pseudocode;
  const total = question.pseudocode.length;
  if (phase === 'identify') {
    // No single step to anchor on yet — the whole point is that they're hunting.
    const focus = { kind: 'hunting', total, lastWrong: wrongLine != null ? wrongLine + 1 : null };
    const note = 'Student is looking for the buggy line'
      + (wrongLine != null ? `; last guessed step ${wrongLine + 1} — that line is fine` : '')
      + '.';
    // no run while hunting: a trace of the buggy code shows where it goes wrong,
    // and finding that is the exercise
    return { lines, note: withPicture(note, question), focus, run: null };
  }
  if (phase === 'fix') {
    const line = selectedLine ?? 0;
    const focus = {
      kind:   'fix',
      stepNo: line + 1,
      total,
      line:   question.pseudocode[line],
      hint:   question.step_hints?.[line] ?? null,
      lastWrong: wrongFix ?? null,
    };
    let note = `Student found the buggy line (step ${focus.stepNo}: "${focus.line}") and is choosing a fix`
      + (wrongFix != null ? `; last tried '${wrongFix}' — wrong` : '')
      + '.';
    if (focus.hint) note += ` The board's hint for this step is a question for the student to answer (lead them to it, don't answer it for them): ${focus.hint}`;
    const run = wrongFix != null
      ? answerRun(question, lines.map((l, i) => (i === line ? wrongFix : l)), line)
      : null;
    return { lines, note: withPicture(note, question), focus, run };
  }
  return { lines, note: null, focus: null, run: null };
}

/**
 * Ordering. The board is two plain views (CodePool, AssemblyArea), so
 * AgenticSession derives this from its own state: `attempt` = the placed lines in
 * order; `wrong` = every step is placed and the order fails; `check` = the step
 * the board's hint points at (the first one placed too early), or null.
 */
export function orderingState(question, attempt, { wrong = false, check = null } = {}) {
  const total = question.correctOrder?.length ?? question.pseudocode.length;
  const placed = attempt.length;
  const isWrong = Boolean(wrong) && placed > 0;
  const focus = { kind: 'assembly', placed, total, wrong: isWrong, check: isWrong ? check : null };
  let note;
  if (isWrong) {
    note = `Student placed all ${placed} steps but the order fails`
      + (focus.check ? `; the board points them at the step "${focus.check}"` : '')
      + '.';
  } else if (placed > 0) {
    note = `Student has placed ${placed} of ${total} steps so far.`;
  } else {
    note = 'Student has not placed any steps yet.';
  }
  return { lines: attempt, note: withPicture(note, question), focus, run: isWrong ? answerRun(question, attempt) : null };
}


// ── what the tutor judges against ────────────────────────────────────────────

// Some operations accept multiple valid step orders (q.validOrders — e.g.
// createNode before vs. after traversal). The tutor's error analysis compares
// positionally, so give it the valid order CLOSEST to the student's attempt —
// otherwise it confidently "corrects" a legal alternative (found by tutor-sim
// sweep on insertAtPosition).
export function closestCorrectLines(q, attemptLines) {
  const orders = (q.validOrders?.length ? q.validOrders : null) ?? (q.correctOrder ? [q.correctOrder] : []);
  let best = null, bestScore = -1;
  for (const ord of orders) {
    const lines = ord.map(i => q.pseudocode[i]);
    const score = lines.reduce((s, l, i) => s + ((attemptLines[i] ?? null) === l ? 1 : 0), 0);
    if (score > bestScore) { bestScore = score; best = lines; }
  }
  return best ?? [];
}

// What the tutor judges the student against (never shown to them), per type.
// find_bug has no correctOrder: the reference is the board's code with the bug
// line fixed. It used to be [] there (and the proactive push sent the pre-blanked
// fill_blank lines), so the tutor was told every line was an "extra block" and
// that nothing was wrong (2026-12-06 tutor review).
export function tutorReference(q, orderingAttempt = []) {
  const type = q.question_type ?? 'ordering';
  if (type === 'ordering') return closestCorrectLines(q, orderingAttempt);
  if (type === 'fill_blank') {
    // fill_blank pseudocode arrives pre-blanked — restore the answers
    return q.pseudocode.map((line, i) => {
      const b = (q.blanks ?? []).find(x => x.line === i);
      return b ? line.replace('___', b.answer) : line;
    });
  }
  if (type === 'find_bug' && q.bug_line != null && q.fix) {
    return q.pseudocode.map((line, i) => (i === q.bug_line ? q.fix : line));
  }
  return (q.correctOrder ?? []).map(i => q.pseudocode[i]);
}

// ── the opening turn (the model writes it) ───────────────────────────────────

// Same prefix as the second-mistake push: the server counts both as turns the
// game started (rate limit, telemetry `proactive`), stores them, and the chat
// window hides them. The text after it says what happened, in plain words.
export const OPENING_PREFIX = '[PROACTIVE_INIT]';

/**
 * Which board situation an opening was written for. Reopening the chat with
 * the same key shows the conversation as it was; a new key (a new wrong pick,
 * the next blank, a different order) gets a new opening turn.
 */
export function openingKey(f) {
  if (!f) return 'none';
  return JSON.stringify([f.kind, f.stepNo ?? null, f.lastWrong ?? null, f.placed ?? null, f.wrong ?? null, f.check ?? null]);
}

/** What the game tells the tutor when the student opens the chat. */
export function openingMessage(f) {
  const say = (s) => `${OPENING_PREFIX} The student opened the tutor ${s}`;
  if (f?.kind === 'blank') {
    return say(f.lastWrong ? 'right after a wrong answer in this blank.' : 'on this step, before answering it.');
  }
  if (f?.kind === 'fix') {
    return say(f.lastWrong ? 'right after choosing a fix that does not work.' : 'after finding the buggy line, before choosing its fix.');
  }
  if (f?.kind === 'hunting') {
    return say(f.lastWrong ? 'right after clicking a line that is not the bug.' : 'before picking a line.');
  }
  if (f?.kind === 'assembly') {
    if (f.wrong) return say('right after their full order failed.');
    return say(f.placed > 0 ? `with ${f.placed} of ${f.total} steps placed.` : 'before placing any step.');
  }
  return say('on this question.');
}

/** The second-mistake push (AgenticSession): the game offers help unasked. */
export function stuckMessage(errorCount) {
  return `${OPENING_PREFIX} The student has made ${errorCount} wrong answers on this question, so the game is offering help without being asked.`;
}

// ── the fallback opening message (no model) ──────────────────────────────────

/**
 * Shown only when the model can't be reached (or in reviewing mode, where the
 * analysis card's question is already typed in the box). In reviewing mode the
 * exercise is done, so "where are you stuck?" is the wrong question to open with.
 */
export function buildGreeting({ phase, questionTitle: title, questionType, boardFocus: f }) {
  if (phase === 'reviewing') {
    return `Nice work finishing "${title}". Ask me anything about it — why a step goes where it does, or what happens in an edge case.`;
  }

  // A step hint is a question; one written as a statement still gets a question after it.
  const closer = (hint, fallback) =>
    hint ? (hint.trim().endsWith('?') ? hint : `${hint}\n\n${fallback}`) : fallback;

  if (f?.kind === 'blank') {
    const parts = [];
    if (f.solved > 0) {
      parts.push(f.solved === 1
        ? 'Nice — the first blank is filled in correctly.'
        : `Nice — the first ${f.solved} blanks are filled in correctly.`);
    }
    parts.push(`You're on step ${f.stepNo} of ${f.total}:\n\n    ${f.line}`);
    // A wrong pick already prints the step hint under the line on the board.
    // Repeating it here reads like a broken record, so open on what they tried.
    parts.push(f.lastWrong
      ? `You tried '${f.lastWrong}' there. What did you expect it to do when that line runs?`
      : closer(f.hint, 'What are you thinking for this blank?'));
    return parts.join('\n\n');
  }

  if (f?.kind === 'fix') {
    return [
      `You've found the buggy line — step ${f.stepNo} of ${f.total}:\n\n    ${f.line}`,
      f.lastWrong
        ? `The fix you tried, '${f.lastWrong}', isn't the one. What did you expect that version to change?`
        : closer(f.hint, 'What would you change it to?'),
    ].join('\n\n');
  }

  if (f?.kind === 'hunting') {
    // The step they clicked is fine, so it splits the code: if everything still
    // looks right after it, the bug comes later; if not, it came earlier.
    if (f.lastWrong) {
      return `Step ${f.lastWrong} is fine — that line does its job. Here's a way to narrow it down: run the code by hand on the list under "Current state", up to and including step ${f.lastWrong}. Does everything still look right at that point?`;
    }
    return `Hi! I'm your tutor for "${title}". Let's find the bug by running the code by hand instead of guessing. Take the list under "Current state" and go one line at a time, checking it against "Goal state". What does step 1 do?`;
  }

  if (f?.kind === 'assembly') {
    if (f.wrong) {
      // `check` is the first step placed too early, so the useful question is
      // whether what it needs has already happened by then.
      return f.check
        ? `That order doesn't work yet. Run it by hand on the list under "Current state", one step at a time. When you reach the step the board points at:\n\n    ${f.check}\n\nhas everything it needs already happened?`
        : `That order doesn't work yet. Run it by hand on the list under "Current state", one step at a time. After which step does it first stop matching "Goal state"?`;
    }
    if (f.placed > 0) {
      const done = f.placed === 1 ? 'your first step' : `your first ${f.placed} steps`;
      return `You've placed ${f.placed} of ${f.total} steps. Before the next one, run them by hand on the list under "Current state": what does it look like after ${done}?`;
    }
    return `Hi! I'm your tutor for "${title}". A good way in is to look for a step that only works if another step has already run. Can you spot one pair like that?`;
  }

  return {
    fill_blank: `Hi! I'm your tutor for "${title}". Which blank are you unsure about — and what do you think belongs there?`,
    find_bug:   `Hi! I'm your tutor for "${title}". Let's find the bug by running the code by hand instead of guessing. What does step 1 do to the list under "Current state"?`,
    ordering:   `Hi! I'm your tutor for "${title}". Which step are you stuck on — or tell me the order you're considering?`,
  }[questionType] ?? `Hi! I'm your tutor for "${title}". Which step are you stuck on?`;
}
