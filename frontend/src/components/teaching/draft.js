// What a learner is writing to Mira (GameMira's box): { key, text }. It belongs to the step of the
// board it was begun on (`key`), whatever she says or thinks about meanwhile. A question that did not
// get through comes back without a step: the board can have moved on while it was on its way.

export const draftOn = (draft, key) => (draft.key === key || draft.key === null ? draft.text : '');

/** The question back in the box, unless something else was written since. */
export const putBack = (draft, text) => (draft.text ? draft : { key: null, text });

// the page's own answers to a question that did not get through (useTeachingRun.ask)
const UNSENT = new Set(['error', 'stale', 'blocked', 'busy']);
export const notSent = reply => UNSENT.has(reply?.class);
