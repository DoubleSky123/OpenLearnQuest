import { useEffect, useMemo, useRef } from 'react';
import { FillBlankView } from '../FillBlankBoard';
import { FindBugView } from '../FindBugBoard';
import CodePool from '../CodePool';
import AssemblyArea from '../AssemblyArea';
import { bugBoard, bugListValues, fillBoard, focusLost, missedCheck, orderBoard, orderToSend } from './lesson';

// The game's three boards on a lesson question (TA6.5 B6): the same drawing as the
// regular game (FillBlankView, FindBugView, CodePool + AssemblyArea), but a pick is
// sent to the server and the board shows only what the server's view says. The
// boards keep a short verdict ("Not quite."); Mira says the rest.
//
// `busy` (a move is on its way) only makes a click do nothing: the buttons are not
// disabled meanwhile, so a keyboard user's focus stays on the option they pressed.
//
// A check without hints has one try: a missed one leaves the board as the learner left it, with
// nothing to press (`over`). What the answer should have been is Mira's to say, or not.
const OVER = 'is-over';

// When a move took the focused control away (a blank solved, the bug's line found),
// the focus goes to the board's next control instead of the top of the page. Not on the
// board as it opened (a new question, a resumed one): the page puts the focus on the
// question's heading then, so its title and instruction are read first.
function useFocusNext(container, key, selector) {
  const opened = useRef(key);
  useEffect(() => {
    if (key === opened.current || !focusLost() || !container.current) return;
    [...container.current.querySelectorAll(selector)].find(el => !el.disabled)?.focus({ preventScroll: true });
  }, [container, key, selector]);
}

export function LessonFillBlank({ view, act, busy }) {
  const { task, result } = view;
  const board = useMemo(() => fillBoard(task, result), [task, result]);
  const over = missedCheck(view);
  const box = useRef(null);
  useFocusNext(box, `${task.instance_id}:${task.active_slot}`, 'button');

  function pick(line, optionId) {
    const slot = board.slotAt(line);
    if (busy || !slot || slot.slot_id !== task.active_slot) return;
    act('submit', { kind: 'blank', slot_id: slot.slot_id, option_id: optionId });
  }

  return (
    <div ref={box} className={over ? OVER : undefined}>
      <FillBlankView
        pseudocode={task.pseudocode || []}
        blanks={board.blanks}
        activeLine={board.activeLine}
        errorLine={board.errorLine}
        errorText="Not quite."
        onPick={pick}
        disabled={over}
        done={board.done}
        execution={board.execution}
        board={task.board || {}}
      />
    </div>
  );
}

export function LessonFindBug({ view, act, busy }) {
  const { task, result } = view;
  const board = bugBoard(task, result);
  const over = missedCheck(view);
  const box = useRef(null);
  useFocusNext(box, `${task.instance_id}:${task.phase}`, 'button');

  return (
    <div ref={box} className={over ? OVER : undefined}>
      <FindBugView
        pseudocode={task.pseudocode || []}
        phase={board.phase}
        foundLine={board.foundLine}
        wrongLine={board.wrongLine}
        wrongLineText="This line is doing its job."
        fixOptions={board.fixOptions}
        wrongFix={board.wrongFix}
        wrongFixText="That’s not the fix."
        onLine={line => { if (!busy) act('submit', { kind: 'line', line }); }}
        onFix={key => { if (!busy) act('submit', { kind: 'fix', option_id: key }); }}
        disabled={over}
        over={over}
        fixedText={board.fixedText}
        explanation={board.explanation}
        listValues={bugListValues(task, board.phase === 'done')}
        board={task.board || {}}
      />
    </div>
  );
}

/**
 * Ordering: the student's placed blocks are the page's selection (block ids, kept
 * across a wrong answer by the run's reducer). A full board is sent at once, as the
 * game checks a full assembly; the same order is not sent twice in a row. The board
 * has exactly as many places as the program has steps.
 */
export function LessonOrdering({ view, act, busy, placed, setPlaced }) {
  const { task, result } = view;
  const board = orderBoard(task, placed, result);
  const lastSent = useRef(null);
  const box = useRef(null);
  const refocus = useRef(null);
  const done = board.correct || !!board.over;
  // after a wrong order the focus waits on the first placed block (to take one back)
  useFocusNext(box, `${task.instance_id}:${view.revision}`, '[data-ordering="assembly"] button');

  // a block moved: the focus goes to the block now in its place, else the nearest one
  useEffect(() => {
    const want = refocus.current;
    refocus.current = null;
    if (!want || !box.current) return;
    const pool = [...box.current.querySelectorAll('[data-ordering="pool"] button:not([disabled])')];
    const asm = [...box.current.querySelectorAll('[data-ordering="assembly"] button:not([disabled])')];
    const list = want.from === 'pool' ? (pool.length ? pool : asm) : (asm.length ? asm : pool);
    list[Math.min(want.index, list.length - 1)]?.focus({ preventScroll: true });
  });

  function place(i) {
    if (busy || done || board.full) return;
    const block = board.pool[i];
    if (!block) return;
    const next = [...board.placed.map(b => b.id), block.id];
    setPlaced(next);
    refocus.current = { from: 'pool', index: i };
    const send = orderToSend(task, next, lastSent.current);
    if (send) {
      lastSent.current = send.join(',');
      act('submit', { kind: 'order', blocks: send });
    }
  }

  function unplace(i) {
    if (busy || done) return;
    lastSent.current = null;
    setPlaced(board.placed.map(b => b.id).filter((_, j) => j !== i));
    refocus.current = { from: 'assembly', index: i };
  }

  function reset() {
    if (busy || done) return;
    lastSent.current = null;
    setPlaced([]);
    refocus.current = { from: 'pool', index: 0 };
  }

  return (
    <div ref={box} className={`flex flex-col gap-4${board.over ? ` ${OVER}` : ''}`}>
      <div data-ordering="pool">
        <CodePool codePool={board.pool} currentLevel={null} onBlockClick={place} disabled={done || board.full} />
      </div>
      <div data-ordering="assembly">
        <AssemblyArea
          assemblyArea={board.placed}
          currentLevel={null}
          isCorrectOrder={board.correct}
          errorDetails={board.wrong ? { message: board.over ? 'This order does not work.' : 'Not this order yet.' } : null}
          onBlockClick={unplace}
          onReset={reset}
          hintsElsewhere
          disabled={done}
        />
      </div>
    </div>
  );
}
