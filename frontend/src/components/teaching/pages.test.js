// The learning map, the learning profile, the questions and the dialog as React draws them
// from the server's own pages (ta66Views.fixtures.json). No browser is here: what needs one
// (the focus, the modal, the history, a press) is walked in a real one.
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import fixtures from './ta66Views.fixtures.json';
import { OpenRunDialog, TryAgain } from './ConfirmDialog';
import { ExampleCard } from './DiagramCards';
import LearningMap, { MapPage } from './LearningMap';
import { Profile } from './LearningProfile';
import PlacementSession from './PlacementSession';
import { exampleOf } from './lesson';
import { IDLE, SIGNED_OUT, longDate, nextCard, openReducer, refusalOf, unitName } from './learningPath';
import { placementLabel } from './placement';
import GameTopBar from '../shared/GameTopBar';
import ScreenBoundary from '../shared/ScreenBoundary';

const nothing = () => {};
const draw = (type, props) => renderToStaticMarkup(createElement(type, props));
const SIGNS = { '&#x27;': "'", '&quot;': '"', '&lt;': '<', '&gt;': '>', '&amp;': '&' };
const words = html => html.replace(/<[^>]*>/g, ' ').replace(/&(#x27|quot|lt|gt|amp);/g, s => SIGNS[s]).replace(/\s+/g, ' ').trim();
const inWords = text => text.replace(/\s+/g, ' ').trim();
/** Every button in reading order: what stands on it, whether it is the filled one. */
const buttons = html => [...html.matchAll(/<button\b([^>]*)>([\s\S]*?)<\/button>/g)].map(([, attributes, inside]) => ({
  label: words(inside.replace(/<span class="sr-only">[\s\S]*?<\/span>/g, '')), says: words(inside),
  main: /is-primary/.test(attributes), off: /\bdisabled=""/.test(attributes), attributes }));
const count = (text, part) => text.split(part).length - 1;

describe('the learning map', () => {
  const every = Object.entries(fixtures.path);
  const map = (path, opening = IDLE) =>
    draw(MapPage, { path, learner: 'u1', opening, press: nothing, units: { current: null }, onProfile: nothing });
  /** The page in two parts: over the units, and each unit's card. */
  const parts = html => {
    const [top, list] = html.split('<ol class="lm-units">');
    return { top, cards: list.split('<li class="lm-unit').slice(1) };
  };

  it('says of a unit what the server says, and each thing on its own', () => {
    for (const [name, path] of every) {
      const { cards } = parts(map(path));
      expect(cards.length, name).toBe(5);
      path.units.forEach((unit, i) => {
        const [card, where] = [words(cards[i]), `${name} ${unit.id}`];
        for (const text of [unitName(unit), unit.big_idea, unit.progress.text]) expect(card, where).toContain(inWords(text));
        expect(count(card, 'Suggested'), where).toBe(unit.suggested ? 1 : 0);
        expect(count(card, 'Under way'), where).toBe(unit.under_way ? 1 : 0);
        for (const text of [unit.verified.text, unit.verified.left]) if (text) expect(card, where).toContain(inWords(text));
        if (unit.verified.left) expect(unit.progress.state, where).toBe('done');        // done and checked are two things
        if (!unit.verified.text && !unit.verified.left) expect(card, where).not.toMatch(/checked/i);
        const checked = unit.operations.filter(o => o.verified).length;
        expect(count(card, ', checked'), where).toBe(checked);
        expect(count(cards[i], 'lucide-badge-check'), where).toBe(checked + (unit.verified.text ? 1 : 0));
        expect(count(card, ', done'), where).toBe(unit.operations.filter(o => o.state === 'done').length);
      });
    }
  });

  it('has a way into every unit that is open, and the server’s sentence where one is not', () => {
    for (const [name, path] of every) {
      const { cards } = parts(map(path));
      path.units.forEach((unit, i) => {
        const ways = buttons(cards[i]).filter(b => /lm-btn/.test(b.attributes));
        const where = `${name} ${unit.id}`;
        if (unit.available) {
          expect(ways.map(b => b.says), where).toEqual([`${unit.open.label} ${unitName(unit)}`]);
        } else {
          expect(ways, where).toEqual([]);
          expect(words(cards[i]), where).toContain(unit.locked_text);
        }
      });
      if (!name.startsWith('ordered:')) expect(path.units.every(u => u.available), name).toBe(true);
    }
  });

  it('fills one button on the page: Mira’s own, or that of the unit under way, else of the one suggested', () => {
    let both = 0, hers = 0;
    for (const [name, path] of every) {
      const filled = parts(map(path)).cards.map((card, i) => buttons(card).some(b => b.main) && path.units[i].id).filter(Boolean);
      const under = path.units.find(u => u.under_way), suggested = path.units.find(u => u.suggested);
      if (under && suggested && under !== suggested) both += 1;
      const main = under ?? suggested;
      if (nextCard(path)) hers += 1;
      expect(filled, name).toEqual(main && !nextCard(path) ? [main.id] : []);
    }
    expect(both).toBeGreaterThan(0);
    expect(hers).toBeGreaterThan(0);
  });

  it('keeps a unit’s hints closed, and offers none where there are none', () => {
    let hints = 0;
    for (const [name, path] of every) {
      parts(map(path)).cards.forEach((card, i) => {
        const { watch_for: watch, id } = path.units[i];
        expect(count(words(card), 'Watch out for'), `${name} ${id}`).toBe(watch.length ? 1 : 0);
        expect(card, `${name} ${id}`).toMatch(/<ul id="[^"]+-watch" class="lm-watch" hidden="">/);
        hints += watch.length;
      });
    }
    expect(hints).toBeGreaterThan(0);
  });

  it('starts with Mira: her moves, the first one filled, and the profile once there is one', () => {
    for (const [name, path] of every) {
      const { top } = parts(map(path));
      const moves = buttons(top).filter(b => /lm-btn/.test(b.attributes));
      expect(moves.map(b => b.label), name).toEqual(path.mira.moves.map(m => m.label));
      expect(moves.map(b => b.main), name).toEqual(path.mira.moves.map((_, i) => i === 0));
      expect(count(words(top), 'Your learning profile'), name).toBe(path.report ? 1 : 0);
      if (path.report?.on) expect(words(top), name).toContain(longDate(path.report.on));
      expect(count(words(top), 'Suggested'), name).toBe(path.suggestion && path.mira.moves[0].operation === path.suggestion.operation ? 1 : 0);
    }
  });

  it('says what each sign means, and that done and checked are not the same', () => {
    const legend = words(map(fixtures.path.first_visit).match(/<p class="lm-legend">([\s\S]*?)<\/p>/)[1]);
    expect(legend).toMatch(/Started .*Done .*Checked /);
    expect(legend).toMatch(/Done .*Help is fine\..*Checked .*on your own/);
  });

  it('says on the pressed button that it opens, and there alone', () => {
    const path = fixtures.path['suggested:conflicting'];
    const step = { body: { request_id: 'r1' } };
    const sent = openReducer(IDLE, { type: 'sent', at: 'unit:compose', step });
    const page = parts(map(path, sent));
    const all = [...buttons(page.top), ...page.cards.flatMap(buttons)];
    expect(all.filter(b => b.label === 'Opening…').map(b => b.says)).toEqual([`Opening… ${unitName(path.units[4])}`]);
    for (const b of all.filter(one => /lm-btn/.test(one.attributes))) {
      expect(b.attributes, b.says).toContain('aria-disabled="true"');         // none of them opens a second one
      expect(b.off, b.says).toBe(false);                                      // and none loses the focus
    }
    const failed = parts(map(path, openReducer(sent, { type: 'failed' })));
    expect(failed.cards.map(card => /role="alert"/.test(card))).toEqual([false, false, false, false, true]);
    expect(buttons(failed.cards[4]).at(-1).label).toBe('Try again');
    expect(failed.top).not.toContain('role="alert"');
  });
});

describe('the question before work under way closes', () => {
  const step = { body: { request_id: 'r1' } };
  const asked = refusal => openReducer(openReducer(IDLE, { type: 'sent', at: 'unit:compose', step }), refusalOf(refusal));
  const dialog = opening => draw(OpenRunDialog, { opening: { ...opening, choose: nothing, retry: nothing }, opener: { current: null }, onClose: nothing });
  const choices = html => buttons(html).filter(b => /lm-btn/.test(b.attributes));

  it('is the server’s, with both of its choices, and the safe one stands out when a yes is for good', () => {
    const refusals = Object.entries(fixtures.refused).filter(([, r]) => r.code === 'unfinished');
    const kinds = new Set();
    for (const [name, refusal] of refusals) {
      const html = dialog(asked({ status: 409, code: 'unfinished', data: refusal }));
      for (const text of [refusal.title, refusal.detail]) expect(words(html), name).toContain(text);
      const { stay, go } = refusal.choices;
      const safe = stay?.label ?? 'Back';
      const { kind } = refusal.unfinished;
      kinds.add(kind);
      // a lesson can be opened again; the questions and a check are over once they are closed
      expect(choices(html).map(b => b.label), name).toEqual(kind === 'lesson' ? [go.label, safe] : [safe, go.label]);
      expect(choices(html).map(b => b.main), name).toEqual([true, false]);
    }
    expect([...kinds].sort()).toEqual(['check', 'lesson', 'placement']);
  });

  it('cannot be left while an answer to it is on its way', () => {
    const open = asked({ status: 409, code: 'unfinished', data: fixtures.refused.unfinished_lesson });
    const going = dialog(openReducer(open, { type: 'sent', chosen: 'go', step }));
    expect(going).toMatch(/<p role="status" class="sr-only">Opening…<\/p>/);
    const cross = html => buttons(html).find(b => b.attributes.includes('aria-label="Close"')).attributes;
    expect(cross(going)).toContain('aria-disabled="true"');
    expect(choices(going).map(b => b.label)).toEqual(['Opening…', fixtures.refused.unfinished_lesson.choices.stay.label]);
    expect(cross(dialog(open))).not.toContain('aria-disabled');
    const failed = dialog(openReducer(openReducer(open, { type: 'sent', chosen: 'go', step }), { type: 'failed' }));
    expect(failed).toContain('role="alert"');
    expect(choices(failed)[0].label).toBe('Try again');
  });

  it('is a sentence and a way back when the server only refuses, and the sign-in when that has ended', () => {
    const { detail } = fixtures.refused.unknown_unit;
    const says = dialog(asked({ status: 422, data: { detail } }));
    expect(words(says)).toContain(detail);
    expect(choices(says)).toMatchObject([{ label: 'Back', main: true }]);
    const out = dialog(asked({ status: 401, data: { detail: 'Not authenticated' } }));
    expect(words(out)).toContain(SIGNED_OUT);
    expect(words(out)).not.toContain('Not authenticated');
    expect(choices(out)).toMatchObject([{ label: 'Sign in again', main: true }, { label: 'Back', main: false }]);
    expect(dialog(IDLE)).toBe('');
  });
});

describe('the learning profile', () => {
  const read = Object.entries(fixtures.profile).filter(([, page]) => page.available);
  const profile = page => draw(Profile, { page, onMap: nothing });
  const ways = html => buttons(html).filter(b => /lm-/.test(b.attributes));

  it('keeps the four groups apart: each has its name, its note and what is in it', () => {
    expect(read.length).toBeGreaterThan(10);
    for (const [name, page] of read) {
      const html = profile(page);
      const groups = html.split('<section class="lm-sheet lm-group ').slice(1).map(g => g.split('</section>')[0]);
      expect(groups.length, name).toBe(4);
      page.groups.forEach((group, i) => {
        const said = words(groups[i]);
        const where = `${name} ${group.key}`;
        expect(groups[i].startsWith(`is-${group.key}"`), where).toBe(true);
        expect(said, where).toContain(group.title);
        if (group.items.length) expect(said, where).toContain(inWords(group.note));
        else expect(said.split('> ').at(-1), where).toBe(`${group.title} ${inWords(group.empty)}`);          // and nothing else
        for (const item of group.items) {
          expect(said, where).toContain(item.name);
          expect(said, where).toContain(inWords(item.why));
        }
      });
    }
  });

  // name in the fixtures -> the groups with something in them ("Not assessed" always has)
  const LEARNERS = {
    complete: ['demonstrated'],                                                 // every answer right
    short: ['needs_practice'],                                                  // every answer wrong
    unsure: ['needs_practice', 'demonstrated', 'worth_checking'],               // often “Not sure”
    one_unsure: ['demonstrated', 'worth_checking'],
    right_after_the_example: ['demonstrated', 'worth_checking'],                // assisted
    stopped: null,                                                              // partial: ended early
    conflicting: ['demonstrated', 'worth_checking'],                            // D2 and D2a disagree
    many_misses: null,
  };

  it('says nothing about the learner over a group with nothing in it', () => {
    const notes = {};
    for (const [, page] of read) for (const g of page.groups) if (g.note) notes[g.key] = inWords(g.note);
    expect(Object.keys(notes).length).toBe(4);
    for (const [name, filled] of Object.entries(LEARNERS)) {
      const page = fixtures.profile[name];
      const said = words(profile(page));
      for (const { key, items, note } of page.groups) {
        if (filled && key !== 'not_assessed') expect(items.length > 0, `${name} ${key}`).toBe(filled.includes(key));
        expect(note !== null, `${name} ${key}`).toBe(items.length > 0);
        expect(said.includes(notes[key]), `${name} ${key}`).toBe(items.length > 0);
      }
    }
  });

  it('leaves a claim out also when the page holds one over an empty group', () => {
    const page = fixtures.profile.complete;
    const claim = 'You had no right answer on two or more related questions.';
    const old = { ...page, groups: page.groups.map(g => (g.items.length ? g : { ...g, note: claim })) };
    expect(words(profile(old))).not.toContain(claim);
  });

  it('names a question by the number it had, as often as there are', () => {
    let seen = 0;
    for (const [name, page] of read) {
      const said = words(profile(page));
      const happened = page.groups.flatMap(g => g.items.flatMap(i => i.happened));
      for (const h of happened) expect(said, name).toContain(inWords(`Question ${h.number} · ${h.question} ${h.text}`));
      expect((said.match(/Question \d+ ·/g) ?? []).length, name).toBe(happened.length);
      seen += happened.length;
    }
    expect(seen).toBeGreaterThan(10);
  });

  it('looks like no mark: no tick, no percentage, no bar', () => {
    for (const [name, page] of read) {
      const html = profile(page);
      expect(words(html), name).not.toMatch(/\d\s?%|\bscore\b/i);
      expect(html, name).not.toMatch(/lucide-(badge-)?check|progressbar|<progress|<meter/);
    }
  });

  it('has where to begin, what the questions covered, and one way on', () => {
    for (const [name, page] of read) {
      const html = profile(page);
      const said = words(html);
      expect(page.coverage.filter(row => row.number).length, name).toBe(5);
      for (const row of page.coverage) expect(said, name).toContain(inWords(`${row.number ? unitName(row) : row.title} ${row.text}`));
      if (page.suggestion) expect(said, name).toContain(inWords(page.suggestion.reason));
      expect(count(said, 'Suggested'), name).toBe(page.suggestion ? 1 : 0);
      if (page.partial) expect(said, name).toContain(inWords(page.partial));
      expect(ways(html), name).toMatchObject([{ label: page.primary.label, main: true }]);
    }
  });
});

describe('the questions that find a starting point', () => {
  const V = fixtures.views;
  const page = view => draw(PlacementSession, { opened: view, xp: 0, onMap: nothing, onProfile: nothing, onLesson: nothing });
  const lm = html => buttons(html).filter(b => /lm-btn/.test(b.attributes));

  it('are asked without the slides and the guide beside them: nobody would record that help', () => {
    for (const [name, view] of Object.entries(V).filter(([, v]) => v.placement && !v.lesson)) {
      const html = page(view);
      expect(html, name).not.toMatch(/Concepts|Game Guide/);
      expect(words(html), name).toContain('← Back');
    }
    const bar = props => draw(GameTopBar, { onBack: nothing, title: 'T', showTimer: false, ...props });
    expect(bar({})).toMatch(/Game Guide[\s\S]*Concepts/);                   // the lessons and the games keep both
    expect(bar({ guides: false })).not.toMatch(/Concepts|Game Guide/);
  });

  it('wait for a choice, and offer “Skip” and an end beside it', () => {
    const questions = Object.entries(V).filter(([name]) => name.startsWith('question:'));
    expect(questions.length).toBeGreaterThan(8);
    for (const [name, view] of questions) {
      const html = page(view);
      const said = words(html);
      const { labels, asked, most } = view.placement;
      expect(said, name).toContain(`Question ${asked + 1} of up to ${most}`);
      expect(said, name).toContain(inWords(view.task.title));
      expect(lm(html).map(b => [b.label, b.main, b.off]), name).toEqual([[labels.submit, true, true], [labels.skip, false, false]]);
      expect(said, name).toContain(labels.finish);
      expect(html, name).not.toMatch(/is-right|is-wrong|lucide-(badge-)?check/);
    }
  });

  it('begin with what they are, and pause and end where the server says', () => {
    const { labels } = V.welcome.placement;
    expect(lm(page(V.welcome)).map(b => [b.label, b.main])).toEqual([[labels.start, true], [labels.help, false], [labels.skip, false]]);
    expect(lm(page(V.paused)).map(b => [b.label, b.main])).toEqual([[placementLabel(V.paused, 'resume'), true], ['Back to the learning path', false]]);
    for (const name of Object.keys(V).filter(n => n.startsWith('placed:'))) {
      expect(page(V[name]), name).not.toMatch(/<main|mira-/);                 // its profile, or the map, is next
    }
    const gone = page({ ...V['question:P01'], placement: { status: 'unavailable', text: 'These questions changed.' } });
    expect(words(gone)).toContain('These questions changed.');
    expect(lm(gone)).toMatchObject([{ label: 'Back to the learning path', main: true }]);
  });

  it('lead to the lesson that another window chose', () => {
    const html = page(V.lesson_chosen);
    expect(words(html)).toContain(`You chose Unit ${V.lesson_chosen.lesson.unit.number} in another window.`);
    expect(lm(html).map(b => [b.label, b.main])).toEqual([['Go to the lesson', true], ['Back to the learning path', false]]);
  });

  it('show the example with its line first; TA6.5’s warm-up has the same card', () => {
    const example = exampleOf(V.example);
    const card = more => draw(ExampleCard, { example, eyebrow: 'An example', act: nothing, busy: false, ...more });
    for (const html of [page(V.example), card({ onward: true }), card({})]) {
      expect(buttons(html).filter(b => /data-primary-move/.test(b.attributes)).map(b => b.label)).toEqual(['Run this line']);
      expect(words(html)).toContain(V.example.placement.labels.continue);
    }
    expect(card({ onward: true })).toBe(card({}));                            // they part only once the line has run
  });
});

describe('a page the server did not give', () => {
  it('says which of the two it is on the map: not there, or the sign-in is over', () => {
    const map = trouble => draw(LearningMap, { learner: 'u1', ready: false, trouble, onAgain: nothing, onRead: nothing,
      onOpened: nothing, onProfile: nothing, onShut: nothing });
    const lost = map({ signedOut: false }), out = map({ signedOut: true });
    expect(lost).toContain('role="alert"');
    expect(words(lost)).toBe('Your learning path didn’t load. Try again');
    expect(words(out)).toBe(`${SIGNED_OUT} Sign in again`);
    expect(map(null)).not.toContain('role="alert"');                         // still on its way: its place is kept
  });

  it('keeps the button while it is asked for again, and says so', () => {
    const [idle] = buttons(draw(TryAgain, { onClick: nothing })), [asking] = buttons(draw(TryAgain, { onClick: nothing, asking: true }));
    expect(idle).toMatchObject({ label: 'Try again', main: true, off: false });
    expect(idle.attributes).not.toContain('aria-disabled');
    expect(asking).toMatchObject({ label: 'Loading…', main: true, off: false });   // never `disabled`: that would take the focus away
    expect(asking.attributes).toContain('aria-disabled="true"');
  });

  it('asks once, however often it is pressed before the answer', () => {
    let asked = 0;
    const press = asking => TryAgain({ asking, onClick: () => { asked += 1; } }).props.onClick();
    press(true);
    expect(asked).toBe(0);
    press(false);
    expect(asked).toBe(1);
  });
});

describe('a screen that broke or did not load', () => {
  it('says so and offers a way on, in the page or in its place', () => {
    const broken = props => {
      const boundary = new ScreenBoundary(props);
      boundary.state = ScreenBoundary.getDerivedStateFromError();
      return renderToStaticMarkup(boundary.render());
    };
    const page = broken({ onBack: nothing });
    expect(page).toContain('role="alert"');
    expect(buttons(page).map(b => b.label)).toEqual(['Try again', 'Back to the learning path']);
    const inline = broken({ inline: true, text: 'Your learning path didn’t load.' });
    expect(words(inline)).toBe('Your learning path didn’t load. Try again');
    expect(inline).not.toContain('min-h-screen');
    expect(new ScreenBoundary({ children: 'the screen' }).render()).toBe('the screen');
  });
});
