import { describe, expect, it, vi } from 'vitest';
import fixtures from '../components/teaching/ta66Views.fixtures.json';
import { enter, forgetNav, leaveForMap, markScreen, navState, readNav, restoreTo, stepTo } from './teachingNav';

// The browser's history as far as these helpers use it.
function browser() {
  const entries = [null];
  let at = 0;
  return {
    scrollRestoration: 'auto',
    get state() { return entries[at]; },
    get screens() { return entries.map(e => e?.olq?.screen ?? null); },
    pushState(state) { entries.splice(at + 1, Infinity, state); at += 1; },
    replaceState(state) { entries[at] = state; },
    back() { at = Math.max(0, at - 1); },
    forward() { at = Math.min(entries.length - 1, at + 1); },
  };
}

describe('an entry of the history', () => {
  it('is this learner’s, or it is nothing', () => {
    const state = navState('u1', 'lesson', 'insertAtTail');
    expect(state).toEqual({ olq: { v: 1, user: 'u1', screen: 'lesson', operation: 'insertAtTail' } });
    expect(readNav(state, 'u1')).toBe(state.olq);
    for (const [other, user] of [[state, 'u2'], [state, null], [state, undefined], [null, 'u1'], [{}, 'u1'],
      [{ olq: { ...state.olq, v: 2 } }, 'u1'], [{ olq: { ...state.olq, screen: 'admin' } }, 'u1'],
      [{ olq: { v: 1, screen: 'path' } }, undefined]]) {
      expect(readNav(other, user)).toBeNull();
    }
    expect(navState('u1', 'path')).toEqual({ olq: { v: 1, user: 'u1', screen: 'path' } });
  });
});

describe('where an entry leads after a refresh', () => {
  // the route adds `open` to what these were made from
  const S = Object.fromEntries(Object.entries(fixtures.status).map(([name, status]) => [name, { open: true, ...status }]));
  const to = (screen, status) => restoreTo({ screen }, status);

  it('follows what the server says is under way, and names the run to read', () => {
    expect(to('placement', S.under_way)).toEqual({ screen: 'placement', run: S.under_way.active_run.run_id });
    expect(to('lesson', S.in_the_lesson)).toEqual({ screen: 'lesson', run: S.in_the_lesson.active_run.run_id });
    expect(to('placement', S.ended)).toEqual({ screen: 'profile' });
  });

  it('never brings back what is over: the map instead', () => {
    expect(to('placement', S.never_opened)).toEqual({ screen: 'path' });
    expect(to('placement', S.in_the_lesson)).toEqual({ screen: 'path' });
    expect(to('lesson', S.under_way)).toEqual({ screen: 'path' });
    const skipped = { ...S.ended, placement: { ...S.ended.placement, exit: 'skipped' } };
    expect(to('placement', skipped)).toEqual({ screen: 'path' });      // there is no profile to show
  });

  it('just reads the map and the profile', () => {
    for (const status of Object.values(S)) {
      expect(to('path', status)).toEqual({ screen: 'path' });
      expect(to('profile', status)).toEqual({ screen: 'profile' });
    }
  });

  it('is home, as before, once the map is switched off', () => {
    const { map, ...without } = S.under_way;
    expect(map).toBeTruthy();
    for (const status of [without, { open: false, map: 'open' }, null]) {
      expect(to('placement', status)).toEqual({ screen: 'home' });
    }
    expect(restoreTo(null, S.under_way)).toEqual({ screen: 'home' });
  });
});

describe('a step in the browser’s history', () => {
  const at = screen => ({ v: 1, user: 'u1', screen });

  it('shows the map or the profile at once, and asks the server about the other two', () => {
    for (const screen of ['path', 'profile']) expect(stepTo(at(screen), { on: true })).toEqual({ screen });
    for (const screen of ['lesson', 'placement']) {
      expect(stepTo(at(screen), { on: true })).toEqual({ restoring: { entry: at(screen), boot: false } });
    }
    expect(stepTo(null, { on: true })).toEqual({ screen: 'path' });     // an entry of the page before it, or none
  });

  it('moves nothing while none of these screens is on', () => {
    for (const entry of [null, at('path'), at('lesson')]) expect(stepTo(entry, { on: false })).toEqual({ forget: true });
  });

  it('does not wait for an answer that is late: Back from it shows the map', () => {
    const restoring = { entry: at('lesson'), boot: false };
    for (const on of [true, false]) {
      expect(stepTo(at('path'), { restoring, on })).toEqual({ screen: 'path' });
      expect(stepTo(at('placement'), { restoring, on })).toEqual({ restoring: { entry: at('placement'), boot: false } });
    }
  });

  it('after a refresh every screen waits for the server: the map may be off by now', () => {
    const restoring = { entry: at('lesson'), boot: true };
    for (const screen of ['path', 'profile', 'lesson']) {
      expect(stepTo(at(screen), { restoring })).toEqual({ restoring: { entry: at(screen), boot: true } });
    }
    expect(stepTo(null, { restoring })).toEqual({ restoring: null });   // home
  });
});

describe('the steps of one visit', () => {
  it('Back from any of the three leads to the map, however they followed each other', () => {
    const h = browser();
    markScreen('u1', 'path', h);
    enter('u1', 'placement', null, h);
    expect(h.screens).toEqual(['path', 'placement']);
    enter('u1', 'profile', null, h);                                    // the questions ended
    expect(h.screens).toEqual(['path', 'profile']);
    expect(leaveForMap('u1', h)).toBe(true);
    expect(readNav(h.state, 'u1').screen).toBe('path');
    enter('u1', 'lesson', 'insertAtHead', h);
    expect(h.screens).toEqual(['path', 'lesson']);
    expect(h.state.olq.operation).toBe('insertAtHead');
    expect(h.scrollRestoration).toBe('manual');
  });

  it('gives the map its entry when a screen is entered from a page without one', () => {
    const h = browser();
    enter('u1', 'placement', null, h);
    expect(h.screens).toEqual(['path', 'placement']);
  });

  it('corrects an entry that led somewhere else, and leaves a right one alone', () => {
    const h = browser();
    markScreen('u1', 'path', h);
    enter('u1', 'lesson', 'insertAtHead', h);
    const same = h.state;
    markScreen('u1', 'lesson', h);
    expect(h.state).toBe(same);
    markScreen('u1', 'path', h);                                        // the lesson was over
    expect(h.screens).toEqual(['path', 'path']);
  });

  it('has nothing to go back to on the map itself, or on another learner’s entry', () => {
    const h = browser();
    expect(leaveForMap('u1', h)).toBe(false);
    markScreen('u1', 'path', h);
    expect(leaveForMap('u1', h)).toBe(false);
    enter('u1', 'profile', null, h);
    expect(leaveForMap('u2', h)).toBe(false);
    expect(readNav(h.state, 'u1').screen).toBe('profile');
  });

  it('never goes back over an entry from before a refresh: the map takes its place', async () => {
    const h = browser();
    markScreen('u1', 'path', h);
    enter('u1', 'lesson', 'insertAtHead', h);
    vi.resetModules();                                                  // the page is loaded again
    const again = await import('./teachingNav');
    expect(again.leaveForMap('u1', h)).toBe(false);                     // what lies under it is not known
    again.markScreen('u1', 'path', h);
    expect(h.screens).toEqual(['path', 'path']);
    again.enter('u1', 'profile', null, h);
    expect(again.leaveForMap('u1', h)).toBe(true);                      // this one it added itself
    expect(h.screens).toEqual(['path', 'path', 'profile']);
  });

  it('forgets its own entry and nobody else’s', () => {
    const h = browser();
    markScreen('u1', 'path', h);
    forgetNav(h);
    expect(h.state).toBeNull();
    expect(h.scrollRestoration).toBe('auto');
    h.replaceState({ someone: 'else' });
    forgetNav(h);
    expect(h.state).toEqual({ someone: 'else' });
  });
});
