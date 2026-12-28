import { describe, expect, it } from 'vitest';
import {
  boardLines, buttonLabel, canAsk, canQuestion, costWords, earlierPicks, instructions, milestonesToShow, recapGroups,
  recapKind, recordedOnly, shownId, sourceName,
  teacherTurn, teacherUI, videoLink,
} from './presentation';
import { QUESTION_CHARS, actionBody, askBody, challengeBody, progressPath } from '../../services/teachingApi';
import { newerView } from './useTeachingRun';

const task = { instance_id: 'ti_x', kind: 'lab', pick: 'option', purpose: 'practice', item_key: 'lab:tail' };
const view = { revision: 3, screen: 'task', task, actions: ['submit', 'pause', 'help'] };

describe('teaching view', () => {
  it.each(['diagnose', 'probe', 'assessment'])('keeps %s neutral even when complete', purpose => {
    const check = { ...view, task: { ...task, purpose }, result: { complete: true } };
    expect(recordedOnly(check.task)).toBe(true);
    expect(canAsk(check)).toBe(false);
    expect(teacherTurn(check).pose).toBeUndefined();
    expect(teacherTurn(check).title).toMatch(/recorded/i);
  });

  it('never celebrates a completed but incorrect transfer', () => {
    const check = { ...view, task: { ...task, purpose: 'transfer' }, result: { complete: true, outcome: 'wrong' } };
    expect(canAsk(check)).toBe(false);
    expect(teacherTurn(check).pose).not.toBe('happy');
  });

  it('keeps help invitation, actual help, and passive review separate', () => {
    expect(canAsk(view)).toBe(true);
    expect(canAsk({ ...view, actions: ['submit'] })).toBe(false);
    expect(shownId({ ...view, offer: { help: 'hint' } })).toBe('ti_x');
    const hint = { ...view, screen: 'help', help: { help_id: 'th_x', text: 'Look at the arrow.' } };
    expect(shownId(hint)).toBe('th_x');
    expect(teacherTurn(hint).text).toBe(hint.help.text);
    expect(shownId({ ...view, screen: 'result' })).toBeNull();
  });

  it('renders only filled slots and names the next human-readable line', () => {
    const question = {
      kind: 'fill_blank', active_slot: 's2', pseudocode: ['curr = ___;', '___ = n;'],
      slots: [{ line: 0, slot_id: 's1', filled: 'head' }, { line: 1, slot_id: 's2' }],
    };
    expect(boardLines(question)).toEqual(['curr = head;', '___ = n;']);
    expect(instructions(question)).toContain('line 2');
  });

  it('does not complete a bug repair when the line alone was found', () => {
    const t = { kind: 'find_bug', purpose: 'practice', phase: 'fix', found_line: 0, pseudocode: ['old'] };
    expect(instructions(t)).toContain('line 1');
    expect(teacherTurn({ ...view, task: t, result: { target: 'line', outcome: 'correct', complete: false } }).text).toMatch(/repair/);
    expect(boardLines(t)).toEqual(['old']);
    expect(boardLines({ ...t, fixed_text: 'new' })).toEqual(['new']);
  });

  it('sends only the instance selection, and never invents an action', () => {
    const answer = { kind: 'line', line: 0 };
    expect(actionBody(view, 'submit', answer)).toEqual({
      answer, action: 'submit', revision: 3, instance_id: 'ti_x', request_id: expect.any(String),
    });
    expect(actionBody(view, 'pause')).not.toHaveProperty('instance_id');
    expect(() => actionBody(view, 'decline')).toThrow();
  });
});

// TA5: the teacher's turn comes from the server (reviewed lines); the page only draws it.
const turn = (over = {}) => ({
  turn_id: 'tt4-offer_trace', revision: 4, instance_id: 'ti_x', intent: 'offer', text: 'Not yet. One question first.',
  anchor: null, buttons: [{ action: 'accept', label: 'Trace it with me' }, { action: 'decline', label: 'I’ll try myself' }],
  ...over,
});
const offered = { ...view, revision: 4, actions: ['accept', 'decline', 'help', 'pause', 'submit'], offer: { help: 'trace' },
  result: { outcome: 'wrong', complete: false, attempt: 1 }, message: 'Not yet.' };

describe('the server teacher turn', () => {
  it('says the server line with its buttons, and only actions the screen accepts', () => {
    const ui = teacherUI({ ...offered, teacher_turn: turn() });
    expect(ui.text).toBe('Not yet. One question first.');
    expect(ui.pose).toBe('question');
    expect(ui.buttons.map(b => b.action)).toEqual(['accept', 'decline']);
    const fewer = teacherUI({ ...offered, actions: ['submit'], teacher_turn: turn() });
    expect(fewer.buttons).toEqual([]);
  });

  it('falls back to the page’s own words when there is no turn, or it is about another item', () => {
    expect(teacherUI(offered).text).toBe(teacherTurn(offered).text);
    const other = teacherUI({ ...offered, teacher_turn: turn({ instance_id: 'ti_old' }) });
    expect(other.text).toBe(teacherTurn(offered).text);
    expect(other.buttons).toEqual([]);
  });

  it.each(['probe', 'diagnose', 'assessment'])('keeps one calm pose on a %s, whatever the intent', purpose => {
    const v = { ...view, task: { ...task, purpose }, actions: ['submit', 'decline'],
      teacher_turn: turn({ intent: 'ask', text: 'Predict it.', buttons: [{ action: 'decline', label: 'I’ll fix it myself' }] }) };
    const ui = teacherUI(v);
    expect(ui.pose).toBeUndefined();
    expect(ui.title).toBe(teacherTurn(v).title);
    expect(ui.buttons.map(b => b.label)).toEqual(['I’ll fix it myself']);
  });

  it('never smiles at a one-try check that went wrong', () => {
    const v = { ...view, screen: 'result', task: { ...task, purpose: 'transfer' }, actions: ['next', 'pause'],
      result: { outcome: 'wrong', complete: true }, teacher_turn: turn({ intent: 'feedback', text: 'Not this time.', buttons: [] }) };
    expect(teacherUI(v).pose).not.toBe('happy');
  });

  it('names the kind of help on a help screen', () => {
    const help = { ...view, screen: 'help', actions: ['continue', 'pause'], help: { help_id: 'th_1', kind: 'compare', compare: {} },
      teacher_turn: turn({ intent: 'demonstrate', text: 'Compare the arrow out of 65.', buttons: [{ action: 'continue', label: 'Back' }] }) };
    expect(teacherUI(help).title).toMatch(/two programs/i);
    expect(buttonLabel(help, 'continue', 'Back to the task')).toBe('Back');
    expect(buttonLabel(help, 'next', 'Continue')).toBe('Continue');
    const video = { ...help, help: { help_id: 'th_2', kind: 'video', video: { title: 'Pointers', url: 'https://youtu.be/x' } } };
    expect(teacherUI(video).title).toMatch(/video/i);
  });

  it('shows "thinking" while the decision is still coming', () => {
    const v = { ...offered, pending: { retry_after_ms: 600 }, teacher_turn: turn({ intent: 'think', text: 'One moment.', buttons: [] }) };
    expect(teacherUI(v).title).toBe('One moment');
    expect(canQuestion(v)).toBe(false);
  });
});

describe('what the student may do and see', () => {
  it('lets a student type a question on practice and review only', () => {
    const active = { ...view, status: 'active' };
    expect(canQuestion(active)).toBe(true);
    expect(canQuestion({ ...active, screen: 'result' })).toBe(true);
    for (const purpose of ['transfer', 'challenge', 'assessment', 'probe', 'diagnose', 'guided', 'explain']) {
      expect(canQuestion({ ...active, task: { ...task, purpose } })).toBe(false);
    }
    expect(canQuestion({ ...active, side: { of: 'Add a node at the end' } })).toBe(false);
    expect(canQuestion({ ...active, status: 'ended' })).toBe(false);
    expect(canQuestion({ ...active, screen: 'paused', task: undefined })).toBe(false);
  });

  it('keeps milestones off an open task or help, and needs an id and words', () => {
    const ms = [{ event_id: 'e1', type: 'verified', says: 'You checked it.' }, { event_id: 'e2', type: 'verified' }];
    expect(milestonesToShow({ ...view, milestones: ms })).toEqual([]);
    expect(milestonesToShow({ ...view, screen: 'help', milestones: ms })).toEqual([]);
    expect(milestonesToShow({ ...view, screen: 'result', milestones: ms }).map(m => m.event_id)).toEqual(['e1']);
    expect(milestonesToShow({ ...view, screen: 'summary' })).toEqual([]);
  });

  it('lists earlier picks once each, and never on a prediction', () => {
    const t = { ...task, earlier: [{ target: 'pick', choice: 'curr' }, { target: 'pick', choice: 'curr' }, { target: 'pick', choice: 'head' }] };
    expect(earlierPicks(t)).toEqual(['curr', 'head']);
    expect(earlierPicks({ ...t, purpose: 'probe' })).toEqual([]);
    expect(earlierPicks({ ...task })).toEqual([]);
    const order = { ...t, kind: 'ordering', item_key: 'op:insertAtTail:ordering', earlier: [{ target: 'order', choice: 'a; b;' }] };
    expect(earlierPicks(order)).toEqual([]);          // the board keeps the order they placed
  });

  it('groups the recap by how each exercise went, and never sorts a check without feedback by its result', () => {
    const summary = [
      { title: 'Append 69', how: 'assisted', purpose: 'practice' },
      { title: 'Insert at Head', how: 'independent', purpose: 'practice' },
      { title: 'Insert at Tail', how: 'corrected', purpose: 'practice' },
      { title: 'Remove the tail', how: 'missed', purpose: 'transfer' },
      { title: 'A later check', how: 'independent', purpose: 'assessment' },
      { title: 'Skipped check', how: 'skipped', purpose: 'assessment' },
      { title: 'Another one', how: 'assisted', purpose: 'practice' },
    ];
    const groups = recapGroups(summary);
    expect(groups.map(g => g.key)).toEqual(['own', 'fixed', 'helped', 'check', 'saved']);
    expect(groups.find(g => g.key === 'helped').items.map(i => i.title)).toEqual(['Append 69', 'Another one']);
    expect(groups.find(g => g.key === 'own').items.map(i => i.title)).toEqual(['Insert at Head']);
    expect(groups.find(g => g.key === 'saved').items.map(i => i.title)).toEqual(['A later check']);
    expect(groups.find(g => g.key === 'check').items.map(i => i.title)).toEqual(['Remove the tail', 'Skipped check']);
    expect(recapGroups([])).toEqual([]);
  });

  it('groups a repeat answered right on the first try with the ones done on their own', () => {
    const groups = recapGroups([
      { title: 'Insert at Head', how: 'corrected', retried: false, purpose: 'practice' },
      { title: 'Remove at Head', how: 'corrected', retried: true, purpose: 'practice' },
      { title: 'An older run', how: 'corrected', purpose: 'practice' },   // no flag: as before
    ]);
    expect(groups.find(g => g.key === 'own').items.map(i => i.title)).toEqual(['Insert at Head']);
    expect(groups.find(g => g.key === 'fixed').items.map(i => i.title)).toEqual(['Remove at Head', 'An older run']);
  });

  it('names the kind of a course exercise in the recap, where the title alone repeats', () => {
    expect(recapKind({ item_key: 'op:insertAtTail:fill_blank' })).toBe('Fill in the blank');
    expect(recapKind({ item_key: 'op:insertAtTail:ordering' })).toBe('Arrange the lines');
    expect(recapKind({ item_key: 'lab:tail' })).toBeNull();
    expect(recapKind({})).toBeNull();
  });

  it('opens only https videos', () => {
    expect(videoLink({ url: 'https://www.youtube.com/watch?v=abc' })).toBe('https://www.youtube.com/watch?v=abc');
    expect(videoLink({ url: 'javascript:alert(1)' })).toBeNull();
    expect(videoLink({ url: 'http://example.com' })).toBeNull();
    expect(videoLink({})).toBeNull();
  });
});

describe('requests', () => {
  it('sends the instance with accept and decline, not with explain', () => {
    const v = { ...offered, screen: 'result', actions: ['accept', 'decline', 'explain', 'next'] };
    expect(actionBody(v, 'accept')).toMatchObject({ action: 'accept', instance_id: 'ti_x', revision: 4 });
    expect(actionBody(v, 'decline')).toMatchObject({ instance_id: 'ti_x' });
    expect(actionBody(v, 'explain')).not.toHaveProperty('instance_id');
  });

  it('asks with the page’s revision and item, trimmed and capped', () => {
    const body = askBody(view, '  why this one?  ');
    expect(body).toEqual({ request_id: expect.any(String), revision: 3, text: 'why this one?', instance_id: 'ti_x' });
    expect(askBody({ revision: 1 }, 'x'.repeat(600)).text).toHaveLength(QUESTION_CHARS);
    expect(askBody({ revision: 1 }, 'hi')).not.toHaveProperty('instance_id');
  });

  it('asks for a check of one skill as a new plan', () => {
    expect(challengeBody('KC03')).toMatchObject({ module_id: 'singly', restart: false, intent: 'challenge', goal: 'KC03' });
  });

  it('never lets an older view of the same run replace a newer one', () => {
    const now = { run_id: 'tr_1', revision: 5 };
    expect(newerView(now, { run_id: 'tr_1', revision: 4 })).toBe(now);
    const later = { run_id: 'tr_1', revision: 6 };
    expect(newerView(now, later)).toBe(later);
    const same = { run_id: 'tr_1', revision: 5, pending: null };
    expect(newerView(now, same)).toBe(same);
  });
});

describe('the progress view', () => {
  it('says the kind of each exercise beside its title', () => {
    expect(sourceName({ exercise: 'Remove at Head', kind: 'find_bug', on: '2026-12-23' }))
      .toBe('Remove at Head · Find the bug');
    expect(sourceName({ exercise: 'Cut the last link', kind: null })).toBe('Cut the last link');
    expect(sourceName({ exercise: 'Remove at Head', kind: 'something new' })).toBe('Remove at Head');
  });

  it('asks for the days in the page’s own time zone', () => {
    expect(progressPath(480)).toMatch(/\/me\/progress\?tz=480$/);
    expect(progressPath(-330)).toMatch(/\?tz=-330$/);
    expect(progressPath(Number.NaN)).toMatch(/\?tz=0$/);
    expect(progressPath()).toMatch(/\?tz=-?\d+$/);
  });
});

describe('the teacher’s record of a decision', () => {
  it('says what a call cost and whether it was billed, never zero for an unknown', () => {
    expect(costWords(null)).toBe('none (no model call)');
    expect(costWords({ usd: 0.00011, billed: true })).toBe('$0.000110');
    expect(costWords({ usd: 0.00011, billed: false })).toBe('$0.000110 (not billed: a fake model)');
    expect(costWords({ usd: 0.00011, billed: null })).toBe('$0.000110 (client not recorded)');
    expect(costWords({ usd: null, why: 'no_rate' })).toBe('no estimate (no rate for this model)');
    expect(costWords({ usd: null, why: 'no_tokens' })).toBe('no estimate (no token counts)');
  });
});
