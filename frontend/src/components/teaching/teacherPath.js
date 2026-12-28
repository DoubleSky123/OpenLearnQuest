// One student's way through Mira's next steps, for a teacher (TA6.6 Phase H, GET
// /admin/students/{id}/path; the demo's replays carry the same `way`). Pure helpers, tested in
// teacherPath.test.js; TeacherPath.jsx draws it. The facts and their words are the server's
// (teacher_path.py). What is here only names a code, picks what stands in a one-line summary, and
// says "not on record" where the payload holds nothing: a gap is never left out quietly.
import { FOR, SKILLS, capital, unitWords, whoDecided } from './studio';

export const NOT_ON_RECORD = 'not on record';
const spaced = code => String(code).replace(/[_-]/g, ' ');
const said = (table, code) => (code == null ? null : table[code] ?? spaced(code));

/** A time of the record as it was written (UTC), to the minute: "2026-01-05 09:05". */
export const when = at => (at ? String(at).slice(0, 16).replace('T', ' ') : null);

/** From one time to another; the day is said once when it is the same. */
export function span(from, to) {
  const [a, b] = [when(from), when(to)];
  if (!a) return b ? `ended ${b}` : NOT_ON_RECORD;
  if (!b) return `began ${a}`;
  return a.slice(0, 10) === b.slice(0, 10) ? `${a} to ${b.slice(11)}` : `${a} to ${b}`;
}

export const times = n => (n === 1 ? 'once' : `${n} times`);
export const many = (n, one, more = `${one}s`) => `${n} ${n === 1 ? one : more}`;

// How a question ended (orchestrator.HOW, said of the student).
const ENDED = {
  independent: 'right on their own, on the first try', corrected: 'right on their own, after another try', assisted: 'right, with help',
  missed: 'not right', skipped: 'left without finishing', recorded: 'the prediction is saved, not marked',
  saved: 'the answer is saved, not marked', guided: 'done, step by step with Mira',
};
export const endedWords = code => said(ENDED, code);

// What a question on screen was for.
const PURPOSE = {
  practice: 'practice, hints allowed', review: 'a review, hints allowed', challenge: 'a check without hints',
  transfer: 'a check without hints, in a new place', assessment: 'a later check without hints', diagnose: 'a short question, no marks',
};
export const purposeWords = code => said(PURPOSE, code);

// Why a choice was on the list (next_rules, `reason`), said of the student.
const REASON = {
  next_in_unit: 'next in the unit', start_unit: 'begins the unit', after_help: 'came right only with help',
  after_miss: 'was missed', same_again: 'the same mistake came back', need: 'needs practice', uncertain: 'not certain yet',
  strong: 'earlier answers were right on their own', new_place: 'try the idea in a new place', time_to_check: 'time for a later check',
  no_new_question: 'no new question about it is left', unit_ready: 'the unit’s main ideas were right on their own',
  wait: 'it was only just explained', you_skipped: 'the last check about it was skipped',
  not_yet: 'the other ideas of the new exercise are not in place yet', right_many_times: 'right many times in a row already',
  one_more: 'the short questions about it go on', new_kind: 'try the idea in another kind of question',
  more_than_again: 'right more than once on this kind of question',
};
export const reasonWords = codes => (codes?.length ? codes.map(code => said(REASON, code)).join('; ') : null);

const STATE = {
  checked: 'verified by the rubric', shown: 'shown on their own', open: 'something is still open', need: 'needs practice',
  uncertain: 'not sure yet', practised: 'practised, not shown yet', unknown: 'not seen yet',
};

/** The row about the skill that the planner was shown, in one line. Its counts are of lesson
 * answers only: a need from the short questions stands there with zeros. */
export function givenWords(given) {
  if (!given) return null;
  const counts = `in lessons: right alone ${given.right_alone ?? NOT_ON_RECORD}, with help ${given.helped ?? NOT_ON_RECORD}, missed ${given.missed ?? NOT_ON_RECORD}`;
  const from = given.from === 'placement' ? ' (from the short questions)' : '';
  return [`${said(STATE, given.state)}${from}`, counts, given.mistake && `a mistake by name: ${spaced(given.mistake)}`,
    given.repeated && 'the mistake came back', given.open_since_days != null && `open for ${many(given.open_since_days, 'day')}`]
    .filter(Boolean).join(' · ');
}

const FACTS = { all_runs: 'the answers of every lesson', this_run: 'the answers of this lesson only' };
const EPISODES = { included: 'what went wrong before', not_included: 'not what went wrong before', off: 'not what went wrong before' };
const CHAT = { included: 'what the student typed', not_included: 'not what the student typed', off: 'not what the student typed' };
/** What of the student's history the planner could read. Null: no planner was asked. */
export function memoryWords(memory) {
  if (!memory) return null;
  const { sources: s, earlier_lessons: n } = memory;
  if (!s) return `Which part of the history it read is ${NOT_ON_RECORD}.`;
  const parts = [said(FACTS, s.facts), said(EPISODES, s.episodes), said(CHAT, s.chat)].filter(Boolean);
  return `${capital(parts.join('; '))}. Earlier difficulties in front of it: ${n ?? NOT_ON_RECORD}.`;
}

/** A next step by name: what it is for, the exercise, the unit. `short`: for a one-line summary. */
export function cardWords(card, { short = false } = {}) {
  if (!card) return null;
  const does = card.says ?? said(FOR, card.for);
  const unit = card.unit != null ? `Unit ${card.unit}` : null;
  if (card.for === 'move_on') return unit ? `${does}: ${unit}` : does;
  const what = card.exercise ? `“${card.exercise}”` : skillName(card.skill);
  return [what ? `${does}: ${what}` : does, unit, !short && card.exercise && skillName(card.skill)].filter(Boolean).join(' · ');
}
const skillName = skill => (skill ? skill.name ?? skill.id : null);

/** An option on a step's list, as a card: it holds its skill's id and the words of what it is for. */
export const optionCard = o => ({ ...o, for: Object.keys(FOR).find(key => FOR[key] === o.says) ?? null,
  skill: o.skill ? { id: o.skill, name: SKILLS[o.skill] ?? o.skill } : null });

/** The options that read exactly like another one of the list, their difficulty included: their ids
 * have to stand beside them. */
const reads = o => `${cardWords(optionCard(o))}|${o.level ?? ''}`;
export const alike = options => new Set(options.filter(o => options.some(x => x !== o && reads(x) === reads(o))).map(o => o.id));

/** What became of an option: it ran, it was proposed, it was the rule's. An option can be all three. */
export function optionMarks(o, step) {
  const is = card => card?.id === o.id;
  return [is(step.ran) && 'ran', is(step.proposed?.card) && 'proposed', is(step.shadow?.proposed?.card) && 'proposed in the shadow, did not act',
    is(step.rule_would) && 'the rule’s choice'].filter(Boolean);
}

/** With hints or without; the two that name no exercise (kept for later, the next unit) have neither. */
export function helpWords(card) {
  if (!card || ['review', 'move_on'].includes(card.for) || card.help == null) return null;
  return card.help ? 'hints allowed' : 'no hints';
}
export const levelWords = level => (level == null ? null : `difficulty ${level} of 3`);

/** What the student did with a step. On the map "opened a unit" does not say whether it was the one
 * suggested, so that is said with it. */
export function learnerWords({ learner, kind }) {
  if (!learner) return null;
  return learner.says + (kind === 'path' && learner.followed === false ? ', not the first suggestion' : '');
}

/** Before the line of a step: whether it was on the student's page. A line that was prepared and
 * never shown is not one they read. */
export function lineWords({ ran, source }) {
  if (source === 'learner' || ran.on_page) return 'On the student’s page:';
  return ran.on_page === false ? 'Prepared, and not on the student’s page:' : `Prepared (whether it was on the page is ${NOT_ON_RECORD}):`;
}

/** One step as a line: when, who decided, what ran, what the student did, how it went. A decision
 * on the map puts no question on screen itself; the one it led to is a step of its own. */
export function stepLine(step) {
  const { result, ran, source } = step;
  const did = learnerWords(step);
  return {
    at: when(step.at) ?? 'no time on record', moment: step.moment, source,
    ran: cardWords(ran, { short: true }) ?? (source === 'waiting' ? 'Nothing has run yet' : 'Nothing ran'),
    // "the learner chose" is on the badge already
    learner: source === 'learner' ? null : did ? `Student: ${did}` : `What the student did: ${NOT_ON_RECORD}`,
    ended: step.served ? `Result: ${endedWords(result?.ended) ?? NOT_ON_RECORD}` : null,
  };
}

// Is a decision still what is suggested (teacher_path.STANDING)? One of the past needs no badge, unless
// an answer it rested on was withdrawn since.
const STANDS = { now: 'Suggested now', not_valid: 'Not valid any more', dropped: 'Dropped' };
export function standingBadge({ standing: s }) {
  if (!s) return null;
  return STANDS[s.state] ?? (s.withdrawn ? 'Rested on a withdrawn answer' : null);
}
/** The same in full: whether it holds, and what became of the answers it named. */
export function standingWords({ standing: s }) {
  if (!s) return [];
  const all = s.withdrawn === s.rested_on;
  return [`${s.says}.`, s.withdrawn > 0 && (s.rested_on === 1 ? 'The answer it rested on was withdrawn later: the question was faulty.'
    : `${all ? 'All' : s.withdrawn} of the ${s.rested_on} answers it rested on ${s.withdrawn === 1 ? 'was' : 'were'} withdrawn later: ${s.withdrawn === 1 ? 'the question was' : 'those questions were'} faulty.`)].filter(Boolean);
}

const same = (a, b) => !!a && !!b && a.id === b.id;

/**
 * What was proposed, what the rule would have done and what ran, side by side. Each says itself
 * when there is nothing, and why: `none`.
 */
export function compared(step) {
  const { proposed, rule_would: rule, ran, source } = step;
  const asked = proposed ? null
    : source === 'learner' ? 'Nobody proposed it in this step: the student opened it.'
    : source === 'rule' ? (step.shadow ? 'Nobody’s proposal could act: see the shadow box.' : 'Nobody was asked: the rule decided.')
    : source === 'waiting' ? 'Not here yet.'
    : 'No proposal is on record.';
  return {
    proposed: proposed && {
      card: proposed.card, text: cardWords(proposed.card) ?? `${said(FOR, proposed.decision) ?? NOT_ON_RECORD} (which exercise is ${NOT_ON_RECORD})`,
      allowed: !!proposed.allowed, refused: proposed.refused, reason: proposed.reason, cited: proposed.cited ?? [], ran: same(proposed.card, ran),
    },
    none: asked,
    rule: { text: cardWords(rule) ?? capital(NOT_ON_RECORD), same: ran ? same(rule, ran) : null },
    ran: { text: cardWords(ran) ?? 'Nothing ran', by: whoDecided(source) },
  };
}

/** Was the question on screen the one that was named? `as_named` null: the step named none. */
export function servedWords(served) {
  if (!served) return null;
  if (served.as_named === true) return 'It was the exercise that was named.';
  if (served.as_named === false) return `It was not as named: ${served.differs ?? `how it differs is ${NOT_ON_RECORD}`}.`;
  return 'This step named no exercise that could be put on screen: what came is the unit’s own next question.';
}

/** Help inside a question, line by line, and whether the page said it was on screen. */
export const helpLine = h => capital(h.says ?? spaced(h.kind ?? h.what));
export const seenWords = h => (h.what !== 'given' ? null : h.seen === 'yes' ? 'seen: the page said it was on screen' : 'not confirmed: the page never said it was on screen');

/** The skills with something on record, and those without: the second are only named. */
export function splitSkills(skills) {
  const silent = s => s.state === 'unknown' && !s.answers.length && !s.answers_before && !s.open && !s.from;
  return { known: skills.filter(s => !silent(s)), silent: skills.filter(silent) };
}

/** Counts of one skill in words. They are of lesson answers: the short questions are in none of them. */
export function skillCounts(s) {
  return [
    s.kinds_there_are ? `in lessons, right on their own in ${s.kinds_right_alone} of ${many(s.kinds_there_are, 'kind')} of question` : 'no question in the lessons can check this skill',
    s.right_with_help > 0 && `right with help ${times(s.right_with_help)}`,
    s.questions_missed > 0 && `${many(s.questions_missed, 'question')} missed`,
  ].filter(Boolean).join(' · ');
}

/** Has nothing of the path happened yet? Then the page says so, and lists no empty parts. */
export const nothingYet = way => !way.placements.length && !way.steps.length && !splitSkills(way.skills).known.length;

/** Whose suggestion stands on the map now. The words name a planner; which kind it was is with the
 * step that decided it. */
export function nowSource(way) {
  const { by, decision_id: id } = way.now;
  const step = id && way.steps.find(s => s.id === id);
  if (step) return step.source;
  return by === 'the rule' ? 'rule' : by?.startsWith('the rule') || by?.startsWith('the server') ? 'fallback' : null;
}

/** An attempt at finding a starting point, in the words around its own. */
export function attemptWords(p) {
  const ended = p.ended ? `${p.ended.by === 'learner' ? 'The student ended it' : 'The rules ended it'}: ${p.ended.says ?? spaced(p.ended.reason ?? NOT_ON_RECORD)}`
    : p.status === 'ended' ? `How it ended is ${NOT_ON_RECORD}.` : 'Not finished: the student can go on with it.';
  return {
    when: span(p.started_at, p.ended_at), ended,
    came: p.came_for ? `Came for ${unitWords(p.came_for)}.` : null,
    chose: p.chose ? `Then opened ${unitWords(p.chose)}.` : `Which unit they opened after it is ${NOT_ON_RECORD}.`,
  };
}
