import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, ArrowRight, CircleCheck, CircleDashed, GitBranch, History, RotateCcw, Sprout, UserRound } from 'lucide-react';
import { adminApi } from '../services/api';
import { LabScreen } from './AdaptiveLab';
import './controllerStudio.css';

const answer = choice => ({ action: 'answer', choice });
const move = action => ({ action });
const steps = (...values) => values.map(v => v.startsWith('/') ? move(v.slice(1)) : answer(v));
const close = steps('curr.next', '/next', 'b>null', '/next');
const profiles = [
  { key: 'links', title: 'Pointer confusion',
    text: 'Follows a loop but expects a variable assignment to change a link.',
    entry: steps('b', 'c', 'c', 'b'),
    plan: steps('curr', 'null', 'd', '/continue', 'c>d').concat(close) },
  { key: 'intro', title: 'First encounter',
    text: 'Needs practice reading a diagram. Starts with one pointer move.',
    entry: steps('unsure', 'unsure'),
    plan: steps('/continue', 'c', '/next', 'a>b', '/next', 'curr', 'd', '/continue', 'c>d',
      'curr.next', '/next', 'c>null', '/continue', 'b>null', '/next') },
  { key: 'loop', title: 'Loop tracing',
    text: 'Reads a single condition but needs to trace a whole loop.',
    entry: steps('b', 'b', 'null', 'no'),
    plan: steps('c', '/next', 'next', '/next', 'curr', 'null', 'null').concat(close) },
  { key: 'head', title: 'Head insertion',
    text: 'Can traverse the list. Needs to preserve a reference before overwriting it.',
    entry: steps('b', 'b', 'c', 'a'),
    plan: steps('line2', '/next', 'preserve', '/next').concat(close) },
  { key: 'order', title: 'Independent',
    text: 'Ready to arrange the entire operation and transfer it to a deletion.',
    entry: steps('b', 'b', 'c', 'b'),
    plan: steps('create,start,walk,link', '/next', 'b>null', '/next') },
];
const stageNames = {
  start: 'Welcome', diagnostic: 'Entry check', recommend: 'Starting point', trial: 'Practice',
  result: 'Feedback', probe: 'Prediction', aside: 'Guided practice', demo: 'Demonstration', done: 'Summary',
};
const actionNames = {
  ASK: 'Ask a question', RECOMMEND: 'Suggest a starting point', DEMO: 'Show one step',
  RESPECT: 'Follow the student’s choice', TRY: 'Try it on the board', RESULT: 'Give feedback',
  RETRY: 'Return to the exercise', START: 'Start practice', DONE: 'Review the session',
  TRANSFER: 'Check independent transfer', NEXT: 'Move to the next exercise',
  SIMPLIFY: 'Simplify the problem', RETURN: 'Return to the start',
};

function DecisionPanel({ data }) {
  const latest = data.recent[0];
  const stage = data.screen === 'trial' && data.phase === 'transfer'
    ? 'Transfer' : stageNames[data.screen];
  return (
    <aside className="ctl-panel" aria-label="Controller decisions">
      <header><GitBranch size={18} /> Teaching decision <span>{latest?.mode === 'shadow' ? 'Shadow' : 'Rule-based'}</span></header>
      <div className="ctl-decision" aria-live="polite">
        <div className="ctl-kicker">{data.concept || stage}</div>
        <h2>{latest ? actionNames[latest.act] || latest.act : 'Waiting for the first move'}</h2>
        {latest && <p className="ctl-reason">{latest.reason}</p>}
        <dl>
          {latest && <><dt>Observed</dt><dd>{latest.observation}{latest.outcome && <span className={'ctl-outcome ' + latest.outcome}>{latest.outcome}</span>}</dd></>}
          <dt>On screen</dt><dd>{stage}{data.focus && ' · ' + data.focus}</dd>
          {data.hypothesis && <><dt>Hypothesis</dt><dd>{data.hypothesis}</dd></>}
          {data.route && <><dt>Starting point</dt><dd>{data.route}</dd></>}
        </dl>
        {data.entry.length > 0 && <div className="ctl-entry" aria-label="Diagnostic evidence">
          {data.entry.map(item => <span key={item.key} className={'ctl-outcome ' + item.outcome}>{item.key} · {item.outcome}</span>)}
        </div>}
        {data.results.length > 0 && <div className="ctl-results">
          {data.results.map(item => <p key={item.task}>
            {['missed', 'skipped'].includes(item.how)
              ? <CircleDashed size={14} className="ctl-incomplete" /> : <CircleCheck size={14} />}
            {item.text}
          </p>)}
        </div>}
      </div>
      {latest && <div className="ctl-log">
        <h3><History size={16}/> Recent decisions</h3>
        <ol>{data.recent.map(event => <li key={event.step}>
          <span>{event.step}</span>
          <details>
            <summary>{event.observation} <b>{event.act}</b></summary>
            <p>{event.reason}</p><code>{event.rule}</code>
          </details>
        </li>)}</ol>
      </div>}
    </aside>
  );
}

export function LiveDecisions({ student }) {
  const [snapshot, setSnapshot] = useState(undefined);
  const [error, setError] = useState('');
  useEffect(() => {
    let active = true, timer;
    const read = async () => {
      try {
        const value = await adminApi.labDecisions(student.id);
        if (active) { setSnapshot(value); setError(''); }
      } catch (e) {
        if (active) { setError(e.message); setSnapshot(null); }
      } finally {
        if (active) timer = setTimeout(read, 3000);
      }
    };
    read();
    return () => { active = false; clearTimeout(timer); };
  }, [student.id]);
  return (
    <div className="mb-5">
      <h2 className="text-sm font-bold text-slate-600 mb-2">Adaptive Lab · {student.username} · refreshes every 3 s</h2>
      {snapshot ? <DecisionPanel data={snapshot}/> :
        <p className="text-sm p-4 rounded-lg bg-white text-slate-600">{error || (snapshot === null ? 'No lab activity yet.' : 'Reading decisions…')}</p>}
    </div>
  );
}

export default function ControllerStudio({ preview = adminApi.previewLab, onBack }) {
  const [profile, setProfile] = useState(profiles[0]);
  const [moves, setMoves] = useState([]);
  const [display, setDisplay] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const serial = useRef(0);
  const script = [move('begin'), ...profile.entry, move('start'), ...profile.plan];
  const aligned = moves.every((m,i) => m.action === script[i]?.action && (m.choice ?? null) === (script[i]?.choice ?? null));
  const next = aligned && script[moves.length];

  async function show(list, selected = profile) {
    const request = ++serial.current;
    setBusy(true);
    setError('');
    try {
      const result = await preview(list);
      if (request !== serial.current) return;
      setProfile(selected);
      setMoves(list);
      setDisplay(result);
    } catch (e) {
      if (request === serial.current) setError(e.message);
    } finally {
      if (request === serial.current) setBusy(false);
    }
  }
  useEffect(() => {
    show([]);
    return () => { serial.current += 1; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const view = display?.view;
  const reset = () => show([]);
  const respond = (action, choice = null) => action === 'restart' ? reset() : show([...moves, { action, choice }]);
  return (
    <main className="ctl-studio">
      <div className="ctl-top"><div>
        {onBack && <button onClick={onBack} aria-label="Back to dashboard"><ArrowLeft size={19}/></button>}
        <span className="ctl-brand"><GitBranch size={19}/></span> OpenLearnQuest
        <span className="ctl-divider"/> <span className="ctl-lab">Adaptive Lab</span>
        <span className="ctl-mode">Instructor demo</span>
      </div></div>
      <div className="ctl-shell">
        <section className="ctl-controls" aria-label="Simulated student">
          <div className="ctl-selector"><Sprout size={20}/>
            <select aria-label="Student profile" disabled={busy} value={profile.key}
              onChange={e => show([], profiles.find(p => p.key === e.target.value))}>
              {profiles.map(p => <option key={p.key} value={p.key}>{p.title}</option>)}
            </select>
          </div>
          <p>{profile.text}</p>
          <div className="ctl-actions">
            <button title="Restart this demo" aria-label="Restart demo" onClick={reset} disabled={busy}><RotateCcw size={16}/></button>
            <button title="Undo last move" aria-label="Undo move" onClick={() => show(moves.slice(0,-1))} disabled={busy || !moves.length}><ArrowLeft size={16}/></button>
            {aligned && moves.length < profile.entry.length + 1 &&
              <button disabled={busy} onClick={() => show(script.slice(0,profile.entry.length+1))}>Skip to practice</button>}
            {next && <button className="ctl-primary" disabled={busy} onClick={() => show([...moves,next])}>
              Next move <ArrowRight size={16}/>
            </button>}
          </div>
        </section>
        {error && <p className="p-3 text-red-800 bg-red-50 my-2 rounded-xl" role="alert">{error}</p>}
        <div className="ctl-grid">
          <section className="ctl-board">
            <div className="ctl-head"><UserRound size={17}/> Student view
              <span>{view?.task?.phase === 'transfer' ? 'Transfer' : stageNames[view?.screen]}</span></div>
            {view && <LabScreen key={profile.key + moves.length} view={view} busy={busy} act={respond}/>}
            <p className="ctl-note">{view?.screen === 'done'
              ? 'Run complete. Pick another profile or restart to try a different path.'
              : aligned ? 'Use Next move to follow the simulated student, or try the exercise yourself.'
              : 'You’re choosing the answers. Use Undo to return to the guided path.'}</p>
          </section>
          {display && <DecisionPanel data={display.teacher}/>}
        </div>
        <footer>Simulated activity only. No grades or student records are saved. <span>{display?.teacher.policy}</span></footer>
      </div>
    </main>
  );
}

