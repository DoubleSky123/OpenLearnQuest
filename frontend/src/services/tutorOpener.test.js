import { describe, expect, it } from 'vitest';
import {
  boardOf, boardPicture, buildGreeting, fillBlankState, findBugState, OPENING_PREFIX, openingKey, openingMessage,
  orderingState, stuckMessage,
} from './tutorOpener';

const questions = (text) => (text.match(/\?/g) ?? []).length;

const fill = {
  question_type: 'fill_blank',
  pseudocode: ['curr = ___;', 'while (curr.next.next != NULL) curr = curr.next;', 'temp = ___;'],
  blanks: [{ line: 0, answer: 'head' }, { line: 2, answer: 'curr.next' }],
  step_hints: ['A singly linked list can only be walked forwards — so where must the walk begin?', 'b?', 'c?'],
};
const bug = {
  question_type: 'find_bug',
  pseudocode: ['curr = head;', 'while (curr != NULL) curr = curr.next;', 'curr.next = newNode;'],
  bug_line: 1,
  step_hints: ['a?', 'Where exactly does this loop stop, and why is that the right node?', 'c?'],
};
const order = {
  question_type: 'ordering',
  pseudocode: ['temp = head;', 'head = head.next;', 'free(temp);'],
  correctOrder: [0, 1, 2],
};
const open = (questionType, boardFocus) =>
  buildGreeting({ phase: 'solving', questionTitle: 'Remove at Head', questionType, boardFocus });

describe('board state', () => {
  it('fill in the blank: the open step, its hint, the last wrong pick', () => {
    const s = fillBlankState(fill, ['head', null], { lineIdx: 2, word: 'curr' });
    expect(s.lines[0]).toBe('curr = head;');                   // resolved blank put back in
    expect(s.focus).toMatchObject({ kind: 'blank', stepNo: 3, solved: 1, lastWrong: 'curr' });
    expect(s.note).toContain("last tried 'curr'");
    expect(fillBlankState(fill, ['head', 'curr.next']).focus).toBeNull();
  });

  it('find the bug: hunting, then the fix', () => {
    expect(findBugState(bug, { phase: 'identify', wrongLine: 0 }).focus)
      .toEqual({ kind: 'hunting', total: 3, lastWrong: 1 });
    const fix = findBugState(bug, { phase: 'fix', selectedLine: 1 });
    expect(fix.focus).toMatchObject({ kind: 'fix', stepNo: 2, line: bug.pseudocode[1] });
  });

  it('ordering: nothing placed, some placed, a wrong full order', () => {
    expect(orderingState(order, []).note).toMatch(/^Student has not placed any steps yet\. On their board/);
    expect(orderingState(order, ['temp = head;']).focus).toMatchObject({ placed: 1, total: 3, wrong: false });
    const wrong = orderingState(order, ['head = head.next;', 'temp = head;', 'free(temp);'],
                                { wrong: true, check: 'head = head.next;' });
    expect(wrong.focus).toMatchObject({ wrong: true, check: 'head = head.next;' });
    expect(wrong.note).toContain('the board points them at the step "head = head.next;"');
  });
});

// buildGreeting is now only the fallback, when the model can't be reached
describe('fallback opening message', () => {
  it('find the bug no longer asks "which line looks suspicious"', () => {
    const before = open('find_bug', findBugState(bug, { phase: 'identify' }).focus);
    expect(before).not.toMatch(/suspicious/);
    expect(before).toMatch(/running the code by hand/);
    expect(before).toMatch(/Current state/);
  });

  it('a wrong click splits the code at the line they picked', () => {
    const after = open('find_bug', findBugState(bug, { phase: 'identify', wrongLine: 2 }).focus);
    expect(after).toMatch(/^Step 3 is fine/);
    expect(after).toMatch(/up to and including step 3/);
  });

  it('ordering opens on what the board shows', () => {
    expect(open('ordering', orderingState(order, []).focus)).toMatch(/only works if another step has already run/);
    expect(open('ordering', orderingState(order, ['temp = head;']).focus)).toMatch(/placed 1 of 3/);
    const wrong = open('ordering', orderingState(order, ['head = head.next;', 'temp = head;', 'free(temp);'],
                                                 { wrong: true, check: 'head = head.next;' }).focus);
    expect(wrong).toContain('    head = head.next;');
    expect(wrong).toMatch(/has everything it needs already happened\?$/);
  });

  it('fill in the blank shows the step and its hint; after a wrong pick, asks what they expected', () => {
    const before = open('fill_blank', fillBlankState(fill, [null, null]).focus);
    expect(before).toContain('    curr = ___;');
    expect(before.endsWith(fill.step_hints[0])).toBe(true);
    const after = open('fill_blank', fillBlankState(fill, [null, null], { lineIdx: 0, word: 'NULL' }).focus);
    expect(after).toMatch(/You tried 'NULL' there\. What did you expect/);
  });

  it('every solving opener ends in exactly one question', () => {
    const foci = [
      fillBlankState(fill, [null, null]).focus,
      fillBlankState(fill, [null, null], { lineIdx: 0, word: 'NULL' }).focus,
      findBugState(bug, { phase: 'identify' }).focus,
      findBugState(bug, { phase: 'identify', wrongLine: 0 }).focus,
      findBugState(bug, { phase: 'fix', selectedLine: 1 }).focus,
      orderingState(order, []).focus,
      orderingState(order, ['temp = head;']).focus,
      orderingState(order, ['free(temp);', 'temp = head;', 'head = head.next;'], { wrong: true }).focus,
      null,
    ];
    for (const f of foci) {
      for (const type of ['fill_blank', 'find_bug', 'ordering']) {
        if (f && type !== { blank: 'fill_blank', hunting: 'find_bug', fix: 'find_bug', assembly: 'ordering' }[f.kind]) continue;
        const text = open(type, f);
        expect(text.trim().endsWith('?'), text).toBe(true);
        if (f) expect(questions(text), text).toBe(1);
      }
    }
  });
});

describe('what the tutor judges against', () => {
  it('find the bug: the board code with the bug line fixed, not an empty list', async () => {
    const { tutorReference } = await import('./tutorOpener');
    const ref = tutorReference({ ...bug, fix: 'while (curr.next != NULL) curr = curr.next;' });
    expect(ref).toEqual(['curr = head;', 'while (curr.next != NULL) curr = curr.next;', 'curr.next = newNode;']);
  });
});

describe('the opening turn (the model writes it)', () => {
  const foci = {
    blank: fillBlankState(fill, [null, null]).focus,
    blankWrong: fillBlankState(fill, [null, null], { lineIdx: 0, word: 'NULL' }).focus,
    hunting: findBugState(bug, { phase: 'identify' }).focus,
    huntingWrong: findBugState(bug, { phase: 'identify', wrongLine: 0 }).focus,
    fix: findBugState(bug, { phase: 'fix', selectedLine: 1 }).focus,
    none: orderingState(order, []).focus,
    some: orderingState(order, ['temp = head;']).focus,
    wrongOrder: orderingState(order, ['head = head.next;', 'temp = head;', 'free(temp);'], { wrong: true }).focus,
  };

  it('is a game turn that says what happened, before or after a wrong answer', () => {
    for (const f of [...Object.values(foci), null]) expect(openingMessage(f).startsWith(OPENING_PREFIX)).toBe(true);
    expect(openingMessage(foci.blank)).toMatch(/before answering/);
    expect(openingMessage(foci.blankWrong)).toMatch(/right after a wrong answer/);
    expect(openingMessage(foci.huntingWrong)).toMatch(/a line that is not the bug/);
    expect(openingMessage(foci.wrongOrder)).toMatch(/full order failed/);
    expect(openingMessage(foci.some)).toMatch(/1 of 3 steps placed/);
    expect(stuckMessage(2).startsWith(OPENING_PREFIX)).toBe(true);
  });

  it('a new situation on the board gets a new opening; the same one does not', () => {
    expect(openingKey(fillBlankState(fill, [null, null]).focus)).toBe(openingKey(foci.blank));
    const keys = Object.values(foci).map(openingKey);
    expect(new Set(keys).size).toBe(keys.length);
    expect(openingKey(fillBlankState(fill, ['head', null]).focus)).not.toBe(openingKey(foci.blank));   // next blank
    expect(openingKey(null)).toBe('none');
  });

  it('the tutor sees the lists on the board', () => {
    const nodes = (...v) => v.map((value, i) => ({ id: i + 1, value, next: i + 2 }));
    expect(boardPicture({ operation: 'insertAtHead', initialNodes: nodes(59, 88), goalPattern: [52, 59, 88], operationValue: 52 }))
      .toBe('On their board, "Current state": head → 59 → 88 → NULL. "Goal state": head → 52 → 59 → 88 → NULL. '
            + 'In this question the new value is 52.');
    expect(boardPicture({ operation: 'insertIntoEmpty', initialNodes: [], goalPattern: [36], operationValue: 36 }))
      .toContain('"Current state": head → NULL (an empty list)');
    expect(boardPicture({ operation: 'insertAtPosition', initialNodes: nodes(1, 2), goalPattern: [1, 9, 2], operationValue: 9, operationPosition: 1 }))
      .toContain('index = 1 (0-based');
    expect(boardPicture({ operation: 'mergeSortedLists', isMerge: true, l1Values: [7, 12], l2Values: [22], goalPattern: [7, 12, 22] }))
      .toContain('l1 → 7 → 12 → NULL; l2 → 22 → NULL');
    const loop = boardPicture({ operation: 'detectCycle', initialNodes: nodes(75, 86, 51), cycleTo: 1, goalPattern: [75, 86, 51] });
    expect(loop).toContain('head → 75 → 86 → 51 → back to the 86 (index 1), a loop');
    expect(loop).toContain('return true');
    expect(fillBlankState({ ...fill, initialNodes: nodes(3, 4), goalPattern: [3] }, [null, null]).note)
      .toContain('"Current state": head → 3 → 4 → NULL');
  });
});

// The server runs a wrong answer and tells the tutor what it does (answer_run.py):
// the board sends the whole program as the student would have written it.
describe('the wrong answer the server runs for the tutor', () => {
  const board = { initialNodes: [{ value: 4 }, { value: 99 }, { value: 17 }], operationPosition: 2 };

  it('fill in the blank: their pick in this blank, every other blank answered', () => {
    const s = fillBlankState({ ...fill, ...board }, [null, null], { lineIdx: 0, word: 'head.next' });
    expect(s.run).toEqual({
      lines: ['curr = head.next;', fill.pseudocode[1], 'temp = curr.next;'],
      board: { values: [4, 99, 17], value: null, index: 2, l2: null, cycle_to: null },
      step: 0,
    });
    expect(fillBlankState(fill, [null, null]).run).toBeNull();          // nothing answered yet
  });

  it('find the bug: never while hunting; a wrong fix goes into the found line', () => {
    expect(findBugState(bug, { phase: 'identify', wrongLine: 0 }).run).toBeNull();
    expect(findBugState(bug, { phase: 'fix', selectedLine: 1 }).run).toBeNull();
    const s = findBugState(bug, { phase: 'fix', selectedLine: 1, wrongFix: 'while (curr.next != NULL) curr = curr;' });
    expect(s.run.lines).toEqual([bug.pseudocode[0], 'while (curr.next != NULL) curr = curr;', bug.pseudocode[2]]);
    expect(s.run.step).toBe(1);
  });

  it('ordering: only a full order that failed, as placed', () => {
    const placed = ['head = head.next;', 'temp = head;', 'free(temp);'];
    expect(orderingState(order, placed).run).toBeNull();
    expect(orderingState(order, placed, { wrong: true }).run).toMatchObject({ lines: placed, step: null });
  });

  it('the board as the executor reads it: merge has two lists, detectCycle its loop', () => {
    expect(boardOf({ isMerge: true, l1Values: [1, 4], l2Values: [2] }))
      .toEqual({ values: [1, 4], value: null, index: null, l2: [2], cycle_to: null });
    expect(boardOf({ initialNodes: [{ value: 3 }, { value: 86 }], cycleTo: 1, operationValue: 35 }))
      .toEqual({ values: [3, 86], value: 35, index: null, l2: null, cycle_to: 1 });
  });
});
