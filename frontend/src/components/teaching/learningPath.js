import { lessonBody, placementBody } from '../../services/teachingApi';

// The learning map's logic without a browser (TA6.6 D): what its cards say, and what
// happens when a unit or the placement is opened from it. What is suggested, checked, open
// or done, and every sentence about the learner, is the payload's (GET /me/path): nothing
// here derives one of them from another.

/** "2026-12-25" in words. It is the learner's own day already (the request says the zone). */
export function longDate(day) {
  const [, y, m, d] = /^(\d{4})-(\d{2})-(\d{2})$/.exec(day ?? '') ?? [];
  return y ? new Date(+y, m - 1, +d).toLocaleDateString('en-US', { year: 'numeric', month: 'long', day: 'numeric' }) : '';
}

export const unitName = u => `Unit ${u.number} · ${u.title}`;

/**
 * The card under Mira: what stays when her bubble has faded. It is about whatever her first
 * move opens: the work left open, the suggested unit and why, or a unit already begun (how
 * far it is, once something in it is done: "0 of 4 done" after two right answers would read
 * like lost work). Null when that move opens none of them (a first visit, "Choose a unit"):
 * the card then holds her title over the moves.
 */
export function nextCard({ mira, unfinished, suggestion, units }) {
  const first = mira.moves[0];
  if (unfinished && unfinished.kind === first?.do && (first.do !== 'lesson' || unfinished.operation === first.operation)) {
    return { tag: 'Under way', title: unfinished.number ? unitName(unfinished) : 'Finding your starting point', text: unfinished.text };
  }
  if (first?.do !== 'lesson') return null;
  if (suggestion?.operation === first.operation) {
    return { tag: 'Suggested', title: unitName(suggestion), ...exerciseOf(suggestion), text: suggestion.reason,
      ...(suggestion.note ? { note: suggestion.note } : {}) };
  }
  const unit = units.find(u => u.operations.some(o => o.operation === first.operation));
  return unit ? { tag: null, title: unitName(unit), text: unit.progress.done > 0 ? unit.progress.text : null } : null;
}

/** The suggested exercise by name, unless the reason beside it names it already: { activity }, and
 * `check` when it is one question without hints, which practises nothing. */
export function exerciseOf({ activity, reason, kind }) {
  return { activity: activity && !reason?.includes(activity) ? activity : null, ...(kind === 'check' ? { check: true } : {}) };
}

/** What Mira says in her bubble. The card under her holds the end of her message (the reason,
 * how far the work is): the bubble leaves that part to it, so nothing stands there twice. */
export function bubbleText({ mira }, card) {
  const held = card?.text;
  return held && mira.text.endsWith(held) ? mira.text.slice(0, -held.length).trim() : mira.text;
}

/** The small link to the placement: only when none of Mira's moves leads there already. */
export function placementLink({ placement, mira }) {
  return placement && !mira.moves.some(m => m.do === 'placement') ? placement : null;
}

/** The old cards (Competitive): the unit to finish before the one at `i` opens. It opens once
 * every unit before it is done, so this is the nearest that is not, as on the map (its
 * `locked_text`). In the course's order that is the one just before. On the open map a later
 * unit can be done first, and the card must not ask for one that is done. */
export const finishFirst = (units, i) => units.slice(0, i).findLast(u => !u.mastered) ?? units[i - 1];

// Mira says a message once per visit: a learner who looks at the profile and comes back finds
// her quiet, and a tap shows the message again. The key is the server's and says nothing
// itself (same key, same message). Kept in memory only: once the page is loaded again she
// speaks again.
const heard = new Set();
const heardId = (learner, key) => `${learner} ${key}`;
export const wasHeard = (learner, key) => heard.has(heardId(learner, key));
export const nowHeard = (learner, key) => { heard.add(heardId(learner, key)); };

// ── opening a unit, or the placement ─────────────────────────────────────────────────

/** A move as a request. `begin`: the placement's own first move, sent right after it.
 * `receipt`: the one of the map it was pressed on (an older one can still be open in another
 * window); no other page has one. A move can say which way in it is and what it opens with
 * (`choice`, `card`): both go along as they came. */
export function stepOf(move, receipt = null) {
  return move.do === 'placement' ? { body: placementBody(move.operation), begin: move.begin }
    : { body: lessonBody(move.operation, receipt, move) };
}

/** A move by what it does, not by its place: her suggestion can change while the page is open, and
 * the button that stays keeps the focus and what was said on it. `at`: where it stands. */
export const moveAt = (at, { do: what, operation, begin, choice, card }) =>
  [at, what, operation, begin, choice, card].filter(Boolean).join(':');

/** What the profile suggests as a move: its button names the exercise (`card`, TA6.6 E). Null
 * while a suggestion is only a unit: that one is opened from the map. */
export function startOf(suggestion) {
  if (!suggestion?.card || !suggestion.button) return null;
  return { do: 'lesson', operation: suggestion.operation, label: suggestion.button, choice: 'suggestion', card: suggestion.card };
}

// One request at a time. `at` is the button that was pressed: it says "Opening…", and it is
// where a failure is told and the focus returns. A failure keeps the request, so "Try again"
// sends the same one (the server answers a resend with its first answer). A refusal changed
// nothing on the server: `asks` holds its question and both choices (`asked`: the request it
// is about, whichever choice was tried since), `says` its sentence. A yes can be answered
// with a new question (another window opened something else): it takes the old one's place.
// A suggestion that is gone (TA6.6 E) asks too: `asks.moves` are then the choices.

export const IDLE = { at: null, step: null, sending: false, failed: false, chosen: null, asks: null, asked: null, says: null };

export function openReducer(state, event) {
  switch (event.type) {
    case 'sent':        // from a button of the page (`at`), or from the open dialog (`chosen`)
      return event.chosen != null
        ? { ...state, step: event.step, chosen: event.chosen, sending: true, failed: false }
        : { ...IDLE, at: event.at ?? state.at, step: event.step, sending: true };
    case 'retried':
      return state.failed ? { ...state, sending: true, failed: false } : state;
    case 'went_on':     // the run is open, its first move is next: a retry sends that one
      return { ...state, step: event.step };
    case 'failed':
      return { ...state, sending: false, failed: true };
    case 'asks':
      return { ...IDLE, at: state.at, asks: event.asks, asked: state.step };
    case 'says':
      return { ...IDLE, at: state.at, says: event.says };
    case 'closed':
      return IDLE;
    default:
      return state;
  }
}

/** A press that was not meant for the dialog that has just come up (`shownAt`): the second one
 * of a double click or a double tap on the button behind it. On a phone a choice can stand
 * right there. A key press never is one (`detail` 0). */
export const strayPress = ({ detail, timeStamp }, shownAt) => detail > 1 || (detail > 0 && timeStamp - shownAt < 500);

/** The login has run out. Loading the page again leads to the sign-in. */
export const SIGNED_OUT = 'Your sign-in has ended. Please sign in again.';
const CLOSED = 'Lessons with Mira aren’t open right now.';
const REFUSED = 'This can’t be opened right now.';

/** What an opening that did not go through comes to (an event for openReducer). `forGood`: a
 * yes ends what is under way for good, so staying is the choice that stands out. */
export function refusalOf(err) {
  const { status, code, data } = err ?? {};
  if (status === 409 && code === 'unfinished' && data?.choices?.go) {
    // a unit can be opened again; the questions and a check that close are over
    const forGood = data.unfinished?.kind !== 'lesson';
    return { type: 'asks', asks: { title: data.title, text: data.detail, stay: data.choices.stay ?? null, go: data.choices.go, forGood } };
  }
  if (status === 409 && code === 'changed' && data?.moves?.length) {
    return { type: 'asks', asks: { title: data.title, text: data.detail, moves: data.moves } };
  }
  if (status === 401) return { type: 'says', says: SIGNED_OUT };
  if (status === 403) return { type: 'says', says: CLOSED };
  // a sentence for the learner; a 422 about the request's own shape is a list, and not one
  if (status === 409 || status === 422) return { type: 'says', says: typeof data?.detail === 'string' ? data.detail : REFUSED };
  return { type: 'failed' };
}

/**
 * The first move to send once the placement is open, or null. The map's button was the
 * learner's yes: the same invitation is not shown twice. Only on its first screen; one that
 * was left in the middle is shown as it stands.
 */
export function beginWith(view, begin) {
  return begin && view.placement && view.screen === 'welcome' && view.actions?.includes(begin) ? begin : null;
}

/** The screen an opened run belongs to. A placement that is over leads to its profile, or
 * back to the map when it was skipped (there is none to show). A lesson that is over was
 * closed in another window before this answer came (a request sent again brings the lesson it
 * once opened): the map says what is under way now. */
export function screenOf(view) {
  if (view.lesson || !view.placement) return view.status === 'ended' ? 'path' : 'lesson';
  if (view.screen !== 'placed') return 'placement';
  return view.placement.exit?.reason === 'skipped' ? 'path' : 'profile';
}
