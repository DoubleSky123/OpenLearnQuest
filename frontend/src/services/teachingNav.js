// The browser's history for the new learning path (TA6.6 C, D). Four screens use it: the
// map (`path`), the placement, the learning profile and a lesson opened from the map. Back
// returns to the map, and a refresh comes back to the screen the learner was on. The rest
// of the app keeps no entries: there a refresh lands on the home city, as before.
//
// An entry names its learner, so on a shared computer it opens nothing for the next one.
// It is only a wish: what is really under way is the server's to say (`restoreTo`), and
// coming back never creates anything.

export const LEARNING_SCREENS = new Set(['path', 'placement', 'profile', 'lesson']);

export function navState(user, screen, operation = null) {
  return { olq: { v: 1, user, screen, ...(operation ? { operation } : {}) } };
}

/** This learner's entry in a history state, or null (nothing, another learner's, another shape). */
export function readNav(state, user) {
  const entry = state?.olq;
  return entry?.v === 1 && user != null && entry.user === user && LEARNING_SCREENS.has(entry.screen) ? entry : null;
}

/**
 * Where an entry leads after a refresh or Forward, by the status just read: { screen, run }.
 * `home` = the new map is switched off by now. A lesson or a placement comes back only while
 * the server says it is under way (`run` is read, never opened). A placement that ended
 * meanwhile leads to its profile, one that was skipped has none.
 */
export function restoreTo(entry, status) {
  if (!entry || !status?.open || !status.map) return { screen: 'home' };
  const active = status.active_run;
  if (entry.screen === 'placement' && active?.placement) {
    if (active.placement.status !== 'ended') return { screen: 'placement', run: active.run_id };
    return { screen: status.placement?.exit === 'skipped' ? 'path' : 'profile' };
  }
  if (entry.screen === 'lesson' && active?.lesson) return { screen: 'lesson', run: active.run_id };
  return { screen: entry.screen === 'profile' ? 'profile' : 'path' };
}

/**
 * What a step in the browser's history asks for, by the entry it came to: `restoring` (ask
 * the server what is still there), `screen` (show it), or `forget` (none of these screens is
 * on: nothing moves). `on`: one of them is. `restoring`, when given: an earlier step still
 * waits for that answer. After a refresh (`boot`) the answer decides about every screen, and
 * whether the map is still on. Later only a lesson and a placement need one: Back from a
 * Forward that takes long shows the map at once.
 */
export function stepTo(entry, { restoring = null, on = false }) {
  if (restoring?.boot) return { restoring: entry && { entry, boot: true } };
  if (!restoring && !on) return { forget: true };
  if (entry?.screen === 'lesson' || entry?.screen === 'placement') return { restoring: { entry, boot: false } };
  return { screen: entry?.screen ?? 'path' };
}

// ── the entries themselves (`h`: the browser's history; a stand-in in the tests) ──────

/** This screen is shown: the entry says so. It is the map's own way in, and it corrects an
 * entry that led somewhere else (a placement that had ended leads to its profile). The page
 * starts at its top each time; the browser would scroll before the map has loaded. */
export function markScreen(user, screen, h = window.history) {
  if (readNav(h.state, user)?.screen !== screen) h.replaceState(navState(user, screen), '');
  h.scrollRestoration = 'manual';
}

// Whether this page, since it was loaded, put an entry above the map's. After a refresh it
// cannot know what lies under its entry: when the refresh was pressed while a lesson was
// still opening, Chrome counts wrong, and going back would leave the app.
let above = false;

/** To one of the other three. From the map it gets an entry above the map's, so Back leads
 * there. From one of the three it takes that entry's place (a placement that ended becomes
 * its profile), or Back would lead to a screen that is over. */
export function enter(user, screen, operation = null, h = window.history) {
  const here = readNav(h.state, user);
  if (here && here.screen !== 'path') {
    h.replaceState(navState(user, screen, operation), '');
    return;
  }
  markScreen(user, 'path', h);
  h.pushState(navState(user, screen, operation), '');
  above = true;
}

/** The page's own Back to the map. True: the browser goes back, and its `popstate` shows the
 * map. False: the page shows the map itself, in this entry's place. */
export function leaveForMap(user, h = window.history) {
  const here = readNav(h.state, user);
  if (!above || !here || here.screen === 'path') return false;
  h.back();
  return true;
}

/** Any other screen, a log-out, another learner: nothing here to come back to. */
export function forgetNav(h = window.history) {
  if (!h.state?.olq) return;
  h.replaceState(null, '');
  h.scrollRestoration = 'auto';
}
