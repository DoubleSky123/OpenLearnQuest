// What a teacher reads about one decision and one student (design doc 8.3), shared by
// the admin dashboard's live view (AgentDecisions) and the demo (AgentStudio). Plain
// words from the server (teacher.py); nothing here is ever on a student's page.
// DecisionRecord = TA6.5 section 9's five questions about one decision (what happened,
// why, what Mira did: proposed / on the page / seen, whether it helped, the audit).
// StudentPath = one student's way through Mira's next steps (TA6.6 Phase H, TeacherPath):
// read when a teacher opens it, and only then.
import { useEffect, useId, useRef, useState } from 'react';
import { ChevronRight } from 'lucide-react';
import { costWords } from './presentation';
import { aboutNext, capital, didWords, proposerOf, sourceOf, whoDecided } from './studio';
import { adminTeachingPath } from '../../services/teachingApi';
import TeacherPath, { SourceBadge } from './TeacherPath.jsx';

const RESULT_TONE = {
  verified: 'text-emerald-700', provisional: 'text-sky-700', needs_check: 'text-amber-700',
  learning: 'text-slate-600', unknown: 'text-slate-500',
};

function Section({ title, children }) {
  return (
    <div className="mt-2">
      <h4 className="text-xs font-bold uppercase tracking-wide text-slate-500">{title}</h4>
      <div className="text-slate-700">{children}</div>
    </div>
  );
}

function Evidence({ rows, empty }) {
  if (!rows?.length) return <p className="text-slate-500">{empty}</p>;
  return (
    <ul className="list-disc pl-5">
      {rows.map((r, i) => <li key={i}>
        {r.exercise}: {r.what}
        {r.counts ? <span className="text-emerald-700"> · counts</span>
          : <span className="text-slate-500"> · does not count ({r.why_not})</span>}
      </li>)}
    </ul>
  );
}

const SEEN = {
  yes: 'the page confirmed it was shown',
  not_confirmed: 'the page has not confirmed it was shown',
  no_confirmation: 'a line without help: the page does not confirm these',
};

const words = s => (s ?? '').split('_').join(' ');

function Muted({ children }) {
  return <span className="text-slate-500">{children}</span>;
}

// `d`: the decision the record is of. One about what comes next (TA6.6) is on no exercise: what it
// did and what came before it are `d`'s own words, and the student's page holds the reason, not this.
export function DecisionRecord({ r, d = null }) {
  if (!r) return null;
  const next = aboutNext(d);
  const { happened: h, why: w, mira: m, effect: e, audit: a } = r;
  const helpBefore = h.help_before.map(x => x.what === 'given'
    ? `${x.says} (${x.seen === 'yes' ? 'seen' : 'not confirmed'})` : x.says);
  return (
    <details className="mt-3 rounded border border-slate-200 p-2" open>
      <summary className="cursor-pointer text-xs font-bold uppercase tracking-wide text-slate-500">
        The record: five questions
      </summary>
      <Section title="1 · What happened">
        <p>
          {next ? d.student_did ?? 'Between exercises' : <>
            {h.exercise ?? h.item_key ?? 'Between exercises'}
            {h.step && ` · ${h.step}`}{h.attempt && ` · try ${h.attempt}`}
            {h.answer && ` · answered ${h.answer}`}
            {h.outcome_says && ` · ${h.outcome_says} (judged by the server)`}
          </>}
        </p>
        <p className="text-slate-500">
          Plan {h.run} · revision {h.revision}{h.purpose && ` · purpose ${h.purpose}`}
          {h.family && ` · family ${h.family}`}{h.skill && ` · skill ${h.skill}`}
        </p>
        <p className="text-slate-500">Help before it: {helpBefore.length ? helpBefore.join('; ') : 'none'}</p>
      </Section>
      <Section title="2 · Why this move">
        <p>
          Group policy {w.assigned_policy}{w.policy_version && ` (${w.policy_version})`} · mode {w.mode}
          {' '}· after {words(w.trigger)} · decided by {whoDecided(a.source)}
        </p>
        {w.strategy && <p>Strategy: {words(w.strategy)}{w.diagnosis && ` · its read: ${words(w.diagnosis)}`}</p>}
        {w.rationale && <p className="text-slate-500">Reason given: {w.rationale}</p>}
        {w.expected && <p className="text-slate-500">Expected next: {words(w.expected)}</p>}
        {w.eligible_actions.length > 0 && <p className="text-slate-500">Allowed then: {w.eligible_actions.join(', ')}</p>}
        <p className="text-slate-500">
          Evidence cited: {w.cited.length
            ? w.cited.map(c => `${c.alias}${c.says ? ` = ${c.says}` : c.in_context ? '' : next ? ' (the student’s next steps say what it is)' : ' (not in its context)'}`).join('; ')
            : 'none'}
        </p>
      </Section>
      <Section title="3 · What Mira did">
        {m.proposed && <p>
          Proposed by {proposerOf(a)}: {next ? didWords(d.model_proposed) : <>
            {m.proposed.action}{m.proposed.text && ` · “${m.proposed.text}”`}
            {m.proposed.question && ` “${m.proposed.question}”`}
          </>}
        </p>}
        {m.checked && <p className={m.checked === 'allowed' ? 'text-emerald-700' : 'text-rose-700'}>
          Checked: {m.checked}{m.refused_because && ` (${m.refused_because})`}
        </p>}
        {m.executed && <p>Ran: {next ? didWords(d.did) : <>{m.executed.action}{m.executed.option && ` (${m.executed.option})`}</>} · by {whoDecided(a.source)}</p>}
        {m.exercise_shown && <p>Put on the screen: {m.exercise_shown}</p>}
        {m.rendered
          ? <p>
              On the page: {m.rendered.title && <strong>{m.rendered.title}. </strong>}
              {m.rendered.text ? `“${m.rendered.text}”` : <Muted>(no words)</Muted>}
              {m.rendered.question && ` “${m.rendered.question}”`}
              {m.rendered.reviewed && <span className="text-slate-500"> · reviewed line {m.rendered.key}</span>}
            </p>
          : <p><Muted>{next ? 'What the page said about it is with the student’s next steps' : 'Nothing on the page for it'}</Muted></p>}
        {m.help.length > 0 && <p className="text-slate-500">Counted as help: {m.help.join(', ')}</p>}
        {m.seen && <p className="text-slate-500">Seen: {SEEN[m.seen] ?? m.seen}</p>}
        {m.offer && <p className="text-slate-500">Offer ({m.offer.resource ?? m.offer.help}): {m.offer_taken}</p>}
        {m.fallback && <p className="text-amber-700">Fallback: {m.fallback}</p>}
      </Section>
      <Section title="4 · Did it help?">
        <p>Their next move: {e.next_move ?? <Muted>unknown (nothing yet)</Muted>}</p>
        <p>
          Next answer on this exercise: {e.next_answer
            ? `${e.next_answer}${e.next_answer_class ? ` · ${e.next_answer_class}` : ''}`
              + (e.seconds_to_next_answer != null ? ` · ${e.seconds_to_next_answer} s later` : '')
            : <Muted>unknown</Muted>}
        </p>
        <p className="text-slate-500">
          Help after it: {e.help_after} given, {e.asked_after} asked for
          {e.questions_after > 0 && ` · ${e.questions_after} typed question${e.questions_after > 1 ? 's' : ''}`}
          {e.exercise_closed && ` · the exercise ended: ${e.exercise_closed}`}
        </p>
        {e.episode && <p className="text-slate-500">
          The difficulty: {e.episode.status}{e.episode.recurred ? ' · it came back later' : ''}
        </p>}
        <p className="text-slate-500">
          Later exercises of the kind: {e.later.length
            ? e.later.map(x => `${x.kind}: ${x.says}`).join('; ') : 'unknown (none yet)'}
        </p>
      </Section>
      <Section title="5 · Audit">
        <p><SourceBadge source={a.source} /> {a.source_says}</p>
        <p className="text-slate-500">
          Provider calls: {a.provider_calls}{a.model && ` · ${a.model}`}{a.latency_ms != null && ` · ${a.latency_ms} ms`}
          {a.tokens && ` · ${a.tokens.input_tokens} input / ${a.tokens.output_tokens} output tokens`}
        </p>
        <p className="text-slate-500">
          Estimated cost: {costWords(a.cost)}
          {a.cost?.source && <> · rates checked {a.cost.checked} (<a className="underline" href={a.cost.source}
            target="_blank" rel="noreferrer">source</a>)</>}
        </p>
        <p className="text-slate-500">
          Versions: {Object.entries(a.versions).map(([k, v]) => `${k} ${v}`).join(' · ')} · rubric {a.rubric} · bank {a.bank}
        </p>
        {(a.error || a.fallback) && <p className="text-amber-700">Failure or fallback: {a.error ?? a.fallback}</p>}
      </Section>
    </details>
  );
}

export function DecisionDetail({ d }) {
  if (!d) return null;
  const source = sourceOf(d);
  const who = whoDecided(source) + (d.executor === 'agent' && source !== 'shadow' ? ', checked by the guards' : '');
  const proposer = capital(proposerOf(d));
  return (
    <div className="mt-2 border-t border-slate-100 pt-2 text-sm">
      <Section title="Goal at the time">{d.goal ? `${d.goal.name} (${d.goal.id})` : <Muted>None named</Muted>}</Section>
      <Section title="What the student had just done">{d.student_did ?? <Muted>Nothing yet</Muted>}</Section>
      <Section title="What ran, and who chose it">
        <p>{didWords(d.did) || '(nothing ran)'} · chosen by {who}</p>
        {d.rule_says && <p className="text-slate-500">The rule: {d.rule_says}</p>}
        {d.model_proposed && <p className={d.allowed ? 'text-emerald-700' : 'text-rose-700'}>
          {proposer} proposed: {didWords(d.model_proposed)} ({d.allowed ? 'allowed' : 'refused: ' + (d.refused_says ?? d.refused_because ?? 'unknown')})
        </p>}
        {d.model_read && <p className="text-slate-500">The read of the student that came with it: {d.model_read}</p>}
        {d.fallback && <p className="text-amber-700">Fallback: the rule ran instead, because {d.fallback_says ?? d.fallback}.</p>}
      </Section>
      <Section title="Evidence for, up to this point"><Evidence rows={d.evidence?.for} empty="None yet" /></Section>
      <Section title="Evidence against"><Evidence rows={d.evidence?.against} empty="None" /></Section>
      {d.missing && <Section title={`Still missing (${d.missing.result_says})`}>
        {d.missing.still_needed.length ? <ul className="list-disc pl-5">{d.missing.still_needed.map(w => <li key={w}>{w}</li>)}</ul>
          : <p className="text-emerald-700">Nothing: checked.</p>}
      </Section>}
      <Section title="Open guesses">
        {d.guesses?.length ? <ul className="list-disc pl-5">{d.guesses.map(g => <li key={g.id}>{g.says}</li>)}</ul>
          : <p className="text-slate-500">None</p>}
      </Section>
      {d.options?.length > 0 && <Section title="Options there were">
        <ul className="list-disc pl-5">{d.options.map(o => <li key={o.id}>{o.says}</li>)}</ul>
      </Section>}
      <Section title="What happened next">{d.then ?? <Muted>No result yet</Muted>}</Section>
      <DecisionRecord r={d.record} d={d} />
    </div>
  );
}

export function StudentSummary({ s }) {
  if (!s) return null;
  const ep = s.episodes ?? {};
  return (
    <div className="rounded-lg border border-slate-200 bg-white p-3 text-sm">
      <h3 className="font-semibold text-slate-700">Where the student stands <span className="font-normal text-slate-500">· as of {s.as_of}</span></h3>
      {s.latest?.length ? <ul className="mt-1 flex flex-col gap-1">
        {s.latest.map(x => <li key={x.id}>
          <span className="font-medium">{x.name}</span>{' '}
          <span className={RESULT_TONE[x.result] ?? ''}>· {x.result_says}</span>
          {x.still_needed?.length > 0 && <span className="text-slate-500"> · still: {x.still_needed.join(' ')}</span>}
          {x.later_check && <span className="text-slate-500"> · {x.later_check}</span>}
        </li>)}
      </ul> : <p className="text-slate-500">Nothing judged yet.</p>}
      {s.misconceptions?.length > 0 && <>
        <h4 className="mt-2 text-xs font-bold uppercase tracking-wide text-slate-500">Wrong ideas seen</h4>
        <ul className="list-disc pl-5">{s.misconceptions.map(m => <li key={m.id}>
          “{m.belief}” · {m.status_says} ({m.picks} pick{m.picks === 1 ? '' : 's'}, {m.counters} counter{m.counters === 1 ? '' : 's'})
        </li>)}</ul>
      </>}
      <p className="mt-2 text-slate-500">
        Difficulties: {ep.open ?? 0} open, {ep.resolved ?? 0} resolved, {ep.unresolved ?? 0} unresolved, {ep.interrupted ?? 0} interrupted
      </p>
      {s.gaps?.length > 0 && <details className="mt-2">
        <summary className="cursor-pointer text-slate-500">Content gaps ({s.gaps.length}): what no exercise can check yet</summary>
        <ul className="list-disc pl-5 text-slate-500">{s.gaps.map(g => <li key={g.id}>{g.name}: {g.says.join(' ')}</li>)}</ul>
      </details>}
    </div>
  );
}

// ── the student's way (TA6.6 Phase H) ─────────────────────────────────────────

const REFUSED = {
  401: 'Your sign-in has ended. Sign in again to read this.',
  403: 'Closed while a study or the lab pilot runs. The record is kept, and can be read again after it.',
  404: 'No such student.',
};

/** What stands under the heading once it is open: `way` (kept while it is read again), or why not. */
export function PathState({ way = null, error = null, reading = false, onAgain }) {
  const final = error && REFUSED[error.status];
  return <>
    {error && (
      <div role="alert" className="rounded-lg border border-rose-300 bg-rose-50 p-3 text-rose-800">
        <p>{final ?? `Couldn’t read the next steps${way ? ' again: this is what was read before' : ''}. ${error.message ?? ''}`}</p>
        {!final && <button type="button" className="mt-1 min-h-[36px] font-semibold underline" onClick={onAgain}>Try again</button>}
      </div>
    )}
    {!way && !error && <p role="status" className="text-slate-600">Reading the next steps…</p>}
    {way && !final && <>
      <p>
        <button type="button" className="min-h-[36px] font-semibold text-blue-900 underline" aria-disabled={reading || undefined}
          onClick={() => !reading && onAgain()}>{reading ? 'Reading again…' : 'Read again'}</button>
      </p>
      <TeacherPath way={way} level={4} />
    </>}
  </>;
}

/** `version` moves when the student's plan does: an open panel then reads the way again, and keeps
 * what is on screen (and every step that is open) until the new one is there. */
export function StudentPath({ student, version = null, read = adminTeachingPath }) {
  const [open, setOpen] = useState(false);
  const [turn, setTurn] = useState(0);
  const [state, setState] = useState({ way: null, error: null, reading: false });
  const id = useId();
  const panel = useRef(null);
  useEffect(() => {
    if (!open) return undefined;
    const controller = new AbortController();
    read(student.id, controller.signal)
      .then(way => { if (!controller.signal.aborted) setState({ way, error: null, reading: false }); })
      .catch(error => {
        if (controller.signal.aborted) return;
        // closed now: what was read goes away, and with it whatever had the focus
        if (REFUSED[error.status] && panel.current?.contains(document.activeElement)) panel.current.focus();
        setState(s => ({ ...s, error, reading: false }));
      });
    return () => controller.abort();
  }, [open, student.id, version, turn, read]);
  // “Try again” goes away with the error: the focus moves to the panel first, never to nowhere
  const again = () => { if (state.error) panel.current?.focus(); setState(s => ({ ...s, error: s.way ? s.error : null, reading: true })); setTurn(n => n + 1); };
  return (
    <section className="mb-3 rounded-lg border border-slate-200 bg-white text-sm">
      <h3>
        <button type="button" aria-expanded={open} aria-controls={open ? id : undefined} onClick={() => setOpen(!open)}
          className="flex w-full min-h-[44px] items-center gap-2 rounded-lg p-3 text-left font-semibold text-slate-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-violet-700">
          <ChevronRight size={18} aria-hidden="true" className={open ? 'rotate-90' : ''} />
          <span>Mira’s next steps <span className="font-normal text-slate-500">· from the starting point to now, step by step</span></span>
        </button>
      </h3>
      {open && <div id={id} ref={panel} tabIndex={-1} role="group" aria-label="Mira’s next steps" className="p-3 pt-0"><PathState {...state} onAgain={again} /></div>}
    </section>
  );
}
