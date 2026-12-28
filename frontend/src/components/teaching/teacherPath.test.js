// One student's way as a teacher reads it, drawn by React from the server's own payloads
// (ta66Teacher.fixtures.json, backend/export_teacher_views.py). Sources that the sandbox cannot make
// (a real model, a fake one, shadow, a refused proposal) are a fixture's step with those fields
// changed. No browser is here: what needs one (the focus, a press, the width) is walked in a real one.
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import fixtures from './ta66Teacher.fixtures.json';
import { Decision } from './AgentDecisions';
import { PageCard, PlacedCard } from './AgentStudio';
import { DecisionDetail, PathState, StudentPath } from './TeacherDetail';
import TeacherPath, { SourceBadge, Step } from './TeacherPath.jsx';
import { SOURCES, playable, sourceBadge } from './studio';
import {
  alike, attemptWords, cardWords, compared, endedWords, givenWords, helpLine, helpWords, learnerWords, lineWords, memoryWords, nothingYet,
  nowSource, optionCard, optionMarks, purposeWords, reasonWords, seenWords, servedWords, skillCounts, span, splitSkills,
  standingBadge, standingWords, stepLine, when,
} from './teacherPath.js';

const { ways } = fixtures;
const every = Object.entries(ways);
const steps = every.flatMap(([name, way]) => way.steps.map((step, i) => [`${name} ${i + 1}`, step, way]));
const nothing = () => {};
const draw = (type, props) => renderToStaticMarkup(createElement(type, props));
const SIGNS = { '&#x27;': "'", '&quot;': '"', '&lt;': '<', '&gt;': '>', '&amp;': '&' };
const words = html => html.replace(/<[^>]*>/g, ' ').replace(/&(#x27|quot|lt|gt|amp);/g, s => SIGNS[s]).replace(/\s+/g, ' ').trim();
const levels = html => [...html.matchAll(/<h(\d)/g)].map(m => +m[1]);
const page = (way, level) => draw(TeacherPath, { way, level });
/** A step as it is when it is opened. */
const opened = step => draw(Step, { step, n: 1, level: 4, open: true, onToggle: nothing });
const closed = step => draw(Step, { step, n: 1, level: 4, open: false, onToggle: nothing });
const row = (html, label) => words(html.split(`<dt>${label}</dt>`)[1]?.split('<div class="tp-row">')[0] ?? '');

const [mapStep, chosen, went] = ways['N03:stand_in'].steps;
const other = ways['N02:stand_in'].steps[0].proposed;
const live = { ...mapStep, source: 'live', source_says: 'the model’s move ran (a live call)', client: 'anthropic', model: 'model-x' };
const fake = { ...mapStep, source: 'fake', source_says: 'a fake model’s move ran', client: 'fake', model: 'model-x' };
const refused = { ...mapStep, source: 'fallback', client: 'anthropic', model: 'model-x', fallback: 'the model cited evidence it was never shown',
  proposed: { ...mapStep.proposed, card: other.card, allowed: false, refused: 'the model cited evidence it was never shown', cited: [{ id: 'S-KC99', says: null }] } };
const shadowed = { ...ways['N04:rule'].steps[0], shadow: { id: 'td_s', client: 'anthropic', same_as_ran: false, failed: null, proposed: { ...other, reason: 'A reason of its own.' } } };

describe('the page as a whole', () => {
  it('draws every way: who decided, the starting point, now, the skills, what is not known, the steps', () => {
    for (const [name, way] of every) {
      const text = words(page(way));
      expect(text, name).toContain(way.group.says);
      expect(text, name).toContain(`read up to fact ${way.as_of_seq}`);
      expect(text, name).toMatch(/real model calls so far: 0/);
      for (const s of way.sources) expect(text, name).toContain(`${s.n} ${sourceBadge(s.source)} ${s.says}`);
      for (const p of way.placements) for (const q of p.questions) expect(text, name).toContain(`${q.question} ${q.outcome}`);
      for (const p of way.placements) expect(text, name).toContain(p.suggests.why);
      for (const s of way.skills) expect(text, name).toContain(`${s.name} ${s.id}`);
      for (const g of way.uncertain) expect(text, name).toContain(g.title);
      expect(text, name).toContain(way.now.card.told_the_learner);
      expect(text, name).toMatch(/No teacher has reviewed these yet/);
      for (const d of way.drafts) expect(text, name).toContain(d.what);
      expect(text, name).toMatch(/The oldest first/);
      expect(text, name).not.toMatch(/undefined|\[object|null\b|NaN/);
    }
  });
  it('never adds the sources up, and never calls what the demo made a model’s', () => {
    for (const [name, way] of every) {
      const text = words(page(way));
      const total = way.sources.reduce((n, s) => n + s.n, 0);
      if (way.sources.length > 1) expect(text, name).not.toMatch(new RegExp(`\\b${total} decisions`));
      expect(text, name).not.toMatch(/Real model\b/);
      expect(text, name).toMatch(/separate counts/);
    }
  });
  it('keeps the headings in order, from whatever level the page is at', () => {
    for (const level of [3, 4]) for (const [name, way] of every) {
      const found = levels(page(way, level));
      expect(found[0], name).toBe(level);
      found.reduce((before, now) => { expect(now, name).toBeLessThanOrEqual(before + 1); return now; });
      expect(Math.min(...found), name).toBe(level);
    }
  });
  it('says every part that opens, and leaves the closed ones out of the page', () => {
    const html = page(ways['N04:rule']);
    const buttons = [...html.matchAll(/<button([^>]*)>/g)].map(m => m[1]).filter(a => !/tp-all/.test(a));
    expect(buttons.length).toBeGreaterThan(5);
    for (const b of buttons) expect(b).toMatch(/aria-expanded="false"/);
    expect(html).not.toContain('<dl');
  });
  it('reads as nothing yet for a student without a path, and lists no empty part', () => {
    const way = { ...ways['N01:rule'], placements: [], steps: [], sources: [], now: { open: true, waiting: false, card: null, by: null, why: null, decision_id: null },
      skills: ways['N01:rule'].skills.map(s => ({ ...s, state: 'unknown', from: null, answers: [], open: null })) };
    expect(nothingYet(way)).toBe(true);
    const text = words(page(way));
    expect(text).toMatch(/Nothing yet/);
    expect(text).toMatch(/The map suggests no exercise/);
    expect(text).not.toMatch(/Step by step|What nobody knows|Starting point/);
    for (const [name, one] of every) expect(nothingYet(one), name).toBe(false);
    // answers from lessons before the path came: known skills, and still no step
    const before = words(page({ ...ways['N04:rule'], placements: [], steps: [] }));
    expect(before).toMatch(/never opened the questions/);
    expect(before).toMatch(/No next step is on record yet/);
  });
  it('says when the path is off, when the planner is choosing, and which steps are not listed', () => {
    const way = ways['N04:rule'];
    expect(words(page({ ...way, now: { open: false, card: null, says: 'Mira’s next steps are switched off.' } }))).toContain('switched off');
    expect(words(page({ ...way, now: { open: true, waiting: true, card: null, by: null, why: null } }))).toContain('The planner is choosing now');
    expect(words(page({ ...way, earlier: 4 }))).toMatch(/4 earlier steps are on record and not listed here.*5\. 2026-01-05/);
  });
});

describe('a question that was withdrawn', () => {
  const [before, after] = [ways['withdrawn:before'], ways['withdrawn:after']];
  it('takes the suggestion that rested on it off the page, and says so under “Now”', () => {
    const text = words(page(before));
    expect(text).toMatch(/In the open lesson: A check without hints.*Not valid any more Not suggested any more: a question it rested on was withdrawn/);
    expect(text).not.toContain(before.now.lesson.card.told_the_learner);
    expect(words(page(after))).not.toContain('In the open lesson');
    const valid = { ...before, now: { ...before.now, lesson: { ...before.now.lesson, valid: true, says: 'Suggested to the learner now' } } };
    expect(words(page(valid))).toContain(`The lesson says: “${before.now.lesson.card.told_the_learner}”`);
  });
  it('leaves the decision as it was made, with its reason, its answer and what became of both', () => {
    const [was, is] = [before.steps[1], after.steps[1]];
    expect([standingBadge(was), standingBadge(is), standingBadge(before.steps[0])]).toEqual(['Not valid any more', 'Dropped', null]);
    expect(words(closed(is))).toContain('Dropped A check without hints');
    const html = opened(is);
    expect(row(html, 'Does it still hold')).toBe('Dropped before the learner acted on it: a question it rested on was withdrawn. The answer it rested on was withdrawn later: the question was faulty.');
    expect(row(html, 'What it went by')).toContain('Withdrawn');
    expect(row(html, 'What ran')).toContain(is.ran.told_the_learner);
    expect(row(html, 'What the student did')).toContain('Never got it: it was dropped first');
    expect(row(html, 'Not known')).not.toContain('what the learner did');
  });
  it('is told apart from a decision that still holds, and counted when only some answers fell', () => {
    const step = standing => ({ standing: { says: 'A past decision', state: 'past', rested_on: 3, withdrawn: 0, ...standing } });
    expect(standingBadge(step({ state: 'now' }))).toBe('Suggested now');
    expect(standingBadge(step({ withdrawn: 1 }))).toBe('Rested on a withdrawn answer');
    expect(standingWords(step({ withdrawn: 1 }))[1]).toBe('1 of the 3 answers it rested on was withdrawn later: the question was faulty.');
    expect(standingWords(step({ withdrawn: 3 }))[1]).toBe('All of the 3 answers it rested on were withdrawn later: those questions were faulty.');
    expect(standingWords(step({}))).toEqual(['A past decision.']);
  });
});

describe('the starting point', () => {
  const [attempt] = ways['N02:stand_in'].placements;
  const text = p => words(page({ ...ways['N02:stand_in'], placements: [p] }));
  it('says how it ended, by whom, and what they opened then', () => {
    expect(attemptWords(attempt).ended).toMatch(/^The rules ended it: Three different questions/);
    expect(attemptWords({ ...attempt, ended: { by: 'learner', reason: 'stopped', says: 'They stopped.' } }).ended).toBe('The student ended it: They stopped.');
    expect(attemptWords({ ...attempt, status: 'active', ended: null }).ended).toMatch(/^Not finished/);
    expect(attemptWords(attempt)).toMatchObject({ came: null, chose: 'Then opened Unit 5.' });
    expect(attemptWords({ ...attempt, came_for: 'walk', chose: null })).toMatchObject({ came: 'Came for Unit 2.', chose: 'Which unit they opened after it is not on record.' });
  });
  it('says whether the profile was on screen, and what it explained', () => {
    expect(text(attempt)).toMatch(/The learning profile on screen: not on record, so nobody knows whether they read it/);
    const read = { ...attempt, profile_on_screen: [{ at: '2026-01-05T09:05:30', seq: 50, explained: ['Choosing where to stop'] }] };
    expect(text(read)).toMatch(/2026-01-05 09:05 · it explained: Choosing where to stop/);
  });
  it('keeps the answers when nothing can be read from them any more', () => {
    const old = text({ ...attempt, skills: [], coverage: [], suggests: null });
    expect(old).toMatch(/Follow a pointer right/);
    expect(old).toMatch(/nothing is read from these answers/);
    const faulty = text({ ...attempt, questions: attempt.questions.map((q, i) => ({ ...q, withdrawn: i === 0 })) });
    expect(faulty).toMatch(/Follow a pointer right Withdrawn: the question was faulty/);
  });
});

describe('the line beside a step', () => {
  it('says whether it was on the student’s page, and never that they read it', () => {
    const line = ran => lineWords({ source: 'rule', ran });
    expect(line({ on_page: true })).toBe('On the student’s page:');
    expect(line({ on_page: false })).toMatch(/not on the student’s page/);
    expect(line({ on_page: null })).toMatch(/not on record/);
    const all = Object.values(ways).flatMap(w => w.steps.filter(s => s.ran).map(s => words(opened(s)))).join(' ');
    expect(all).toMatch(/On the student’s page: “/);
    expect(all).not.toMatch(/The student read/);
  });
});

describe('what is known', () => {
  it('keeps “shown” and “verified” apart, and says what an open skill still needs', () => {
    const text = words(page(ways['N04:rule']));
    expect(text).toMatch(/Walking along a list KC05 Something is still open · from their lessons · not verified/);
    expect(text).toMatch(/Still open: right only with help, in Insert at Tail: fill in the blank \(filling in a line\), 2026-01-05 09:08/);
    expect(text).toMatch(/What it still needs: a new kind of question/);
    const [s] = ways['N04:rule'].skills.filter(x => x.id === 'KC03');
    const verified = { ...ways['N04:rule'], skills: [{ ...s, state: 'checked', says: 'verified by the rubric', verified: true, check_due: true }] };
    expect(words(page(verified))).toMatch(/verified by the rubric · a later check is due/);
  });
  it('counts what the lessons say, and what no question can check', () => {
    const at = (way, id) => ways[way].skills.find(s => s.id === id);
    expect(skillCounts(at('N04:rule', 'KC03'))).toBe('in lessons, right on their own in 1 of 7 kinds of question · right with help once');
    expect(skillCounts(at('N04:rule', 'KC01'))).toBe('in lessons, right on their own in 0 of 5 kinds of question');
    expect(skillCounts({ ...at('N04:rule', 'KC01'), kinds_there_are: 0 })).toMatch(/^no question/);
    const { known, silent } = splitSkills(ways['N04:rule'].skills);
    expect(silent.map(s => s.id)).toEqual(['KC01', 'KC08', 'KC09']);
    expect(known.length + silent.length).toBe(12);
  });
  it('marks a withdrawn answer in words, and gives it no count', () => {
    const way = ways['N04:rule'];
    const answer = { ...way.steps[2].result.answers[0], withdrawn: true, counts: false, on_their_own: false, why_not: null, says: 'withdrawn: the question was faulty' };
    const text = row(opened({ ...way.steps[2], result: { ...way.steps[2].result, answers: [answer] } }), 'How it went');
    expect(text).toMatch(/Withdrawn Name the arrow in code · Moving a pointer or changing an arrow: withdrawn: the question was faulty/);
    expect(text).not.toMatch(/count/);
  });
  it('does not leave a practised skill under “No answer yet” as if nothing had happened', () => {
    for (const way of Object.values(ways)) {
      const at = key => (way.uncertain.find(g => g.key === key)?.skills ?? []).map(s => s.id);
      const state = id => way.skills.find(s => s.id === id).state;
      expect(at('not_seen').every(id => state(id) === 'unknown')).toBe(true);
      expect(at('practised').every(id => state(id) === 'practised')).toBe(true);
    }
  });
});

describe('whose suggestion stands now', () => {
  it('names the kind of planner by the step that decided it', () => {
    expect(nowSource(ways['N02:stand_in'])).toBe('stand_in');
    expect(nowSource(ways['N04:rule'])).toBe('rule');
    expect(nowSource(ways['N03:down'])).toBe('fallback');
    expect(nowSource({ now: { by: 'Group B\'s planner', decision_id: 'td_gone' }, steps: [] })).toBeNull();
  });
});

describe('one step', () => {
  it('is one line: when, who decided, what ran, what the student did, how it went', () => {
    for (const [name, step] of steps) {
      const text = words(closed(step));
      expect(text, name).toContain(when(step.at));
      expect(text, name).toContain(step.moment);
      expect(text, name).toContain(sourceBadge(step.source));
      expect(text, name).toContain(cardWords(step.ran, { short: true }));
      if (step.learner && step.source !== 'learner') expect(text, name).toContain(step.learner.says);
      if (step.served) expect(text, name).toMatch(/Result: /);
    }
    expect(stepLine(mapStep)).toMatchObject({ learner: 'Student: followed the suggestion', ended: null });
    expect(stepLine(went)).toMatchObject({ learner: 'Student: went on with it', ended: 'Result: not on record' });
    expect(stepLine({ ...went, learner: null }).learner).toBe('What the student did: not on record');
    expect(stepLine({ ...went, ran: null, source: 'waiting' }).ran).toBe('Nothing has run yet');
    expect(stepLine({ ...went, ran: null, source: 'stale' }).ran).toBe('Nothing ran');
    expect(learnerWords(ways['N02:stand_in'].steps[0])).toBe('opened the unit from its start, not the first suggestion');
  });
  it('opened, answers every question of a teacher, with “not on record” for what is not there', () => {
    const labels = ['What it went by', 'Proposed', 'The rule would have', 'What ran', 'What the student did', 'The exercise that came', 'Not known', 'For the record'];
    for (const [name, step] of steps) {
      const html = opened(step);
      for (const label of labels) expect(row(html, label), `${name}: ${label}`).not.toBe('');
      const text = words(html);
      for (const u of step.unknown) expect(text, name).toMatch(new RegExp(u, 'i'));
      expect(text, name).toContain(step.id);
      expect(text, name).not.toMatch(/undefined|\[object|\bnull\b|NaN/);
      expect(html, name).toMatch(/aria-expanded="true"/);
      if (step.served) for (const label of ['Help in it', 'How it went', 'Next time, without help']) expect(row(html, label), `${name}: ${label}`).not.toBe('');
      else expect(html, name).not.toContain('<dt>Help in it</dt>');
    }
    const bare = words(opened({ ...went, learner: null, client: null, model: null, rule_would: null }));
    expect(bare).toMatch(/What the student did not on record/);
    expect(bare).toMatch(/The rule would have Not on record/);
    expect(bare).toMatch(/client not on record · model not on record/);
  });
  it('says help was seen only when the page confirmed it', () => {
    const helped = ways['N04:rule'].steps[1];
    expect(row(opened(helped), 'Help in it')).toMatch(/Asked for help The step's hint · seen: the page said it was on screen/);
    const unseen = { ...helped, result: { ...helped.result, help: helped.result.help.map(h => (h.what === 'given' ? { ...h, seen: 'not_confirmed' } : h)) } };
    expect(row(opened(unseen), 'Help in it')).toMatch(/not confirmed: the page never said it was on screen/);
    expect(seenWords({ what: 'asked' })).toBeNull();
    expect(helpLine({ says: null, kind: 'final_hint' })).toBe('Final hint');
  });
  it('says whether what came was what was named', () => {
    expect(servedWords(chosen.served)).toBe('It was the exercise that was named.');
    expect(servedWords({ as_named: false, differs: 'another exercise than the one named' })).toMatch(/not as named: another exercise/);
    expect(servedWords({ as_named: false, differs: null })).toMatch(/how it differs is not on record/);
    expect(servedWords({ as_named: null })).toMatch(/named no exercise/);
    expect(row(opened({ ...chosen, served: { ...chosen.served, seen: false } }), 'The exercise that came')).toMatch(/Not confirmed/);
  });
  it('says the next answer without help, or that there is none', () => {
    const later = { exercise: 'Swap', seq: 90, says: 'x', withdrawn: false };
    const at = next => row(opened({ ...chosen, result: { ...chosen.result, next_alone: next } }), 'Next time, without help');
    expect(at({ ...later, right: true })).toBe('Right, in Swap · fact 90');
    expect(at({ ...later, right: false })).toBe('Wrong, in Swap · fact 90');
    expect(at(null)).toMatch(/^Not on record: no later answer/);
  });
  it('names what decided inside the question, without calling a missing answer a refusal', () => {
    const inside = { decision_id: 'td_1', trigger: 'help', source: 'fallback', did: 'hint', proposed: null, refused: 'the model did not answer', fallback: 'the model did not answer' };
    const text = row(opened({ ...ways['N04:rule'].steps[1], teaching: [inside] }), 'Decided inside the question');
    expect(text).toBe('Rule, as fallback Help was asked for: The step’s hint · the rule stepped in: the model did not answer');
  });
});

describe('a real model, a fake one, a stand-in, a fallback and a shadow never look alike', () => {
  it('says who proposed and who decided', () => {
    const proposedBy = step => row(opened(step), 'Proposed');
    expect(proposedBy(live)).toMatch(/Proposed by the real model\. Allowed by the guards , and it ran\./);
    expect(proposedBy(fake)).toMatch(/Proposed by a fake model \(no real call\)/);
    expect(proposedBy(mapStep)).toMatch(/Proposed by the demo’s stand-in \(no model\)/);
    expect(proposedBy(chosen)).toMatch(/Nobody proposed it in this step: the student opened it/);
    expect(proposedBy(ways['N04:rule'].steps[0])).toBe('Nobody was asked: the rule decided.');
    expect(proposedBy(ways['N03:down'].steps[0])).toBe('No proposal is on record.');
    for (const step of [fake, mapStep, chosen, ways['N03:down'].steps[0]]) expect(words(opened(step))).not.toMatch(/[Rr]eal model\b/);
    expect(row(opened(live), 'What ran')).toMatch(/Decided by the real model/);
    expect(row(opened(ways['N03:down'].steps[0]), 'What ran')).toMatch(/Decided by the rule, in the planner’s place\. Why the rule stepped in: the model did not answer/);
  });
  it('shows a refused proposal beside what ran, and what it cited without having seen it', () => {
    const html = opened(refused);
    expect(row(html, 'Proposed')).toMatch(/Insert at Tail.*Proposed by the real model\. Refused: the model cited evidence it was never shown.*S-KC99 \(not among what it was shown\)/);
    expect(row(html, 'Proposed')).not.toMatch(/it ran/);
    expect(row(html, 'What ran')).toMatch(/Merge Two Sorted Lists.*Why the rule stepped in/);
    expect(words(closed(refused))).toMatch(/Rule, as fallback/);
    expect(words(closed(refused))).not.toMatch(/Real model/);
    expect(compared(refused).proposed.ran).toBe(false);
  });
  it('keeps a shadow proposal in a box that says it did not act', () => {
    const html = opened(shadowed);
    const box = row(html, 'In the shadow');
    expect(box).toMatch(/^Shadow, did not act This did not act\. The student never saw it\..*Insert at Tail.*Proposed by the real model/);
    expect(box).toMatch(/another choice than the one that ran/);
    expect(box).not.toMatch(/and it ran/);
    expect(row(html, 'What ran')).toMatch(/Decided by the rule\./);
    expect(row(html, 'Proposed')).toMatch(/see the shadow box/);
    expect(optionMarks({ id: other.card.id }, shadowed)).toEqual(['proposed in the shadow, did not act']);
    const failed = opened({ ...shadowed, shadow: { id: 'x', client: null, proposed: null, same_as_ran: null, failed: 'the model took too long' } });
    expect(row(failed, 'In the shadow')).toMatch(/It proposed nothing: the model took too long/);
    expect(opened(mapStep)).not.toContain('In the shadow');
  });
  it('has a badge of its own for each, in words and in its look', () => {
    const drawn = Object.keys(SOURCES).map(source => draw(SourceBadge, { source }));
    expect(new Set(drawn.map(words)).size).toBe(drawn.length);
    expect(new Set(drawn.map(html => /class="([^"]+)"/.exec(html)[1])).size).toBe(drawn.length);
  });
});

describe('codes in words', () => {
  it('has words for every code of the fixtures, and shows a new one readably', () => {
    for (const [name, step] of steps) {
      for (const card of [step.ran, ...step.options]) expect(reasonWords(card.reasons), name).not.toMatch(/_/);
      if (step.served) expect(purposeWords(step.served.purpose), name).toMatch(/hints/);
      if (step.result?.ended) expect(endedWords(step.result.ended), name).toMatch(/right/);
      if (step.rested_on.memory) expect(memoryWords(step.rested_on.memory), name).toMatch(/^The answers of/);
    }
    expect(reasonWords(['some_new_reason'])).toBe('some new reason');
    expect([reasonWords([]), endedWords(null), memoryWords(null), givenWords(null)]).toEqual([null, null, null, null]);
  });
  it('says which history the planner could read', () => {
    expect(memoryWords(mapStep.rested_on.memory)).toMatch(/every lesson; what went wrong before; not what the student typed/);
    expect(memoryWords({ sources: { facts: 'this_run', episodes: 'not_included', chat: 'not_included' }, earlier_lessons: 0 }))
      .toBe('The answers of this lesson only; not what went wrong before; not what the student typed. Earlier difficulties in front of it: 0.');
    expect(givenWords({ state: 'open', right_alone: 0, helped: 2, missed: 1, mistake: 'stop-too-early', repeated: true, open_since_days: 1 }))
      .toBe('something is still open · in lessons: right alone 0, with help 2, missed 1 · a mistake by name: stop too early · the mistake came back · open for 1 day');
  });
  it('names a card with an exercise, a skill or a unit', () => {
    expect(cardWords({ for: 'review', says: 'Keep it for a later day', exercise: null, unit: 2, skill: { id: 'KC05', name: 'Walking along a list' } }))
      .toBe('Keep it for a later day: Walking along a list · Unit 2');
    expect(cardWords({ for: 'move_on', says: 'Go to the next unit', exercise: null, unit: 3, skill: null })).toBe('Go to the next unit: Unit 3');
    expect(helpWords({ for: 'move_on', help: true })).toBeNull();
    expect(cardWords(null)).toBeNull();
    for (const [name, step] of steps) for (const o of step.options) expect(optionCard(o).for, name).not.toBeNull();
  });
  it('tells options apart that read the same', () => {
    const levels = went.options.map(o => o.level).filter(l => l != null);
    expect(new Set(levels).size).toBeGreaterThan(1);                          // the same exercise at another difficulty
    for (const l of new Set(levels)) expect(words(opened(went))).toContain(`difficulty ${l} of 3`);
    for (const list of [went.options, mapStep.options]) expect(alike(list).size).toBe(0);
    const twin = { ...went.options[0], id: 'T99' };                           // nothing to tell them apart by: their ids stand there
    expect([...alike([...went.options, twin])]).toEqual([went.options[0].id, 'T99']);
  });
  it('writes a time as the record has it', () => {
    expect(span('2026-01-05T09:01:00', '2026-01-05T09:05:00')).toBe('2026-01-05 09:01 to 09:05');
    expect(span('2026-01-05T09:01:00', '2026-01-06T09:05:00')).toBe('2026-01-05 09:01 to 2026-01-06 09:05');
    expect([span('2026-01-05T09:01:00', null), span(null, null), when(null)]).toEqual(['began 2026-01-05 09:01', 'not on record', null]);
  });
});

describe('the panel on a student’s page', () => {
  const way = ways['N04:rule'];
  it('is closed at first, and reads nothing before it is opened', () => {
    let reads = 0;
    const html = draw(StudentPath, { student: { id: 'u1' }, read: () => { reads += 1; return new Promise(nothing); } });
    expect(html).toMatch(/<h3><button[^>]*aria-expanded="false"/);
    expect([reads, words(html)]).toEqual([0, 'Mira’s next steps · from the starting point to now, step by step']);
  });
  it('says that it is reading, that it failed, and that it is closed', () => {
    const at = props => words(draw(PathState, { onAgain: nothing, ...props }));
    expect(at({})).toBe('Reading the next steps…');
    expect(at({ error: { status: 500, message: 'Request failed' } })).toBe('Couldn’t read the next steps. Request failed Try again');
    expect(at({ error: { status: 403 } })).toMatch(/^Closed while a study or the lab pilot runs/);
    expect(at({ error: { status: 403 } })).not.toMatch(/Try again/);
    expect(at({ error: { status: 403 }, way })).not.toMatch(/Starting point/);        // closed while it was open: nothing of it stays
    expect(at({ error: { status: 401 } })).toMatch(/sign-in has ended/);
    expect(at({ error: { status: 404 } })).toBe('No such student.');
    expect(at({ error: { message: 'Failed to fetch' }, way })).toMatch(/this is what was read before.*Starting point/);
    expect(levels(draw(PathState, { way, onAgain: nothing }))[0]).toBe(4);
  });
});

describe('the list of decisions', () => {
  const all = fixtures.replays['N02:stand_in'].steps.flatMap(s => s.decisions);
  const next = all.find(d => d.kind === 'path');
  const line = d => words(draw(Decision, { d, detail: d, open: false }));
  it('reads a decision about what comes next: what for, the exercise, the skill by name', () => {
    const text = line(next);
    expect(text).toMatch(/The short questions were over Stand-in, no model Done · chosen by the demo’s stand-in \(no model\)/);
    expect(text).toMatch(/Practise one idea: “Insert at Tail: fill in the blank” for “Walking along a list” \(KC05\), with hints/);
    expect(text).toMatch(/The demo’s stand-in \(no model\) proposed:/);
    // the server's \`why\` is the planner's own reason here: the student never reads it
    expect(text).not.toMatch(/as the student reads it/);
    expect(line({ ...next, kind: 'in_item', did: 'hint: a line', rule_would: null, model_proposed: null, why: 'Because.' })).toMatch(/as the student reads it: Because\./);
  });
  it('never says “the model” of a simulated or a logged choice', () => {
    for (const d of all) expect(line(d)).not.toMatch(/chosen by (the|a) (real )?model|Model proposed/);
    expect(line({ ...next, source: 'live', client: 'anthropic', model: 'm' })).toMatch(/Real model Done · chosen by the real model/);
    expect(line({ ...next, source: 'fake', client: 'fake', model: 'm' })).toMatch(/Fake model Done · chosen by a fake model \(no real call\)/);
    expect(line({ ...next, source: 'learner', executor: 'learner', trigger: 'chosen', model_proposed: null })).toMatch(/opened this exercise from the map The learner chose Done · chosen by the learner/);
    const shadow = line({ ...next, source: 'shadow', status: 'shadowed', executor: null, did: null, client: 'anthropic', model: 'm' });
    expect(shadow).toMatch(/Shadow, did not act .*This one did not act: it was only logged/);
    expect(shadow).toMatch(/The real model proposed/);
    expect(shadow).not.toMatch(/chosen by/);
  });
  it('opened, keeps what the planner did and what the record holds in the same words', () => {
    const text = words(draw(DecisionDetail, { d: next }));
    expect(text).toMatch(/chosen by the demo’s stand-in \(no model\), checked by the guards/);
    expect(text).toMatch(/Ran: Practise one idea/);
    expect(text).toMatch(/1 · What happened Find the stopping point: chose 3/);
    expect(text).not.toMatch(/not in its context|lab:D3|by agent|cand-/);
    const inside = all.find(d => d.trigger === 'placement_answer');
    expect(words(draw(DecisionDetail, { d: inside }))).toMatch(/A short question, no marks/);
  });
});

describe('the map and the profile in the demo', () => {
  const maps = fixtures.replays['N02:stand_in'].steps.filter(s => s.page).map(s => s.page);
  const buttons = html => [...html.matchAll(/<button\b[^>]*>([\s\S]*?)<\/button>/g)].map(m => words(m[1]));
  it('has a button for every move that differs, and names what it cannot play', () => {
    for (const map of maps) {
      const html = draw(PageCard, { page: map, onPlay: nothing });
      expect(buttons(html)).toEqual(playable(map).map(m => m.label));        // two that do the same are one
      for (const u of map.units) expect(words(html)).toContain(`Unit ${u.number} · ${u.title}`);
      if (map.suggested) expect(words(html)).toContain(map.suggested.reason);
      expect(levels(html)).toEqual([3]);
    }
    const html = draw(PageCard, { page: maps[1], profile: true, busy: true, onPlay: nothing });
    expect(words(html)).toMatch(/with no move of its own in this demo: “Choose another unit”/);
    expect(buttons(html).at(-1)).toBe('Read the learning profile');
    expect(html.match(/aria-disabled="true"/g).length).toBe(buttons(html).length);        // held, not taken away: the focus stays
  });
  it('draws the profile, and the end of the questions without going on by itself', () => {
    const profile = { kind: 'profile', title: 'Your learning profile', text: 'You read arrows.', buttons: ['See the map'], moves: [{ label: 'The learning map', move: { do: 'map' } }],
      groups: [{ title: 'Needs practice', items: ['Choosing where to stop'] }, { title: 'Worth checking', items: [] }] };
    const text = words(draw(PageCard, { page: profile, onPlay: nothing }));
    expect(text).toMatch(/Needs practice: Choosing where to stop Worth checking: none/);
    expect(buttons(draw(PlacedCard, { onPlay: nothing }))).toEqual(['Read the learning profile', 'Look at the learning map']);
    expect(buttons(draw(PlacedCard, { skipped: true, onPlay: nothing }))).toEqual(['Look at the learning map']);
  });
});
