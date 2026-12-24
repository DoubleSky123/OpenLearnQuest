import { describe, expect, it } from 'vitest';
import {
  askMove, branchNotice, decisionTone, keepTrajectory, lastView, latestFirst, moveFromBody, moveLabel, originNotice,
  sandboxTransport,
} from './studio';

describe('the demo turns the page’s requests into sandbox moves', () => {
  it('keeps the action and the answer, never the ids the sandbox fills', () => {
    const body = { request_id: 'r1', revision: 4, action: 'submit', instance_id: 'ti_x', answer: { kind: 'choice', option_id: 'o2' } };
    expect(moveFromBody(body)).toEqual({ do: 'submit', answer: { kind: 'choice', option_id: 'o2' } });
    expect(moveFromBody({ request_id: 'r', revision: 1, action: 'next' })).toEqual({ do: 'next' });
  });
  it('opens, restarts and checks a skill from POST /runs bodies', () => {
    expect(moveFromBody({ request_id: 'r', module_id: 'singly', restart: false })).toEqual({ do: 'open' });
    expect(moveFromBody({ request_id: 'r', restart: true })).toEqual({ do: 'restart' });
    expect(moveFromBody({ request_id: 'r', restart: false, intent: 'challenge', goal: 'KC03' })).toEqual({ do: 'challenge', goal: 'KC03' });
  });
  it('trims a question', () => {
    expect(askMove('  why?  ')).toEqual({ do: 'ask', text: 'why?' });
    expect(askMove('x'.repeat(400)).text).toHaveLength(300);
  });
});

describe('the timeline', () => {
  it('says each move in a teacher’s words', () => {
    expect(moveLabel({ do: 'submit', pick: 'curr' })).toBe('Answered “curr”');
    expect(moveLabel({ do: 'submit', right: false })).toBe('Answered wrong');
    expect(moveLabel({ do: 'submit', right: true, order: 'alt' })).toMatch(/another valid order/);
    expect(moveLabel({ do: 'submit', answer: { kind: 'blank' } })).toBe('Answered (own click)');
    expect(moveLabel({ do: 'submit', answer: { kind: 'choice' }, was: 'wrong' })).toBe('Answered (own click, wrong)');
    expect(moveLabel({ do: 'decline' })).toMatch(/fix it myself/);
    expect(moveLabel({ do: 'later', days: 2 })).toBe('Came back 2 days later');
  });
  it('the screen is the last step that went through', () => {
    expect(lastView([{ ok: true, view: { r: 1 } }, { ok: false, view: { r: 1 } }])).toEqual({ r: 1 });
    expect(lastView([])).toBeNull();
  });
  it('a fallback or a refusal shows before who chose', () => {
    expect(decisionTone({ fallback: 'timeout', executor: 'rule' })).toBe('fallback');
    expect(decisionTone({ model_proposed: 'x', allowed: false, executor: 'rule' })).toBe('refused');
    expect(decisionTone({ executor: 'agent', model_proposed: 'x', allowed: true })).toBe('agent');
    expect(decisionTone({ executor: 'rule' })).toBe('rule');
  });
  it('the live list shows the newest 12 unless all are asked for', () => {
    const ds = Array.from({ length: 20 }, (_, i) => ({ id: i }));
    expect(latestFirst(ds).map(d => d.id)).toEqual([19, 18, 17, 16, 15, 14, 13, 12, 11, 10, 9, 8]);
    expect(latestFirst(ds, 12, true)).toHaveLength(20);
  });
});

describe('the sandbox behind the student’s page', () => {
  function rig(answer) {
    const state = { moves: [{ do: 'open' }], steps: [{ ok: true, view: { revision: 0 } }], replays: [] };
    const t = sandboxTransport({
      moves: () => state.moves, steps: () => state.steps,
      replay: async moves => { state.replays.push(moves); return answer(moves); },
      commit: out => { state.moves = out.moves; state.steps = out.steps; },
    });
    return { t, state };
  }
  it('a move replays everything with it added and keeps it when it went through', async () => {
    const { t, state } = rig(moves => ({ moves, steps: moves.map((m, i) => ({ ok: true, view: { revision: i } })) }));
    const view = await t.sendMove('tr_1', { request_id: 'x', revision: 0, action: 'start' });
    expect(view).toEqual({ revision: 1 });
    expect(state.replays[0]).toEqual([{ do: 'open' }, { do: 'start' }]);
    expect(state.moves).toHaveLength(2);
    expect(await t.readRun('tr_1')).toEqual({ revision: 1 });
  });
  it('a refused move is a 409 and is not kept', async () => {
    const { t, state } = rig(moves => ({ moves, steps: [{ ok: true, view: { revision: 0 } }, { ok: false, refused: 'Not here.' }] }));
    await expect(t.sendMove('tr_1', { request_id: 'x', revision: 0, action: 'continue' })).rejects.toMatchObject({ status: 409, message: 'Not here.' });
    expect(state.moves).toEqual([{ do: 'open' }]);
    expect(await t.readRun('tr_1')).toEqual({ revision: 0 });
  });
  it('a question returns the teacher’s reply and the screen', async () => {
    const { t } = rig(moves => ({ moves, steps: [{ ok: true, view: { revision: 0 } }, { ok: true, view: { revision: 0 }, reply: { text: 'Hi' } }] }));
    expect(await t.askTeacher('tr_1', { text: 'why?' })).toEqual({ reply: { text: 'Hi' }, view: { revision: 0 } });
  });
  it('the progress page reads the sandbox student, never the real API; confirmations send nothing', async () => {
    let calls = 0;
    const t = sandboxTransport({ moves: () => [], steps: () => [], progress: () => ({ skills: [] }),
      replay: async () => { calls += 1; return { moves: [], steps: [] }; }, commit: () => {} });
    expect(await t.readProgress()).toEqual({ skills: [] });
    expect(await t.confirmShown('tr_1', {})).toEqual({});
    expect(await t.confirmMilestone('tr_1', 'ev_1')).toEqual({});
    expect(calls).toBe(0);
    const none = sandboxTransport({ moves: () => [], steps: () => [], replay: async () => ({}), commit: () => {} });
    expect(await none.readProgress()).toBeNull();
  });
});

describe('comparing planners', () => {
  const sent = [{ do: 'open' }, { do: 'start' }, { do: 'submit', answer: { option_id: 'o2' } }, { do: 'next' }];
  it('keeps the original moves apart from the prefix another planner accepted', () => {
    const bound = { ...sent[2], on: { item: 'lab:Q2', seed: 7, step: 'pick' }, was: 'wrong' };
    expect(keepTrajectory(sent, [sent[0], sent[1], bound])).toEqual([sent[0], sent[1], bound, sent[3]]);
    expect(keepTrajectory(sent, [sent[0]])).toEqual(sent);                 // a shorter prefix loses nothing
    expect(keepTrajectory(sent, [])).toEqual(sent);
  });
  it('says where the original moves stopped fitting, and why', () => {
    const branch = { index: 2, move: { ...sent[2], was: 'wrong' }, why: 'This answer was given on Q2.' };
    expect(branchNotice(branch, 4)).toBe('The original moves fit up to move 2 of 4. '
      + 'Move 3 (Answered (own click, wrong)): This answer was given on Q2.');
    expect(branchNotice(null, 4)).toBeNull();
  });
  it('keeps saying the moves are a replay, and the way back, after going on from a branch', () => {
    const origin = { planner: 'rule', moves: sent };
    const branch = { index: 2, move: { ...sent[2], was: 'wrong' }, why: 'This answer was given on Q2.' };
    expect(originNotice(branch, origin, 'stand_in')).toBe(branchNotice(branch, 4));
    expect(originNotice(null, origin, 'stand_in')).toBe('The original 4 moves were made under another planner; '
      + 'here they are replayed under this one, as far as they fit.');
    expect(originNotice(null, origin, 'stand_in', true)).toMatch(/, then the move offered where they stopped\.$/);
    expect(originNotice(null, origin, 'rule')).toBeNull();               // the teacher's own moves: nothing to say
    expect(originNotice(null, null, 'stand_in')).toBeNull();
  });
});
