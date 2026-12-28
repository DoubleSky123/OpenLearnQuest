// The Tutor Agent page's state as a pure reducer (design doc 8.2): the view on screen,
// the student's unsent selection, the one request on its way and what went wrong.
// useTeachingRun does the I/O and nothing else; every change of state is here, so it
// can be tested without a browser.
//
// Rules the reducer keeps:
// - a view is never replaced by an older one of the same run (a slow read, a poll or
//   a resent move that lands after a newer answer);
// - one request at a time: a second send while one is on its way changes nothing;
// - a failed move keeps its body, so "Retry" sends the same request id (the server
//   answers a resend with the stored response: never a second move);
// - the unsent selection belongs to one item and screen: a new one starts empty.

import { SIGNED_OUT } from './learningPath';

// While the teacher is still deciding (a 202, `pending`), the page re-reads the run.
// The server gives the planner 6 s; after that, opening the run again lets the rule
// decide in its place. Mira writing her own line on a lesson question gets longer
// (`pending.wait_ms`: the time left before the server's deadline): the page waits
// that long plus a second, so its reopen lands after the deadline, not before.
export const RECOVER_AFTER_MS = 7000;
export const STOP_AFTER_MS = 30000;

export function recoverAfterMs(pending) {
  const wait = Number(pending?.wait_ms);
  if (pending?.wait_ms == null || !Number.isFinite(wait)) return RECOVER_AFTER_MS;
  return Math.min(Math.max(RECOVER_AFTER_MS, wait + 1000), STOP_AFTER_MS - 5000);
}

export function newerView(current, updated) {
  return updated.run_id === current.run_id && updated.revision < current.revision ? current : updated;
}

/**
 * What of this screen is still to come: Mira's advice on a finished question, or her suggestion at
 * the end of a lesson, while Group B's planner chooses it (TA6.6 E). Null when nothing is. Unlike
 * `pending` it holds no move back, and its answer comes at the same revision.
 */
export function choosing(view) {
  const next = view.screen === 'result' ? view.advice
    : ['summary', 'ended'].includes(view.screen) ? view.outcomes?.suggested : null;
  return next?.waiting ? next : null;
}

/** The same screen once nobody waits any more: no advice, and every way on it had. */
function without(view) {
  if (view.screen === 'result') return { ...view, advice: { waiting: false, kind: null } };
  const { suggested } = view.outcomes;
  return { ...view, outcomes: { ...view.outcomes, suggested: { title: suggested.title, waiting: false, text: null, moves: [] } } };
}

export function placeOf(view) {
  return [view.run_id, view.task?.instance_id ?? '', view.screen].join('/');
}

export function initRun(view) {
  return { view, draft: { place: placeOf(view), answer: null }, sending: null, problem: null };
}

// blocked | submitting | done | pending | paused | ready
export function phase(state) {
  const { view } = state;
  if (state.problem?.blocked) return 'blocked';
  if (state.sending) return 'submitting';
  if (view.status === 'ended' || ['summary', 'ended'].includes(view.screen)) return 'done';
  if (view.pending && view.status === 'active') return 'pending';
  if (view.screen === 'paused') return 'paused';
  return 'ready';
}

export function selection(state) {
  return state.draft.place === placeOf(state.view) ? state.draft.answer : null;
}

export const MESSAGES = {
  409: 'Another window updated this activity. Here is the latest step.',
  422: 'That action was not accepted. Check the current step and try again.',
  failed: 'We couldn’t confirm that step. Your selection is still here.',
  blocked: 'Practice is no longer available. Return to the learning path.',
};

// After a move the selection is spent, except a wrong order: it stays on the board to
// be rearranged.
function clearsSelection(body, view) {
  if (['next', 'skip', 'finish'].includes(body?.action)) return true;
  if (body?.action !== 'submit') return false;
  return !(body.answer?.kind === 'order' && view.result?.outcome === 'wrong');
}

function sameRun(state, view) {
  return !!view && view.run_id === state.view.run_id;
}

export function runReducer(state, event) {
  switch (event.type) {
    case 'select':
      return { ...state, draft: { place: placeOf(state.view), answer: event.answer } };

    case 'send':                                    // a move (or a question) leaves the page
      if (state.sending || state.problem?.blocked) return state;
      return { ...state, sending: { kind: event.kind ?? 'move', body: event.body ?? null },
        problem: event.kind === 'ask' ? state.problem : null };

    case 'received': {                              // the answer to a move (200 or 202)
      if (!sameRun(state, event.view)) return { ...state, sending: null };
      const view = newerView(state.view, event.view);
      const draft = view === event.view && clearsSelection(event.body, view)
        ? { place: placeOf(view), answer: null } : state.draft;
      return { ...state, view, draft, sending: null };
    }

    case 'rejected': {                              // 409 / 422: the latest screen instead
      const view = sameRun(state, event.view) ? newerView(state.view, event.view) : state.view;
      return { ...state, view, sending: null, draft: { place: placeOf(view), answer: null },
        problem: { message: MESSAGES[event.status] ?? MESSAGES[422] } };
    }

    case 'failed':                                  // no answer: keep the selection and the body
      return { ...state, sending: null, problem: { message: MESSAGES.failed, retryBody: event.body ?? null } };

    case 'blocked':                                 // 401 / 403 / 404: nothing more to do here
      return { ...state, sending: null, problem: { blocked: true, status: event.status, message: event.status === 401 ? SIGNED_OUT : MESSAGES.blocked } };

    case 'polled':                                  // a re-read while the teacher was deciding
      if (!sameRun(state, event.view)) return state;
      if (!(event.view.revision > event.waiting || !event.view.pending)) return state;
      return { ...state, view: newerView(state.view, event.view) };

    case 'watched': {                               // a re-read while Mira was choosing what comes next
      // never while a move is on its way: its answer decides. And never an older one.
      if (state.sending || !sameRun(state, event.view)) return state;
      const view = newerView(state.view, event.view);
      const nothingNew = view.revision === state.view.revision && choosing(view) && choosing(state.view);
      return view === state.view || nothingNew ? state : { ...state, view };
    }

    case 'let_go':                                  // it never came: the screen goes on without it
      return choosing(state.view) && state.view.revision === event.revision
        ? { ...state, view: without(state.view) } : state;

    case 'asked':                                   // a question's answer (and maybe a new screen)
      return { ...state, sending: null,
        view: sameRun(state, event.view) ? newerView(state.view, event.view) : state.view };

    case 'settled':                                 // a request ended with nothing to show
      return { ...state, sending: null };

    default:
      return state;
  }
}
