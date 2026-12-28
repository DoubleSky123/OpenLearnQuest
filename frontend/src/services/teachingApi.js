import { moveId as requestId, request } from './api';

const root = '/api/teaching';
const path = id => root + '/runs/' + encodeURIComponent(id);
// The server refuses these without the instance on screen (orchestrator.NEEDS_INSTANCE;
// lesson.test.js compares the two through the exported lesson views). On the first
// screen nothing is on screen yet: the first lesson's warm-up (TA6.5 phase D) offers its
// example (help) and skip there, and those name no instance.
export const NEEDS_INSTANCE = new Set(['submit', 'help', 'accept', 'decline', 'skip', 'reveal', 'animate', 'solution']);
const needsInstance = NEEDS_INSTANCE;

export function actionBody(view, action, answer) {
  if (!view.actions.includes(action)) throw new Error('This action is no longer available.');
  const body = { request_id: requestId(), revision: view.revision, action };
  if (needsInstance.has(action) && view.screen !== 'welcome') body.instance_id = view.task.instance_id;
  if (action === 'submit') body.answer = answer;
  return body;
}

/** A signal for one request: it ends with `signal`, or after `ms`, whichever comes first.
 * (AbortSignal.any is missing in Safari before 17.4 and Chrome before 116.) */
export function endsBy(signal, ms) {
  const late = AbortSignal.timeout(ms);
  if (AbortSignal.any) return AbortSignal.any([signal, late]);
  const both = new AbortController();
  for (const one of [signal, late]) {
    if (one.aborted) both.abort(one.reason);
    else one.addEventListener('abort', () => both.abort(one.reason), { once: true });
  }
  return both.signal;
}

// Keep the original body for retries. A replay can be older than the live run.
// A 202 (the teacher is still deciding) comes back like a 200, with `pending`.
export async function sendMove(runId, body, signal) {
  const url = runId ? path(runId) + '/actions' : root + '/runs';
  const view = await request('POST', url, body, signal);
  if (view.replayed && view.current_revision > view.revision) {
    return readRun(view.run_id, signal);
  }
  return view;
}

export const teachingStatus = signal => request('GET', root + '/status', undefined, signal);
// The page's own offset from UTC (minutes, as Date gives it): the days these views name are the student's.
const mine = (view, offset) => `${root}/me/${view}?tz=${Number.isFinite(offset) ? Math.round(offset) : 0}`;
export const progressPath = (offset = new Date().getTimezoneOffset()) => mine('progress', offset);
// The learning map and the learning profile (TA6.6 C, D). Read-only: both are made again on
// every read, and a read opens, issues and records nothing.
export const mapPath = (offset = new Date().getTimezoneOffset()) => mine('path', offset);
export const profilePath = (offset = new Date().getTimezoneOffset()) => mine('placement', offset);
// `asked`: this page asked her already, or tried to (askMap). The map then says what there is to say.
export const readMap = (signal, asked = false) => request('GET', mapPath() + (asked ? '&asked=true' : ''), undefined, signal);
// Back on a map that says nobody was asked for the answers there are now (`next.ask`, TA6.6 E):
// Group B's planner is asked, once. Until then the map suggests nothing. It is read again after it.
export const askMap = signal => request('POST', root + '/me/path/ask', { request_id: requestId() }, signal);
export const readProfile = signal => request('GET', profilePath(), undefined, signal);
// The profile is on screen: what it explains about a missed question is help the learner had,
// and is recorded like any other. `receipt`: the one that came with that very page, which is how
// the server knows what it said. Nobody waits for the answer, and nothing is said without one.
export const noteProfileShown = receipt =>
  request('POST', root + '/me/placement/shown', { request_id: requestId(), receipt }).catch(() => null);
export const readProgress = signal => request('GET', progressPath(), undefined, signal);
export const readRun = (id, signal) => request('GET', path(id), undefined, signal);
export const openBody = () => ({ request_id: requestId(), module_id: 'singly', restart: false });
// Check one skill now: the server ends the current plan and plans the check.
export const challengeBody = goal => ({ ...openBody(), intent: 'challenge', goal });
// A unit card of the regular game (TA6.5): the lesson for the unit this operation belongs to
// (the same unit's lesson resumes; another unit's ends the active one). `receipt`: only from the
// learning map, the one that came with the page on screen. It holds what was suggested there: the
// record of the lesson says whether the learner took it. `choice` and `card` (TA6.6 E-G): which of
// the page's ways in was pressed and the exercise it named, sent as the server gave them. A way in
// that names none sends neither.
export const lessonBody = (operation, receipt = null, { choice, card } = {}) =>
  ({ ...openBody(), intent: 'lesson', focus: { operation }, ...(receipt ? { receipt } : {}),
    ...(choice ? { choice } : {}), ...(card ? { card } : {}) });
// Find a starting point before any unit (TA6.6): the same run becomes the lesson chosen later.
// `operation`: the unit the learner was about to open, a wish the server keeps.
export const placementBody = (operation = null) =>
  ({ ...openBody(), intent: 'placement', ...(operation ? { focus: { operation } } : {}) });
// The learner's yes when opening something would close the work under way (a 409, code
// `unfinished`): the same request with what the server says to send, as a new one.
export const agreedBody = (body, send) => ({ ...body, ...send, request_id: requestId() });
export const shownBody = id => ({ request_id: requestId(), shown_id: id });
// What the learner did with a video: opened it, or says that they watched it. Neither is the same as
// having it on screen, and the record keeps the three apart.
export const videoBody = (id, what) => ({ ...shownBody(id), what });
export const confirmShown = (id, body, signal) => request('POST', path(id) + '/shown', body, signal);

// A question typed to the teacher. The server classifies it and never stores the text;
// a request for help on a practice item is the same help as the button (a move).
export const QUESTION_CHARS = 500;             // as the server takes it (contracts.QUESTION_CHARS)
export function askBody(view, text) {
  const body = { request_id: requestId(), revision: view.revision, text: text.trim().slice(0, QUESTION_CHARS) };
  if (view.task?.instance_id) body.instance_id = view.task.instance_id;
  return body;
}

export async function askTeacher(runId, body, signal) {
  const out = await request('POST', path(runId) + '/questions', body, signal);
  if (out.replayed && out.current_revision > (out.view?.revision ?? -1)) {
    return { ...out, view: await readRun(runId, signal) };
  }
  return out;
}

// A milestone card was on screen: the server does not send it again.
export const seenBody = () => ({ request_id: requestId() });
export const confirmMilestone = (runId, eventId, body, signal) =>
  request('POST', path(runId) + '/milestones/' + encodeURIComponent(eventId) + '/seen', body, signal);

// The teacher's view (admin only): a student's plans and every decision in plain words.
export const adminTeachingRuns = (userId, signal) =>
  request('GET', root + '/admin/students/' + encodeURIComponent(userId) + '/runs', undefined, signal);
export const adminTeachingDecisions = (runId, afterRevision = -1, signal) =>
  request('GET', root + '/admin/runs/' + encodeURIComponent(runId) + '/decisions?after_revision=' + afterRevision,
    undefined, signal);
// One decision in detail (doc 8.3) and one student's judgements, gaps and misconceptions.
export const adminTeachingDecision = (decisionId, signal) =>
  request('GET', root + '/admin/decisions/' + encodeURIComponent(decisionId), undefined, signal);
export const adminTeachingStudent = (userId, signal) =>
  request('GET', root + '/admin/students/' + encodeURIComponent(userId) + '/summary', undefined, signal);
// One student's way so far (TA6.6 H): where the starting point put them, what is known about each
// skill, and every next step with what it rested on and what came of it. Reading it writes nothing.
export const adminTeachingPath = (userId, signal) =>
  request('GET', root + '/admin/students/' + encodeURIComponent(userId) + '/path', undefined, signal);
// The demo sandbox: scripted students, the planners, and a replay of moves (nothing real).
export const adminSandbox = signal => request('GET', root + '/admin/sandbox', undefined, signal);
// The switches as the server runs them (entry, model, policy) and whether there are records to read.
export const adminTeachingStatus = signal => request('GET', root + '/admin/status', undefined, signal);
export const adminPreview = (body, signal) => request('POST', root + '/admin/preview', body, signal);
