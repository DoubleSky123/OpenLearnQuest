// The learning map's helpers on the server's own pages: ta66Views.fixtures.json comes from
// the real server code (backend export_placement_views.py), with synthetic learners. Its
// sentences are drafts and will change: they are read from it here, never written down.
import { describe, expect, it } from 'vitest';
import lessons from './lessonViews.fixtures.json';
import fixtures from './ta66Views.fixtures.json';
import {
  IDLE, SIGNED_OUT, beginWith, bubbleText, finishFirst, longDate, nextCard, nowHeard, openReducer, placementLink, refusalOf, screenOf,
  stepOf, strayPress, unitName, wasHeard,
} from './learningPath';
import { actionBody, agreedBody, lessonBody } from '../../services/teachingApi';

const P = fixtures.path;
const V = fixtures.views;
const R = fixtures.refused;
const every = Object.entries(P);
const unitOf = (path, operation) => path.units.find(u => u.operations.some(o => o.operation === operation));

describe('a day in words', () => {
  it('is the day the server named, in any time zone', () => {
    expect(longDate('2026-12-25')).toBe('December 25, 2026');
    expect(longDate('2026-01-01')).toBe('January 1, 2026');
    for (const none of [null, undefined, '', 'soon']) expect(longDate(none)).toBe('');
  });
});

describe('a unit by name', () => {
  it('has its number first, the same everywhere', () => {
    expect(unitName({ number: 2, title: 'Walk on' })).toBe('Unit 2 · Walk on');
  });
});

describe('the card under Mira', () => {
  it('holds the suggested unit, what it practises and why', () => {
    const { suggestion } = P['suggested:conflicting'];
    expect(suggestion.activity && suggestion.reason).toBeTruthy();
    expect(nextCard(P['suggested:conflicting'])).toEqual({ tag: 'Suggested', title: unitName(suggestion),
      activity: suggestion.activity, text: suggestion.reason });
  });

  it('holds the work under way before anything suggested', () => {
    const lesson = { ...P.lesson_under_way, suggestion: P['suggested:conflicting'].suggestion };
    expect(nextCard(lesson)).toEqual({ tag: 'Under way', title: unitName(lesson.unfinished), text: lesson.unfinished.text });
    const { unfinished } = P.continue_placement;
    expect(nextCard(P.continue_placement)).toEqual({ tag: 'Under way', title: 'Finding your starting point', text: unfinished.text });
    // but only when that is what the first move opens
    const { suggestion } = P['suggested:conflicting'];
    expect(suggestion.operation).not.toBe(lesson.unfinished.operation);
    const other = { ...lesson, mira: { ...lesson.mira, moves: [{ do: 'lesson', operation: suggestion.operation, label: 'Start' }] } };
    expect(nextCard(other)).toMatchObject({ tag: 'Suggested', title: unitName(suggestion) });
  });

  it('holds a unit already begun, and how far it is only once something in it is done', () => {
    const path = P.returning;
    const unit = unitOf(path, path.mira.moves[0].operation);
    const at = done => ({ ...path, units: path.units.map(u => (u === unit ? { ...u, progress: { ...u.progress, done } } : u)) });
    expect(nextCard(at(1))).toEqual({ tag: null, title: unitName(unit), text: unit.progress.text });
    expect(nextCard(at(0))).toEqual({ tag: null, title: unitName(unit), text: null });
  });

  it('is none when the first move opens nothing of these', () => {
    const choosing = every.filter(([, path]) => path.mira.moves[0].do === 'units');
    expect(choosing.length).toBeGreaterThan(2);
    for (const [name, path] of choosing) expect(nextCard(path), name).toBeNull();
    expect(nextCard(P.first_visit)).toBeNull();
    // a check has its own page: the map says nothing about it, and asks before it is closed
    expect(P.check_under_way.unfinished.kind).toBe('check');
    expect(nextCard(P.check_under_way)).toBeNull();
  });

  it('is about what the first move opens, on every page', () => {
    for (const [name, path] of every) {
      const card = nextCard(path);
      const first = path.mira.moves[0];
      if (!card) { expect(first.do, name).not.toBe('lesson'); continue; }
      expect(card.title, name).toBeTruthy();
      if (card.tag) expect(card.text, name).toBeTruthy();            // what is open, or why: never a tag alone
      if (first.do === 'lesson') {
        const unit = unitOf(path, first.operation);
        expect(card.title, name).toBe(unitName(unit));
        expect(card.tag === 'Suggested', name).toBe(unit.suggested && !unit.under_way);
      }
    }
  });
});

describe('what Mira says beside it', () => {
  it('is her message without its end when the card holds that: nothing is lost or said twice', () => {
    for (const [name, path] of every) {
      const card = nextCard(path);
      const says = bubbleText(path, card);
      const shared = !!card?.text && path.mira.text.endsWith(card.text);
      expect(shared ? `${says} ${card.text}` : says, name).toBe(path.mira.text);
      expect(says, name).toBeTruthy();                               // she never opens an empty bubble
      if (path.mira.kind === 'suggested') expect(shared, name).toBe(true);
    }
  });

  it('is all of it when the card has no such sentence', () => {
    const { text } = P.returning.mira;
    for (const card of [null, { title: 'Unit 2', text: null }, { title: 'Unit 2', text: 'Something else.' }]) {
      expect(bubbleText(P.returning, card)).toBe(text);
    }
    expect(bubbleText({ mira: { text: 'All of it.' } }, { text: 'All of it.' })).toBe('');
  });

  it('is said once a visit, for this learner', () => {
    const [one, other] = [P.first_visit.mira.key, P.returning.mira.key];
    expect(wasHeard('u1', one)).toBe(false);
    nowHeard('u1', one);
    expect(wasHeard('u1', one)).toBe(true);
    expect(wasHeard('u2', one)).toBe(false);
    expect(wasHeard('u1', other)).toBe(false);
  });
});

describe('the way to the placement', () => {
  it('stands there once: as one of Mira’s moves, or as the small link', () => {
    for (const [name, path] of every) {
      const moves = path.mira.moves.filter(m => m.do === 'placement').length;
      const link = placementLink(path);
      if (moves) expect(link, name).toBeNull();
      else expect(link, name).toBe(path.placement ?? null);
    }
    expect(placementLink(P.lesson_under_way).label).toBeTruthy();
    expect(placementLink(P.first_visit)).toBeNull();
    expect(placementLink(P.no_placement)).toBeNull();
  });
});

describe('the unit cards', () => {
  it('mark the suggested unit, and only that one', () => {
    for (const [name, path] of every) {
      expect(path.units.filter(u => u.suggested).map(u => u.id), name).toEqual(path.suggestion ? [path.suggestion.unit] : []);
    }
  });

  it('can do without the hints: a unit whose questions can still be asked has none', () => {
    for (const [name, path] of every) {
      for (const unit of path.units) {
        expect(Array.isArray(unit.watch_for) && !!unit.big_idea, `${name} ${unit.id}`).toBe(true);
        expect(unit.available ? unit.open.label : unit.locked_text, `${name} ${unit.id}`).toBeTruthy();
      }
    }
  });
});

describe('the old cards: which unit to finish first', () => {
  const units = done => [1, 2, 3, 4, 5].map(number => ({ number, mastered: done.includes(number) }));

  it('is the one just before while the units are done in order', () => {
    for (const done of [[], [1], [1, 2], [1, 2, 3]]) {
      for (let i = done.length + 1; i < 5; i++) expect(finishFirst(units(done), i).number, `${done} ${i}`).toBe(i);
    }
    expect(finishFirst(units([]), 0)).toBeUndefined();                  // the first one is never locked
  });

  it('is never one that is done: on the open map a later unit can come first', () => {
    expect(finishFirst(units([3]), 3).number).toBe(2);
    expect(finishFirst(units([2, 3]), 3).number).toBe(1);
    expect(finishFirst(units([1, 3, 4]), 4).number).toBe(2);
  });

  it('is the one the server names on the map', () => {
    let locked = 0;
    for (const [name, path] of every) {
      const same = path.units.map(u => ({ title: u.title, mastered: u.progress.state === 'done' }));
      path.units.forEach((unit, i) => {
        if (unit.available) return;
        locked += 1;
        expect(unit.locked_text, `${name} ${unit.id}`).toContain(finishFirst(same, i).title);
      });
    }
    expect(locked).toBeGreaterThan(5);
  });
});

describe('what a unit opened from the map says', () => {
  const lesson = operation => ({ do: 'lesson', operation });

  it('is the receipt of that very page, whether it suggested something or not', () => {
    expect(new Set(every.map(([, path]) => path.receipt)).size).toBe(every.length);
    for (const [name, path] of every) {
      const shown = path.receipt;
      expect(shown, name).toBeTruthy();
      const cards = path.units.filter(u => u.available).map(u => lesson(u.open.operation));
      for (const move of [...path.mira.moves.filter(m => m.do === 'lesson'), ...cards]) {
        expect(stepOf(move, shown).body, name).toMatchObject({ intent: 'lesson', focus: { operation: move.operation }, receipt: shown });
      }
    }
  });

  it('goes along when they stay, and with a yes', () => {
    const shown = P['suggested:conflicting'].receipt;
    const { stay, go } = R.unfinished_lesson.choices;
    expect(stepOf(stay, shown).body.receipt).toBe(shown);
    expect(agreedBody(stepOf(lesson('sortList'), shown).body, go.send).receipt).toBe(shown);
  });

  it('is nothing for the placement, or on a page without the map', () => {
    const shown = P['suggested:conflicting'].receipt;
    expect(stepOf({ do: 'placement', begin: 'start' }, shown).body).not.toHaveProperty('receipt');
    expect(stepOf(R.unfinished_placement.choices.stay, shown).body).not.toHaveProperty('receipt');
    expect(stepOf(lesson('sortList')).body).not.toHaveProperty('receipt');      // the lesson page's own opening
  });
});

describe('opening a unit', () => {
  const step = { body: lessonBody('sortList') };
  const sent = openReducer(IDLE, { type: 'sent', at: 'unit:compose', step });

  it('says so on the button that was pressed, and starts clean the next time', () => {
    expect(sent).toMatchObject({ at: 'unit:compose', sending: true, failed: false, step });
    expect(openReducer(sent, { type: 'closed' })).toEqual(IDLE);
  });

  it('keeps the request when no answer came: Try again sends the same one', () => {
    const failed = openReducer(sent, refusalOf(new TypeError('Failed to fetch')));
    expect(failed).toMatchObject({ at: 'unit:compose', sending: false, failed: true, step });
    expect(openReducer(failed, { type: 'retried' })).toMatchObject({ sending: true, failed: false, step });
    expect(openReducer(sent, { type: 'retried' })).toBe(sent);            // nothing to try again
    for (const status of [500, 502, 429]) expect(refusalOf({ status })).toEqual({ type: 'failed' });
  });

  it('goes on with the first move once the run is open', () => {
    const next = { run: 'tr_1', body: { action: 'start' } };
    const failed = openReducer(openReducer(sent, { type: 'went_on', step: next }), { type: 'failed' });
    expect(failed.step).toBe(next);                                      // the run is not opened a second time
  });

  it('asks the server’s question before work under way is closed', () => {
    const refusal = R.unfinished_lesson;
    const asks = openReducer(sent, refusalOf({ status: 409, code: refusal.code, data: refusal }));
    expect(asks).toMatchObject({ at: 'unit:compose', sending: false, step: null, asked: step,
      asks: { title: refusal.title, text: refusal.detail, stay: refusal.choices.stay, go: refusal.choices.go } });
    expect(refusalOf({ status: 409, code: 'unfinished', data: R.unfinished_check }).asks.stay).toBeNull();
    expect(refusalOf({ status: 409, code: 'unfinished', data: R.unfinished_placement }).asks.stay.do).toBe('placement');
  });

  it('knows which yes is for good: a unit can be opened again, the questions and a check cannot', () => {
    const forGood = data => refusalOf({ status: 409, code: 'unfinished', data }).asks.forGood;
    const asking = Object.entries(R).filter(([, data]) => data.code === 'unfinished');
    for (const [name, data] of asking) expect(forGood(data), name).toBe(data.unfinished.kind !== 'lesson');
    expect(asking.map(([, data]) => forGood(data))).toEqual(expect.arrayContaining([true, false]));
    const { choices } = R.unfinished_lesson;
    expect(forGood({ detail: 'Work is under way.', choices })).toBe(true);     // it does not say what: the careful way
  });

  it('a yes that fails can be sent again, and one that comes too late meets the new question', () => {
    const [one, two] = [R.unfinished_lesson, R.unfinished_check];
    const asks = openReducer(sent, refusalOf({ status: 409, code: 'unfinished', data: one }));
    const yes = { body: agreedBody(asks.asked.body, asks.asks.go.send) };
    const going = openReducer(asks, { type: 'sent', chosen: 'go', step: yes });
    expect(going).toMatchObject({ chosen: 'go', sending: true, asks: asks.asks, asked: step });
    const failed = openReducer(going, { type: 'failed' });
    expect(failed).toMatchObject({ chosen: 'go', failed: true, step: yes, asks: asks.asks });
    const again = openReducer(going, refusalOf({ status: 409, code: 'unfinished', data: two }));
    expect(again.asks.title).toBe(two.title);
    // the next yes is about the new question: its own send, over the request as it is now
    expect(agreedBody(again.asked.body, again.asks.go.send)).toMatchObject({ focus: { operation: 'sortList' }, ...two.choices.go.send });
  });

  it('says the server’s sentence when it only refuses', () => {
    for (const name of ['done', 'locked', 'unknown_unit', 'closed_again']) {
      const event = refusalOf({ status: 409, code: R[name].code, data: R[name] });
      expect(event, name).toEqual({ type: 'says', says: R[name].detail });
    }
    expect(refusalOf({ status: 403, data: R.closed }).says).toMatch(/aren’t open/);
    expect(refusalOf({ status: 401, data: { detail: 'Not authenticated' } })).toEqual({ type: 'says', says: SIGNED_OUT });
    // field errors are no sentence for a learner, and a question without its choices is none
    for (const data of [{ detail: [{ msg: 'field required' }] }, {}, null]) {
      expect(refusalOf({ status: 422, data }).says).toBe('This can’t be opened right now.');
    }
    expect(refusalOf({ status: 409, code: 'unfinished', data: { detail: 'Work is under way.' } }))
      .toEqual({ type: 'says', says: 'Work is under way.' });
  });
});

describe('a press on the question that has just come up', () => {
  const press = (timeStamp, detail = 1) => strayPress({ timeStamp, detail }, 1000);

  it('is not one when it was the second tap on the button behind it', () => {
    for (const later of [-20, 0, 90, 300, 450]) expect(press(1000 + later), later).toBe(true);
    expect(press(1700, 2)).toBe(true);                 // a slow double click, as the browser counts it
  });

  it('counts once the question could be read, and always from the keyboard', () => {
    for (const later of [500, 900, 60000]) expect(press(1000 + later), later).toBe(false);
    for (const later of [0, 90, 900]) expect(press(1000 + later, 0), later).toBe(false);
  });
});

describe('the first move of the placement', () => {
  it('is sent for the learner once: only from its first screen', () => {
    expect(beginWith(V.welcome, 'start')).toBe('start');
    expect(beginWith(V.welcome, 'help')).toBe('help');
    expect(actionBody(V.welcome, 'start')).not.toHaveProperty('instance_id');
    expect(beginWith(V.welcome, undefined)).toBeNull();
    for (const name of ['paused', 'example', 'question:P01', 'placed:complete', 'lesson_chosen']) {
      expect(beginWith(V[name], 'start'), name).toBeNull();
    }
    expect(beginWith({ ...V.paused, actions: ['start'] }, 'start')).toBeNull();
  });
});

describe('the screen an open run belongs to', () => {
  it('is the lesson’s, the placement’s, or where a placement that is over leads', () => {
    for (const [name, view] of Object.entries(V)) {
      const to = name.startsWith('lesson_') ? 'lesson' : name === 'placed:skipped' ? 'path'
        : name.startsWith('placed:') ? 'profile' : 'placement';
      expect(screenOf(view), name).toBe(to);
    }
  });

  it('is the map for a lesson that another window closed before its answer came here', () => {
    expect(V.lesson_chosen.status).toBe('active');
    expect(screenOf({ ...V.lesson_chosen, status: 'ended', screen: 'ended' })).toBe('path');
  });

  it('is the lesson’s for TA6.5’s warm-up, which carries a placement of its own', () => {
    for (const [name, view] of Object.entries(lessons.w_views)) expect(screenOf(view), name).toBe('lesson');
    expect(Object.values(lessons.w_views).filter(view => view.placement).length).toBeGreaterThan(3);
  });
});

describe('the moves of a page', () => {
  it('are ones this page knows, and carry what their request needs', () => {
    for (const [name, path] of every) {
      expect(path.mira.moves.length, name).toBeGreaterThan(0);
      for (const move of path.mira.moves) {
        expect(['lesson', 'placement', 'profile', 'units'], name).toContain(move.do);
        expect(move.label, name).toBeTruthy();
        if (move.do === 'lesson') expect(stepOf(move).body.focus.operation, name).toBeTruthy();
        if (move.do === 'placement') {
          expect(stepOf(move).begin, name).toBe(move.begin);
          expect(stepOf(move).body.focus?.operation, name).toBe(move.operation);
        }
      }
    }
  });
});
