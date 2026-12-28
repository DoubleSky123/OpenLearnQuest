import { createElement, useId, useState } from 'react';
import { ChevronRight } from 'lucide-react';
import { SKILLS, capital, didWords, proposerOf, sourceBadge, triggerWords } from './studio';
import {
  NOT_ON_RECORD, alike, attemptWords, cardWords, compared, endedWords, givenWords, helpLine, helpWords, learnerWords, levelWords, lineWords, many, memoryWords,
  nothingYet, nowSource, optionCard, optionMarks, purposeWords, reasonWords, seenWords, servedWords, skillCounts, splitSkills,
  standingBadge, standingWords, stepLine, when,
} from './teacherPath.js';
import './teacherPath.css';
// (TeacherPath.jsx and teacherPath.js differ only in case: with its ending in every import, no
// system can take one for the other.)

// One student's way through Mira's next steps, read back from the record (TA6.6 Phase H): for the
// admin's student page (TeacherDetail) and the demo (AgentStudio). It answers, without asking
// anyone: where the starting point put them, what is known about each skill, what Mira suggested
// and why, what was proposed and what ran, what the student chose, which exercise came, the help
// and whether it was on screen, how it went, and what is not known. Read-only; never on a student's
// page. Who decided is a badge in words, and each kind keeps its own number.

export function SourceBadge({ source }) {
  return <span className={'tp-badge is-' + (source || 'none')}>{sourceBadge(source)}</span>;
}

const Heading = ({ level, className, children, ...rest }) => createElement(`h${Math.min(level, 6)}`, { className, ...rest }, children);
const None = ({ children = NOT_ON_RECORD }) => <span className="tp-none">{children}</span>;

/** A part that opens. Closed, what is in it is not on the page at all. */
export function Fold({ label, note = null, className = '', children }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <div className={className}>
      <button type="button" className="tp-fold" aria-expanded={open} aria-controls={open ? id : undefined} onClick={() => setOpen(!open)}>
        <ChevronRight size={16} aria-hidden="true" /><span>{label}{note && <small> {note}</small>}</span>
      </button>
      {open && <div id={id} className="tp-folded">{children}</div>}
    </div>
  );
}

function Skill({ skill }) {
  if (!skill) return null;
  return <span>{skill.name ?? skill.id}{skill.name && skill.name !== skill.id && <small className="tp-code"> {skill.id}</small>}</span>;
}

function Section({ level, title, note = null, children }) {
  const id = useId();
  return (
    <section className="tp-section" aria-labelledby={id}>
      <Heading level={level} id={id} className="tp-title">{title}</Heading>
      {note && <p className="tp-note">{note}</p>}
      {children}
    </section>
  );
}

function Answers({ rows, empty }) {
  if (!rows?.length) return <p><None>{empty}</None></p>;
  return (
    <ul className="tp-list">
      {rows.map(r => (
        <li key={r.seq} className={r.withdrawn ? 'is-withdrawn' : undefined}>
          {r.withdrawn && <span className="tp-mark">Withdrawn</span>} {r.exercise}
          {r.skill && <> · {SKILLS[r.skill] ?? r.skill}</>}: {r.says}
          {!r.withdrawn && (r.counts ? ' · counts for the rubric' : ` · does not count (${r.why_not ?? `why is ${NOT_ON_RECORD}`})`)}
          <small className="tp-code"> fact {r.seq}</small>
        </li>
      ))}
    </ul>
  );
}

// ── who decided, and under which rules ────────────────────────────────────────────────

function About({ way }) {
  const { group, sources, real_model_calls: calls } = way;
  return (
    <div className="tp-about">
      <p>
        <strong>{group.says}</strong>
        {!group.assigned && ' (not assigned yet: this is what a new lesson would get)'}
        {' '}· read up to fact {way.as_of_seq} · real model calls so far: <strong>{calls}</strong>
      </p>
      <p className="tp-note">Times are UTC. A fact is one entry in the student’s record.</p>
      {sources.length > 0 && <>
        <p id="tp-sources" className="tp-lead">Who made the decisions on record, help inside questions included. These are separate counts.</p>
        <ul className="tp-sources" aria-labelledby="tp-sources">
          {sources.map(s => <li key={s.source}><b>{s.n}</b><SourceBadge source={s.source} /><span>{s.says}</span></li>)}
        </ul>
      </>}
    </div>
  );
}

function Drafts({ drafts }) {
  if (!drafts.length) return null;
  return (
    <div className="tp-drafts" role="note">
      <p><strong>No teacher has reviewed these yet.</strong> The decisions below rest on drafts:</p>
      <ul className="tp-list">{drafts.map(d => <li key={d.what}>{d.what} <small className="tp-code">{d.version}</small></li>)}</ul>
    </div>
  );
}

// ── the starting point ────────────────────────────────────────────────────────────────

function Attempt({ attempt: p, n, level }) {
  const w = attemptWords(p);
  const looked = p.coverage.length > 0 || p.skills.length > 0;
  return (
    <article className="tp-card">
      <Heading level={level} className="tp-sub">Attempt {n} <small>· {w.when}</small></Heading>
      {w.came && <p>{w.came}</p>}
      {p.questions.length > 0 ? (
        <ol className="tp-questions">
          {p.questions.map(q => (
            <li key={q.n}><span>{q.question}</span><b className={'tp-outcome is-' + q.outcome.replace(/\W+/g, '-')}>{q.outcome}</b>
              {q.withdrawn && <span className="tp-mark">Withdrawn: the question was faulty</span>}</li>
          ))}
        </ol>
      ) : <p><None>No question was answered.</None></p>}
      {p.examples_watched > 0 && <p>Examples watched: {p.examples_watched}</p>}
      <p>{w.ended}</p>
      <p>
        <b>What it suggested:</b>{' '}
        {p.suggests ? <>Unit {p.suggests.unit}. “{p.suggests.why}”</>
          : <None>{looked ? NOT_ON_RECORD : 'nothing is read from these answers (the questions are still open, or their files are no longer on the server)'}</None>}
      </p>
      <p>{w.chose}</p>
      <div>
        <b>The learning profile on screen:</b>{' '}
        {p.profile_on_screen.length === 0 ? <None>not on record, so nobody knows whether they read it</None> : (
          <ul className="tp-list">
            {p.profile_on_screen.map(s => <li key={s.seq}>{when(s.at)}{s.explained.length > 0 ? ` · it explained: ${s.explained.join(', ')}` : ' · it explained no missed question'}</li>)}
          </ul>
        )}
      </div>
      {looked && (
        <Fold label="What it said about each skill" note={`(${many(p.questions.length, 'question')})`}>
          {p.skills.map(g => (
            <div key={g.group} className="tp-group">
              <b>{g.group}</b>
              {g.names.length ? <ul className="tp-list">{g.names.map((name, i) => <li key={name}>{name}: {g.why[i] ?? <None />}</li>)}</ul>
                : <p><None>No skill</None></p>}
            </div>
          ))}
          <div className="tp-group">
            <b>What was looked at</b>
            <ul className="tp-list">{p.coverage.map(c => <li key={c.title}>{c.number != null && `Unit ${c.number} · `}{c.title}: {c.text}</li>)}</ul>
          </div>
        </Fold>
      )}
      <p className="tp-code">Attempt {p.attempt} · {Object.entries(p.versions).map(([k, v]) => `${k} ${v ?? NOT_ON_RECORD}`).join(' · ')}</p>
    </article>
  );
}

// ── now ───────────────────────────────────────────────────────────────────────────────

/** What an open lesson suggests beside its finished question: another suggestion than the map's. */
function InLesson({ lesson }) {
  if (!lesson) return null;
  return (
    <div className={`tp-card${lesson.valid ? '' : ' is-withdrawn'}`}>
      <p className="tp-main">In the open lesson: {cardWords(lesson.card)}</p>
      {lesson.valid ? <p>The lesson says: “{lesson.card.told_the_learner}”</p> : <p><span className="tp-mark">Not valid any more</span> {lesson.says}.</p>}
    </div>
  );
}

function Now({ way }) {
  return <><OnMap way={way} /><InLesson lesson={way.now.lesson} /></>;
}

function OnMap({ way }) {
  const { now } = way;
  const source = nowSource(way);
  if (!now.open) return <p>{now.says}</p>;
  if (now.waiting) return <p>The planner is choosing now. Nothing is suggested until it has answered.</p>;
  if (!now.card) return <p><None>The map suggests no exercise.</None></p>;
  return (
    <div className="tp-card">
      <p className="tp-main">{cardWords(now.card)}</p>
      <Facts card={now.card} />
      <p>The map says: “{now.card.told_the_learner}”</p>
      <p className="tp-who">{source && <SourceBadge source={source} />} <span>Chosen by {now.by ?? NOT_ON_RECORD}{now.why && `, because ${now.why}`}.</span></p>
    </div>
  );
}

/** Hints, difficulty and why the choice was on the list. */
function Facts({ card }) {
  const about = [helpWords(card), levelWords(card.level), reasonWords(card.reasons) && `why it was on the list: ${reasonWords(card.reasons)}`].filter(Boolean);
  return about.length > 0 && <p className="tp-note">{capital(about.join(' · '))}</p>;
}

// ── what is known ─────────────────────────────────────────────────────────────────────

function Known({ s, level }) {
  const { open } = s;
  return (
    <article className="tp-card">
      <Heading level={level} className="tp-sub"><Skill skill={s} /></Heading>
      <p><b>{capital(s.says)}</b> · {s.from ?? <None>where that comes from is not on record</None>} · {s.verified ? 'verified by the rubric' : 'not verified'}{s.check_due && ' · a later check is due'}</p>
      <p className="tp-note">{capital(skillCounts(s))}</p>
      {open && (
        <div className="tp-open">
          <p><b>Still open:</b> {open.how}, in {open.exercise} ({open.where}), {when(open.since)}</p>
          {open.mistakes.length > 0 && <p>The mistake: “{open.mistakes.join('”; “')}”</p>}
          {open.again.length > 0 && <p>It came back: “{open.again.join('”; “')}”</p>}
          <p>What it still needs: {open.needs}</p>
          <p className="tp-note">
            {capital(`${many(open.questions_missed, 'question')} missed · ${many(open.right_since, 'check')} right since`)}
            {open.checks_skipped > 0 && ` · ${many(open.checks_skipped, 'check')} skipped`}
          </p>
        </div>
      )}
      {s.answers.length > 0 ? (
        <Fold label={`Lesson answers (${s.answers.length + s.answers_before})`}>
          {s.answers_before > 0 && <p className="tp-note">The {many(s.answers_before, 'answer')} before these {s.answers.length} are not listed here.</p>}
          <Answers rows={s.answers} />
        </Fold>
      ) : <p><None>{s.state === 'practised' ? 'No lesson answer that could check it' : 'No lesson answer yet'}</None></p>}
    </article>
  );
}

function Skills({ way, level }) {
  const { known, silent } = splitSkills(way.skills);
  return <>
    <div className="tp-grid">{known.map(s => <Known key={s.id} s={s} level={level} />)}</div>
    {silent.length > 0 && (
      <p className="tp-silent"><b>Nothing on record, so not verified:</b> {silent.map((s, i) => <span key={s.id}>{i > 0 && '; '}<Skill skill={s} />{!s.kinds_there_are && ' (no question can check it)'}</span>)}</p>
    )}
  </>;
}

// ── one step ──────────────────────────────────────────────────────────────────────────

const Row = ({ label, children }) => <div className="tp-row"><dt>{label}</dt><dd>{children}</dd></div>;

function Options({ step }) {
  if (!step.options.length) return <None />;
  const twins = alike(step.options);
  return (
    <ul className="tp-list">
      {step.options.map(o => {
        const card = optionCard(o), marks = optionMarks(o, step);
        return (
          <li key={o.id}>{cardWords(card)} <small>({[helpWords(card), levelWords(o.level), reasonWords(o.reasons)].filter(Boolean).join('; ')})</small>
            {twins.has(o.id) && <small className="tp-code"> {o.id}</small>}
            {marks.length > 0 && ' '}{marks.map(m => <span key={m} className="tp-mark">{m}</span>)}</li>
        );
      })}
    </ul>
  );
}

function Proposal({ who, text, allowed, refused, reason, cited, ran }) {
  return <>
    <p>{text}</p>
    <p>Proposed by {who}. {allowed ? <span className="tp-yes">Allowed by the guards</span> : <span className="tp-no">Refused: {refused ?? `why is ${NOT_ON_RECORD}`}</span>}
      {ran != null && allowed && (ran ? ', and it ran.' : ', but something else ran.')}</p>
    {reason && <p className="tp-note">The reason it gave: {reason}</p>}
    <p className="tp-note">What it named as its evidence: {cited.length === 0 ? 'nothing' : cited.map(c => c.says ?? `${c.id} (not among what it was shown)`).join('; ')}</p>
  </>;
}

function Shadow({ step }) {
  const { shadow } = step;
  if (!shadow) return null;
  const { proposed: p } = shadow;
  return (
    <div className="tp-shadow" role="note">
      <p><SourceBadge source="shadow" /> <b>This did not act.</b> The student never saw it.</p>
      {p ? <>
        <Proposal who={proposerOf(shadow)} text={cardWords(p.card) ?? capital(NOT_ON_RECORD)} allowed={p.allowed} refused={p.refused} reason={p.reason} cited={p.cited ?? []} />
        <p>{shadow.same_as_ran == null ? `Whether it is what ran is ${NOT_ON_RECORD}.` : shadow.same_as_ran ? 'It is the same choice as the one that ran.' : 'It is another choice than the one that ran.'}</p>
      </> : <p>It proposed nothing: {shadow.failed ?? `why is ${NOT_ON_RECORD}`}</p>}
    </div>
  );
}

function Inside({ rows }) {
  return (
    <ul className="tp-list">
      {rows.map(r => (
        <li key={r.decision_id}>
          <SourceBadge source={r.source} /> {triggerWords(r)}: {didWords(r.did) ?? 'nothing ran'}
          {r.proposed && r.proposed !== r.did && <> · proposed: {didWords(r.proposed)}{r.refused && ` (refused: ${r.refused})`}</>}
          {r.fallback && <> · the rule stepped in: {r.fallback}</>}
        </li>
      ))}
    </ul>
  );
}

function StepDetail({ step }) {
  const { rested_on: base, ran, served, result, learner } = step;
  const { proposed, none, rule, ran: did } = compared(step);
  return (
    <dl className="tp-detail">
      <Row label="Does it still hold">{standingWords(step).map(line => <p key={line}>{line}</p>)}</Row>
      <Row label="What it went by">
        <p>The record up to fact {base.answers_up_to ?? NOT_ON_RECORD}{ran?.skill && <>, about <Skill skill={ran.skill} />{base.from ? ` (${base.from})` : ''}</>}.</p>
        {base.mistake && <p>The mistake it is about: “{base.mistake}”</p>}
        <Answers rows={base.answers} empty={base.from === 'from the short questions' ? 'The short questions only: it names no lesson answer.' : 'It names no lesson answer.'} />
        {base.memory && <p>What the planner could read: {memoryWords(base.memory)}</p>}
        {base.memory && <p>What it was shown about this skill: {givenWords(base.given_to_the_model) ?? <None>nothing about it, or no single skill was meant</None>}</p>}
      </Row>
      <Row label={`What the options were (${step.options.length})`}><Options step={step} /></Row>
      <Row label="Proposed">
        {proposed ? <Proposal who={proposerOf(step)} {...proposed} /> : <None>{none}</None>}
      </Row>
      <Row label="The rule would have">
        <p>{rule.text}{' '}{rule.same != null && <span className="tp-mark">{rule.same ? 'the same as what ran' : 'not what ran'}</span>}</p>
      </Row>
      <Row label="What ran">
        <p className="tp-main">{did.text}</p>
        {ran && <Facts card={ran} />}
        <p>Decided by {did.by}.</p>
        {step.fallback && <p className="tp-fallback">Why the rule stepped in: {step.fallback}</p>}
        {ran && <p>{lineWords(step)} {ran.told_the_learner ? `“${ran.told_the_learner}”` : <None>{step.source === 'learner' ? 'no reason, they opened it themselves' : NOT_ON_RECORD}</None>}</p>}
      </Row>
      {step.shadow && <Row label="In the shadow"><Shadow step={step} /></Row>}
      <Row label="What the student did">
        {learner ? <p>{capital(learnerWords(step))}{learner.unit != null && `: Unit ${learner.unit}`} <small>· {when(learner.at)} · fact {learner.seq ?? NOT_ON_RECORD}</small></p> : <None />}
      </Row>
      <Row label="The exercise that came">
        {served ? <>
          <p><b>{served.exercise}</b> · {purposeWords(served.purpose) ?? NOT_ON_RECORD}</p>
          <p>{servedWords(served)}</p>
          <p>{served.seen ? 'The page said it was on screen.' : 'Not confirmed: the page never said it was on screen.'}</p>
        </> : <None>{step.kind === 'path' ? 'None from this step itself: what the student opens from the map has a step of its own.' : 'None is on record.'}</None>}
      </Row>
      {served && <>
        <Row label="Help in it">
          {result.help.length ? <ul className="tp-list">{result.help.map(h => <li key={h.seq}>{helpLine(h)}{seenWords(h) && <> · <span className={h.seen === 'yes' ? 'tp-yes' : 'tp-no'}>{seenWords(h)}</span></>}</li>)}</ul>
            : <None>No help is on record.</None>}
        </Row>
        <Row label="How it went">
          <p>{capital(endedWords(result.ended)) || <None>How it ended is not on record</None>}</p>
          <Answers rows={result.answers} empty="No answer that says something about a skill is on record." />
        </Row>
        <Row label="Next time, without help">
          {result.next_alone ? <p>{result.next_alone.withdrawn && <span className="tp-mark">Withdrawn</span>} {result.next_alone.right ? 'Right' : 'Wrong'}, in {result.next_alone.exercise} <small>· fact {result.next_alone.seq}</small></p>
            : <None>Not on record{ran?.skill ? ': no later answer about this skill without help' : ': this step was about no single skill'}</None>}
        </Row>
        {step.teaching.length > 0 && <Row label="Decided inside the question"><Inside rows={step.teaching} /></Row>}
      </>}
      <Row label="Not known">
        {step.unknown.length ? <ul className="tp-list">{step.unknown.map(u => <li key={u}>{capital(u)}</li>)}</ul> : 'Nothing is missing from this step.'}
      </Row>
      <Row label="For the record">
        <p className="tp-code">
          {step.group ?? step.policy} · mode {step.mode ?? NOT_ON_RECORD} · {step.source_says ?? sourceBadge(step.source)} · client {step.client ?? NOT_ON_RECORD} · model {step.model ?? NOT_ON_RECORD}
          <br />{step.id} · {step.run_id} · {Object.entries(step.versions).map(([k, v]) => `${k} ${v}`).join(' · ')}
        </p>
      </Row>
    </dl>
  );
}

/** One step: a line, and all of it when it is opened. */
export function Step({ step, n, level, open, onToggle }) {
  const line = stepLine(step);
  const id = useId();
  return (
    <li className="tp-step">
      <Heading level={level}>
        <button type="button" className="tp-line" aria-expanded={open} aria-controls={open ? id : undefined} onClick={onToggle}>
          <ChevronRight size={18} aria-hidden="true" />
          <span className="tp-when"><span>{n}. {line.at}</span> <span>{line.moment}</span></span>
          <span className="tp-what">
            <SourceBadge source={line.source} />{step.shadow && <> <SourceBadge source="shadow" /></>}
            {standingBadge(step) && <span className={`tp-standing is-${step.standing.state}`}>{standingBadge(step)}</span>}
            <b>{line.ran}</b>
            {[line.learner, line.ended].filter(Boolean).map(part => <small key={part}>{part}</small>)}
          </span>
        </button>
      </Heading>
      {open && <div id={id}><StepDetail step={step} /></div>}
    </li>
  );
}

function Steps({ way, level }) {
  const [open, setOpen] = useState(() => new Set());
  const { steps, earlier } = way;
  const toggle = id => setOpen(prev => {
    const next = new Set(prev);
    if (!next.delete(id)) next.add(id);
    return next;
  });
  if (!steps.length) return <p><None>No next step is on record yet.</None></p>;
  const all = steps.every(s => open.has(s.id));
  return <>
    {earlier > 0 && <p>{capital(many(earlier, 'earlier step'))} {earlier === 1 ? 'is' : 'are'} on record and not listed here.</p>}
    <button type="button" className="tp-all" onClick={() => setOpen(new Set(all ? [] : steps.map(s => s.id)))}>{all ? 'Close all the steps' : 'Open all the steps'}</button>
    <ol className="tp-steps">
      {steps.map((s, i) => <Step key={s.id} step={s} n={earlier + i + 1} level={level} open={open.has(s.id)} onToggle={() => toggle(s.id)} />)}
    </ol>
  </>;
}

/** The whole way. `level`: that of its section headings, so they follow the page's own. */
export default function TeacherPath({ way, level = 3 }) {
  const empty = nothingYet(way);
  return (
    <div className="tp">
      <About way={way} />
      <Drafts drafts={way.drafts} />
      {empty && <p className="tp-card">Nothing yet: this student has not answered the questions that find a starting point, and no next step is on record.</p>}
      {!empty && (
        <Section level={level} title="Starting point" note={way.placements.length > 1 ? 'The oldest attempt first.' : null}>
          {way.placements.length ? way.placements.map((p, i) => <Attempt key={p.attempt} attempt={p} n={i + 1} level={level + 1} />)
            : <p><None>They never opened the questions that find a starting point.</None></p>}
        </Section>
      )}
      <Section level={level} title="Now" note="What the learning map suggests at this moment."><Now way={way} /></Section>
      {!empty && <>
        <Section level={level} title="What is known" note="What the answers say about each skill now. “Verified” is the rubric’s word alone: right answers in enough different questions, without help.">
          <Skills way={way} level={level + 1} />
        </Section>
        <Section level={level} title="What nobody knows yet" note="A skill can stand in more than one group.">
          {way.uncertain.length ? way.uncertain.map(g => (
            <div key={g.key} className="tp-group"><b>{g.title}</b>
              <ul className="tp-chips">{g.skills.map(s => <li key={s.id}><Skill skill={s} /></li>)}</ul></div>
          )) : <p><None>Nothing is listed.</None></p>}
        </Section>
        <Section level={level} title="Step by step" note="The oldest first. Each line is one decision about what comes next, as it was made; open it for what it rested on, whether it still holds and what came of it. What is suggested now stands under “Now”.">
          <Steps way={way} level={level + 1} />
        </Section>
      </>}
    </div>
  );
}
