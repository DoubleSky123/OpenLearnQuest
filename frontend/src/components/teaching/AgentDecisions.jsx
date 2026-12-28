import { useEffect, useState } from 'react';
import {
  adminTeachingDecision, adminTeachingDecisions, adminTeachingRuns, adminTeachingStudent,
} from '../../services/teachingApi';
import { aboutNext, capital, didWords, latestFirst, proposerOf, sourceOf, triggerWords, whoDecided } from './studio';
import { DecisionDetail, StudentPath, StudentSummary } from './TeacherDetail';
import { SourceBadge } from './TeacherPath.jsx';

// The teacher's view of the Tutor Agent (admin only, UI doc 7.1, design doc 8.3): where
// the student stands, a student's plans and, for one plan, every decision in plain
// words: what triggered it, what ran and who chose it, what the model proposed and
// whether it was allowed, the rule's choice beside it. A row opens to the detail: the
// goal then, what the student did, the evidence for and against, what was missing,
// the guesses, the options and what happened next. Read-only; the student's page
// never loads this. Who decided is a badge in words (studio.SOURCES): a real model, a
// fake one, the demo's stand-in, the rule, a fallback, shadow and the learner's own
// choice never look alike. The way from the starting point to now is StudentPath (TA6.6 H).

const STATUS = {
  executed: 'Done', stale: 'Dropped: the student moved first', superseded: 'Not ready in time: the rule decided',
  requested: 'Waiting for the model', calling: 'Waiting for the model', shadow: 'Shadow: being logged',
  shadow_calling: 'Shadow: being logged', shadowed: 'Shadow: logged only, not shown',
};

// One decision's detail, read again whenever the plan moves (its "then" fills in).
function DetailLoader({ id, version }) {
  const [state, setState] = useState({ id: null, detail: null, error: '' });
  useEffect(() => {
    const controller = new AbortController();
    adminTeachingDecision(id, controller.signal)
      .then(detail => setState({ id, detail, error: '' }))
      .catch(e => { if (!controller.signal.aborted) setState(s => ({ ...s, id, error: e.message })); });
    return () => controller.abort();
  }, [id, version]);
  if (state.id !== id) return <p className="mt-2 text-slate-500">Reading the detail…</p>;
  if (state.error && !state.detail) return <p className="mt-2 text-rose-700">{state.error}</p>;
  return <DecisionDetail d={state.detail} />;
}

export function Decision({ d, version, open, onToggle, detail }) {
  const source = sourceOf(d);
  const shadow = source === 'shadow';
  const proposer = capital(proposerOf(d));
  const differs = d.rule_would && d.rule_would !== d.did;
  return (
    <li className="rounded-lg border border-slate-200 bg-white p-3 text-sm">
      <div className="flex flex-wrap items-baseline gap-2">
        <span className="font-mono text-xs text-slate-500">r{d.revision}</span>
        <span className="font-semibold text-slate-700">{triggerWords(d)}</span>
        <SourceBadge source={source} />
        <span className="text-xs text-slate-500">{STATUS[d.status] ?? d.status}{d.executor && !shadow ? ' · chosen by ' + whoDecided(source) : ''}</span>
      </div>
      <p className="mt-1 text-slate-800">{didWords(d.did) || (shadow ? 'This one did not act: it was only logged.' : '(nothing ran)')}</p>
      {/* what the student reads about a next step is with the step itself (StudentPath), not in `why` */}
      {d.why && !aboutNext(d) && <p className="text-slate-500">Why, as the student reads it: {d.why}</p>}
      {d.model_proposed && <p className="mt-1 text-slate-600">
        {proposer} proposed: {didWords(d.model_proposed)}{' '}
        <span className={d.allowed ? 'text-emerald-700' : 'text-rose-700'}>
          ({d.allowed ? 'allowed' : 'refused: ' + (d.refused_says ?? d.refused_because ?? 'unknown')})
        </span>
      </p>}
      {d.allowed && d.adjusted?.length > 0 && <p className="text-slate-500">Put right before the student saw it: {d.adjusted.join('; ')}</p>}
      {d.model_reason && <p className="text-slate-500">The reason it gave (never shown to the student): {d.model_reason}</p>}
      {d.model_read && <p className="text-slate-500">Its read of the student: {d.model_read}</p>}
      {differs && <p className="text-slate-500">The rule {shadow ? 'chose' : 'would have'}: {didWords(d.rule_would)}</p>}
      {d.fallback && <p className="text-amber-700">The rule ran instead: {d.fallback_says ?? d.fallback}</p>}
      {d.latency_ms != null && d.model && <p className="text-xs text-slate-500">
        {d.model} · {d.latency_ms} ms{d.usage?.output_tokens != null ? ' · ' + d.usage.output_tokens + ' tokens out' : ''}
      </p>}
      {onToggle && <button className="mt-1 text-xs font-semibold text-sky-700 underline" aria-expanded={open}
        onClick={onToggle}>{open ? 'Hide the detail' : 'Why, and what came of it'}</button>}
      {open && (detail ? <DecisionDetail d={detail} /> : <DetailLoader id={d.id} version={version} />)}
    </li>
  );
}

export default function AgentDecisions({ student, switches }) {
  const [runs, setRuns] = useState(undefined);
  const [chosen, setChosen] = useState(null);
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [open, setOpen] = useState(() => new Set());
  const [all, setAll] = useState(false);
  const [summary, setSummary] = useState(null);
  const runId = chosen ?? runs?.[0]?.run_id ?? null;
  const version = data?.run_id === runId ? data.revision : null;

  useEffect(() => {
    const controller = new AbortController();
    adminTeachingRuns(student.id, controller.signal)
      .then(list => { setRuns(list); setError(''); })
      .catch(e => { if (!controller.signal.aborted) { setRuns([]); setError(e.message); } });
    return () => controller.abort();
  }, [student.id]);

  useEffect(() => {
    if (!runId) return;
    let active = true;
    let timer;
    const controller = new AbortController();
    const read = async () => {
      try {
        const value = await adminTeachingDecisions(runId, -1, controller.signal);
        if (active) { setData(value); setError(''); }
      } catch (e) {
        if (active) setError(e.message);
      } finally {
        if (active) timer = setTimeout(read, 3000);
      }
    };
    read();
    return () => { active = false; controller.abort(); clearTimeout(timer); };
  }, [runId]);

  // Where the student stands: read again when the plan moves.
  useEffect(() => {
    const controller = new AbortController();
    adminTeachingStudent(student.id, controller.signal)
      .then(value => setSummary({ id: student.id, value }))
      .catch(() => { /* the decisions still show; the next move reads it again */ });
    return () => controller.abort();
  }, [student.id, version]);

  const shown = data?.run_id === runId ? data : null;
  const toggle = id => setOpen(prev => {
    const next = new Set(prev);
    if (next.has(id)) next.delete(id); else next.add(id);
    return next;
  });
  const listed = shown ? latestFirst(shown.decisions, 12, all) : [];
  return (
    <div className="mb-5">
      <h2 className="mb-2 text-sm font-bold text-slate-600">Tutor Agent · {student.username} · refreshes every 3 s</h2>
      {switches?.mode === 'off' && <p className="mb-2 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">
        Closed to students (TUTOR_AGENT_MODE=off). These are the records it kept; a plan left unfinished
        continues when it opens again.</p>}
      {switches && switches.mode !== 'off' && switches.model === 'off' &&
        <p className="mb-2 rounded-lg bg-amber-50 px-3 py-2 text-sm text-amber-800">
          The model is switched off (TUTOR_AGENT_MODEL=off): the rule decides every step until it is
          switched back on. In a plan given to the model, each of those decisions shows as a fallback.</p>}
      {summary?.id === student.id && <div className="mb-3"><StudentSummary s={summary.value} /></div>}
      <StudentPath student={student} version={version} />
      {runs === undefined && <p className="rounded-lg bg-white p-4 text-sm text-slate-600">Reading plans…</p>}
      {runs?.length === 0 && <p className="rounded-lg bg-white p-4 text-sm text-slate-600">{error || 'No Tutor Agent plans yet.'}</p>}
      {runs?.length > 0 && <>
        <label className="mb-2 flex items-center gap-2 text-sm text-slate-600">
          Plan
          <select className="min-w-0 max-w-full rounded border border-slate-300 bg-white px-2 py-1" value={runId ?? ''}
            onChange={e => setChosen(e.target.value)}>
            {runs.map(r => <option key={r.run_id} value={r.run_id}>
              {(r.started_at || '').slice(0, 16).replace('T', ' ')} · {r.policy} · {r.status} · {r.done} done
            </option>)}
          </select>
        </label>
        {error && <p className="text-sm text-rose-700">{error}</p>}
        {!shown ? <p className="rounded-lg bg-white p-4 text-sm text-slate-600">Reading decisions…</p>
          : shown.decisions.length === 0 ? <p className="rounded-lg bg-white p-4 text-sm text-slate-600">No decisions in this plan yet.</p>
            : <>
              <ol className="flex flex-col gap-2">{listed.map(d => <Decision key={d.id} d={d} version={version}
                open={open.has(d.id)} onToggle={() => toggle(d.id)} />)}</ol>
              {shown.decisions.length > 12 && <button className="mt-2 text-sm font-semibold text-sky-700 underline"
                onClick={() => setAll(!all)}>{all ? 'Show the newest 12' : `Show all ${shown.decisions.length}`}</button>}
            </>}
      </>}
    </div>
  );
}
