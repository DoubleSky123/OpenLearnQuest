import { useEffect, useRef, useState } from 'react';
import { Pause } from 'lucide-react';
import GameTopBar from '../shared/GameTopBar';
import ConfirmDialog, { SignInAgain, TryAgain } from './ConfirmDialog';
import { ExampleCard } from './DiagramCards';
import GameMira from './GameMira';
import Mira from './Mira';
import { exampleOf, focusLost, labReady, lessonShownIds, lessonTurn } from './lesson';
import { SIGNED_OUT, screenOf } from './learningPath';
import { besideTheCard, captionOf, firstMoves, placementLabel, placementScreen, questionCount } from './placement';
import { LabExercise } from './TeachingBoard';
import { useTransport } from './transport';
import { useConfirmShown, useTeachingRun } from './useTeachingRun';
import { endsBy } from '../../services/teachingApi';
import './teaching.css';
import './learning.css';

// Finding a starting point before any unit (TA6.6 C): the server's own run, one diagram
// question at a time. What was answered is saved, never judged on these screens: no tick, no
// cross, no colour for it, and no bar that would read as a score. Mira says the server's
// line and takes no question here. When it is over, the learning profile is next.

const SILENT = { question: null, at: null, seq: 0, streaming: false, inTurn: false, ask: () => false };

function Page({ xp, onMap, children }) {
  return (
    <div className="lm-page">
      {/* the slides would help with a question, and nobody would record that they did; the guide is
          about lives and a timer, and here are none */}
      <GameTopBar onBack={onMap} xp={xp} showTimer={false} guides={false} title="Stress-Free Mode" titleColor="text-indigo-600" />
      {children}
    </div>
  );
}

// What it is for and what it asks of them, before the first question: Mira's words, then the moves.
function Welcome({ view, turn, act, busy, headingRef }) {
  return <>
    <h1 ref={headingRef} tabIndex={-1}>{turn?.title || 'Find your starting point'}</h1>
    {turn && <div className="ta-entry lm-entry lm-saw"><Mira pose={turn.pose} text={turn.text} hold /></div>}
    <div className="lm-moves">
      {firstMoves(view).map(m => (
        <button key={m.action} type="button" disabled={busy} onClick={() => act(m.action)}
          className={`lm-btn${m.primary ? ' is-primary' : ''}`}>{m.label}</button>
      ))}
    </div>
  </>;
}

// What came of the last move when it was not the next screen. Until one that had no answer is
// sent again no other can be: "Try again" is then the only way on, and once the questions are
// closed the way back is.
function Notice({ problem, onMap }) {
  const box = useRef(null);
  const stuck = !!problem?.retry, closed = !!problem?.blocked;
  useEffect(() => { if (stuck || closed) box.current?.querySelector('button')?.focus(); }, [stuck, closed]);
  if (!problem) return null;
  const signedOut = problem.status === 401;
  return (
    <div ref={box} role="alert" className="lm-notice">
      <p>{stuck ? 'That didn’t go through.' : signedOut ? SIGNED_OUT : problem.message}</p>
      {stuck && <button type="button" className="lm-link" onClick={problem.retry}>Try again</button>}
      {closed && (signedOut ? <SignInAgain look="lm-link" />
        : <button type="button" className="lm-link" onClick={onMap}>Back to the learning path</button>)}
    </div>
  );
}

function QuestionCard({ session, headingRef, cardRef }) {
  const { view, act, busy, problem, answer, setAnswer } = session;
  const { task, actions } = view;
  const [ending, setEnding] = useState(false);
  const endButton = useRef(null);
  // a move without an answer can only be sent again: until then the choice stays as it is
  const stuck = !!problem?.retry;
  const closed = !!problem?.blocked;
  const still = busy || stuck || closed;
  const main = useRef(null);
  useEffect(() => { if (stuck) main.current?.focus(); }, [stuck]);
  return (
    <div ref={cardRef} aria-busy={busy} className="lm-sheet ta-lab">
      <div className="lm-count">
        <span>{questionCount(view)}</span>
        {actions.includes('pause') && (
          <button type="button" className="lm-link" disabled={still} onClick={() => act('pause')}>
            <Pause size={16} aria-hidden="true" />{placementLabel(view, 'pause')}
          </button>
        )}
      </div>
      <h1 ref={headingRef} tabIndex={-1}>{task.title}</h1>
      <p className="lm-prompt">{task.prompt}</p>
      <fieldset disabled={still} className="ta-exercise">
        <legend className="sr-only">{task.prompt}</legend>
        <LabExercise task={{ ...task, caption: captionOf(task) }} answer={answer} onChange={setAnswer} />
      </fieldset>
      {stuck && <p role="alert" className="lm-problem mt-4">{problem.message}</p>}
      <div className="lm-moves mt-5">
        <button ref={main} type="button" className={`lm-btn is-primary${busy ? ' is-waiting' : ''}`}
          aria-disabled={busy || undefined} disabled={closed || (!still && !labReady(answer))}
          onClick={() => { if (stuck) problem.retry(); else if (!busy) act('submit', answer); }}>
          {stuck ? 'Try again' : placementLabel(view, 'submit')}
        </button>
        {actions.includes('skip') && (
          <button type="button" className="lm-btn" disabled={still} onClick={() => act('skip')}>{placementLabel(view, 'skip')}</button>
        )}
      </div>
      <div className="lm-foot">
        <p>You can leave and come back: your place is saved. Ending closes these questions for good.</p>
        {actions.includes('finish') && (
          <button ref={endButton} type="button" className="lm-link" disabled={still} onClick={() => setEnding(true)}>{placementLabel(view, 'finish')}</button>
        )}
      </div>
      {ending && (
        <ConfirmDialog title="End the questions?" text="You cannot go on with them later. Your answers so far stay saved."
          opener={endButton} onClose={() => setEnding(false)}>
          <div className="lm-moves">
            <button type="button" className="lm-btn is-primary" onClick={() => setEnding(false)}>Go on with the questions</button>
            <button type="button" className="lm-btn" onClick={() => { setEnding(false); act('finish'); }}>{placementLabel(view, 'finish')}</button>
          </div>
        </ConfirmDialog>
      )}
    </div>
  );
}

// Nothing to answer on this screen: what it is, and the ways on. `way` = { label, go }.
function NoteCard({ title, way = null, busy = false, onMap, headingRef }) {
  return (
    <div className="lm-sheet">
      <h1 ref={headingRef} tabIndex={-1}>{title}</h1>
      <div className="lm-moves mt-5">
        {way && <button type="button" className="lm-btn is-primary" disabled={busy} onClick={way.go}>{way.label}</button>}
        <button type="button" className={`lm-btn${way ? '' : ' is-primary'}`} onClick={onMap}>Back to the learning path</button>
      </div>
    </div>
  );
}

function PlacementRun({ initialView, xp, onMap, onProfile, onLesson }) {
  const session = useTeachingRun(initialView);
  const { view, act, busy, problem } = session;
  const screen = placementScreen(view);
  const turn = lessonTurn(view);
  const example = exampleOf(view);

  // what the page confirms it showed (POST /shown): the question, the example
  const cardRef = useRef(null);
  const shown = lessonShownIds(view);
  useConfirmShown(view.run_id, shown.task ?? null, cardRef);
  useConfirmShown(view.run_id, shown.help ?? null, cardRef);

  // over: the learning profile, or the map when it was skipped
  const next = screen === 'placed' ? screenOf(view) : null;
  useEffect(() => {
    if (next) (next === 'path' ? onMap : onProfile)();
  }, [next, onMap, onProfile]);

  // each screen and each question starts at its top, with the focus on its heading
  const headingRef = useRef(null);
  const place = `${screen}:${view.task?.instance_id ?? ''}`;
  const first = useRef(place);
  useEffect(() => {
    headingRef.current?.focus({ preventScroll: true });
    if (first.current !== place) window.scrollTo(0, 0);
    first.current = null;
  }, [place]);
  // an answer can take what had the focus away: another window moved on, the choice is gone
  // and the button that sent it is off
  useEffect(() => {
    if (focusLost()) headingRef.current?.focus({ preventScroll: true });
  }, [view.revision, problem?.message]);

  if (next) return <Page xp={xp} onMap={onMap} />;
  const waits = busy || !!problem?.retry || !!problem?.blocked;
  if (screen === 'welcome') return (
    <Page xp={xp} onMap={onMap}>
      <main className="lm-sheets is-welcome">
        <Notice problem={problem} onMap={onMap} />
        <Welcome view={view} turn={turn} act={act} busy={waits} headingRef={headingRef} />
      </main>
    </Page>
  );
  const held = screen !== 'question';
  return (
    <Page xp={xp} onMap={onMap}>
      <main className={`lm-columns is-${screen}`}>
        <div className="lm-main">
          {/* the question says it itself, beside its answer */}
          {!(screen === 'question' && problem?.retry) && <Notice problem={problem} onMap={onMap} />}
          {screen === 'paused' && (
            <NoteCard title="Paused" way={{ label: placementLabel(view, 'resume'), go: () => act('resume') }} busy={waits} onMap={onMap} headingRef={headingRef} />
          )}
          {screen === 'example' && (
            <ExampleCard example={example} eyebrow="An example" onward act={act} busy={waits} headingRef={headingRef} cardRef={cardRef} />
          )}
          {screen === 'question' && <QuestionCard key={view.task.instance_id} session={session} headingRef={headingRef} cardRef={cardRef} />}
          {screen === 'lesson' && (
            <NoteCard title={`You chose ${view.lesson.unit ? `Unit ${view.lesson.unit.number}` : 'a unit'} in another window.`}
              way={{ label: 'Go to the lesson', go: () => onLesson(view) }} onMap={onMap} headingRef={headingRef} />
          )}
          {screen === 'unavailable' && <NoteCard title={view.placement.text} onMap={onMap} headingRef={headingRef} />}
          {screen === 'other' && <NoteCard title="This can’t be shown right now." onMap={onMap} headingRef={headingRef} />}
        </div>
        {turn && !['lesson', 'unavailable', 'other'].includes(screen) && (
          <div className="lm-side">
            <GameMira turn={besideTheCard(turn)} convo={SILENT} thinking={false} draftKey={place} questionKey={place}
              askable={false} paused={held} busy={busy} />
          </div>
        )}
      </main>
    </Page>
  );
}

/**
 * Finding a starting point. It comes here open from the learning map (`opened`, its view);
 * after a refresh `run` names it: it is read, nothing is opened. `onMap`: back to the
 * map (the place is saved), `onProfile`: it is over, `onLesson(view)`: another window
 * already chose a unit.
 */
export default function PlacementSession({ opened = null, run = null, xp, onMap, onProfile, onLesson }) {
  const { readRun } = useTransport();
  const [view, setView] = useState(opened);
  const [failure, setFailure] = useState(null);
  const [turn, setTurn] = useState(0);
  useEffect(() => {
    if (opened || !run) return undefined;
    const controller = new AbortController();
    readRun(run, endsBy(controller.signal, 20000))
      .then(read => { if (!controller.signal.aborted) setView(read); })
      .catch(err => {
        if (controller.signal.aborted) return;
        setFailure(err.status === 401 ? { signedOut: true, text: SIGNED_OUT }
          : [403, 404].includes(err.status) ? { text: 'These questions aren’t open right now.' }
          : { again: true, text: 'Your questions didn’t load.' });
      });
    return () => controller.abort();
  }, [opened, run, readRun, turn]);

  if (view) return <PlacementRun key={view.run_id} initialView={view} xp={xp} onMap={onMap} onProfile={onProfile} onLesson={onLesson} />;
  return (
    <Page xp={xp} onMap={onMap}>
      <main className="lm-columns">
        {failure ? (
          <div role="alert" className="lm-sheet lm-main">
            <p className="lm-problem">{failure.text}</p>
            <div className="lm-moves mt-5">
              {failure.signedOut && <SignInAgain />}
              {failure.again && <TryAgain asking={failure.asking} onClick={() => { setFailure({ ...failure, asking: true }); setTurn(t => t + 1); }} />}
              <button type="button" className={`lm-btn${failure.again || failure.signedOut ? '' : ' is-primary'}`} onClick={onMap}>Back to the learning path</button>
            </div>
          </div>
        ) : <p role="status" className="lm-loading">Loading your questions…</p>}
      </main>
    </Page>
  );
}
