import { describe, expect, it } from 'vitest';
import { MESSAGES, initRun, newerView, phase, placeOf, runReducer, selection } from './runState';
import { SIGNED_OUT } from './learningPath';
import { actionBody } from '../../services/teachingApi';

const task = { instance_id: 'ti_a', kind: 'fill_blank', purpose: 'practice', slots: [] };
const base = { run_id: 'tr_1', revision: 4, status: 'active', screen: 'task', task, actions: ['submit', 'help', 'pause'] };

function run(...events) {
  return events.reduce(runReducer, initRun(base));
}

describe('the run reducer', () => {
  it('keeps one unsent selection per item and screen', () => {
    let s = run({ type: 'select', answer: { slot: 's1', option: 'o2' } });
    expect(selection(s)).toEqual({ slot: 's1', option: 'o2' });
    s = runReducer(s, { type: 'received', body: null, view: { ...base, revision: 5, task: { ...task, instance_id: 'ti_b' } } });
    expect(selection(s)).toBeNull();                       // a new item starts empty
    expect(placeOf(s.view)).toBe('tr_1/ti_b/task');
  });

  it('sends one request at a time: a second click changes nothing', () => {
    const body = actionBody(base, 'submit', { kind: 'blank', slot_id: 's1', option_id: 'o2' });
    const once = run({ type: 'send', body });
    const twice = runReducer(once, { type: 'send', body: actionBody(base, 'submit', { kind: 'blank', slot_id: 's1', option_id: 'o3' }) });
    expect(twice).toBe(once);
    expect(phase(once)).toBe('submitting');
  });

  it('never lets an older view replace a newer one', () => {
    const s = run({ type: 'received', body: null, view: { ...base, revision: 9 } });
    const late = runReducer(s, { type: 'received', body: null, view: { ...base, revision: 6, screen: 'help' } });
    expect(late.view.revision).toBe(9);
    expect(late.sending).toBeNull();
    const poll = runReducer(s, { type: 'polled', waiting: 5, view: { ...base, revision: 7 } });
    expect(poll.view.revision).toBe(9);
    expect(newerView({ ...base, revision: 3 }, { ...base, run_id: 'tr_2', revision: 1 }).run_id).toBe('tr_2');
  });

  it('spends the selection on a submit, except a wrong order that stays to be rearranged', () => {
    const blank = actionBody(base, 'submit', { kind: 'blank', slot_id: 's1', option_id: 'o2' });
    let s = run({ type: 'select', answer: 'x' }, { type: 'send', body: blank },
      { type: 'received', body: blank, view: { ...base, revision: 5, result: { outcome: 'wrong' } } });
    expect(selection(s)).toBeNull();

    const order = actionBody(base, 'submit', { kind: 'order', blocks: ['b1', 'b2'] });
    s = run({ type: 'select', answer: ['b1', 'b2'] }, { type: 'send', body: order },
      { type: 'received', body: order, view: { ...base, revision: 5, result: { outcome: 'wrong' } } });
    expect(selection(s)).toEqual(['b1', 'b2']);
    s = runReducer(s, { type: 'send', body: order });
    s = runReducer(s, { type: 'received', body: order, view: { ...base, revision: 6, result: { outcome: 'correct' } } });
    expect(selection(s)).toBeNull();
  });

  it('keeps the body of a failed move, so a retry is the same request', () => {
    const body = actionBody(base, 'submit', { kind: 'blank', slot_id: 's1', option_id: 'o2' });
    const s = run({ type: 'select', answer: 'x' }, { type: 'send', body }, { type: 'failed', body });
    expect(s.problem.retryBody).toBe(body);
    expect(s.problem.retryBody.request_id).toBe(body.request_id);
    expect(selection(s)).toBe('x');                        // the selection is still there
    expect(phase(s)).toBe('ready');
    const again = runReducer(s, { type: 'send', body: s.problem.retryBody });
    expect(again.sending.body.request_id).toBe(body.request_id);
    expect(again.problem).toBeNull();
  });

  it('shows the latest screen after a conflict and clears the selection', () => {
    const s = run({ type: 'select', answer: 'x' }, { type: 'send', body: actionBody(base, 'help') },
      { type: 'rejected', status: 409, view: { ...base, revision: 8, screen: 'help' } });
    expect(s.view.revision).toBe(8);
    expect(s.problem.message).toBe(MESSAGES[409]);
    expect(s.problem.retryBody).toBeUndefined();
    expect(selection(s)).toBeNull();
  });

  it('stops for good when the plan is gone or closed', () => {
    const s = run({ type: 'send', body: actionBody(base, 'pause') }, { type: 'blocked' });
    expect(phase(s)).toBe('blocked');
    expect(runReducer(s, { type: 'send', body: actionBody(base, 'help') })).toBe(s);
  });

  it('tells an ended sign-in from a lesson that is closed', () => {
    const says = status => run({ type: 'send', body: actionBody(base, 'pause') }, { type: 'blocked', status }).problem;
    expect(says(401)).toMatchObject({ blocked: true, status: 401, message: SIGNED_OUT });
    for (const status of [403, 404]) expect(says(status)).toMatchObject({ blocked: true, status, message: MESSAGES.blocked });
  });

  it('applies a re-read while waiting only once the decision is in', () => {
    const waiting = run({ type: 'received', body: null, view: { ...base, revision: 5, pending: { retry_after_ms: 600 } } });
    expect(phase(waiting)).toBe('pending');
    const still = runReducer(waiting, { type: 'polled', waiting: 5, view: { ...base, revision: 5, pending: { retry_after_ms: 600 } } });
    expect(still).toBe(waiting);
    const decided = runReducer(waiting, { type: 'polled', waiting: 5, view: { ...base, revision: 6, screen: 'help' } });
    expect(decided.view.screen).toBe('help');
    expect(phase(decided)).toBe('ready');
    const other = runReducer(waiting, { type: 'polled', waiting: 5, view: { ...base, run_id: 'tr_9', revision: 1 } });
    expect(other).toBe(waiting);
  });

  it('a pause while waiting is a move like any other', () => {
    const waiting = run({ type: 'received', body: null, view: { ...base, revision: 5, pending: { retry_after_ms: 600 } } });
    const body = actionBody(waiting.view, 'pause');
    const s = runReducer(runReducer(waiting, { type: 'send', body }),
      { type: 'received', body, view: { ...base, revision: 6, screen: 'paused', actions: ['resume'] } });
    expect(phase(s)).toBe('paused');
  });

  it('a question keeps a failed move waiting for its retry', () => {
    const body = actionBody(base, 'submit', { kind: 'blank', slot_id: 's1', option_id: 'o2' });
    let s = run({ type: 'send', body }, { type: 'failed', body });
    s = runReducer(s, { type: 'send', kind: 'ask' });
    expect(s.problem.retryBody).toBe(body);
    s = runReducer(s, { type: 'asked', view: { ...base, revision: 4 } });
    expect(s.sending).toBeNull();
    expect(s.problem.retryBody).toBe(body);
  });

  it('names the phase of each screen', () => {
    expect(phase(initRun(base))).toBe('ready');
    expect(phase(initRun({ ...base, screen: 'paused' }))).toBe('paused');
    expect(phase(initRun({ ...base, screen: 'summary' }))).toBe('done');
    expect(phase(initRun({ ...base, status: 'ended', screen: 'ended' }))).toBe('done');
  });
});
