import { describe, expect, it } from 'vitest';
import { lessonBody, placementBody } from '../../services/teachingApi';
import {
  FOR, SKILLS, SOURCES, aboutNext, askMove, branchNotice, decisionTone, didWords, keepTrajectory, lastView, latestFirst, moveFromBody,
  moveLabel, onScreen, originNotice, playable, proposerOf, sandboxTransport, sourceBadge, sourceOf, triggerWords, unitWords, unplayed,
  whoDecided,
} from './studio';
import fixtures from './ta66Teacher.fixtures.json';

const replay = fixtures.replays['N02:stand_in'];
const maps = replay.steps.filter(s => s.page?.kind === 'map').map(s => s.page);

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
    expect(askMove('x'.repeat(600)).text).toHaveLength(500);        // as long as the page's own box takes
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

describe('Mira’s next steps in the demo (TA6.6 H)', () => {
  it('names every move of every scripted student, and none by its code', () => {
    for (const script of fixtures.sandbox.path.scripts) for (const move of script.moves) {
      expect(moveLabel(move), `${script.id} ${move.do}`).toMatch(/^[A-Z]/);
      expect(moveLabel(move)).not.toMatch(/_|undefined/);
    }
    expect(['placement', 'map', 'profile', 'suggestion', 'move_on'].map(what => moveLabel({ do: what }))).toEqual([
      'Opened the questions that find a starting point', 'Looked at the learning map', 'Read the learning profile',
      'Followed Mira’s suggestion', 'Went on to the unit Mira named']);
    expect(moveLabel({ do: 'unit', unit: 'compose', choice: 'start' })).toBe('Opened Unit 5 from its start, from the map');
    expect(moveLabel({ do: 'unit', unit: 'two_pointers', choice: 'quick_check' })).toBe('Asked for a quick check before Unit 4');
    expect(moveLabel({ do: 'unit', unit: 'front' })).toBe('Opened Unit 1, from the map');
  });
  it('knows the units by the map’s own numbers', () => {
    let seen = 0;
    for (const map of maps) for (const { label, move } of map.moves) {
      const number = /^Unit (\d)/.exec(label)?.[1];
      if (!number) continue;
      seen += 1;
      expect(unitWords(move.unit)).toBe('Unit ' + number);
    }
    expect(seen).toBeGreaterThan(5);
    expect(unitWords(null)).toBeNull();
    expect(unitWords('a_new_one')).toBe('a new one');
  });
  it('knows the skills by the names the path has for them', () => {
    for (const s of fixtures.ways['N03:stand_in'].skills) expect(SKILLS[s.id]).toBe(s.name);
    expect(Object.keys(SKILLS)).toHaveLength(12);
  });

  it('turns what a lesson opens into the sandbox’s moves', () => {
    expect(moveFromBody(lessonBody('insertAtTail', null, { choice: 'move_on' }))).toEqual({ do: 'move_on' });
    expect(moveFromBody(lessonBody('insertAtTail', null, { choice: 'suggestion', card: 'c1' }))).toEqual({ do: 'suggestion' });
    expect(moveFromBody(lessonBody('insertAtTail'))).toEqual({ do: 'lesson', operation: 'insertAtTail' });
    expect(moveFromBody(placementBody())).toEqual({ do: 'placement' });
  });
  it('never plays the first suggestion for the second button', async () => {
    const view = { outcomes: { suggested: { moves: [{ choice: 'suggestion', card: 'c1' }, { choice: 'suggestion', card: 'c2' }] } } };
    const body = card => lessonBody('insertAtTail', null, { choice: 'suggestion', card });
    expect(moveFromBody(body('c1'), view)).toEqual({ do: 'suggestion' });
    expect(moveFromBody(body('c2'), view)).toBeNull();
    let replays = 0;
    const t = sandboxTransport({ moves: () => [], steps: () => [{ ok: true, view }], commit: () => {},
      replay: async moves => { replays += 1; return { moves, steps: [{ ok: true, view }] }; } });
    await expect(t.sendMove(null, body('c2'))).rejects.toMatchObject({ status: 409, data: { detail: expect.stringMatching(/first suggestion only/) } });
    expect(replays).toBe(0);
    await t.sendMove(null, body('c1'));
    expect(replays).toBe(1);
  });

  it('knows what is on screen after each step', () => {
    const kinds = replay.steps.map((_, i) => onScreen(replay.steps.slice(0, i + 1)).kind);
    expect(kinds).toEqual(['page', ...Array(7).fill('placement'), 'placed', 'page', 'lesson', 'page']);
    expect(onScreen([])).toEqual({ kind: null });
    expect(onScreen([...replay.steps, { ok: false, view: {} }]).kind).toBe('page');           // a refused move changes nothing
    expect(onScreen([{ ok: true, view: { run_id: 'r', screen: 'task' } }]).kind).toBe('plan');
    expect(onScreen([{ ok: true, view: { run_id: 'r', screen: 'placed', placement: { exit: { reason: 'skipped' } } } }]).skipped).toBe(true);
  });
  it('names the buttons of the map it cannot play', () => {
    for (const map of maps) {
      expect([...playable(map).map(m => m.label), ...unplayed(map)]).toEqual(expect.arrayContaining(map.buttons));
      const played = playable(map).map(m => JSON.stringify(m.move));
      expect(new Set(played).size).toBe(played.length);
    }
    expect(unplayed(maps[1])).toEqual(['Choose another unit']);
    const twice = { buttons: ['Begin', 'See an example'], moves: [{ label: 'Begin', move: { do: 'placement' } }, { label: 'See an example', move: { do: 'placement' } }] };
    expect([playable(twice).length, unplayed(twice)]).toEqual([1, ['See an example']]);
    expect(unplayed(undefined)).toEqual([]);
  });
});

describe('who decided', () => {
  const kinds = ['live', 'fake', 'stand_in', 'unrecorded', 'fallback', 'shadow', 'rule', 'learner', 'waiting', 'stale'];
  it('has a name of its own for every source, and calls no simulated one real', () => {
    expect(Object.keys(SOURCES)).toEqual(kinds);
    expect(new Set(kinds.map(sourceBadge)).size).toBe(kinds.length);
    expect(new Set(kinds.map(whoDecided)).size).toBe(kinds.length);
    expect(kinds.filter(k => /real model/i.test(sourceBadge(k)) || /the real model/i.test(whoDecided(k)))).toEqual(['live']);
    expect(whoDecided('stand_in')).toMatch(/no model/);
    expect(whoDecided('fake')).toMatch(/no real call/);
    expect(sourceBadge('something_new')).toBe('something new');
    expect(sourceBadge(null)).toBe('Not on record');
  });
  it('gives each its own tone', () => {
    const at = source => decisionTone({ source, executor: ['live', 'fake', 'stand_in'].includes(source) ? 'agent' : 'rule', ...(source === 'fallback' ? { fallback: 'timeout' } : {}) });
    expect(kinds.map(at)).toEqual(['live', 'fake', 'stand_in', 'agent', 'fallback', 'shadow', 'rule', 'learner', 'waiting', 'stale']);
    // a shadow proposal that was refused, or never came, stood in for nothing
    expect(decisionTone({ source: 'shadow', model_proposed: 'x', allowed: false })).toBe('shadow');
    expect(decisionTone({ source: 'shadow', fallback: 'timeout' })).toBe('shadow');
  });
  it('reads a row from before the source was kept', () => {
    expect(sourceOf({ executor: 'agent' })).toBe('unrecorded');
    expect(sourceOf({ executor: 'learner' })).toBe('learner');
    expect(sourceOf({ executor: 'rule', status: 'shadowed' })).toBe('shadow');
    expect(sourceOf({ executor: 'rule', status: 'superseded' })).toBe('fallback');
    expect(sourceOf({ status: 'calling' })).toBe('waiting');
    expect(sourceOf({ record: { audit: { source: 'fake' } }, executor: 'agent' })).toBe('fake');
  });
  it('says who proposed, also when the rule ran in its place', () => {
    expect(proposerOf({ client: 'anthropic', model: 'm' })).toBe('the real model');
    expect(proposerOf({ client: 'fake', model: 'm' })).toMatch(/^a fake model/);
    expect(proposerOf({ client: null, model: 'm' })).toMatch(/not on record/);
    expect(proposerOf({ client: null, model: null })).toMatch(/stand-in/);
  });
});

describe('a next step in words', () => {
  it('says what it is for, the exercise and the skill by name', () => {
    expect(didWords('practice: “Insert at Tail: fill in the blank” for KC05, with hints'))
      .toBe('Practise one idea: “Insert at Tail: fill in the blank” for “Walking along a list” (KC05), with hints');
    expect(didWords('check: “Build a tail insertion” for KC08, without hints'))
      .toBe('A check without hints: “Build a tail insertion” for “Linking a new node in” (KC08)');
    expect(didWords('continue: “Sort Linked List: fill in the blank”')).toBe(`${FOR.continue}: “Sort Linked List: fill in the blank”`);
    expect(didWords('review: KC05 is kept for later')).toBe('Keep it for a later day: “Walking along a list” (KC05)');
    expect(didWords('move_on: Unit 3')).toBe('Go to the next unit: Unit 3');
  });
  it('leaves an older decision’s line as the server wrote it', () => {
    for (const text of ['practice Append 69', 'offer: A prediction on a new list', 'explain (contrast): “KC05 is a code.”']) expect(didWords(text)).toBe(text);
    expect(didWords(null)).toBeNull();
    expect(didWords('diagnose Follow a pointer')).toBe('A short question, no marks: “Follow a pointer”');
    expect(didWords('feedback')).toMatch(/^Mira said/);
  });
  it('tells a decision about what comes next from the others', () => {
    const all = replay.steps.flatMap(s => s.decisions);
    expect(all.filter(aboutNext).map(d => d.trigger)).toEqual(['placement_done', 'start']);
    for (const d of all) {
      expect(didWords(d.did), d.id).not.toMatch(/^(continue|practice|check|review|move_on|diagnose)\b/);
      expect(triggerWords(d), d.id).not.toMatch(/_/);
    }
    expect(aboutNext({ kind: 'between', did: 'practice Append 69' })).toBe(false);
    expect(aboutNext({ kind: 'in_item', did: 'check: x' })).toBe(false);
    expect(aboutNext(null)).toBe(false);
  });
  it('says what a decision answered', () => {
    expect(triggerWords({ trigger: 'start' })).toBe('The plan started');
    expect(triggerWords({ trigger: 'start', did: 'diagnose Follow a pointer' })).toBe('The short questions began');
    expect(triggerWords({ trigger: 'some_new_one' })).toBe('Some new one');
    expect(triggerWords({})).toBe('');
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
