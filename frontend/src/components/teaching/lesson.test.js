// The lesson page's helpers on the server's own views: lessonViews.fixtures.json is a
// Group A lesson replayed through the real orchestrator (backend export_lesson_views.py;
// test_lesson_view_fixtures.py fails when it is stale). Nothing here is hand-written
// server data, so a change in what the server sends shows up as a failing test.
import { describe, expect, it } from 'vitest';
import fixtures from './lessonViews.fixtures.json';
import {
  askedAbove, boardQuestion, bugBoard, bugListValues, canAskLesson, exampleOf, fillBoard, focusLost, instructionOf,
  labReady, labelFor, lessonShownIds, lessonTurn, orderBoard, orderToSend, pendingLine, praiseId, praisedBefore,
  rememberPraise, resultMoves, thinkingLine, lessonEntry, warmUpOf, welcomeMoves,
} from './lesson';
import { RECOVER_AFTER_MS, STOP_AFTER_MS, initRun, recoverAfterMs, runReducer, selection } from './runState';
import { NEEDS_INSTANCE, actionBody, lessonBody } from '../../services/teachingApi';

const V = fixtures.views;
const B = fixtures.b_views;
const W = fixtures.w_views;
const copy = v => JSON.parse(JSON.stringify(v));
const idsOf = (task, text) => {
  const left = [...task.blocks];
  return text.split('\n').map(label => left.splice(left.findIndex(b => b.label === label), 1)[0].id);
};

describe('the fill-in board, drawn from the server', () => {
  it('offers the open blank with the server’s opaque option ids, never an answer', () => {
    const { task, result } = V.fill_task;
    const board = fillBoard(task, result);
    expect(board.activeLine).toBe(task.slots[0].line);
    expect(board.errorLine).toBeNull();
    expect(board.done).toBe(false);
    expect(board.blanks[task.slots[0].line].options).toEqual(task.slots[0].options.map(o => ({ key: o.id, label: o.label })));
    expect(JSON.stringify(task)).not.toMatch(/"answer"|"correct"/);
  });

  it('marks a line wrong only when the server judged the open blank wrong', () => {
    expect(fillBoard(V.fill_wrong_first.task, V.fill_wrong_first.result).errorLine).toBe(V.fill_wrong_first.task.slots[0].line);
    // right on the first blank: the second is open and nothing is red
    const right = fillBoard(V.fill_step_right.task, V.fill_step_right.result);
    expect(right.errorLine).toBeNull();
    expect(right.activeLine).toBe(V.fill_step_right.task.slots[1].line);
  });

  it('shows a solved blank as the server filled it, and the list after the solved lines', () => {
    const { task, result } = V.fill_step_right;
    const board = fillBoard(task, result);
    expect(board.blanks[task.slots[0].line].filled).toBe(task.slots[0].filled);
    expect(board.blanks[task.slots[1].line].filled).toBeNull();
    // insertAtHead is drawn step by step: the new node exists, outside the list until linked
    expect(board.execution).toBeTruthy();
  });

  it('is done when the server says every blank is filled', () => {
    const board = fillBoard(V.fill_done.task, V.fill_done.result);
    expect(board.done).toBe(true);
    expect(board.activeLine).toBeNull();
    expect(V.fill_done.task.slots.every(s => s.filled)).toBe(true);
  });
});

describe('the find-the-bug board, drawn from the server', () => {
  it('looks for the line first, with no fix offered', () => {
    const board = bugBoard(V.bug_task.task, V.bug_task.result);
    expect(board.phase).toBe('identify');
    expect(board.fixOptions).toEqual([]);
    expect(board.wrongLine).toBeNull();
  });

  it('marks the line the server said is fine', () => {
    const { task, result } = V.bug_line_wrong;
    expect(result.outcome).toBe('wrong');
    expect(bugBoard(task, result).wrongLine).toBe(result.line);
  });

  it('offers the fixes only once the line is found, by opaque ids', () => {
    const { task, result } = V.bug_fix_phase;
    const board = bugBoard(task, result);
    expect(board.phase).toBe('fix');
    expect(board.foundLine).toBe(task.found_line);
    expect(board.wrongLine).toBeNull();
    expect(board.fixOptions.map(o => o.key)).toEqual(task.fix_options.map(o => o.id));
  });

  it('marks the fix the server judged wrong', () => {
    const { task, result } = V.bug_fix_wrong;
    const board = bugBoard(task, result);
    expect(board.wrongFix).toBe(task.fix_options.find(o => o.label === result.choice).id);
  });

  it('shows the repaired line, the game’s explanation and the goal list once fixed', () => {
    const { task, result } = V.bug_done;
    const board = bugBoard(task, result);
    expect(board.phase).toBe('done');
    expect(board.fixedText).toBe(task.fixed_text);
    expect(board.explanation).toBeTruthy();
    expect(bugListValues(task, true)).toEqual(task.board.goalPattern);
    expect(bugListValues(V.bug_task.task, false)).toEqual(V.bug_task.task.board.initialNodes.map(n => n.value));
  });
});

describe('the ordering board, drawn from the server', () => {
  const { task } = V.order_task;

  it('starts with every block in the pool and as many places as steps', () => {
    const board = orderBoard(task, [], null);
    expect(board.pool).toHaveLength(task.blocks.length);
    expect(board.placed).toEqual([]);
    expect(board.full).toBe(false);
  });

  it('sends a full board once, and again only after a block moved', () => {
    const order = task.blocks.slice(0, task.slots).map(b => b.id);
    expect(orderToSend(task, order.slice(0, -1), null)).toBeNull();
    expect(orderToSend(task, order, null)).toEqual(order);
    expect(orderToSend(task, order, order.join(','))).toBeNull();
    expect(orderToSend(task, [...order].reverse(), order.join(','))).toEqual([...order].reverse());
  });

  it('keeps a wrong order on the board and says so until a block moves', () => {
    const wrong = V.order_wrong;
    const placed = idsOf(wrong.task, wrong.result.choice);
    // the run's reducer keeps the selection after a wrong order
    let state = initRun(V.order_task);
    state = runReducer(state, { type: 'select', answer: placed });
    const body = actionBody(V.order_task, 'submit', { kind: 'order', blocks: placed });
    state = runReducer(state, { type: 'send', body });
    state = runReducer(state, { type: 'received', body, view: wrong });
    expect(selection(state)).toEqual(placed);
    expect(orderBoard(wrong.task, placed, wrong.result).wrong).toBe(true);
    expect(orderBoard(wrong.task, placed.slice(0, -1), wrong.result).wrong).toBe(false);
  });

  it('shows the order the server accepted on the result screen', () => {
    const { task: done, result } = V.order_done;
    const board = orderBoard(done, [], result);
    expect(board.correct).toBe(true);
    expect(board.placed.map(b => b.label)).toEqual(result.choice.split('\n'));
    expect(board.pool).toHaveLength(done.blocks.length - done.slots);
  });
});

describe('what Mira says comes from the server', () => {
  it('greets with the unit and a Start button', () => {
    const turn = lessonTurn(V.welcome);
    expect(turn.title).toBe('Unit 1 · Change the front');
    expect(turn.text).toBe(V.welcome.teacher_turn.text);
    expect(turn.actions).toEqual([{ id: 'start', label: 'Start', primary: true }]);
    expect(turn.pose).toBe('wave');
  });

  it('says each line of the rule, on the question it is about', () => {
    for (const name of ['fill_task', 'fill_hint', 'fill_wrong_first', 'fill_wrong_second', 'fill_final_open',
      'bug_line_wrong', 'bug_fix_wrong', 'order_wrong']) {
      const turn = lessonTurn(V[name]);
      expect(turn.text, name).toBe(V[name].teacher_turn.text);
      expect(turn.actions, name).toEqual([]);
    }
    expect(lessonTurn(V.fill_step_right).kind).toBe('step');
  });

  it('is quiet when the server has nothing new (a resumed question), never the page’s own words', () => {
    expect(lessonTurn(V.resumed)).toBeNull();
    const other = copy(V.fill_task);
    other.teacher_turn.instance_id = 'ti_another';
    expect(lessonTurn(other)).toBeNull();
    expect(lessonTurn(V.paused).text).toBe(V.paused.teacher_turn.text);
  });

  it('offers the unlock’s choice with the server’s labels, and only actions the screen accepts', () => {
    const turn = lessonTurn(V.unlock);
    expect(turn.actions.map(a => a.id)).toEqual(['advance', 'stay']);
    expect(turn.actions[0].primary).toBe(true);
    const moves = resultMoves(V.unlock);
    expect(moves.map(m => [m.action, m.label])).toEqual(V.unlock.teacher_turn.buttons.map(b => [b.action, b.label]));
    const narrowed = copy(V.unlock);
    narrowed.actions = narrowed.actions.filter(a => a !== 'stay');
    expect(lessonTurn(narrowed).actions.map(a => a.id)).toEqual(['advance']);
  });

  it('moves on with Next, and finishes on the last question', () => {
    expect(resultMoves(V.fill_done).map(m => m.label)).toEqual(['Next question →']);
    const last = copy(V.fill_done);
    last.progress = { done: last.progress.planned, planned: last.progress.planned };
    expect(resultMoves(last).map(m => m.label)).toEqual(['Finish the lesson →']);
    // Mira's Next says what the page's says
    const mira = a => lessonTurn(a).actions.find(x => x.id === 'next')?.label;
    expect(mira(V.fill_done)).toBe('Next question');
    expect(mira(last)).toBe('Finish the lesson');
    expect(resultMoves(V.fill_task)).toEqual([]);
    expect(labelFor(V.unlock, 'stay', 'x')).toBe(V.unlock.teacher_turn.buttons.find(b => b.action === 'stay').label);
  });
});

describe('Group B: the page waits for Mira, then she says her own line', () => {
  it('says what Mira is doing while the server waits for her, and lets the student keep working', () => {
    expect(pendingLine(B.b_wrong_waiting)).toBe('Mira is looking at what your answer does. You can keep working.');
    expect(pendingLine(B.b_question_waiting)).toBe('Mira is thinking about your question. You can keep working.');
    expect(pendingLine({ pending: { retry_after_ms: 600 } })).toBe('Mira is choosing what comes next. You can keep working.');
    expect(thinkingLine(B.b_wrong_waiting)).toBe('Looking at what your answer does…');
    expect(thinkingLine(B.b_question_waiting)).toBe('Thinking about your question…');
    expect(canAskLesson(B.b_wrong_waiting)).toBe(false);          // one decision at a time
    expect(canAskLesson(B.b_wrong_answered)).toBe(true);
  });

  it('waits as long as the server lets Mira write, then a second more, before asking the rule', () => {
    expect(recoverAfterMs(B.b_wrong_waiting.pending)).toBe(B.b_wrong_waiting.pending.wait_ms + 1000);
    expect(recoverAfterMs({ retry_after_ms: 600 })).toBe(RECOVER_AFTER_MS);       // a between-items decision
    expect(recoverAfterMs({ wait_ms: 0 })).toBe(RECOVER_AFTER_MS);                // never sooner than before
    expect(recoverAfterMs({ wait_ms: 10 ** 9 })).toBeLessThan(STOP_AFTER_MS);     // never past the last poll
    expect(recoverAfterMs(null)).toBe(RECOVER_AFTER_MS);
  });

  it('shows her line from the server, never the page’s own words', () => {
    const turn = lessonTurn(B.b_wrong_answered);
    expect(turn.text).toBe(B.b_wrong_answered.teacher_turn.text);
    expect(turn.title).toBe(B.b_wrong_answered.teacher_turn.title);
    expect(turn.pose).toBe('explain');
    expect(turn.note).toBeNull();
    expect(lessonTurn(B.b_wrong_waiting).text).toBe('One moment.');
    // her one question comes on its own line under her words
    const asking = copy(B.b_wrong_answered);
    asking.teacher_turn.question = 'Where does `curr` stop?';
    expect(lessonTurn(asking).note).toBe('Where does `curr` stop?');
  });

  it('shows the typed question above Mira while she thinks and above her answer, and nowhere else', () => {
    const rev = B.b_question_waiting.revision;
    const asked = { question: 'I still don’t understand this.', inTurn: true, rev };
    const answered = lessonTurn(B.b_question_answered);
    expect(answered.answersQuestion).toBe(true);
    expect(answered.rev).toBeGreaterThan(rev);
    expect(askedAbove(asked, B.b_question_waiting, lessonTurn(B.b_question_waiting))).toBe(asked.question);
    expect(askedAbove(asked, B.b_question_answered, answered)).toBe(asked.question);
    // a move in between: the turn that follows answers the move, not the question
    expect(askedAbove(asked, B.b_wrong_answered, lessonTurn(B.b_wrong_answered))).toBeNull();
    // Group A answers in the reply box: nothing above her line
    expect(askedAbove({ ...asked, inTurn: false }, B.b_question_answered, answered)).toBeNull();
    // with the model switched off the answer comes with the question itself, at one revision
    expect(askedAbove({ ...asked, rev: answered.rev }, B.b_question_answered, answered)).toBe(asked.question);
    // an answer from before this question was asked is not its answer
    expect(askedAbove({ ...asked, rev: answered.rev + 1 }, B.b_question_answered, answered)).toBeNull();
  });
});

describe('what the page confirms it showed', () => {
  it('the question while it is on screen', () => {
    expect(lessonShownIds(V.fill_task)).toEqual({ task: V.fill_task.task.instance_id });
    expect(lessonShownIds(V.fill_done).task).toBeUndefined();
  });

  it('Mira’s line when it carries a hint, the animation only while open, the final hint only once opened', () => {
    expect(lessonShownIds(V.fill_hint, { miraSeen: true }).mira).toBe(V.fill_hint.teacher_turn.help_id);
    expect(lessonShownIds(V.fill_hint, { miraSeen: false }).mira).toBeUndefined();
    expect(lessonShownIds(V.fill_wrong_first, { animationOpen: true }).animation).toBe(V.fill_wrong_first.effect.help_id);
    expect(lessonShownIds(V.fill_wrong_first, { animationOpen: false }).animation).toBeUndefined();
    expect(lessonShownIds(V.fill_final_available).finalHint).toBeUndefined();
    expect(lessonShownIds(V.fill_final_open).finalHint).toBe(V.fill_final_open.final_hint.help_id);
  });
});

describe('praise is said once per turn, across a reload', () => {
  const tab = () => {
    const kept = new Map();
    return { getItem: k => kept.get(k) ?? null, setItem: (k, v) => kept.set(k, String(v)) };
  };

  it('remembers the praise Mira said by the server’s turn id, per run, and only praise', () => {
    const store = tab();
    const run = V.fill_step_right.run_id;
    const id = praiseId(lessonTurn(V.fill_step_right));
    expect(id).toBe(V.fill_step_right.teacher_turn.turn_id);
    expect(praisedBefore(run, id, store)).toBe(false);
    rememberPraise(run, id, store);
    expect(praisedBefore(run, id, store)).toBe(true);
    expect(praisedBefore('another_run', id, store)).toBe(false);
    expect(praiseId(lessonTurn(V.fill_done))).toBe(V.fill_done.teacher_turn.turn_id);
    // a hint, a wrong answer's line or the welcome is said again: it may not have been read
    for (const name of ['fill_hint', 'fill_wrong_first', 'welcome']) expect(praiseId(lessonTurn(V[name])), name).toBeNull();
  });

  it('a closed or full store changes nothing else', () => {
    const broken = { getItem: () => { throw new Error('closed'); }, setItem: () => { throw new Error('full'); } };
    expect(praisedBefore('r', 'tt1', broken)).toBe(false);
    expect(() => rememberPraise('r', 'tt1', broken)).not.toThrow();
    expect(praisedBefore('r', 'tt1', null)).toBe(false);
  });
});

describe('the first lesson’s warm-up, as the server sends it', () => {
  it('offers the warm-up, an example first and a skip, in the server’s words, Start first', () => {
    const { labels } = W.w_welcome.placement;
    expect(welcomeMoves(W.w_welcome)).toEqual([
      { action: 'start', label: labels.start, primary: true },
      { action: 'help', label: labels.help, primary: false },
      { action: 'skip', label: labels.skip, primary: false },
    ]);
    // once it ended, only the first question, in its own words; a lesson with no warm-up keeps Start
    expect(welcomeMoves(W.w_done)).toEqual([{ action: 'start', label: W.w_done.placement.labels.start, primary: true }]);
    expect(welcomeMoves(V.welcome)).toEqual([{ action: 'start', label: 'Start →', primary: true }]);
    expect(welcomeMoves(W.w_first)).toEqual([]);
  });

  it('draws a warm-up question as one, never as a lesson question', () => {
    const { labels } = W.w_first.placement;
    expect(warmUpOf(W.w_first)).toEqual({ n: 1, most: 4, submit: labels.submit, skip: labels.skip });
    expect(warmUpOf(W.w_second).n).toBe(2);
    expect(warmUpOf(W.w_first_question)).toBeNull();     // the lesson's first question after it
    expect(warmUpOf(V.fill_task)).toBeNull();
    expect(canAskLesson(W.w_first)).toBe(false);          // no typed questions to Mira in the warm-up
    expect(JSON.stringify(W.w_first.task)).not.toMatch(/"answer"|"correct"/);
  });

  it('sends a pick only once it is whole, and “Not sure” is one', () => {
    expect(W.w_first.task.choices.some(c => c.label === 'Not sure')).toBe(true);
    expect(labReady(null)).toBe(false);
    expect(labReady({ kind: 'choice', option_id: 'unsure' })).toBe(true);
    expect(labReady({ kind: 'link', source: 'a' })).toBe(false);
    expect(labReady({ kind: 'link', source: 'a', target: 'b' })).toBe(true);
  });

  it('shows the example before it begins, confirms it once shown, and goes back to the first screen', () => {
    const ex = exampleOf(W.w_example);
    expect(ex).toEqual({ demo: W.w_example.help.demo, helpId: W.w_example.help.help_id,
      back: W.w_example.placement.labels.continue });
    expect(exampleOf(W.w_welcome)).toBeNull();
    expect(lessonShownIds(W.w_example)).toEqual({ help: W.w_example.help.help_id });
    expect(lessonShownIds(W.w_first)).toEqual({ task: W.w_first.task.instance_id });
    expect(W.w_back.screen).toBe('welcome');
  });

  it('names no exercise on the first screen’s moves, and the warm-up question on its own', () => {
    for (const action of ['start', 'help', 'skip']) {
      expect('instance_id' in actionBody(W.w_welcome, action), action).toBe(false);
    }
    expect(actionBody(W.w_first, 'submit', { kind: 'choice', option_id: 'unsure' }).instance_id)
      .toBe(W.w_first.task.instance_id);
    expect(actionBody(W.w_first, 'skip').instance_id).toBe(W.w_first.task.instance_id);
  });
});

describe('the keyboard focus after a move', () => {
  it('counts a control the move disabled or removed as lost, not only the page', () => {
    const body = {};
    expect(focusLost({ activeElement: null, body })).toBe(true);
    expect(focusLost({ activeElement: body, body })).toBe(true);
    // the ordering board's blocks are disabled once the order is right: the focus is gone
    expect(focusLost({ activeElement: { disabled: true, isConnected: true }, body })).toBe(true);
    expect(focusLost({ activeElement: { disabled: false, isConnected: false }, body })).toBe(true);
    expect(focusLost({ activeElement: { disabled: false, isConnected: true }, body })).toBe(false);
  });
});

describe('the path’s suggested entry opens the same lesson as a unit card', () => {
  const units = [
    { id: 1, title: 'Change the front', unlocked: true, mastered: true, next_op: 'removeAtHead' },
    { id: 2, title: 'Walk to the node before', unlocked: true, mastered: false, next_op: 'insertAtTail' },
    { id: 3, title: 'Save next, then go', unlocked: false, mastered: false, next_op: 'reverseList' },
  ];
  it('suggests the unit the course says is next, at its next operation', () => {
    const e = lessonEntry({ open: true, active_run: null }, units, 1);
    expect(e).toMatchObject({ operation: 'insertAtTail', button: 'Start: Walk to the node before' });
  });
  it('continues an unfinished lesson where the server says the student left off', () => {
    const teaching = { open: true, active_run: { lesson: { unit: 1, operation: 'insertAtHead' },
      resume: { text: 'You were working on: Insert at Head. 3 questions done so far.' } } };
    const e = lessonEntry(teaching, units, 1);
    expect(e).toMatchObject({ operation: 'insertAtHead', button: 'Continue: Change the front',
      text: 'You were working on: Insert at Head. 3 questions done so far.' });
  });
  it('suggests nothing while closed, before the status, or with no open unit left', () => {
    expect(lessonEntry({ open: false }, units, 1)).toBeNull();
    expect(lessonEntry(null, units, 1)).toBeNull();
    expect(lessonEntry({ open: true }, units, -1)).toBeNull();
    expect(lessonEntry({ open: true }, units, 2)).toBeNull();          // a locked unit is never suggested
  });
});

describe('the page’s requests', () => {
  it('opens a unit’s lesson by one of its operations', () => {
    const body = lessonBody('insertAtTail');
    expect(body).toMatchObject({ intent: 'lesson', focus: { operation: 'insertAtTail' }, module_id: 'singly', restart: false });
    expect(typeof body.request_id).toBe('string');
  });

  it('names the exercise on screen exactly where the server requires it', () => {
    expect([...NEEDS_INSTANCE].sort()).toEqual(fixtures.needs_instance);
    for (const action of V.fill_final_available.actions) {
      const body = actionBody(V.fill_final_available, action, action === 'submit' ? { kind: 'blank' } : undefined);
      expect('instance_id' in body, action).toBe(fixtures.needs_instance.includes(action));
    }
  });

  it('takes typed questions only on a lesson question', () => {
    expect(canAskLesson(V.fill_task)).toBe(true);
    expect(canAskLesson(V.fill_done)).toBe(true);
    expect(canAskLesson(V.welcome)).toBe(false);
    expect(canAskLesson(V.paused)).toBe(false);
    expect(canAskLesson({ ...V.fill_task, pending: { retry_after_ms: 600 } })).toBe(false);
  });

  it('says which value goes where, from the public board', () => {
    expect(instructionOf(V.fill_task.task)).toBe(`Insert ${V.fill_task.task.board.operationValue} at the head`);
    expect(boardQuestion(V.order_task.task).operation).toBe(V.order_task.task.operation);
  });
});
