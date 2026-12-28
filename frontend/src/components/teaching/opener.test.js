// The requests that open a unit or the placement, with a stand-in for the server: each one is
// answered when the test says so. The hook around it (useOpenRun) only keeps the state.
import { describe, expect, it } from 'vitest';
import fixtures from './ta66Views.fixtures.json';
import pathFixtures from './ta66Path.fixtures.json';
import { IDLE, openReducer } from './learningPath';
import { createOpener } from './opener';

const V = fixtures.views;
const R = fixtures.refused;
const lost = () => new TypeError('Failed to fetch');
const refusal = (status, data) => Object.assign(new Error(data?.detail ?? 'refused'), { status, code: data?.code, data });
const unit = operation => ({ do: 'lesson', operation });

/** A page with an opener: its state, every request it sent, and what it was told to show. */
function page() {
  const seen = { state: IDLE, sent: [], reads: [], opened: [] };
  const waits = [];
  const answer = list => (run, body, signal) => {
    list.push({ run, body, signal: signal ?? body });
    return new Promise((resolve, reject) => waits.push(what => (what instanceof Error ? reject(what) : resolve(what))));
  };
  const opener = createOpener({ sendMove: answer(seen.sent), readRun: answer(seen.reads) },
    event => { seen.state = openReducer(seen.state, event); });
  const onOpened = view => seen.opened.push(view);
  return Object.assign(seen, {
    /** The next request in line gets its answer (a view, or an Error). */
    async gets(what) { waits.shift()(what); await new Promise(r => setTimeout(r)); },
    get waiting() { return waits.length; },
    open: (move, at = 'unit:compose', receipt = 'rc-0') => opener.open(move, at, receipt, onOpened),
    choose: (chosen, receipt = 'rc-0') => opener.choose(chosen, seen.state, receipt, onOpened),
    retry: () => opener.retry(seen.state, onOpened),
    stop: () => opener.stop(),
  });
}

describe('opening a unit', () => {
  it('sends one request, and shows what was opened', async () => {
    const p = page();
    p.open(unit('sortList'), 'unit:compose', 'rc-1');
    expect(p.sent).toHaveLength(1);
    expect(p.sent[0]).toMatchObject({ run: null, body: { intent: 'lesson', restart: false, focus: { operation: 'sortList' }, receipt: 'rc-1' } });
    expect(p.state).toMatchObject({ at: 'unit:compose', sending: true });
    await p.gets(V.lesson_unit_5);
    expect(p.opened).toEqual([V.lesson_unit_5]);
    expect(p.state).toEqual(IDLE);
  });

  it('is one at a time: a second press sends nothing', async () => {
    const p = page();
    p.open(unit('sortList'));
    p.open(unit('insertAtHead'), 'unit:front');
    p.retry();
    expect(p.sent).toHaveLength(1);
    expect(p.state.at).toBe('unit:compose');
    await p.gets(V.lesson_unit_5);
    p.open(unit('insertAtHead'), 'unit:front');
    expect(p.sent).toHaveLength(2);
  });

  it('sends the very same request again when no answer came', async () => {
    const p = page();
    p.open(unit('sortList'));
    await p.gets(lost());
    expect(p.state).toMatchObject({ failed: true, sending: false, at: 'unit:compose' });
    p.retry();
    expect(p.sent[1].body).toBe(p.sent[0].body);                       // its id with it: the server knows it again
    await p.gets(refusal(502));
    p.retry();
    expect(p.sent[2].body.request_id).toBe(p.sent[0].body.request_id);
    await p.gets(V.lesson_unit_5);
    expect(p.opened).toEqual([V.lesson_unit_5]);
  });

  it('says why not, and opens nothing', async () => {
    for (const [err, says] of [[refusal(422, R.unknown_unit), R.unknown_unit.detail], [refusal(403, R.closed), /aren’t open/],
      [refusal(401, { detail: 'Not authenticated' }), /sign in again/]]) {
      const p = page();
      p.open(unit('sortList'));
      await p.gets(err);
      expect(p.state.says).toMatch(says);
      expect(p.opened).toEqual([]);
      p.retry();
      expect(p.sent).toHaveLength(1);                                  // there is nothing to send again
    }
  });
});

describe('the server’s question before work under way is closed', () => {
  async function asked(data = R.unfinished_lesson) {
    const p = page();
    p.open(unit('sortList'), 'unit:compose', 'rc-1');
    await p.gets(refusal(409, data));
    expect(p.state.asks).toMatchObject({ title: data.title });
    expect(p.opened).toEqual([]);
    return p;
  }

  it('a yes names what it closes, as the server wrote it, and is a new request', async () => {
    const p = await asked();
    p.choose('go');
    const [first, yes] = p.sent.map(s => s.body);
    expect(yes).toEqual({ ...first, ...R.unfinished_lesson.choices.go.send, request_id: yes.request_id });
    expect(yes.leaving).toBeTruthy();
    expect(yes.request_id).not.toBe(first.request_id);
    await p.gets(V.lesson_unit_5);
    expect(p.opened).toEqual([V.lesson_unit_5]);
  });

  it('staying opens the work under way, and closes nothing', async () => {
    const p = await asked();
    p.choose('stay', 'rc-1');
    const { body } = p.sent[1];
    expect(body).toMatchObject({ intent: 'lesson', restart: false, focus: { operation: R.unfinished_lesson.choices.stay.operation }, receipt: 'rc-1' });
    expect(body).not.toHaveProperty('leaving');
  });

  it('a yes that got no answer is sent again as it was', async () => {
    const p = await asked();
    p.choose('go');
    await p.gets(lost());
    expect(p.state).toMatchObject({ failed: true, chosen: 'go' });
    expect(p.state.asks).toBeTruthy();                                 // the question stays on screen
    p.retry();
    expect(p.sent[2].body).toBe(p.sent[1].body);
  });

  it('a yes to an old question is asked anew, and the next yes answers the new one', async () => {
    const p = await asked();
    p.choose('go');
    await p.gets(refusal(409, R.unfinished_check));
    expect(p.state.asks.title).toBe(R.unfinished_check.title);
    p.choose('go');
    expect(p.sent[2].body.leaving).toBe(R.unfinished_check.choices.go.send.leaving);
    expect(p.sent[2].body.leaving).not.toBe(p.sent[1].body.leaving);
    expect(p.sent[2].body.focus).toEqual({ operation: 'sortList' });
  });

  it('staying can be asked about in its turn: that yes opens what the new question names', async () => {
    const p = await asked();
    p.choose('stay');
    await p.gets(refusal(409, R.unfinished_check));                      // meanwhile another window began a check
    p.choose('go');
    expect(p.sent[2].body).toMatchObject({ focus: { operation: R.unfinished_lesson.choices.stay.operation }, ...R.unfinished_check.choices.go.send });
  });

  it('is about the placement too: its first move follows the yes', async () => {
    const p = page();
    p.open({ do: 'placement', begin: 'start' }, 'link');
    await p.gets(refusal(409, R.unfinished_lesson_to_placement));
    p.choose('go');
    expect(p.sent[1].body).toMatchObject({ intent: 'placement', leaving: R.unfinished_lesson_to_placement.choices.go.send.leaving });
    await p.gets(V.welcome);
    expect(p.sent[2]).toMatchObject({ run: V.welcome.run_id, body: { action: 'start' } });
  });
});

describe('a suggestion that is gone', () => {
  const { changed } = pathFixtures.refused;
  const { practice, check } = pathFixtures.path;
  const [suggested] = practice.mira.moves;
  const pressed = async () => {
    const p = page();
    const over = p.open(suggested, 'move:lesson', practice.receipt);
    expect(p.sent[0].body).toMatchObject({ choice: suggested.choice, card: suggested.card, receipt: practice.receipt });
    await p.gets(refusal(409, changed));
    expect(await over).toBe('changed');                                 // the page it stood on is read again
    return p;
  };

  it('opens nothing, and says what there is now', async () => {
    const p = await pressed();
    expect(p.opened).toEqual([]);
    expect(p.state).toMatchObject({ sending: false, asks: { title: changed.title, text: changed.detail, moves: changed.moves } });
  });

  it('then opens the one that is chosen, exactly as it came, with the receipt of the map as it is now', async () => {
    for (const i of [0, 1]) {
      const p = await pressed();
      p.choose(i, check.receipt);
      const { operation, choice, card } = changed.moves[i];
      expect(p.sent[1].body).toEqual({ request_id: expect.any(String), module_id: 'singly', restart: false, intent: 'lesson',
        focus: { operation }, receipt: check.receipt, choice, ...(card ? { card } : {}) });
      expect(p.sent[1].body.request_id).not.toBe(p.sent[0].body.request_id);
      await p.gets(V.lesson_unit_5);
      expect(p.opened).toEqual([V.lesson_unit_5]);
      expect(p.state).toEqual(IDLE);
    }
  });

  it('can still meet the question about work under way: that yes keeps the choice and its card', async () => {
    const p = await pressed();
    p.choose(0);
    await p.gets(refusal(409, R.unfinished_lesson));
    expect(p.state.asks.go).toBeTruthy();
    p.choose('go');
    const [, asked, yes] = p.sent.map(s => s.body);
    expect(yes).toEqual({ ...asked, ...R.unfinished_lesson.choices.go.send, request_id: yes.request_id });
    expect(yes.card).toBe(changed.moves[0].card);
  });

  it('is told apart from every other end of a request', async () => {
    const ends = [];
    for (const what of [V.lesson_unit_5, lost(), refusal(409, R.unfinished_lesson), refusal(422, R.unknown_unit)]) {
      const p = page();
      const over = p.open(unit('sortList'));
      await p.gets(what);
      ends.push(await over);
    }
    expect(ends).toEqual([undefined, undefined, undefined, undefined]);
  });
});

describe('opening the placement', () => {
  const start = () => {
    const p = page();
    p.open({ do: 'placement', begin: 'start' }, 'move:0');
    return p;
  };

  it('goes on to its first question: the press on the map was the yes', async () => {
    const p = start();
    expect(p.sent[0]).toMatchObject({ run: null, body: { intent: 'placement' } });
    await p.gets(V.welcome);
    expect(p.opened).toEqual([]);                                      // the invitation is not shown twice
    expect(p.sent[1]).toMatchObject({ run: V.welcome.run_id, body: { action: 'start', revision: V.welcome.revision } });
    await p.gets(V['question:P01']);
    expect(p.opened).toEqual([V['question:P01']]);
  });

  it('does not open a second one when the first move is lost', async () => {
    const p = start();
    await p.gets(V.welcome);
    await p.gets(lost());
    p.retry();
    expect(p.sent.map(s => s.run)).toEqual([null, V.welcome.run_id, V.welcome.run_id]);
    expect(p.sent[2].body).toBe(p.sent[1].body);
  });

  it('shows one that is further on as it stands', async () => {
    for (const name of ['question:P01', 'paused', 'example']) {
      const p = start();
      await p.gets(V[name]);
      expect(p.sent).toHaveLength(1);
      expect(p.opened).toEqual([V[name]]);
    }
  });

  it('reads the run when another window was faster, and says so when that fails too', async () => {
    const p = start();
    await p.gets(V.welcome);
    await p.gets(refusal(409, { detail: 'The page is out of date.' }));
    expect(p.reads).toMatchObject([{ run: V.welcome.run_id }]);
    await p.gets(V['question:P01']);
    expect(p.opened).toEqual([V['question:P01']]);
    expect(p.state).toEqual(IDLE);

    const q = start();
    await q.gets(V.welcome);
    await q.gets(refusal(409, { detail: 'The page is out of date.' }));
    await q.gets(lost());
    expect(q.opened).toEqual([]);
    expect(q.state.says).toBe('The page is out of date.');
  });
});

describe('leaving while something opens', () => {
  it('lets it go: no answer opens anything or changes the page', async () => {
    for (const what of [V.lesson_unit_5, lost(), refusal(409, R.unfinished_lesson)]) {
      const p = page();
      p.open(unit('sortList'));
      const { signal } = p.sent[0];
      expect(signal.aborted).toBe(false);
      p.stop();
      expect(signal.aborted).toBe(true);
      const before = p.state;
      await p.gets(what);
      expect(p.opened).toEqual([]);
      expect(p.state).toBe(before);
    }
  });

  it('sends no first move for a placement that was let go', async () => {
    const p = page();
    p.open({ do: 'placement', begin: 'start' }, 'move:0');
    p.stop();
    await p.gets(V.welcome);
    expect(p.sent).toHaveLength(1);
    expect(p.waiting).toBe(0);

    const q = page();
    q.open({ do: 'placement', begin: 'start' }, 'move:0');
    await q.gets(V.welcome);
    q.stop();
    await q.gets(refusal(409, { detail: 'The page is out of date.' }));
    expect(q.reads).toEqual([]);                                        // nor is the run read for nobody
  });

  it('a late answer does not free the way for a third request', async () => {
    const p = page();
    p.open(unit('sortList'));
    p.stop();
    p.open(unit('insertAtHead'), 'unit:front');
    await p.gets(V.lesson_unit_5);                                     // the one that was let go
    p.open(unit('insertAtTail'), 'unit:walk');
    expect(p.sent).toHaveLength(2);
    await p.gets(V.lesson_first_question);
    expect(p.opened).toEqual([V.lesson_first_question]);
  });
});
