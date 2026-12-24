import { moveId as requestId, request } from './api';

const root = '/api/teaching';
const path = id => root + '/runs/' + encodeURIComponent(id);
// The server refuses these without the instance on screen (orchestrator.NEEDS_INSTANCE;
// lesson.test.js compares the two through the exported lesson views). On the first
// screen nothing is on screen yet: the first lesson's warm-up (TA6.5 phase D) offers its
// example (help) and skip there, and those name no instance.
export const NEEDS_INSTANCE = new Set(['submit', 'help', 'accept', 'decline', 'skip', 'reveal', 'animate']);
const needsInstance = NEEDS_INSTANCE;

export function actionBody(view, action, answer) {
  if (!view.actions.includes(action)) throw new Error('This action is no longer available.');
  const body = { request_id: requestId(), revision: view.revision, action };
  if (needsInstance.has(action) && view.screen !== 'welcome') body.instance_id = view.task.instance_id;
  if (action === 'submit') body.answer = answer;
  return body;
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
// The page's own offset from UTC (minutes, as Date gives it): the progress view's days are the student's.
export const progressPath = (offset = new Date().getTimezoneOffset()) =>
  `${root}/me/progress?tz=${Number.isFinite(offset) ? Math.round(offset) : 0}`;
export const readProgress = signal => request('GET', progressPath(), undefined, signal);
export const readRun = (id, signal) => request('GET', path(id), undefined, signal);
export const openBody = () => ({ request_id: requestId(), module_id: 'singly', restart: false });
// Check one skill now: the server ends the current plan and plans the check.
export const challengeBody = goal => ({ ...openBody(), intent: 'challenge', goal });
// A unit card of the regular game (TA6.5): the lesson for the unit this operation belongs to
// (the same unit's lesson resumes; another unit's ends the active one).
export const lessonBody = operation => ({ ...openBody(), intent: 'lesson', focus: { operation } });
export const shownBody = id => ({ request_id: requestId(), shown_id: id });
export const confirmShown = (id, body, signal) => request('POST', path(id) + '/shown', body, signal);

// A question typed to the teacher. The server classifies it and never stores the text;
// a request for help on a practice item is the same help as the button (a move).
export function askBody(view, text) {
  const body = { request_id: requestId(), revision: view.revision, text: text.trim().slice(0, 300) };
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
// The demo sandbox: scripted students, the planners, and a replay of moves (nothing real).
export const adminSandbox = signal => request('GET', root + '/admin/sandbox', undefined, signal);
// The switches as the server runs them (entry, model, policy) and whether there are records to read.
export const adminTeachingStatus = signal => request('GET', root + '/admin/status', undefined, signal);
export const adminPreview = (body, signal) => request('POST', root + '/admin/preview', body, signal);
