import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import fixtures from '../components/teaching/ta66Views.fixtures.json';
import {
  agreedBody, endsBy, lessonBody, mapPath, noteProfileShown, placementBody, profilePath, progressPath, readMap, sendMove,
} from './teachingApi';

const answer = (status, json) => vi.stubGlobal('fetch', vi.fn(async () => ({ ok: status < 400, status, json })));
beforeEach(() => vi.stubGlobal('localStorage', { getItem: () => null }));
afterEach(() => vi.unstubAllGlobals());

describe('opening a lesson or the placement', () => {
  it('names the unit by one of its operations; the placement needs none', () => {
    expect(lessonBody('insertAtTail')).toMatchObject({ module_id: 'singly', restart: false, intent: 'lesson', focus: { operation: 'insertAtTail' } });
    expect(placementBody()).toMatchObject({ module_id: 'singly', restart: false, intent: 'placement' });
    expect(placementBody()).not.toHaveProperty('focus');
    expect(placementBody('deleteEntireList').focus).toEqual({ operation: 'deleteEntireList' });
  });

  it('sends the receipt of the map it was opened from, and claims nothing itself; elsewhere there is none', () => {
    const { receipt } = fixtures.path['suggested:conflicting'];
    expect(lessonBody('insertAtHead', receipt).receipt).toBe(receipt);
    expect(lessonBody('insertAtHead', receipt)).not.toHaveProperty('suggestion');
    expect(lessonBody('insertAtHead')).not.toHaveProperty('receipt');
    expect(placementBody('insertAtHead')).not.toHaveProperty('receipt');
  });

  it('a yes is the same request with exactly what the server said to send, as a new one', () => {
    for (const [name, refusal] of Object.entries(fixtures.refused).filter(([, r]) => r.code === 'unfinished')) {
      const { send } = refusal.choices.go;
      const asked = lessonBody('sortList');
      const agreed = agreedBody(asked, send);
      expect(agreed, name).toEqual({ ...asked, ...send, request_id: agreed.request_id });
      expect(agreed.request_id).not.toBe(asked.request_id);
      expect(asked.restart).toBe(false);                                // the first one stays as it was sent
    }
  });
});

describe('a refusal', () => {
  it('reaches the page whole: its code and everything it says', async () => {
    const refusal = fixtures.refused.unfinished_lesson;
    answer(409, async () => refusal);
    const err = await sendMove(null, lessonBody('sortList')).catch(e => e);
    expect(err).toMatchObject({ status: 409, code: 'unfinished', message: refusal.detail });
    expect(err.data.choices).toEqual(refusal.choices);
  });

  it('without a code or a body is what it was before', async () => {
    answer(500, async () => { throw new Error('not json'); });
    const err = await readMap().catch(e => e);
    expect(err.status).toBe(500);
    expect(err.code).toBeUndefined();
    expect(err.message).toBeTruthy();
  });
});

describe('an answer the server gave before', () => {
  const { lesson_first_question: old, question_now: now } = { ...fixtures.views, question_now: fixtures.views.lesson_unit_5 };

  it('is not shown as it was then when the run has moved on: the run is read', async () => {
    const replies = [{ ...old, replayed: true, current_revision: old.revision + 2 }, now];
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, status: 200, json: async () => replies.shift() })));
    expect(await sendMove(null, lessonBody('insertAtHead'))).toEqual(now);
    expect(fetch.mock.calls.map(([url, sent]) => [sent.method, url.replace(/.*\/api/, '/api')]))
      .toEqual([['POST', '/api/teaching/runs'], ['GET', `/api/teaching/runs/${old.run_id}`]]);
  });

  it('is shown when nothing came after it', async () => {
    const same = { ...old, replayed: true, current_revision: old.revision };
    answer(200, async () => same);
    expect(await sendMove(null, lessonBody('insertAtHead'))).toEqual(same);
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

describe('the time a request has', () => {
  const ends = async signal => { await new Promise(r => signal.addEventListener('abort', r, { once: true })); return signal.reason; };

  it('is up after a while, or when the page lets it go, also where the browser cannot join two signals', async () => {
    const timeout = AbortSignal.timeout.bind(AbortSignal);
    for (const own of [true, false]) {
      if (!own) vi.stubGlobal('AbortSignal', { timeout });
      const { signal: open } = new AbortController();
      const late = endsBy(open, 20);
      expect(late.aborted).toBe(false);
      expect((await ends(late)).name, String(own)).toBe('TimeoutError');
      expect(open.aborted).toBe(false);                                  // the page’s own is not touched
      const page = new AbortController();
      const left = endsBy(page.signal, 60000);
      page.abort();
      expect(left.aborted, String(own)).toBe(true);
      expect(endsBy(page.signal, 60000).aborted, String(own)).toBe(true); // let go before it was sent
    }
  });
});

describe('the learning profile on screen', () => {
  const { receipt } = fixtures.profile.conflicting;

  it('is noted with that page’s own receipt, and with no word on what it said', async () => {
    answer(200, async () => ({ recorded: true }));
    await noteProfileShown(receipt);
    expect(fetch).toHaveBeenCalledTimes(1);
    const [url, sent] = fetch.mock.calls[0];
    expect(url).toMatch(/\/api\/teaching\/me\/placement\/shown$/);
    expect(sent.method).toBe('POST');
    expect(JSON.parse(sent.body)).toEqual({ request_id: expect.stringMatching(/.{8,}/), receipt });
  });

  it('is not tried again and says nothing when that fails', async () => {
    for (const status of [403, 422, 500]) {
      answer(status, async () => ({ detail: 'no' }));
      await expect(noteProfileShown(receipt), String(status)).resolves.toBeNull();
    }
    vi.stubGlobal('fetch', vi.fn(async () => { throw new TypeError('Failed to fetch'); }));
    await expect(noteProfileShown(receipt)).resolves.toBeNull();
    expect(fetch).toHaveBeenCalledTimes(1);
  });
});

describe('the learner’s own day', () => {
  it('goes along with the map and the profile, like with the progress', () => {
    expect(mapPath(-480)).toBe('/api/teaching/me/path?tz=-480');
    expect(profilePath(330)).toBe('/api/teaching/me/placement?tz=330');
    expect(progressPath(300)).toBe('/api/teaching/me/progress?tz=300');
    expect(mapPath(NaN)).toBe('/api/teaching/me/path?tz=0');
  });
});
