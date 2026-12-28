// Reading again while Mira is choosing what comes next, with a clock and a server of the test's own.
// The pages are the server's (ta66Path.fixtures.json).
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import fixtures from './ta66Path.fixtures.json';
import { draftOn, notSent, putBack } from './draft';
import { LOOKS, followMap, keepLooking } from './follow';
import { choosing, initRun, runReducer } from './runState';
import { actionBody, askMap } from '../../services/teachingApi';

const V = fixtures.views;
const P = fixtures.path;
const refusal = status => Object.assign(new Error('refused'), { status });
const lost = () => new TypeError('Failed to fetch');
const after = ms => vi.advanceTimersByTimeAsync(ms);

/** The page as the browser sees it: hidden or not. */
function tab() {
  const heard = new Set();
  return { hidden: false, heard, addEventListener: (_, f) => heard.add(f), removeEventListener: (_, f) => heard.delete(f),
    turn(hidden) { this.hidden = hidden; [...heard].forEach(f => f()); } };
}

/** A server that gives these answers in turn, and then the last one for ever. */
function server(...answers) {
  const signals = [];
  const read = vi.fn(async signal => {
    signals.push(signal);
    const next = answers.length > 1 ? answers.shift() : answers[0];
    if (next instanceof Error) throw next;
    return typeof next === 'function' ? next() : next;
  });
  return Object.assign(read, { signals });
}

beforeEach(() => vi.useFakeTimers());
afterEach(() => { vi.useRealTimers(); vi.unstubAllGlobals(); });

describe('reading again', () => {
  const start = (read, more = {}) => {
    const doc = tab();
    const got = vi.fn(page => page === 'done'), over = vi.fn();
    return { doc, got, over, stop: keepLooking({ read, got, over, doc, retryMs: 600, ...more }) };
  };

  it('waits as long as the server says, and stops when it has settled', async () => {
    const read = server('wait', 'wait', 'done');
    const { got, over, doc } = start(read);
    await after(590);
    expect(read).not.toHaveBeenCalled();
    await after(20);
    expect(read).toHaveBeenCalledTimes(1);
    await after(60000);
    expect(read).toHaveBeenCalledTimes(3);
    expect(got.mock.calls.map(([page]) => page)).toEqual(['wait', 'wait', 'done']);
    expect(over).not.toHaveBeenCalled();
    expect(doc.heard.size).toBe(0);                          // nothing of it is left behind
    expect(vi.getTimerCount()).toBe(0);
  });

  it('gives up after a while: longer than the server waits, and not for ever', async () => {
    const read = server('wait');
    const { over } = start(read);
    await after(25000);
    expect(over).not.toHaveBeenCalled();
    await after(35000);
    expect(read).toHaveBeenCalledTimes(LOOKS);
    expect(over).toHaveBeenCalledExactlyOnceWith(null);
    await after(60000);
    expect(read).toHaveBeenCalledTimes(LOOKS);
  });

  it('keeps on after an answer that was lost, and stops when it is refused', async () => {
    const read = server(lost(), refusal(502), 'done');
    const one = start(read);
    await after(10000);
    expect(one.got).toHaveBeenCalledExactlyOnceWith('done');
    for (const status of [401, 403, 404]) {
      const no = server(refusal(status));
      const { over } = start(no);
      await after(30000);
      expect(no, String(status)).toHaveBeenCalledTimes(1);
      expect(over.mock.calls[0][0].status, String(status)).toBe(status);
    }
  });

  it('reads nothing while nobody looks at the page, and goes on when it is seen again', async () => {
    const read = server('wait', 'done');
    const { doc, over } = start(read);
    doc.turn(true);
    await after(120000);
    expect(read).not.toHaveBeenCalled();
    expect(over).not.toHaveBeenCalled();                      // that used up no try
    doc.turn(false);
    await after(0);
    expect(read).toHaveBeenCalledTimes(1);
    await after(10000);
    expect(read).toHaveBeenCalledTimes(2);
  });

  it('reads nothing while a move is on its way, and leaves out what came in between', async () => {
    let moving = true;
    const read = server(() => { moving = true; return 'done'; }, 'done');
    const { got } = start(read, { held: () => moving });
    await after(5000);
    expect(read).not.toHaveBeenCalled();
    moving = false;
    await after(700);
    expect(read).toHaveBeenCalledTimes(1);
    expect(got).not.toHaveBeenCalled();                       // it can be from before the move
    moving = false;
    await after(1000);
    expect(got).toHaveBeenCalledExactlyOnceWith('done');
  });

  it('is over with the page: a late answer changes nothing', async () => {
    let answer;
    const read = server(() => new Promise(resolve => { answer = resolve; }));
    const { got, over, stop, doc } = start(read);
    await after(700);
    stop();
    expect(read.signals[0].aborted).toBe(true);
    answer('done');
    await after(60000);
    expect(got).not.toHaveBeenCalled();
    expect(over).not.toHaveBeenCalled();
    expect(read).toHaveBeenCalledTimes(1);
    expect(doc.heard.size).toBe(0);
  });
});

describe('a finished question while Mira is choosing', () => {
  const waiting = V['advice:waiting'];
  const { advice } = V['advice:practice'];
  const later = { ...waiting, actions: ['instead', 'next', 'pause'], advice };
  const s0 = initRun(waiting);
  const watched = (view, state = s0) => runReducer(state, { type: 'watched', view });

  it('takes her advice when it comes, at the same revision', () => {
    expect(choosing(waiting)).toBe(waiting.advice);
    expect(watched(later).view).toBe(later);
    expect(choosing(later)).toBeNull();
    expect(watched({ ...waiting })).toBe(s0);                 // still waiting: nothing to draw again
  });

  it('never goes back: not to an older view, not to another run, not under a move', () => {
    const sent = runReducer(s0, { type: 'send', body: actionBody(waiting, 'next') });
    expect(watched(later, sent)).toBe(sent);
    const moved = runReducer(sent, { type: 'received', body: null, view: { ...V['task:practice'], run_id: waiting.run_id, revision: waiting.revision + 1 } });
    expect(watched(later, moved)).toBe(moved);
    expect(watched({ ...later, run_id: 'tr_other' })).toBe(s0);
    expect(watched({ ...later, revision: waiting.revision - 1 })).toBe(s0);
    const elsewhere = { ...later, revision: waiting.revision + 2, screen: 'task' };
    expect(watched(elsewhere).view).toBe(elsewhere);          // another window went on
  });

  it('lets “Next” be pressed at any moment: the same move with or without her advice', () => {
    for (const view of [waiting, later]) {
      expect(actionBody(view, 'next')).toEqual({ request_id: expect.any(String), revision: waiting.revision, action: 'next' });
    }
    expect(runReducer(s0, { type: 'send', body: actionBody(waiting, 'next') }).sending).toBeTruthy();
  });

  it('is an ordinary result when she never answers', () => {
    const gone = runReducer(s0, { type: 'let_go', revision: waiting.revision });
    expect(gone.view).toEqual({ ...waiting, advice: { waiting: false, kind: null } });
    expect(runReducer(gone, { type: 'let_go', revision: waiting.revision })).toBe(gone);
    const answered = watched(later);
    expect(runReducer(answered, { type: 'let_go', revision: waiting.revision })).toBe(answered);
    expect(runReducer(s0, { type: 'let_go', revision: waiting.revision - 1 })).toBe(s0);
  });

  it('is the same at the end of a lesson, and nowhere else', () => {
    const { outcomes } = V.summary;
    const end = { ...V.summary, outcomes: { ...outcomes, suggested: { title: outcomes.suggested.title, waiting: true, text: 'One moment', moves: [], retry_after_ms: 600 } } };
    const state = initRun(end);
    expect(choosing(end).retry_after_ms).toBe(600);
    expect(watched(V.summary, state).view).toBe(V.summary);
    const gone = runReducer(state, { type: 'let_go', revision: end.revision }).view.outcomes;
    expect(gone.suggested).toEqual({ title: outcomes.suggested.title, waiting: false, text: null, moves: [] });
    expect([gone.session, gone.course, gone.verified]).toEqual([outcomes.session, outcomes.course, outcomes.verified]);
    for (const [name, view] of Object.entries(V).filter(([name]) => name !== 'advice:waiting')) expect(choosing(view), name).toBeNull();
  });
});

describe('the map while Mira is choosing', () => {
  const open = (read, more = {}) => {
    const page = { doc: tab(), asked: { current: false }, ask: vi.fn(async () => ({ waiting: true })), show: vi.fn(), lost: vi.fn(),
      held: () => false, read, ...more };
    return Object.assign(page, { stop: followMap(page) });
  };
  const shown = page => page.show.mock.calls.map(([path]) => path);

  it('is read once when nothing is awaited', async () => {
    for (const path of [P.practice, P.lesson_under_way, { ...P.practice, next: undefined }]) {
      const page = open(server(path));
      await after(60000);
      expect(page.read).toHaveBeenCalledTimes(1);
      expect(shown(page)).toEqual([path]);
      expect(page.ask).not.toHaveBeenCalled();
      expect(page.lost).not.toHaveBeenCalled();
    }
  });

  it('is read again until she has chosen, and drawn once for it', async () => {
    const page = open(server(P.waiting, { ...P.waiting }, { ...P.waiting }, P.group_b));
    await after(0);
    expect(shown(page)).toEqual([P.waiting]);                  // it can be used right away
    await after(60000);
    expect(page.read).toHaveBeenCalledTimes(4);
    expect(shown(page)).toEqual([P.waiting, P.group_b]);
    expect(page.ask).not.toHaveBeenCalled();
  });

  it('asks her once when nobody has, then reads the map again', async () => {
    const page = open(server(P.ask, P.waiting, P.waiting, P.group_b));
    await after(60000);
    expect(page.ask).toHaveBeenCalledTimes(1);
    // nobody has chosen yet, so nothing is suggested: the rule's choice would be a hint of the other group's
    expect([P.ask.suggestion, P.ask.mira.kind, P.ask.next.ask]).toEqual([null, 'waiting', true]);
    expect(shown(page)).toEqual([P.ask, P.group_b]);
    expect(page.read.mock.calls.map(c => c[1])).toEqual([false, true, true, true]);
    // read again for another reason (a question of the server's was closed): she is not asked twice
    const again = open(server(P.group_b), { asked: page.asked, ask: page.ask });
    await after(60000);
    expect(page.ask).toHaveBeenCalledTimes(1);
    expect(again.read.mock.calls.map(c => c[1])).toEqual([true]);
  });

  it('gets the rule\'s suggestion when she could not be asked', async () => {
    const page = open(server(P.ask, P.practice), { ask: vi.fn(async () => { throw lost(); }) });
    await after(60000);
    expect(page.read).toHaveBeenCalledTimes(2);
    expect(page.read.mock.calls[1][1]).toBe(true);
    expect(shown(page)).toEqual([P.ask, P.practice]);
    expect(page.lost).not.toHaveBeenCalled();
  });

  it('says that it may be old only when it still says “one moment”', async () => {
    const page = open(server(P.waiting));
    await after(120000);
    expect(page.lost).toHaveBeenCalledExactlyOnceWith(null);
    const asked = open(server(P.ask, P.waiting));
    await after(120000);
    expect(asked.lost).toHaveBeenCalledExactlyOnceWith(null);
  });

  it('tells a map that did not come, or was closed meanwhile', async () => {
    for (const err of [lost(), refusal(403), refusal(401)]) {
      const page = open(server(err));
      await after(1000);
      expect(page.lost).toHaveBeenCalledExactlyOnceWith(err);
      expect(page.show).not.toHaveBeenCalled();
    }
    const page = open(server(P.waiting, refusal(403)));
    await after(30000);
    expect(page.lost.mock.calls[0][0].status).toBe(403);
    expect(page.read).toHaveBeenCalledTimes(2);
  });

  it('is over with the page, wherever it was', async () => {
    let answer;
    const slow = () => new Promise(resolve => { answer = resolve; });
    const reading = open(server(slow));
    reading.stop();
    answer(P.ask);
    await after(60000);
    expect(reading.show).not.toHaveBeenCalled();
    expect(reading.ask).not.toHaveBeenCalled();

    const polling = open(server(P.waiting));
    await after(1000);
    polling.stop();
    const before = polling.read.mock.calls.length;
    await after(60000);
    expect(polling.read).toHaveBeenCalledTimes(before);

    const asking = open(server(P.ask), { ask: vi.fn(slow) });
    await after(0);
    expect(asking.ask).toHaveBeenCalledTimes(1);
    asking.stop();
    answer({ waiting: true });
    await after(60000);
    expect(asking.read).toHaveBeenCalledTimes(1);
    expect(vi.getTimerCount()).toBe(0);
  });

  it('is asked for with nothing but the request’s own number', async () => {
    vi.stubGlobal('localStorage', { getItem: () => null });
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200, json: async () => ({ waiting: true }) })));
    expect(await askMap()).toEqual({ waiting: true });
    const [url, sent] = fetch.mock.calls[0];
    expect([sent.method, url.replace(/.*\/api/, '/api')]).toEqual(['POST', '/api/teaching/me/path/ask']);
    expect(JSON.parse(sent.body)).toEqual({ request_id: expect.stringMatching(/^.{8,40}$/) });
  });
});

describe('what a learner is writing to Mira', () => {
  const draft = { key: 'ti_1:line0', text: 'why not head' };

  it('belongs to the step it was begun on, and to nothing she says', () => {
    expect(draftOn(draft, 'ti_1:line0')).toBe('why not head');
    expect(draftOn(draft, 'ti_1:line1')).toBe('');
  });

  it('comes back when it did not get through, on whatever step that is', () => {
    const back = putBack({ key: 'ti_1:line0', text: '' }, 'why not head');
    for (const step of ['ti_1:line0', 'ti_1:line1']) expect(draftOn(back, step)).toBe('why not head');
    const typed = { key: 'ti_1:line0', text: 'something else' };
    expect(putBack(typed, 'why not head')).toBe(typed);
  });

  it('is gone only once the question was taken', () => {
    for (const reply of [{ class: 'error' }, { class: 'stale' }, { class: 'blocked' }, { class: 'busy' }]) expect(notSent(reply), reply.class).toBe(true);
    for (const reply of [null, { class: 'how_to', text: 'Like this.' }, { class: 'what_if', in_turn: true }]) expect(notSent(reply)).toBe(false);
  });
});
