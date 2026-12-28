// The lesson page while a student talks an exercise through with Mira (Group B), on the server's own
// views: `t_*` in lessonViews.fixtures.json, a conversation in which no model answers
// (backend export_lesson_views.py). What needs a browser (scrolling, the new tab, the focus) is
// walked in a real one.
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import { describe, expect, it } from 'vitest';
import fixtures from './lessonViews.fixtures.json';
import { converses, earlierRows, lessonShownIds, lessonTurn, solutionOf, videoCard } from './lesson';
import { Earlier, SolutionCard, VideoCard } from './TutorCards';
import { actionBody, videoBody } from '../../services/teachingApi';

const { views: A, t_views: T, t_moves: MOVES } = fixtures;
const nothing = () => {};
const draw = (type, props) => renderToStaticMarkup(createElement(type, props));
const SIGNS = { '&#x27;': "'", '&quot;': '"', '&lt;': '<', '&gt;': '>', '&amp;': '&' };
const words = html => html.replace(/<[^>]*>/g, ' ').replace(/&(#x27|quot|lt|gt|amp);/g, s => SIGNS[s]).replace(/\s+/g, ' ').trim();
const plain = text => text.replace(/`/g, '').replace(/\s+/g, ' ').trim();
const squeezed = text => text.replace(/\s+/g, '');

describe('what was said before on this exercise', () => {
  it('is there in Group B only', () => {
    for (const view of Object.values(A)) {
      expect(converses(view)).toBe(false);
      expect(earlierRows(view)).toEqual([]);
    }
    expect(converses(T.t_new)).toBe(true);
    expect(earlierRows(T.t_new)).toEqual([]);
    expect(draw(Earlier, { rows: [], open: false, onToggle: nothing })).toBe('');
  });

  it('keeps the order, says who, what was tried and how it went, and leaves out the line on screen', () => {
    const rows = earlierRows(T.t_video);
    expect(rows.map(r => r.who)).toEqual(['student', 'mira', 'student', 'mira', 'student', 'mira', 'student']);
    expect(rows[0]).toMatchObject({ text: 'You tried', code: 'head', verdict: 'not quite' });
    expect(rows[1].title).toBe(T.t_wrong.teacher_turn.title);
    expect(rows.map(r => r.text)).not.toContain(T.t_video.teacher_turn.text);
    const html = words(draw(Earlier, { rows, open: true, onToggle: nothing }));
    expect(squeezed(html)).toContain(squeezed(plain(T.t_word.teacher_turn.text)));
    expect(html).toContain('You tried head · not quite');
  });

  it('shows the student’s own words while the page has them, and no made-up ones after a refresh', () => {
    const asked = T.t_video.thread.filter(e => e.did === 'asked');
    const said = Object.fromEntries(asked.map((e, i) => [e.rev, `my words ${i}`]));
    expect(earlierRows(T.t_video, said).filter(r => r.asked).map(r => r.text)).toEqual(['my words 0', 'my words 1', 'my words 2']);
    // the question over her answer is not said twice
    expect(earlierRows(T.t_video, said, 'my words 2').filter(r => r.asked).map(r => r.text)).toEqual(['my words 0', 'my words 1']);
    expect(earlierRows(T.t_video).filter(r => r.asked).every(r => r.text === 'You asked Mira a question.')).toBe(true);
    // the server sends no word of them
    for (const move of MOVES.filter(m => m.do === 'ask')) expect(JSON.stringify(T)).not.toContain(move.text);
  });

  it('opens the videos named before, and only from YouTube', () => {
    const [row] = earlierRows(T.t_solution_ready).filter(r => r.video);
    expect(row.video.url).toBe(T.t_video.teacher_turn.video.url);
  });
});

describe('a video under Mira’s words', () => {
  const card = videoCard(T.t_video.teacher_turn);

  it('is the one the server sent, in a new tab that cannot reach this page', () => {
    expect(card.helpId).toBe(T.t_video.teacher_turn.video.help_id);
    const html = draw(VideoCard, { video: card });
    expect(html).toContain(`href="${card.url}"`);
    expect(html).toContain('target="_blank"');
    expect(html).toContain('rel="noopener noreferrer"');
    expect(words(html)).toContain(card.title);
    expect(words(html)).toContain('Your exercise stays here');
  });

  it('says what to look for once: in her words or on the card', () => {
    const { video, text } = T.t_video.teacher_turn;
    expect(text.toLowerCase()).toContain(video.focus.toLowerCase());
    expect(card.focus).toBeNull();
    expect(videoCard({ video, text: 'This video may help.' }).focus).toBe(video.focus);
  });

  it('opens nothing that is not a YouTube page over https', () => {
    for (const url of ['javascript:alert(1)', 'http://www.youtube.com/watch?v=a', 'https://youtube.com.evil.example/watch', 'https://example.com', '', undefined]) {
      expect(videoCard({ video: { url, title: 'x' }, text: '' }), String(url)).toBeNull();
    }
    expect(videoCard(T.t_word.teacher_turn)).toBeNull();
  });

  it('is told apart on record: on screen, opened, watched', () => {
    expect(lessonShownIds(T.t_video, { miraSeen: true }).video).toBe(card.helpId);
    expect(videoBody(card.helpId, 'opened')).toMatchObject({ shown_id: card.helpId, what: 'opened' });
  });

  it('keeps her words up: teaching is not taken away by a timer', () => {
    for (const name of ['t_wrong', 't_word', 't_lost', 't_video', 't_solution_open', 't_back']) expect(lessonTurn(T[name]).stays, name).toBe(true);
    expect(lessonTurn(T.t_new).stays).toBeUndefined();
    // left to it: a short line under what they typed, nothing to confirm as help, and it goes by itself
    const wait = lessonTurn(T.t_wait);
    expect(wait.text).toMatch(/^Go ahead/);
    expect(wait.stays).toBeUndefined();
    expect(wait.help_id ?? wait.helpId ?? null).toBeNull();
    expect(T.t_wait.teacher_turn.answers_question).toBe(true);
    expect(lessonTurn(T.t_right).stays).toBeUndefined();          // praise fades
    expect(lessonTurn(A.fill_wrong_second).stays).toBeUndefined();        // Group A's page is as it was
  });
});

describe('the whole solution', () => {
  it('is offered after several tries and never before, and never in Group A', () => {
    for (const name of ['t_new', 't_wrong', 't_word', 't_lost', 't_video']) expect(solutionOf(T[name]), name).toBeNull();
    for (const view of Object.values(A)) expect(solutionOf(view)).toBeNull();
    expect(solutionOf(T.t_solution_ready)).toEqual({ open: false });
    const html = words(draw(SolutionCard, { solution: solutionOf(T.t_solution_ready), instance: 'x', onOpen: nothing }));
    expect(html).toContain('It counts as help');
    for (const s of T.t_solution_open.solution.steps) expect(html).not.toContain(s.code);
    expect(actionBody(T.t_solution_ready, 'solution')).toMatchObject({ action: 'solution', instance_id: T.t_solution_ready.task.instance_id });
  });

  it('shows every line: what it is for, what it did, their last try and the idea', () => {
    const solution = solutionOf(T.t_solution_open);
    const html = squeezed(words(draw(SolutionCard, { solution, instance: 'x', onOpen: nothing })));
    for (const s of solution.steps) for (const text of [s.code, s.why, s.does]) expect(html).toContain(squeezed(plain(text)));
    for (const text of [solution.start, solution.end, solution.yours.text, solution.idea.text]) expect(html).toContain(squeezed(plain(text)));
  });

  it('is still there after a break, and on the finished question', () => {
    expect(solutionOf(T.t_back)).toEqual(solutionOf(T.t_solution_open));
    expect(solutionOf(T.t_right).open).toBe(true);
    expect(lessonTurn(T.t_back).text).toMatch(/^Welcome back\./);
  });

  it('is confirmed when its card can be read, not when Mira speaks of it', () => {
    const id = T.t_solution_open.solution.help_id;
    expect(Object.values(lessonShownIds(T.t_solution_open, { miraSeen: true }))).not.toContain(id);
    expect(lessonShownIds(T.t_solution_open, { miraSeen: true, solutionOpen: true }).solution).toBe(id);
  });
});
