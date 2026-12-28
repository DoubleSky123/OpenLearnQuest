// What Mira suggests next, from the server's own pages (TA6.6 E-G): ta66Path.fixtures.json comes from
// the real server code (backend export_path_views.py) with synthetic learners. Its sentences are
// drafts and will change: they are read from it here, never written down. No browser is here: the
// focus, a press and the layout are walked in a real one.
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import lessons from './lessonViews.fixtures.json';
import fixtures from './ta66Path.fixtures.json';
import before from './ta66Views.fixtures.json';
import { OpenRunDialog } from './ConfirmDialog';
import { MapPage, UnitChoices } from './LearningMap';
import { Profile } from './LearningProfile';
import LessonSession from './LessonSession';
import {
  adviceMoves, adviceOf, answeringLearner, canWriteLesson, labWhole, lessonTurn, missedCheck, orderBoard, resultMoves,
  shortHelpOf, shortQuestionOf, warmUpOf,
} from './lesson';
import { IDLE, moveAt, nextCard, openReducer, refusalOf, startOf, stepOf, unitName } from './learningPath';
import { actionBody, lessonBody } from '../../services/teachingApi';

const V = fixtures.views;
const P = fixtures.path;
const every = Object.entries(V);
const maps = Object.entries(P);
const nothing = () => {};
const copy = value => JSON.parse(JSON.stringify(value));

const draw = (type, props) => renderToStaticMarkup(createElement(type, props));
const SIGNS = { '&#x27;': "'", '&quot;': '"', '&lt;': '<', '&gt;': '>', '&amp;': '&' };
const words = html => html.replace(/<[^>]*>/g, ' ').replace(/&(#x27|quot|lt|gt|amp);/g, s => SIGNS[s]).replace(/\s+/g, ' ').trim();
const inWords = text => text.replace(/\s+/g, ' ').trim();
const count = (text, part) => text.split(part).length - 1;
const buttons = html => [...html.matchAll(/<button\b([^>]*)>([\s\S]*?)<\/button>/g)].map(([, attributes, inside]) => ({
  label: words(inside.replace(/<span class="sr-only">[\s\S]*?<\/span>/g, '')), main: /is-primary/.test(attributes),
  off: /\bdisabled=""/.test(attributes), attributes }));
const lesson = view => draw(LessonSession, { opened: view, onBack: nothing, onOpened: nothing, xp: 0 });
/** One part of a page: the section it stands in. */
const part = (html, name) => html.match(new RegExp(`<section class="${name}[\\s\\S]*?</section>`))?.[0] ?? '';
const lm = html => buttons(html).filter(b => /class="lm-(btn|link)/.test(b.attributes));
/** Nothing the server did not send stands on a page as a word. */
const whole = (html, where) => expect(words(html), where).not.toMatch(/\bundefined\b|\[object|\bNaN\b/);

const results = every.filter(([, v]) => v.screen === 'result');
const advised = results.filter(([, v]) => v.advice.kind);

describe('every screen of the path', () => {
  it('is drawn, with nothing missing from it', () => {
    for (const [name, view] of every) {
      const html = lesson(view);
      whole(html, name);
      if (view.task) expect(words(html), name).toContain(view.task.title);
      if (view.task?.prompt) expect(words(html), name).toContain(inWords(view.task.prompt));
    }
  });

  it('is the page it was when the server sends none of it', () => {
    const { advice, activity, outcomes, ...old } = V['advice:check'];
    expect(advice && !activity && !outcomes).toBe(true);
    for (const none of [old, { ...old, advice: null, activity: null, outcomes: null }]) {
      const html = lesson(none);
      expect(html).not.toMatch(/class="lm-/);
      expect(html).toContain('bg-emerald-50 border border-emerald-200');
      expect(html).toContain('✓ Passed');
      expect(lessonTurn(none).actions.map(a => a.id)).toEqual(['next']);
      expect(lessonTurn(none)).not.toHaveProperty('stays');
    }
    for (const [name, view] of Object.entries({ ...lessons.views, ...lessons.b_views, ...lessons.w_views })) {
      expect(lesson(view), name).not.toMatch(/class="lm-|lesson-activity/);
    }
    // the end of a lesson: its button stands under it, as before
    const end = lesson({ ...V.summary, outcomes: null });
    expect(buttons(end).filter(b => b.label === 'Back to the learning path')).toHaveLength(1);
    expect(end).not.toMatch(/class="lm-/);
  });
});

describe('Mira’s advice on a finished question', () => {
  it('stands there with what it says, what it notes and what is not checked yet', () => {
    expect(new Set(advised.map(([, v]) => v.advice.kind))).toEqual(new Set(['continue', 'practice', 'review', 'move_on', 'check', 'again']));
    for (const [name, { advice, ...view }] of advised) {
      const card = part(lesson({ ...view, advice }), 'lm-advice');
      const said = words(card);
      for (const text of [advice.title, advice.text, advice.note, ...advice.remaining].filter(Boolean)) {
        expect(said, name).toContain(inWords(text));
      }
      expect(said.includes('Not checked yet'), name).toBe(advice.remaining.length > 0);
    }
  });

  it('has its button first and filled, then staying, then the quiet second choice', () => {
    for (const [name, view] of advised) {
      const { go, stay, instead, leave } = view.advice;
      const ways = lm(part(lesson(view), 'lm-advice'));
      expect(ways.map(b => b.label), name).toEqual([go, stay, instead, leave].filter(Boolean).map(b => b.label));
      expect(ways.map(b => b.main), name).toEqual(ways.map((_, i) => i === 0));
      expect(ways.every(b => !b.off), name).toBe(true);
      if (instead || leave) expect(ways.at(-1).attributes, name).toContain('class="lm-link"');
      // the button says what comes with it: a press on the words alone would be a guess
      expect(ways[0].attributes, name).toContain('aria-describedby=');
      expect(ways[0].attributes, name).toContain('data-primary-move');
    }
  });

  it('sends the moves the server named, and nothing else', () => {
    for (const [name, view] of advised) {
      const moves = adviceMoves(view);
      for (const move of moves.filter(m => m.action)) {
        const body = actionBody(view, move.action);
        expect(body, name).toEqual({ request_id: expect.any(String), revision: view.revision, action: move.action });
      }
      const { go, stay, instead, leave } = view.advice;
      expect(moves.map(m => m.action ?? m.open?.do ?? (m.leave && 'map')), name)
        .toEqual([{ unit: 'lesson', map: 'map', next: 'next' }[go.do], stay && 'next', instead && 'instead', leave && 'map'].filter(Boolean));
    }
  });

  it('gives no old reason once the question it came from was withdrawn: one way on, and why it changed', () => {
    const view = V['advice:again'];
    const card = part(lesson(view), 'lm-advice');
    expect(words(card)).toContain('One of your earlier questions had a mistake in it. It was not your mistake');
    expect(words(card)).not.toMatch(/without hints|You had some help/);
    expect(lm(card).map(b => b.label)).toEqual(['Next question']);
    expect(view.actions).not.toContain('instead');
  });

  it('has a button for everything her words offer', () => {
    const { text, leave } = V['advice:leave'].advice;
    expect(text).toMatch(/choose another unit/);
    expect(leave.label).toBe('Choose another unit');
    expect(words(lesson(V['advice:leave']))).toContain(leave.label);
  });

  it('opens the next unit without a card and without a receipt', () => {
    const [on, stay] = adviceMoves(V['advice:move_on']);
    const { go } = V['advice:move_on'].advice;
    expect(stepOf(on.open).body).toEqual({ request_id: expect.any(String), module_id: 'singly', restart: false,
      intent: 'lesson', focus: { operation: go.operation }, choice: 'move_on' });
    expect(stay).toMatchObject({ action: 'next', label: V['advice:move_on'].advice.stay.label, primary: false });
  });

  it('never holds “Next” back while she is still choosing, and says that quietly', () => {
    const view = V['advice:waiting'];
    const html = lesson(view);
    const card = part(html, 'lm-advice');
    expect(words(card)).toContain(view.advice.text);
    const ways = lm(card);
    expect(ways.map(b => b.label)).toEqual(resultMoves(view).map(m => m.label));
    expect(ways[0]).toMatchObject({ main: true, off: false });
    expect(ways[0].attributes).not.toContain('aria-disabled');
    // her words come into a region that is there from the start: they are heard when they change
    expect(card).toMatch(/<div role="status" aria-atomic="true"/);
    expect(html).not.toContain('role="alert"');
  });

  it('is the plain way on when there is none', () => {
    const view = { ...V['advice:waiting'], advice: { waiting: false, kind: null } };
    const card = part(lesson(view), 'lm-advice');
    expect(words(card)).toBe(`✓ Passed ${resultMoves(view)[0].label}`);
    expect(card).toContain('is-plain');
    expect(lm(card)).toMatchObject([{ main: true, off: false }]);
  });

  it('keeps the choice an opened question type asks for', () => {
    const { unlock } = lessons.views;
    const view = { ...unlock, advice: { waiting: false, kind: null } };
    expect(lm(part(lesson(view), 'lm-advice')).map(b => b.label)).toEqual(resultMoves(unlock).map(m => m.label));
  });

  it('is only what the screen accepts', () => {
    const view = copy(V['advice:practice']);
    view.actions = ['next', 'pause'];
    expect(adviceMoves(view).map(m => m.action)).toEqual(['next']);          // no second choice without its action
    expect(adviceMoves({ ...view, screen: 'task' })).toEqual([]);
    expect(adviceOf({ ...view, screen: 'task' })).toBeNull();
  });

  it('is the one place with the way on: Mira’s bubble keeps her words and has no second button', () => {
    for (const [name, view] of results) {
      const turn = lessonTurn(view);
      if (!turn) continue;
      expect(turn.actions, name).toEqual([]);
      expect(turn.stays, name).toBe(true);
    }
    const plain = lessonTurn({ ...V['advice:continue'], advice: { waiting: false, kind: null } });
    expect(plain.actions.map(a => a.id)).toEqual(['next']);
  });
});

describe('a check without hints', () => {
  it('has a label and what that means, and no hint button', () => {
    const { activity } = V['task:check'];
    const html = lesson(V['task:check']);
    expect(V['task:check'].actions).not.toContain('help');
    expect(words(html)).toContain(inWords(`${activity.title} ${activity.note}`));
    expect(words(html)).not.toMatch(/Hint|Animation|Concepts/);
    expect(html).not.toContain('Game Guide');                              // the slides are help, and nobody would record it
    expect(lesson(V['task:practice'])).toMatch(/Hint[\s\S]*/);
    expect(lesson(V['result:check_missed'])).toContain('Concepts');       // once it is over they are back
  });

  it('that was missed is finished, not passed', () => {
    const missed = V['result:check_missed'];
    expect(missedCheck(missed)).toBe(true);
    const html = lesson(missed);
    expect(words(html)).toContain('Check finished');
    expect(words(html)).not.toMatch(/Passed|Solved/);
    expect(words(html)).toContain('Your answer');
    for (const line of missed.result.choice.split('\n')) expect(words(html)).toContain(inWords(line));
    for (const [name, view] of results.filter(([, v]) => v.result?.outcome === 'correct')) {
      expect(words(lesson(view)), name).toContain('✓ Passed');
    }
  });

  it('on the ordering board stays as it was sent, with nothing to press', () => {
    const { order_wrong: view } = lessons.views;
    const over = { ...view, screen: 'result', actions: ['next', 'pause'], result: { ...view.result, complete: true },
      activity: V['task:check'].activity, advice: { waiting: false, kind: null } };
    const board = orderBoard(over.task, [], over.result);
    expect(board).toMatchObject({ full: true, wrong: true, correct: false, over: true });
    expect(board.placed.map(b => b.label).join('\n')).toBe(view.result.choice);
    const html = lesson(over);
    expect(words(html)).toContain('This order does not work.');
    expect(words(html)).not.toMatch(/Correct!|Not this order yet/);
    const blocks = buttons(html.match(/<div data-ordering="assembly">[\s\S]*/)[0]).filter(b => /font-mono/.test(b.attributes));
    expect(blocks.length).toBe(view.result.choice.split('\n').length);
    expect(blocks.every(b => b.off)).toBe(true);
  });

  it('on the find-the-bug board asks for nothing more', () => {
    const { bug_line_wrong: view } = lessons.views;
    const over = { ...view, screen: 'result', actions: ['next', 'pause'], result: { ...view.result, complete: true },
      advice: { waiting: false, kind: null } };
    const html = lesson(over);
    expect(words(html)).toContain('This question is over');
    expect(words(html)).not.toContain('Click the line that contains the bug');
    const lines = buttons(html).filter(b => /font-mono/.test(b.attributes));
    expect(lines.length).toBe(view.task.pseudocode.length);
    expect(lines.every(b => b.off)).toBe(true);
    // while it is open nothing of that is there
    expect(words(lesson(view))).toContain('Click the line that contains the bug');
  });
});

describe('a short question', () => {
  it('says what it is for, and has its answer, its hint and a way past it', () => {
    const { activity, task } = V['task:short'];
    const html = lesson(V['task:short']);
    expect(words(html)).toContain(inWords(`${activity.title} ${activity.note}`));
    expect(words(html)).toContain(task.title);
    expect(lm(html).map(b => [b.label, b.main, b.off])).toEqual([['Check my answer', true, true], ['💡 Hint', false, false], ['Skip this question', false, false]]);
    expect(lm(lesson(V['task:check'])).map(b => b.label)).toEqual(['Submit my answer', 'Skip this question']);
  });

  it('that was wrong can be tried again, and shows what was picked', () => {
    const view = V['task:short_wrong'];
    const html = lesson(view);
    expect(words(html)).toContain(`Not quite. Your earlier picks: ${view.task.earlier[0].choice}`);
    expect(words(html)).toContain(view.teacher_turn.text);
    expect(lm(html)[0].label).toBe('Check my answer');
  });

  it('can be sent once the answer is whole', () => {
    const lines = ['a', 'b', 'c', 'd', 'e'];                       // the lab's one ordering question: four of its five lines
    const task = { pick: 'order', choices: lines.map(id => ({ id })) };
    expect(labWhole(task, null)).toBe(false);
    expect(labWhole(task, { kind: 'order', blocks: lines.slice(0, 3) })).toBe(false);
    expect(labWhole(task, { kind: 'order', blocks: lines.slice(0, 4) })).toBe(true);
    const { task: node } = V['task:short'];
    expect(labWhole(node, { kind: 'choice', option_id: 'a' })).toBe(true);
    expect(labWhole({ pick: 'link' }, { kind: 'link', source: 'a' })).toBe(false);
  });

  it('is not the warm-up, and no other question is one', () => {
    expect(shortQuestionOf(V['task:short'])).toMatchObject({ check: false });
    expect(shortQuestionOf(V['task:check'])).toMatchObject({ check: true });
    expect(shortQuestionOf(V['task:practice'])).toBeNull();
    for (const [name, view] of Object.entries(lessons.w_views)) {
      expect(shortQuestionOf(view), name).toBeNull();
      expect(shortHelpOf(view), name).toBeNull();
      if (view.task?.kind === 'lab') expect(warmUpOf(view), name).not.toBeNull();
    }
  });

  it('has its hint in its place, with the way back', () => {
    const base = { ...V['task:short'], screen: 'help', actions: ['continue', 'pause'], teacher_turn: null };
    const hint = { ...base, help: { help_id: 'th_1', kind: 'hint', text: 'Look at the arrow that leaves the first node.' } };
    const html = lesson(hint);
    expect(words(html)).toContain(hint.help.text);
    expect(buttons(html).find(b => b.label === 'Back to the question').attributes).toContain('data-primary-move');
    const { help } = before.views.example;
    const line = lesson({ ...base, help });
    expect(buttons(line).map(b => b.label)).toEqual(expect.arrayContaining(['Run this line', 'Back to the question']));
    expect(words(line)).not.toContain('Warm-up');
  });
});

describe('the end of a lesson', () => {
  const { outcomes } = V.summary;

  it('says four things and makes none of them of another', () => {
    const html = lesson(V.summary);
    const all = html.match(/<div class="lm-outcomes">[\s\S]*?<div class="ta-lab">/)[0];
    const sections = all.split('<section').slice(1).map(s => words('<section' + s.split('</section>')[0]));
    for (const [i, key] of ['session', 'course', 'verified', 'suggested'].entries()) {
      expect(sections[i], key).toContain(outcomes[key].title);
      expect(sections[i], key).toContain(inWords(outcomes[key].text));
      for (const other of ['session', 'course', 'verified', 'suggested'].filter(k => k !== key)) {
        expect(sections[i], `${key} ${other}`).not.toContain(inWords(outcomes[other].text));
      }
    }
    // the exercise is in the reason already
    expect(outcomes.suggested.text).toContain(outcomes.suggested.activity);
    expect(count(sections[3], outcomes.suggested.activity)).toBe(1);
  });

  it('opens what she suggests with its card, and leads back to the map', () => {
    const html = part(lesson(V.summary), 'lm-outcome-next');
    const { moves } = outcomes.suggested;
    expect(lm(html).map(b => [b.label, b.main])).toEqual([...moves.map((m, i) => [m.label, i === 0]), ['Back to the learning path', false]]);
    for (const move of moves) {
      expect(stepOf(move).body).toEqual({ request_id: expect.any(String), module_id: 'singly', restart: false, intent: 'lesson',
        focus: { operation: move.operation }, choice: move.choice, card: move.card });
    }
  });

  it('is whole while her suggestion is on its way, and when there is none', () => {
    const later = suggested => lesson({ ...V.summary, outcomes: { ...outcomes, suggested } });
    const text = V['advice:waiting'].advice.text;
    const waiting = later({ title: outcomes.suggested.title, waiting: true, text, moves: [], retry_after_ms: 600 });
    expect(words(waiting)).toContain(text);
    expect(words(waiting)).toContain(outcomes.course.text);
    expect(lm(waiting)).toMatchObject([{ label: 'Back to the learning path', off: false }]);
    const none = later({ title: outcomes.suggested.title, waiting: false, text: null, moves: [] });
    expect(words(none)).not.toContain(outcomes.suggested.title);
    expect(lm(none)).toMatchObject([{ label: 'Back to the learning path', main: true }]);
    whole(none, 'none');
  });
});

describe('the map with what Mira suggests', () => {
  const map = (path, opening = IDLE) =>
    draw(MapPage, { path, learner: 'u1', opening, press: nothing, units: { current: null }, onProfile: nothing });

  it('is drawn whole, each move once and each sentence once', () => {
    for (const [name, path] of maps) {
      const html = map(path);
      whole(html, name);
      const top = html.split('<ol class="lm-units">')[0];
      expect(buttons(top).filter(b => /lm-btn/.test(b.attributes)).map(b => b.label), name).toEqual(path.mira.moves.map(m => m.label));
      const card = nextCard(path);
      if (card?.tag === 'Suggested') {
        expect(count(words(top), inWords(path.suggestion.reason)), name).toBe(1);
        const [, below] = top.split('class="lm-next"');                          // under her bubble, which may name last time's work
        expect(count(words(`<div ${below}`), path.suggestion.activity), name).toBe(1);        // in the reason, or on a line of its own
        if (path.suggestion.note) expect(words(top), name).toContain(path.suggestion.note);
      }
    }
  });

  it('sends each move as it came: its choice and its card, and neither where there is none', () => {
    let cards = 0, choices = 0, plain = 0;
    for (const [name, path] of maps) {
      const all = [...path.mira.moves, ...path.units.flatMap(u => u.choices?.moves ?? [])].filter(m => m.do === 'lesson');
      for (const move of all) {
        const { body } = stepOf(move, path.receipt);
        const { choice, card } = move;
        expect(body, `${name} ${move.label}`).toEqual({ request_id: expect.any(String), module_id: 'singly', restart: false, intent: 'lesson',
          focus: { operation: move.operation }, receipt: path.receipt, ...(choice ? { choice } : {}), ...(card ? { card } : {}) });
        if (card) cards += 1; else if (choice) choices += 1; else plain += 1;
      }
      // a unit's own button: only the unit
      for (const unit of path.units) {
        const { body } = stepOf({ do: 'lesson', operation: unit.open.operation }, path.receipt);
        expect('choice' in body || 'card' in body, `${name} ${unit.id}`).toBe(false);
      }
    }
    expect([cards, choices, plain].every(n => n > 0)).toBe(true);
    expect(lessonBody('insertAtHead', null, { choice: 'start' })).not.toHaveProperty('card');
  });

  it('keeps one way into every unit: its button, whether there is something to choose behind it or not', () => {
    for (const [name, path] of maps) {
      const cards = map(path).split('<ol class="lm-units">')[1].split('<li class="lm-unit').slice(1);
      path.units.forEach((unit, i) => {
        const ways = buttons(cards[i]).filter(b => /lm-btn/.test(b.attributes));
        expect(ways.map(b => b.label), `${name} ${unit.id}`).toEqual([unit.open.label]);
        expect(ways[0].attributes.includes('aria-expanded="false"'), `${name} ${unit.id}`).toBe(!!unit.choices);
        expect(ways[0].off, `${name} ${unit.id}`).toBe(false);
        if (unit.choices) expect(cards[i], `${name} ${unit.id}`).not.toContain(unit.choices.text.slice(0, 20));    // once it is pressed
      });
    }
  });

  it('then shows the sentence and its ways in, none of them pushed', () => {
    let seen = 0;
    for (const [name, path] of maps) {
      for (const unit of path.units.filter(u => u.choices)) {
        const html = draw(UnitChoices, { unit, opening: IDLE, press: nothing, onClose: nothing });
        whole(html, name);
        expect(words(html), name).toContain(inWords(unit.choices.text));
        expect(buttons(html).map(b => [b.label, b.main, b.off]), name).toEqual(unit.choices.moves.map(m => [m.label, false, false]));
        expect(html, name).toMatch(/role="group" tabindex="-1" aria-labelledby="/);
        expect(html, name).not.toMatch(/role="(alert|dialog)"/);
        seen += 1;
      }
    }
    expect(seen).toBeGreaterThan(10);
  });

  it('says on the way in that was pressed that it opens, or that it did not', () => {
    const unit = P.practice.units.find(u => u.choices);
    const [check, start] = unit.choices.moves;
    const sent = openReducer(IDLE, { type: 'sent', at: moveAt(`unit:${unit.id}`, check), step: stepOf(check) });
    const ways = opening => draw(UnitChoices, { unit, opening, press: nothing, onClose: nothing });
    expect(buttons(ways(sent)).map(b => b.label).slice(0, 2)).toEqual(['Opening…', start.label]);
    const failed = ways(openReducer(sent, { type: 'failed' }));
    expect(buttons(failed).map(b => b.label).slice(0, 2)).toEqual(['Try again', start.label]);
    expect(failed).toContain('role="alert"');
  });

  it('knows its moves by what they do: a new suggestion is a new button', () => {
    for (const [name, path] of maps) {
      const all = path.mira.moves.map(m => moveAt('move', m));
      expect(new Set(all).size, name).toBe(all.length);
      for (const unit of path.units.filter(u => u.choices)) {
        const ways = unit.choices.moves.map(m => moveAt(`unit:${unit.id}`, m));
        expect(new Set(ways).size, `${name} ${unit.id}`).toBe(ways.length);
      }
    }
    const [one, other] = [P.practice.mira.moves, P.check.mira.moves];
    expect(moveAt('move', one[0])).not.toBe(moveAt('move', other[0]));
    expect(moveAt('move', one.at(-1))).toBe(moveAt('move', other.at(-1)));           // “Choose another unit” is the same one
  });

  it('can be used while she is still choosing', () => {
    const { mira, units } = P.waiting;
    expect(nextCard(P.waiting)).toBeNull();
    const html = map(P.waiting);
    expect(words(html)).toContain(inWords(mira.text));
    expect(buttons(html).filter(b => b.off)).toEqual([]);
    expect(units.every(u => u.available)).toBe(true);
  });
});

describe('a suggestion that is gone', () => {
  const { changed } = fixtures.refused;
  const sent = openReducer(IDLE, { type: 'sent', at: 'move:lesson', step: stepOf(P.practice.mira.moves[0], P.practice.receipt) });
  const asks = openReducer(sent, refusalOf({ status: 409, code: changed.code, data: changed }));
  const dialog = opening => draw(OpenRunDialog, { opening: { ...opening, choose: nothing, retry: nothing }, opener: { current: null }, onClose: nothing });
  const choices = html => buttons(html).filter(b => /lm-btn/.test(b.attributes));

  it('is said with what there is now, as choices', () => {
    const html = dialog(asks);
    for (const text of [changed.title, changed.detail]) expect(words(html)).toContain(inWords(text));
    expect(choices(html).map(b => [b.label, b.main])).toEqual(changed.moves.map((m, i) => [m.label, i === 0]));
  });

  it('says on the choice that was made that it opens, or that it did not', () => {
    for (const i of [0, 1]) {
      const going = openReducer(asks, { type: 'sent', chosen: i, step: stepOf(changed.moves[i]) });
      expect(going).toMatchObject({ chosen: i, sending: true, asks: asks.asks });
      expect(choices(dialog(going))[i].label).toBe('Opening…');
      expect(choices(dialog(openReducer(going, { type: 'failed' })))[i].label).toBe('Try again');
    }
  });

  it('is a sentence when there is nothing to choose', () => {
    for (const moves of [undefined, []]) {
      expect(refusalOf({ status: 409, code: 'changed', data: { ...changed, moves } })).toEqual({ type: 'says', says: changed.detail });
    }
  });
});

describe('the profile’s suggestion', () => {
  const page = { ...before.profile.conflicting, suggestion: P.practice.suggestion };
  const profile = shown => draw(Profile, { page: shown, onMap: nothing });

  it('can be started there once it names the exercise; the map stays the main way on', () => {
    const { suggestion } = page;
    const ways = buttons(profile(page)).filter(b => /lm-/.test(b.attributes));
    expect(ways.map(b => [b.label, b.main])).toEqual([[suggestion.button, false], [page.primary.label, true]]);
    expect(words(profile(page))).toContain(suggestion.note);
    expect(stepOf(startOf(suggestion)).body).toEqual({ request_id: expect.any(String), module_id: 'singly', restart: false, intent: 'lesson',
      focus: { operation: suggestion.operation }, choice: 'suggestion', card: suggestion.card });
  });

  it('is only told while it is a unit, as before', () => {
    for (const [name, { suggestion }] of Object.entries(before.profile).filter(([, p]) => p.suggestion)) {
      if (!suggestion.card) expect(startOf(suggestion), name).toBeNull();
    }
    expect(startOf(null)).toBeNull();
    const html = profile({ ...page, suggestion: before.profile.conflicting.suggestion });
    expect(buttons(html).filter(b => /lm-/.test(b.attributes))).toHaveLength(1);
  });

  it('names a check as one', () => {
    const suggestion = { ...P.check.suggestion, reason: 'An earlier answer needed a hint.' };     // the reason does not name it
    expect(suggestion.kind).toBe('check');
    expect(words(profile({ ...page, suggestion }))).toContain(`Check: ${suggestion.activity}`);
    expect(words(profile({ ...page, suggestion }))).toContain(unitName(suggestion));
  });
});

describe('writing to Mira while she thinks', () => {
  const B = lessons.b_views;

  it('stays possible: the box is there while she looks at an answer', () => {
    expect(B.b_wrong_waiting.pending.about).toBe('wrong_answer');
    expect(canWriteLesson(B.b_wrong_waiting)).toBe(true);
    expect(answeringLearner(B.b_wrong_waiting)).toBe(false);
    expect(canWriteLesson(B.b_wrong_answered)).toBe(true);
  });

  it('is one question at a time: hers is answered first', () => {
    expect(canWriteLesson(B.b_question_waiting)).toBe(true);                // what is written stays
    expect(answeringLearner(B.b_question_waiting)).toBe(true);              // and waits
    expect(answeringLearner({ ...B.b_wrong_waiting, pending: { about: 'help' } })).toBe(true);
  });

  it('is not there where she takes no question', () => {
    const pending = { retry_after_ms: 600, about: 'wrong_answer' };
    expect(canWriteLesson({ ...V['task:check'], pending })).toBe(false);     // a check: no help while it is open
    expect(canWriteLesson({ ...V.summary, pending })).toBe(false);
    expect(canWriteLesson({ ...lessons.views.fill_task, pending: { retry_after_ms: 600 } })).toBe(false);
  });
});

// ── then and now, a unit that is done, and the same words everywhere ─────────────────

const mapPage = path => draw(MapPage, { path, learner: 'u1', opening: IDLE, press: nothing, units: { current: null }, onProfile: nothing });
const profilePage = page => draw(Profile, { page, onMap: nothing });
const compared = Object.entries(fixtures.profile).filter(([, page]) => page.since);

describe('the profile: then and now', () => {
  it('is not there before anything was answered in a lesson', () => {
    const { start } = fixtures.profile;
    expect(start.since).toBeUndefined();
    const html = profilePage(start);
    whole(html, 'start');
    expect(html).not.toContain('lm-since');
    expect(html).not.toContain('lm-baseline');
  });

  it('says for each topic that needed more work where it was, where it is now and its later review', () => {
    expect(compared.map(([name]) => name)).toEqual(['practising', 'improved', 'due', 'retained', 'corrected']);
    for (const [name, page] of compared) {
      const { since } = page;
      const card = words(part(profilePage(page), 'lm-sheet lm-group lm-since'));
      whole(profilePage(page), name);
      expect(card, name).toContain(since.heading);
      for (const row of [...since.rows, ...(since.also?.rows ?? [])]) {
        const line = [row.name, ...(row.better ? [row.better] : []), since.columns.start, row.start.label, since.columns.now, row.now.label,
          ...(row.later ? [since.columns.later, row.later.label] : []), row.now.text].join(' ');
        expect(card, name).toContain(inWords(line));
      }
      if (since.checked) expect(card, name).toContain(since.checked);
    }
  });

  it('tells learning, checked, a review that is due and one that went well apart', () => {
    const said = compared.map(([name, { since: { rows: [row] } }]) => [name, row.now.code, row.later?.code ?? null, row.improved]);
    expect(said).toEqual([['practising', 'open', null, false], ['improved', 'checked', 'not_due', true], ['due', 'checked', 'due', true],
      ['retained', 'checked', 'retained', true], ['corrected', 'again', null, false]]);
    const now = compared.map(([, page]) => words(part(profilePage(page), 'lm-sheet lm-group lm-since')));
    expect(new Set(now).size).toBe(now.length);                      // five states, five different cards
  });

  it('says that something improved in words, and only where the server says so', () => {
    for (const [name, page] of compared) {
      const rows = [...page.since.rows, ...(page.since.also?.rows ?? [])];
      const html = part(profilePage(page), 'lm-sheet lm-group lm-since');
      expect(count(html, 'lm-better'), name).toBe(rows.filter(r => r.better).length);
      expect(rows.some(r => r.improved && r.now.code === 'again'), name).toBe(false);
    }
  });

  it('keeps what the first answers showed as it was, under its own heading', () => {
    const groups = page => words(profilePage(page)).slice(words(profilePage(page)).indexOf(page.groups[0].title));
    const { start, corrected, ...later } = fixtures.profile;
    // while a check is open in a lesson the page leaves out how the missed questions work, and nothing else
    const bare = all => all.map(g => ({ ...g, items: g.items.map(i => ({ ...i, happened: [] })) }));
    for (const [name, page] of Object.entries(later)) {
      const closed = page.groups.every(g => g.items.every(i => !i.happened.length));
      expect(page.groups, name).toEqual(closed ? bare(start.groups) : start.groups);
      const html = profilePage(page);
      expect(words(html), name).toContain(inWords(`${page.since.baseline.title} ${page.since.baseline.note}`));
      expect(html.indexOf('lm-since'), name).toBeLessThan(html.indexOf('lm-baseline'));
      expect(html.indexOf('lm-baseline'), name).toBeLessThan(html.indexOf('lm-group-demonstrated'));
      expect(groups(page).slice(0, 80), name).toBe(groups(start).slice(0, 80));
    }
    expect(bare(corrected.groups)).toEqual(bare(start.groups));      // the answer that was taken out was no first answer
  });
});

describe('a unit that is done', () => {
  it('sends the learner on to the next one, and reviewing it is the second button', () => {
    const { advice } = V['advice:unit_done'];
    const [on, stay] = adviceMoves(V['advice:unit_done']);
    expect(on).toMatchObject({ open: { do: 'lesson', operation: advice.go.operation, choice: 'move_on' }, primary: true });
    expect(stay).toMatchObject({ action: 'next', primary: false });
    const card = part(lesson(V['advice:unit_done']), 'lm-advice');
    expect(words(card)).toContain('Unit 1 is done');
    expect(lm(card).map(b => [b.label, b.main]).slice(0, 2)).toEqual([['Go to Unit 2', true], ['Review Unit 1', false]]);
  });

  it('leads back to the map once all five are done, without an exercise that was not asked for', () => {
    const [on, stay] = adviceMoves(V['advice:all_done']);
    expect(on).toEqual({ leave: true, label: V['advice:all_done'].advice.go.label, primary: true });
    expect(stay).toMatchObject({ action: 'next', primary: false });
    expect(words(part(lesson(V['advice:all_done']), 'lm-advice'))).toContain('All five units are done');
  });

  it('is the same on the map: the next unit first and filled, the review a choice, both units open', () => {
    const page = P.unit_done;
    const [first, ...rest] = page.mira.moves;
    expect(page.mira.title).toBe('Unit 1 is done');
    expect(first).toMatchObject({ operation: page.suggestion.operation, choice: 'suggestion' });
    expect(rest.find(m => m.choice === 'review')?.label).toBe('Review Unit 1');
    expect(page.mira.moves.some(m => /^Continue Unit 1/.test(m.label))).toBe(false);
    const html = mapPage(page).split('<ol class="lm-units">')[0];
    const ways = buttons(html).filter(b => /lm-(btn|link|move)/.test(b.attributes));
    expect(ways.filter(b => b.main).map(b => b.label)).toEqual([first.label]);
    const [one, two] = page.units;
    expect([one.progress.state, one.open.choice, one.open.label]).toEqual(['done', 'review', 'Review']);
    expect(two.suggested).toBe(true);
    expect(stepOf({ do: 'lesson', operation: one.open.operation, choice: one.open.choice }, page.receipt).body.choice).toBe('review');
  });

  it('never leaves a finished course with nothing to do', () => {
    const page = P.all_done;
    expect(page.units.every(u => u.progress.state === 'done' && u.open.label === 'Review')).toBe(true);
    expect(page.mira.title).toBe('All five units are done');
    expect(page.mira.moves.length).toBeGreaterThan(1);
  });
});

describe('the words for how far a learner is', () => {
  const pages = [...every.map(([name, view]) => [name, lesson(view)]), ...maps.map(([name, path]) => [`map ${name}`, mapPage(path)]),
    ...Object.entries(fixtures.profile).map(([name, page]) => [`profile ${name}`, profilePage(page)])];

  it('never say "mastered", and never show a skill’s own number or the study’s words', () => {
    for (const [name, html] of pages) {
      expect(words(html), name).not.toMatch(/master|\bKC\d|provisional|misconception|independent evidence|verified/i);
    }
  });

  it('say that an operation is done without saying that it is checked', () => {
    const done = every.filter(([, v]) => v.mastery?.mastered && v.mastery.title && v.screen === 'result');
    for (const [name, view] of done) expect(words(lesson(view)), name).toMatch(/not checked yet|is checked too/);
    for (const [name, path] of maps) {
      for (const unit of path.units) for (const op of unit.operations) {
        expect(typeof op.verified, `${name} ${op.operation ?? op.title}`).toBe('boolean');
      }
    }
  });
});

describe('a question of the check bank', () => {
  const ck = V['task:ck'];
  it('is drawn as a check: its board, its choices and no hint', () => {
    const html = lesson(ck);
    expect(ck.task.item_key).toMatch(/^ck:/);
    expect(buttons(html).some(b => /hint/i.test(b.label))).toBe(false);
    for (const c of ck.task.choices) expect(words(html)).toContain(inWords(c.label));
    expect(shortQuestionOf(ck)).toEqual({ check: true, submit: 'Submit my answer' });
  });

  it('takes as many lines as its own program has', () => {
    const task = { pick: 'order', slots: 6, choices: [] };
    const blocks = ['a', 'b', 'c', 'd', 'e', 'f'];
    expect(labWhole(task, { kind: 'order', blocks })).toBe(true);
    expect(labWhole(task, { kind: 'order', blocks: blocks.slice(0, 4) })).toBe(false);
    expect(labWhole({ pick: 'order', choices: [] }, { kind: 'order', blocks: blocks.slice(0, 4) })).toBe(true);   // the lab's own: four of five
  });
});
