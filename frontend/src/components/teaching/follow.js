import { endsBy } from '../../services/teachingApi';

// What Mira suggests next can take a moment (TA6.6 E: Group B's planner chooses it). The page
// is usable all along and reads again until the server has stopped waiting, which it does by
// itself after a while. No React here: the lesson's hook and the learning map start these, and
// both can be tested without a browser.

// About 35 seconds of reading at the pace below, longer than the server lets a page wait.
export const LOOKS = 16;
const SLOWEST_MS = 3000;
const REFUSED = [401, 403, 404];

/**
 * Reads the same thing again until it has settled. Returns a stop.
 *
 * `read(signal)`. `got(page)`: an answer; true when nothing more is awaited. `over(err)`: no more
 * reading: the server refused (`err`), or it still waits after all the tries (null). `held()`: a
 * move of the learner's is on its way. Nothing is read then, and an answer that comes in between is
 * left out: it can be from before the move. A page nobody looks at (`doc.hidden`) reads nothing
 * and uses up no try; it goes on when it is seen again.
 */
export function keepLooking({ read, got, over, held = () => false, retryMs = 600, first = null, tries = LOOKS,
  doc = globalThis.document }) {
  const controller = new AbortController();
  const { signal } = controller;
  let timer = null, asleep = false, left = tries;
  let pace = Math.min(Math.max(Number(retryMs) || 600, 300), 5000);

  const plan = ms => { timer = setTimeout(look, ms); };
  const seen = () => { if (asleep && !doc.hidden) { asleep = false; look(); } };
  function stop() {
    controller.abort();
    clearTimeout(timer);
    doc?.removeEventListener('visibilitychange', seen);
  }

  async function look() {
    if (doc?.hidden) { asleep = true; return; }
    if (held()) { plan(pace); return; }
    left -= 1;
    try {
      const page = await read(endsBy(signal, 10000));
      if (signal.aborted) return;
      if (!held() && got(page)) { stop(); return; }
    } catch (err) {
      if (signal.aborted) return;
      if (REFUSED.includes(err.status)) { stop(); over(err); return; }
    }
    if (left <= 0) { stop(); over(null); return; }
    pace = Math.max(pace, Math.min(pace * 1.25, SLOWEST_MS));
    plan(pace);
  }

  doc?.addEventListener('visibilitychange', seen);
  plan(first ?? pace);
  return stop;
}

/**
 * The learning map, read once and then for as long as it says that Mira is still choosing
 * (`path.next`). When it says nobody was asked for the answers there are now (`ask`), she is asked,
 * once while the page is open (`asked`, a ref that outlives this reading), and the map is read again,
 * whether or not the question reached her. Until then it suggests nothing, and every unit can be opened.
 *
 * `read(signal, asked)`. `show(page)`: draw it. `lost(err)`: this reading came to nothing (null: she never answered).
 * `held()` as above. Returns a stop.
 */
export function followMap({ read, ask, asked, show, lost, held, doc = globalThis.document }) {
  const controller = new AbortController();
  const { signal } = controller;
  let looking = null;

  function look(page, first = null) {
    looking = keepLooking({
      read: s => read(s, asked.current), held, doc, first, retryMs: page.next?.retry_after_ms,
      got: next => {
        if (next.next?.waiting) return false;
        show(next);
        return true;
      },
      over: lost,
    });
  }

  read(endsBy(signal, 20000), asked.current).then(async page => {
    if (signal.aborted) return;
    show(page);
    if (page.next?.ask && !asked.current) {
      asked.current = true;
      await ask(endsBy(signal, 20000)).catch(() => null);
      if (!signal.aborted) look(page, 0);
    } else if (page.next?.waiting) look(page);
  }).catch(err => { if (!signal.aborted) lost(err); });

  return () => {
    controller.abort();
    looking?.();
  };
}
