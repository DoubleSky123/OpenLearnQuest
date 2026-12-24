import { useEffect, useMemo, useReducer, useRef } from 'react';
import { actionBody, askBody, openBody, seenBody, shownBody } from '../../services/teachingApi';
import { shownId } from './presentation';
import { RECOVER_AFTER_MS, STOP_AFTER_MS, initRun, newerView, phase, recoverAfterMs, runReducer, selection } from './runState';
import { useTransport } from './transport';

// Confirm what the page showed once it was actually visible: an item or a help
// (POST /shown) or a milestone card (its own receipt). Every retry sends the same
// body (the same request id); a confirmed id is never sent again. Receipts do not
// advance the run and must never overwrite a later view.
function useConfirmVisible(run, id, element, how) {
  const receipts = useRef(new Map());
  useEffect(() => {
    if (!run || !id) return;
    const records = receipts.current;
    const target = element.current;
    if (!target || records.get(id) === true) return;
    let inView = false;
    let retryTimer;
    const controller = new AbortController();
    const body = records.get(id) || how.body(id);
    records.set(id, body);
    let sending = false;
    async function confirm() {
      if (!inView || document.hidden || sending || records.get(id) === true) return;
      sending = true;
      try {
        await how.send(run, id, body, AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]));
        records.set(id, true);
      } catch (err) {
        if (!controller.signal.aborted && (!err.status || err.status >= 500)) {
          retryTimer = setTimeout(confirm, 2000);
        }
      } finally {
        sending = false;
      }
    }
    const observer = new IntersectionObserver(([entry]) => {
      inView = entry.isIntersecting;
      if (inView) confirm();
    });
    observer.observe(target);
    document.addEventListener('visibilitychange', confirm);
    return () => {
      controller.abort();
      observer.disconnect();
      clearTimeout(retryTimer);
      document.removeEventListener('visibilitychange', confirm);
    };
  }, [run, id, element, how]);
}

// One thing the page showed (an item, or a help: Mira's line, the animation, the final
// hint), confirmed once `element` was visible. The lesson page confirms several at once,
// each with its own element; `id` null = nothing to confirm now.
export function useConfirmShown(run, id, element) {
  const { confirmShown } = useTransport();
  const how = useMemo(() => ({ body: id => shownBody(id), send: (r, id, body, signal) => confirmShown(r, body, signal) }),
    [confirmShown]);
  useConfirmVisible(run, id, element, how);
}

export function useShown(view, element) {
  useConfirmShown(view.run_id, shownId(view), element);
}

export function useMilestoneSeen(run, eventId, element) {
  const { confirmMilestone } = useTransport();
  const how = useMemo(() => ({ body: () => seenBody(), send: (r, id, body, signal) => confirmMilestone(r, id, body, signal) }),
    [confirmMilestone]);
  useConfirmVisible(run, eventId, element, how);
}

// While the teacher is still deciding (a 202, `pending`), the page re-reads the run
// and, past recoverAfterMs (runState.js), opens it again so the rule decides. The
// student can act all along: a move cancels the decision.
export { RECOVER_AFTER_MS, STOP_AFTER_MS };

export { newerView };

// The page's run: the state lives in runReducer (runState.js); this hook only sends
// and reads. One request at a time (the ref closes the gap between two clicks in one
// tick, before the reducer has seen the first).
export function useTeachingRun(initialView) {
  const { sendMove, readRun, askTeacher } = useTransport();
  const [state, send] = useReducer(runReducer, initialView, initRun);
  const { view, problem } = state;
  const answer = selection(state);
  const busy = !!state.sending;
  const inFlight = useRef(null);
  const waitStart = useRef(null);
  const run = view.run_id;
  const setAnswer = value => send({ type: 'select', answer: value });
  useEffect(() => () => inFlight.current?.abort(), []);

  const waiting = view.pending && view.status === 'active' ? view.revision : null;
  const retryMs = Math.min(Math.max(view.pending?.retry_after_ms ?? 600, 300), 5000);
  const recoverMs = recoverAfterMs(view.pending);
  const blocked = !!problem?.blocked;
  useEffect(() => {
    if (waiting === null || blocked) return;
    if (waitStart.current?.revision !== waiting) waitStart.current = { revision: waiting, at: Date.now() };
    const started = waitStart.current.at;
    const controller = new AbortController();
    let timer;
    async function poll() {
      if (inFlight.current) {                         // a move is on its way: its answer decides
        timer = setTimeout(poll, retryMs);
        return;
      }
      const waited = Date.now() - started;
      if (waited > STOP_AFTER_MS) return;
      try {
        const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(10000)]);
        const updated = waited > recoverMs ? await sendMove(null, openBody(), signal) : await readRun(run, signal);
        if (controller.signal.aborted) return;
        if (updated.run_id === run && (updated.revision > waiting || !updated.pending)) {
          send({ type: 'polled', view: updated, waiting });
          return;
        }
      } catch (err) {
        if (controller.signal.aborted || [401, 403, 404].includes(err.status)) return;
      }
      timer = setTimeout(poll, waited > recoverMs ? 2000 : retryMs);
    }
    timer = setTimeout(poll, retryMs);
    return () => {
      controller.abort();
      clearTimeout(timer);
    };
  }, [run, waiting, retryMs, recoverMs, blocked, sendMove, readRun]);

  async function dispatch(body) {
    if (inFlight.current || blocked) return;
    const controller = new AbortController();
    inFlight.current = controller;
    send({ type: 'send', body });
    try {
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(25000)]);
      try {
        const updated = body ? await sendMove(run, body, signal) : await readRun(run, signal);
        if (!controller.signal.aborted) send({ type: 'received', body, view: updated });
      } catch (err) {
        if (controller.signal.aborted) return;
        if ([409, 422].includes(err.status)) {
          send({ type: 'rejected', status: err.status, view: await readRun(run, signal) });
        } else if ([401, 403, 404].includes(err.status)) {
          send({ type: 'blocked' });
        } else {
          send({ type: 'failed', body });
        }
      }
    } catch (err) {                                 // the re-read after a 409 / 422 failed too
      if (controller.signal.aborted) return;
      send([401, 403, 404].includes(err.status) ? { type: 'blocked' } : { type: 'failed', body });
    } finally {
      inFlight.current = null;
    }
  }

  // returns when the move has its answer (a page that leaves right after can wait for it)
  function act(action, selected) {
    if (busy || problem?.blocked || problem?.retryBody !== undefined || !view.actions.includes(action)) return undefined;
    return dispatch(actionBody(view, action, selected));
  }

  // A question typed to the teacher: the reply, or null. Help on a practice item
  // comes back as a new screen (the same help as the button); anything else leaves
  // the screen as it is.
  async function ask(text) {
    if (inFlight.current || busy || problem?.blocked || !text.trim()) return null;
    const controller = new AbortController();
    inFlight.current = controller;
    send({ type: 'send', kind: 'ask' });
    try {
      const signal = AbortSignal.any([controller.signal, AbortSignal.timeout(15000)]);
      const out = await askTeacher(run, askBody(view, text), signal);
      if (controller.signal.aborted) return null;
      send({ type: 'asked', view: out.view });
      // Group B answers in Mira's next turn (`in_turn`): the page waits for it as for any decision
      if (out.reply?.in_turn) return { ...out.reply, revision: out.view?.revision ?? null };
      return out.reply?.text ? out.reply : null;
    } catch (err) {
      if (controller.signal.aborted) return null;
      if (err.status === 409) {
        let fresh = null;
        try {
          fresh = await readRun(run, controller.signal);
        } catch { /* the next move reads the run again */ }
        send({ type: 'asked', view: fresh });
        return { class: 'stale', text: 'This step changed in the meantime. Here is where you are now: ask again if you like.' };
      }
      if ([401, 403, 404].includes(err.status)) {
        send({ type: 'blocked' });
        return null;
      }
      send({ type: 'settled' });
      return { class: 'error', text: 'I couldn’t read that question just now. Try again in a moment.' };
    } finally {
      inFlight.current = null;
    }
  }

  const shown = problem && {
    message: problem.message, blocked: problem.blocked,
    retry: problem.retryBody !== undefined ? () => dispatch(problem.retryBody) : undefined,
  };
  return { view, answer, setAnswer, act, ask, busy, problem: shown, phase: phase(state) };
}
