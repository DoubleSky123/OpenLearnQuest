// Finding a starting point and the learning profile, on the server's own views
// (ta66Views.fixtures.json: the real server code with synthetic learners). The server's
// sentences are drafts and will change: they are read from there, never written down here.
import { describe, expect, it } from 'vitest';
import fixtures from './ta66Views.fixtures.json';
import { exampleOf, labReady, lessonShownIds, lessonTurn } from './lesson';
import { besideTheCard, byReason, captionOf, firstMoves, placementLabel, placementScreen, questionCount } from './placement';

const V = fixtures.views;
const questions = Object.entries(V).filter(([name]) => name.startsWith('question:'));

describe('which screen a view is', () => {
  it('is the server’s, for every view it sends', () => {
    for (const [name, view] of Object.entries(V)) {
      const screen = name.startsWith('question:') ? 'question' : name.startsWith('placed:') ? 'placed'
        : name.startsWith('lesson_') ? 'lesson' : name.startsWith('welcome') || name === 'picked_up' ? 'welcome' : name;
      expect(placementScreen(view), name).toBe(screen);
    }
  });

  it('is a plain way back when the page has no screen for it', () => {
    expect(placementScreen({ ...V['question:P01'], placement: { status: 'unavailable', text: 'Changed.' } })).toBe('unavailable');
    expect(placementScreen({ screen: 'task', task: { kind: 'fill_blank' }, placement: {} })).toBe('other');
    expect(placementScreen({ screen: 'ended', placement: {} })).toBe('other');
  });
});

describe('the first screen', () => {
  it('offers the server’s moves in its words, one of them first', () => {
    for (const name of ['welcome', 'picked_up', 'welcome_from_a_unit_card']) {
      const { labels } = V[name].placement;
      expect(firstMoves(V[name]), name).toEqual([
        { action: 'start', label: labels.start, primary: true },
        { action: 'help', label: labels.help, primary: false },
        { action: 'skip', label: labels.skip, primary: false },
      ]);
    }
    // after some answers it goes on: the words are not the page's own
    expect(placementLabel(V.picked_up, 'start')).not.toBe(placementLabel(V.welcome, 'start'));
    expect(firstMoves({ ...V.welcome, actions: ['start'] }).map(m => m.action)).toEqual(['start']);
  });

  it('has its title and its moves on the page, and only Mira’s words beside them', () => {
    const turn = lessonTurn(V.welcome);
    expect(turn.title).toBe(V.welcome.teacher_turn.title);
    expect(turn.title).toBeTruthy();
    expect(besideTheCard(turn)).toMatchObject({ text: V.welcome.teacher_turn.text, title: '', actions: [] });
    expect(besideTheCard(null)).toBeNull();
  });

  it('shows the example, and confirms it as shown', () => {
    expect(exampleOf(V.example)).toMatchObject({ back: placementLabel(V.example, 'continue'), demo: { title: V.example.help.demo.title } });
    expect(lessonShownIds(V.example).help).toBe(V.example.help.help_id);
  });
});

describe('a question', () => {
  it('has a count in words, never more than the most', () => {
    expect(questionCount({ placement: { asked: 0, most: 7 } })).toBe('Question 1 of up to 7');
    expect(questions.length).toBeGreaterThan(5);
    for (const [name, view] of questions) {
      const [, n, most] = questionCount(view).match(/^Question (\d+) of up to (\d+)$/).map(Number);
      expect(n <= most, name).toBe(true);
    }
    expect(questionCount({ placement: {} })).toBe('Question 1');
  });

  it('says which moment the diagram shows', () => {
    for (const [name, { task }] of questions) {
      if (task.caption) expect(captionOf(task), name).toBe(task.caption);
      else expect(captionOf(task), name).toMatch(task.code.length ? /^Before the (line runs|two lines run)$/ : /^$/);
    }
    const lines = n => captionOf({ code: Array(n).fill('p = p.next;') });
    expect(lines(1)).toBe('Before the line runs');
    expect(lines(2)).toBe('Before the two lines run');
    expect(lines(3)).toBe('Before the lines run');
    expect(lines(0)).toBe('');                                            // only the diagram: no line will run
    expect(captionOf({ code: [], caption: 'The list now' })).toBe('The list now');
  });

  it('can be answered with each of its choices, and says nothing of right or wrong', () => {
    for (const [name, view] of questions) {
      expect(view.task.choices.length, name).toBeGreaterThan(1);
      for (const c of view.task.choices) expect(labReady({ kind: 'choice', option_id: c.id }), name).toBe(true);
      // on a diagram question the board has the nodes, and only this id gets a button (LabExercise)
      if (view.task.pick === 'node') expect(view.task.choices.map(c => c.id), name).toContain('unsure');
      expect(lessonShownIds(view).task, name).toBe(view.task.instance_id);
      expect(view.result ?? null, name).toBeNull();
      for (const action of ['submit', 'skip', 'finish', 'pause']) expect(view.actions, name).toContain(action);
    }
  });

  it('has a word for every move, the server’s first', () => {
    for (const [name, view] of Object.entries(V)) {
      if (!view.placement) continue;
      for (const action of view.actions) expect(placementLabel(view, action), `${name} ${action}`).toBeTruthy();
      for (const [action, label] of Object.entries(view.placement.labels ?? {})) expect(placementLabel(view, action)).toBe(label);
    }
  });
});

describe('the learning profile', () => {
  const pages = Object.entries(fixtures.profile);
  const shown = pages.filter(([, page]) => page.available);

  it('has the four groups in their order, each with its words', () => {
    expect(shown.length).toBeGreaterThan(5);
    for (const [name, page] of shown) {
      expect(page.groups.map(g => g.key), name).toEqual(['demonstrated', 'needs_practice', 'worth_checking', 'not_assessed']);
      for (const group of page.groups) {
        expect(group.title && group.empty, name).toBeTruthy();
        expect(Boolean(group.note), name).toBe(group.items.length > 0);      // it speaks of what is in the group
        for (const item of group.items) expect(Array.isArray(item.happened) && item.name && item.why, name).toBeTruthy();
      }
      expect(page.coverage.length, name).toBeGreaterThan(0);
      expect(page.mira.text && page.size.text && page.primary.label, name).toBeTruthy();
    }
  });

  it('has a sentence and one way on when there is nothing to show', () => {
    const empty = pages.filter(([, page]) => !page.available);
    expect(empty.length).toBeGreaterThan(2);
    for (const [name, page] of empty) expect(page.text && page.title && page.primary.label, name).toBeTruthy();
  });

  it('says a reason once over all the names it is about', () => {
    for (const [name, page] of shown) {
      const { items } = page.groups[3];
      const rows = byReason(items);
      expect(new Set(rows.map(r => r.why)).size, name).toBe(rows.length);
      expect(rows.flatMap(r => r.names).sort(), name).toEqual(items.map(i => i.name).sort());
    }
    expect(byReason([{ name: 'a', why: 'x' }, { name: 'b', why: 'y' }, { name: 'c', why: 'x' }]))
      .toEqual([{ why: 'x', names: ['a', 'c'] }, { why: 'y', names: ['b'] }]);
    expect(byReason([])).toEqual([]);
  });
});
