// The teacher's demo of the Tutor Agent (AgentStudio): pure helpers, tested in
// studio.test.js. The demo runs the student's real page against the sandbox
// (POST /api/teaching/admin/preview): every move replays the whole session from
// nothing on a throwaway database, so undo is "one move fewer" and a different
// choice at step k is the same moves up to k, then another. Also here, for every view a
// teacher reads (TA6.6 H): who decided, and what a next step is called.
import { QUESTION_CHARS } from '../../services/teachingApi';

// What the page sends -> the sandbox's move (the sandbox fills request ids, the
// revision and the instance on screen). `view`: the screen it was pressed on. A lesson's end can
// offer a second suggestion beside the first; the sandbox plays only the first, so that one is no
// move (null), and never quietly the other.
export function moveFromBody(body, view = null) {
  if (!body) return null;
  if (!('action' in body)) {
    if (body.intent === 'challenge') return { do: 'challenge', goal: body.goal };
    if (body.intent === 'placement') return { do: 'placement' };
    if (body.intent === 'lesson') {
      if (body.choice === 'move_on') return { do: 'move_on' };
      if (body.choice === 'suggestion') {
        const first = view?.outcomes?.suggested?.moves?.find(m => m.choice === 'suggestion');
        return first?.card && body.card && first.card !== body.card ? null : { do: 'suggestion' };
      }
      return { do: 'lesson', operation: body.focus?.operation };
    }
    return { do: body.restart ? 'restart' : 'open' };
  }
  const move = { do: body.action };
  if (body.answer) move.answer = body.answer;
  return move;
}

export const askMove = text => ({ do: 'ask', text: String(text || '').trim().slice(0, QUESTION_CHARS) });

const ACTION = {
  open: 'Opened the plan', restart: 'Started a new plan', start: 'Pressed Start', help: 'Asked for help',
  accept: 'Accepted the help', decline: 'Said “I’ll fix it myself”', continue: 'Went on', retry: 'Tried again',
  next: 'Pressed Next', skip: 'Skipped', pause: 'Paused', resume: 'Resumed', finish: 'Finished',
  explain: 'Chose to explain', ask: 'Asked a question', later: 'Came back later', challenge: 'Asked for a check',
  reveal: 'Opened the final hint', solution: 'Opened the whole solution', animate: 'Opened the animation', advance: 'Went on to the next type of question',
  stay: 'Kept practising the same type of question', instead: 'Took the other way on', lesson: 'Opened a lesson',
  placement: 'Opened the questions that find a starting point', map: 'Looked at the learning map',
  profile: 'Read the learning profile', suggestion: 'Followed Mira’s suggestion', move_on: 'Went on to the unit Mira named',
};

// The five units by the id the records use (backend curriculum.UNITS, in its order). The payload
// names a unit by this id alone in three places; studio.test.js holds the list against the map's.
const UNITS = ['front', 'walk', 'sweep', 'two_pointers', 'compose'];
export function unitWords(id) {
  if (id == null) return null;
  const at = UNITS.indexOf(id);
  return at < 0 ? words(id) : 'Unit ' + (at + 1);
}
const words = code => String(code ?? '').split('_').join(' ');

// One move in a teacher's words, for the timeline.
export function moveLabel(move) {
  if (!move) return '';
  if (move.do === 'submit') {
    if (move.pick) return 'Answered “' + move.pick + '”';
    if (move.right !== undefined) return move.right ? (move.order === 'alt' ? 'Answered right (another valid order)' : 'Answered right') : 'Answered wrong';
    if (move.was === 'correct') return 'Answered (own click, right)';
    if (move.was === 'wrong') return 'Answered (own click, wrong)';
    return 'Answered (own click)';
  }
  if (move.do === 'ask') return 'Asked: “' + (move.text || '') + '”';
  if (move.do === 'later') return 'Came back ' + (move.days ?? 1) + ' day' + ((move.days ?? 1) === 1 ? '' : 's') + ' later';
  if (move.do === 'challenge') return 'Asked to check ' + (move.goal || 'a skill');
  if (move.do === 'unit') {
    const unit = unitWords(move.unit) ?? 'a unit';
    if (move.choice === 'quick_check') return 'Asked for a quick check before ' + unit;
    return 'Opened ' + unit + (move.choice === 'start' ? ' from its start' : '') + ', from the map';
  }
  return ACTION[move.do] ?? move.do;
}

// Comparing planners (TA6.5 section 9). The original moves after a replay: the accepted
// ones (an answer, an own click or a script's pick, comes back bound to the board it was
// given on) and the rest as they were sent. Another planner replays these; going back to the first one replays them all.
export function keepTrajectory(sent, accepted) {
  return [...(accepted ?? []), ...(sent ?? []).slice((accepted ?? []).length)];
}

// Where a replay left the original moves, in the teacher's words (the server's reason).
export function branchNotice(branch, total) {
  if (!branch) return null;
  return `The original moves fit up to move ${branch.index} of ${total}. `
    + `Move ${branch.index + 1} (${moveLabel(branch.move)}): ${branch.why}`;
}

// What the demo says while the moves on screen are not the teacher's own (TA6.5 section
// 9): where a replay of them under another planner stopped, or that it is one (and went
// on with the move offered where it stopped). The way back stays: going back to the first
// planner replays all of the original moves.
export function originNotice(branch, origin, planner, continued = false) {
  if (!origin) return null;
  if (branch) return branchNotice(branch, origin.moves.length);
  if (origin.planner === planner) return null;
  return `The original ${origin.moves.length} moves were made under another planner; here they are replayed `
    + `under this one, as far as they fit${continued ? ', then the move offered where they stopped' : ''}.`;
}

// The screen after a replay: the last step that went through.
export function lastView(steps) {
  return lastOk(steps)?.view ?? null;
}
const lastOk = steps => (steps ?? []).findLast(s => s.ok) ?? null;

/** What the student has in front of them after a replay on the path (TA6.6 H): the map or the
 * profile (`page`, in a few lines), the short questions just over (`placed`: the app goes on to
 * another page by itself, which here would be a move nobody made), or a real page and which one. */
export function onScreen(steps) {
  const last = lastOk(steps);
  if (!last) return { kind: null };
  if (last.page) return { kind: 'page', page: last.page };
  const { view } = last;
  if (!view?.run_id) return { kind: null };
  if (view.placement && !view.lesson) {
    return view.screen === 'placed' ? { kind: 'placed', view, skipped: view.placement.exit?.reason === 'skipped' } : { kind: 'placement', view };
  }
  return { kind: view.lesson ? 'lesson' : 'plan', view };
}

/** What can be played from the map or the profile: two buttons that would play the same move are
 * one here, under the first one's name. */
export const playable = page => (page?.moves ?? []).filter((m, i, all) =>
  all.findIndex(x => JSON.stringify(x.move) === JSON.stringify(m.move)) === i);

/** The buttons on the student's map that this demo has no move of its own for: they are named, never left out. */
export const unplayed = page => (page?.buttons ?? []).filter(label => !playable(page).some(m => m.label === label));

// ── who decided ──────────────────────────────────────────────────────────────────────
// Kept apart in every view a teacher reads: a badge in words, never a colour alone. A simulated
// choice (a fake model's, the demo's stand-in's) is never called a model's, and what only stood in
// the log never looks like what ran.
export const SOURCES = {
  live: { badge: 'Real model', who: 'the real model' },
  fake: { badge: 'Fake model', who: 'a fake model (no real call)' },
  stand_in: { badge: 'Stand-in, no model', who: 'the demo’s stand-in (no model)' },
  unrecorded: { badge: 'Model, which kind not on record', who: 'a model (real or fake is not on record)' },
  fallback: { badge: 'Rule, as fallback', who: 'the rule, in the planner’s place' },
  shadow: { badge: 'Shadow, did not act', who: 'nobody here: a shadow proposal is only logged' },
  rule: { badge: 'Rule', who: 'the rule' },
  learner: { badge: 'The learner chose', who: 'the learner' },
  waiting: { badge: 'Not decided yet', who: 'nobody yet' },
  stale: { badge: 'Nothing ran', who: 'nobody: the student moved first' },
};

/** A decision's source, as the server names it. A row from before it was kept says who ran it. */
export function sourceOf(d) {
  const named = d?.source ?? d?.record?.audit?.source;
  if (named) return named;
  if (d?.mode === 'shadow' || /^shadow/.test(d?.status ?? '')) return 'shadow';
  if (['requested', 'calling', 'prepared'].includes(d?.status)) return 'waiting';
  if (d?.status === 'stale') return 'stale';
  if (d?.executor === 'agent') return 'unrecorded';
  if (d?.executor === 'learner') return 'learner';
  return d?.fallback || d?.status === 'superseded' ? 'fallback' : 'rule';
}

export const sourceBadge = source => SOURCES[source]?.badge ?? (words(source) || 'Not on record');
export const whoDecided = source => SOURCES[source]?.who ?? 'not on record';

/** Who made a proposal, whether or not it ran. Only a call the real client answered is the real
 * model's; without a client and a model on record it was the demo's stand-in. */
export function proposerOf({ client, model } = {}) {
  if (client === 'anthropic') return SOURCES.live.who;
  if (client) return SOURCES.fake.who;
  return model ? SOURCES.unrecorded.who : SOURCES.stand_in.who;
}
export const capital = text => (text ? text[0].toUpperCase() + text.slice(1) : '');

// A decision row's tone: what the teacher should notice first. A shadow row did nothing, so
// nothing in it is a fallback or a refusal of something that would have run.
export function decisionTone(d) {
  const source = sourceOf(d);
  if (['shadow', 'waiting', 'stale'].includes(source)) return source;
  if (d.fallback) return 'fallback';
  if (d.model_proposed && d.allowed === false) return 'refused';
  if (source === 'unrecorded') return 'agent';
  return source;
}

/** What a decision answered, in words. The first of the short questions is no plan's start. */
export function triggerWords({ trigger, did } = {}) {
  if (trigger === 'start' && /^diagnose /.test(did ?? '')) return 'The short questions began';
  return TRIGGER[trigger] ?? capital(words(trigger));
}
const TRIGGER = {
  start: 'The plan started', item_done: 'An exercise was finished', wrong_answer: 'A wrong answer',
  probe_answered: 'A prediction was answered', guided_answered: 'A side task was answered', demo_done: 'A demo was watched',
  help: 'Help was asked for', question: 'A question was typed', placement_answer: 'A short question was answered',
  placement_done: 'The short questions were over', return: 'Back on the learning map',
  chosen: 'The learner opened this exercise from the map', instead: 'The learner took the other way on',
};

// ── a next step in words ─────────────────────────────────────────────────────────────

/** The twelve skills in the learner's own words (backend skill_words). A decision's one-line
 * summary names a skill by its id alone; studio.test.js holds these against the path's names. */
export const SKILLS = {
  KC01: 'Reading where an arrow leads', KC02: 'Moving a pointer along an arrow', KC03: 'Moving a pointer or changing an arrow',
  KC04: 'Making a new node', KC05: 'Walking along a list', KC06: 'Choosing where to stop',
  KC07: 'Keeping a way to reach the rest of the list', KC08: 'Linking a new node in', KC09: 'Taking a node out and deleting it',
  KC10: 'Handling the smallest lists', KC11: 'Following two pointers', KC12: 'Keeping every node in the right list',
};
export const FOR = {
  continue: 'Go on with the unit', practice: 'Practise one idea', check: 'A check without hints',
  review: 'Keep it for a later day', move_on: 'Go to the next unit',
};
const NEXT = /^(continue|practice|check|review|move_on): (.+)$/;
const named = text => text.replace(/\bKC\d\d\b/g, id => (SKILLS[id] ? `“${SKILLS[id]}” (${id})` : id));

/** Is this decision about what comes next (TA6.6: on the map, or a card inside a lesson)? */
export const aboutNext = d => d?.kind === 'path' || (d?.kind === 'between' && [d.did, d.rule_would, d.model_proposed].some(x => NEXT.test(x ?? '')));

// An action that stands alone, without the words it said.
const ALONE = { feedback: 'Mira said what was wrong with that choice', hint: 'The step’s hint', back: 'Back to the exercise' };

/** What a decision did, or was to do, for a teacher: a next step by what it is for, any other line
 * as the server wrote it. */
export function didWords(text) {
  if (!text) return null;
  const [, what, rest] = NEXT.exec(text) ?? [];
  if (what) return `${FOR[what]}: ${named(rest.replace(/ is kept for later$/, '')).replace(/, with(out)? hints$/, (_, out) => (out ? '' : ', with hints'))}`;
  const [, question] = /^diagnose (.+)$/.exec(text) ?? [];
  return question ? `A short question, no marks: “${question}”` : ALONE[text] ?? text;
}

// The admin's live list: the newest first, the last `n` unless all are asked for.
export function latestFirst(decisions, n = 12, all = false) {
  const list = [...(decisions ?? [])].reverse();
  return all ? list : list.slice(0, n);
}

// The sandbox behind the student's page (transport.js): a move replays everything
// with that move added; only a move that went through is kept (`commit`). A refused
// move is a 409 for the page, which then re-reads the last screen.
export function sandboxTransport({ moves, steps, progress, replay, commit }) {
  async function play(move) {
    const out = await replay([...moves(), move]);
    const last = out.steps.at(-1);
    if (!last || !last.ok) {
      const err = new Error(last?.refused || 'That is not possible on this screen.');
      err.status = 409;
      throw err;
    }
    commit(out);
    return last;
  }
  return {
    async sendMove(runId, body) {
      const move = moveFromBody(body, lastView(steps()));
      if (!move) {
        const detail = 'The demo can play Mira’s first suggestion only, not the second button beside it. A student can press both.';
        throw Object.assign(new Error(detail), { status: 409, data: { detail } });
      }
      return (await play(move)).view;
    },
    async readRun() {
      return lastView(steps());
    },
    async askTeacher(runId, body) {
      const last = await play(askMove(body.text));
      return { reply: last.reply, view: last.view };
    },
    confirmShown: async () => ({}),          // the sandbox confirms what is on screen itself
    confirmMilestone: async () => ({}),
    readProgress: async () => progress?.() ?? null,     // the sandbox student's own page
  };
}
