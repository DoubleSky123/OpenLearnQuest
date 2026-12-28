import { useEffect, useRef, useState } from 'react';
import { ArrowLeft, BookOpen, Focus, Pause, Play } from 'lucide-react';
import Mira from './Mira';
import MiraArt from './MiraArt';
import { Comparison, Demonstration, TaskSnapshot, TeachingBoard, VideoHelp, WhyThisTask } from './TeachingBoard';
import SkillReview from './SkillReview';
import {
  buttonLabel, canAsk, canQuestion, milestonesToShow, recapGroups, recapKind, recordedOnly, teacherUI, turnKey,
} from './presentation';
import { useMilestoneSeen, useShown, useTeachingRun } from './useTeachingRun';
import { challengeBody, openBody } from '../../services/teachingApi';
import { useTransport } from './transport';
import './teaching.css';

// Next to Mira: the actions that change how the student looks at the step (UI doc 2.2).
// Moving on (start, next, continue, finish) stays under the board.
const BESIDE_MIRA = new Set(['accept', 'decline', 'explain', 'help']);

const REPLY_TITLE = {
  how_to: 'How this works', why_task: 'Why this task', content_help: 'One step', self_explanation: 'Try it on the board',
  other: 'What I can do here', stale: 'This step changed', error: 'Sorry',
};

const MILESTONE_TITLE = { verified: 'Skill checked', retained: 'Still there days later', needs_check: 'Worth another look' };

// Keyboard users keep their place. The workspace is remounted for every turn, so the
// control just pressed is gone and the focus would fall back to the top of the page:
// it goes to the new screen's heading instead (programmatic focus shows no ring after
// a mouse click). Nothing moves when the student is somewhere else on the page.
function focusHeading(section) {
  const active = document.activeElement;
  if (!section || (active && active !== document.body)) return;
  const target = section.querySelector('h1') ?? section;
  if (!target.hasAttribute('tabindex')) target.setAttribute('tabindex', '-1');
  target.focus({ preventScroll: true });
}

function Result({ view }) {
  const { task, message, result } = view;
  const title = recordedOnly(task) ? 'Answer recorded' : result?.outcome === 'correct' ? 'Task complete' : 'Check complete';
  return <>
    <span className="ta-kind">{task.title}</span>
    <h1>{title}</h1>
    {result?.outcome === 'correct' && ['fill_blank', 'find_bug'].includes(task.kind)
      ? <TaskSnapshot task={task} />
      : result?.choice && <pre className="ta-choice">{result.choice}</pre>}
    <p className="ta-note">{message}</p>
    <WhyThisTask why={view.why} />
  </>;
}

// The recap in groups (doc 8.2): on your own, fixed it yourself, with help, still to
// check, each with one line saying why it is there.
function Summary({ view, onChallenge }) {
  return <>
    <h1>Your practice recap</h1>
    <p>Here’s how each exercise went.</p>
    {recapGroups(view.summary).map(group =>
      <section key={group.key} className={'ta-recap is-' + group.key} aria-label={group.title}>
        <h2>{group.title} <span>· {group.items.length}</span></h2>
        <p>{group.note}</p>
        <ul className="ta-summary">
          {group.items.map((item, i) => <li key={i}>
            <b>{item.title}{recapKind(item) && <small> · {recapKind(item)}</small>}</b>
            {group.key === 'check' && <span>{item.how_text}</span>}
          </li>)}
        </ul>
      </section>)}
    <SkillReview onChallenge={onChallenge} />
  </>;
}

// A judgement worth telling once (a skill checked, still there later, worth another
// look). The page confirms it was on screen; the server then stops sending it.
function MilestoneCard({ run, milestone, onChallenge }) {
  const card = useRef(null);
  useMilestoneSeen(run, milestone.event_id, card);
  return (
    <div ref={card} className={'ta-milestone is-' + milestone.type}>
      <strong>{MILESTONE_TITLE[milestone.type] ?? 'Progress'}</strong>
      <p>{milestone.says}</p>
      {milestone.evidence_summary && <details><summary>Why?</summary><p>{milestone.evidence_summary}</p></details>}
      {onChallenge && milestone.allowed_action === 'challenge' && milestone.scope?.startsWith('KC') &&
        <button className="ta-link" onClick={() => onChallenge(milestone.scope)}>Check it again now</button>}
    </div>
  );
}

// A question typed to Mira (UI doc 4.3): one line, sent once, never saved as text.
function AskTeacher({ ask, disabled, onReply, open, setOpen }) {
  const [text, setText] = useState('');
  const button = useRef(null);
  const closed = useRef(false);
  // closing the box (Close, Escape) puts the focus back on the button that opened it
  useEffect(() => {
    if (!open && closed.current) button.current?.focus();
    closed.current = false;
  }, [open]);
  function close() {
    closed.current = true;
    setOpen(false);
  }
  async function send(event) {
    event.preventDefault();
    const reply = await ask(text);
    if (!reply?.text && !reply?.in_turn) return;       // it did not get through: the words stay in the box
    onReply(reply);
    setText('');
    setOpen(false);
  }
  if (!open) return <button ref={button} type="button" className="ta-link" onClick={() => setOpen(true)}>Ask Mira a question</button>;
  return (
    <form className="ta-ask" onSubmit={send} onKeyDown={e => { if (e.key === 'Escape') close(); }}>
      <label>
        <span>Your question</span>
        <input autoFocus maxLength={300} value={text} onChange={e => setText(e.target.value)} />
      </label>
      <div className="ta-bar">
        <button type="submit" className="ta-pill" disabled={disabled || !text.trim()}>Ask</button>
        <button type="button" className="ta-link" onClick={close}>Close</button>
      </div>
      <p className="ta-hint">Mira can say how this exercise works, why it is in your plan, or show you one step.</p>
    </form>
  );
}

function HelpScreen({ view, after, toggle }) {
  const { help, task } = view;
  if (help.compare) return <Comparison compare={help.compare} />;
  if (help.video) return <VideoHelp video={help.video} />;
  if (help.demo) return <Demonstration demo={help.demo} after={after} toggle={toggle} />;
  return <><span className="ta-kind">{task.title}</span><h1>One hint</h1><p>{help.text}</p><TaskSnapshot task={task} /></>;
}

function Workspace({ run, onBack, quiet, reviewRef, onChallenge, onRestart }) {
  const { view, act, ask, answer, setAnswer, busy, problem } = run;
  const { screen, actions } = view;
  const card = useRef(null);
  const [after, setAfter] = useState(false);
  const [reply, setReply] = useState(null);
  const [asking, setAsking] = useState(false);
  const disabled = busy || !!problem?.retry;
  const ui = teacherUI(view, after);
  const guided = canAsk(view);
  const cards = milestonesToShow(view);
  useShown(view, card);
  // a new screen: its heading; a reply to a question: its "Back to this step" button
  // (the question box that held the focus is gone); back from it: the step's heading
  const back = useRef(null);
  const replied = useRef(false);
  useEffect(() => { focusHeading(card.current); }, []);
  useEffect(() => {
    if (reply) back.current?.focus();
    else if (replied.current) focusHeading(card.current);
    replied.current = !!reply;
  }, [reply]);

  function action(name, label, style = 'ta-primary') {
    if (!actions.includes(name)) return null;
    return <button className={style} disabled={disabled} onClick={() => act(name)}>{label}</button>;
  }

  const said = reply
    ? { title: REPLY_TITLE[reply.class] ?? 'Mira', text: reply.text, pose: reply.class === 'error' ? '' : 'explain' }
    : ui;
  const beside = reply ? [] : ui.buttons.filter(b => BESIDE_MIRA.has(b.action));
  const offer = view.offer && actions.includes('accept');

  return (
    <div className="ta-layout">
      <section ref={card} className="ta-paper" aria-busy={busy} aria-label="Learning activity">
        {screen === 'welcome' && <>
          <span className="ta-kind">Singly linked list</span>
          <h1>Practise with Mira</h1>
          <p>{view.message}</p>
          <p>Work through code and diagrams. Use “Get help” for a hint or a demonstration during practice. The independent check has no hints.</p>
        </>}
        {screen === 'task' && <TeachingBoard view={view} answer={answer} onChange={setAnswer} act={act} disabled={disabled} />}
        {screen === 'help' && <HelpScreen view={view} after={after} toggle={() => setAfter(!after)} />}
        {screen === 'result' && <Result view={view} />}
        {screen === 'paused' && <><h1>Practice paused</h1><p>{view.message}</p></>}
        {view.summary && <Summary view={view} onChallenge={['summary', 'ended'].includes(screen) ? onChallenge : null} />}
        {cards.map(m => <MilestoneCard key={m.event_id} run={view.run_id} milestone={m}
          onChallenge={['summary', 'ended'].includes(screen) ? onChallenge : null} />)}
        {view.pending && <p role="status" className="ta-note">Mira is choosing what comes next. You can keep working.</p>}
        {screen !== 'task' && <div className="ta-bar">
          {action('start', 'Start practice')}
          {action('continue', buttonLabel(view, 'continue', 'Back to the task'))}
          {screen === 'help' && action('decline', buttonLabel(view, 'decline', 'I’ll fix it myself'), 'ta-link')}
          {action('explain', buttonLabel(view, 'explain', 'Explain it to Mira'), 'ta-link')}
          {action('next', buttonLabel(view, 'next', 'Continue'))}
          {action('resume', 'Resume practice')}
          {action('finish', 'Finish practice')}
          {screen === 'ended' && onRestart && <button className="ta-primary" onClick={onRestart}>Start a new plan</button>}
          {screen === 'ended' && onBack && <button className={onRestart ? 'ta-link' : 'ta-primary'} onClick={onBack}>Back to learning path</button>}
        </div>}
        {(guided || offer) && screen === 'task' && !view.side && <div className="ta-help">
          {offer && action('accept', buttonLabel(view, 'accept', 'Show me'), 'ta-link')}
          {offer && action('decline', buttonLabel(view, 'decline', 'I’ll try myself'), 'ta-link')}
          {guided && !offer && action('help', 'Get help', 'ta-link')}
        </div>}
        {problem && <div role="alert" className="ta-note">
          {problem.message}
          {problem.retry && <button className="ta-link" onClick={problem.retry}>Retry</button>}
        </div>}
      </section>
      <Mira key={[after, quiet, reply?.text ?? ''].join('|')} {...said} quiet={quiet} hold={asking} reviewRef={reviewRef}>
        {!quiet && <>
          {beside.length > 0 ? <div className="ta-options">
            {beside.map(b => <button key={b.action} className="ta-pill" disabled={disabled} onClick={() => act(b.action)}>{b.label}</button>)}
          </div> : !reply && guided && <div className="ta-options">
            {action('help', view.offer ? 'Show me a hint' : 'Get help', 'ta-pill')}
          </div>}
          {reply && <div className="ta-options">
            <button ref={back} className="ta-pill" onClick={() => setReply(null)}>Back to this step</button>
          </div>}
          {canQuestion(view) && !reply &&
            <AskTeacher ask={ask} disabled={disabled} onReply={setReply} open={asking} setOpen={setAsking} />}
        </>}
      </Mira>
    </div>
  );
}

export default function TutorSession({ initialView, onBack, onOpen, embedded = false }) {
  const { sendMove } = useTransport();
  const run = useTeachingRun(initialView);
  const { view, busy, problem, act } = run;
  const [quiet, setQuiet] = useState(false);
  const [still, setStill] = useState(false);
  const [note, setNote] = useState(null);
  const reviewRef = useRef(null);
  const { done, planned } = view.progress;
  const key = turnKey(view);

  useEffect(() => { if (!embedded) window.scrollTo(0, 0); }, [key, embedded]);

  // A skill worth another look can be checked now: a new short plan (the server ends this one).
  async function challenge(goal) {
    setNote(null);
    try {
      const next = await sendMove(null, challengeBody(goal));
      onOpen?.(next);
    } catch (err) {
      setNote(err.status === 409 ? err.message : 'Couldn’t start the check. Please try again.');
    }
  }

  // After the end of a plan: the next one (the server starts it; nothing is resent).
  async function restart() {
    setNote(null);
    try {
      onOpen?.(await sendMove(null, openBody()));
    } catch {
      setNote('Couldn’t start a new plan. Please try again.');
    }
  }

  return (
    <main className={'ta-session' + (still ? ' mira-still' : '') + (embedded ? ' is-embedded' : '')}>
      <header>
        <div className="ta-wrap ta-bar">
          {onBack ? <button className="ta-link" onClick={onBack} disabled={busy}><ArrowLeft size={18} /> Learning path</button>
            : <span />}
          <div className="ta-tools">
            {!problem?.blocked && <button className="ta-mobile-mira" aria-label="Review with Mira" onClick={() => reviewRef.current?.review()}>
              <MiraArt />
            </button>}
            <button title="Focus mode" aria-label="Focus mode" aria-pressed={quiet} onClick={() => setQuiet(!quiet)}>
              <Focus size={19} /><span>Focus mode</span>
            </button>
            <button aria-label={still ? 'Resume motion' : 'Pause motion'} title={still ? 'Resume motion' : 'Pause motion'} onClick={() => setStill(!still)}>
              {still ? <Play size={18} /> : <Pause size={18} />}
            </button>
            {!problem?.blocked && view.actions.includes('pause') &&
              <button disabled={busy || !!problem?.retry} onClick={() => act('pause')}>Pause practice</button>}
          </div>
        </div>
      </header>
      <div className="ta-wrap">
        <div className="ta-bar ta-progress">
          <span><BookOpen size={19} /> Singly linked list</span><span>{done} / {planned} tasks</span>
        </div>
        {note && <p role="alert" className="ta-note">{note}</p>}
        {problem?.blocked ? <p role="alert">{problem.message}</p> :
          <Workspace key={key} run={run} quiet={quiet} onBack={onBack} reviewRef={reviewRef}
            onChallenge={onOpen ? challenge : null} onRestart={onOpen ? restart : null} />}
      </div>
    </main>
  );
}
