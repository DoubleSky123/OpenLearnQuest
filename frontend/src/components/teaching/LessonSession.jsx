import { useCallback, useEffect, useRef, useState } from 'react';
import GameTopBar from '../shared/GameTopBar';
import NodeClassComment from '../shared/NodeClassComment';
import ConceptMasteryPanel from '../ConceptMasteryPanel';
import FinalHintCard from '../FinalHintCard';
import LinkedListHintAnimation from '../LinkedListHintAnimation';
import LabBoard from '../LabBoard';
import { LinkedListVisualiser } from '../GoalPattern';
import { getCurrentPattern } from '../../utils/helpers';
import GameMira, { MiraTopbarButton } from './GameMira';
import { LessonFillBlank, LessonFindBug, LessonOrdering } from './LessonBoards';
import { Code, LabExercise } from './TeachingBoard';
import SkillReview from './SkillReview';
import {
  BANNER_ICON, BANNER_STYLE, askedAbove, boardQuestion, canAskLesson, exampleOf, focusLost, instructionOf, labReady,
  lessonShownIds, lessonTurn, pendingLine, praiseId, praisedBefore, rememberPraise, resultMoves, thinkingLine,
  warmUpOf, welcomeMoves,
} from './lesson';
import { milestonesToShow, recapGroups, recapKind } from './presentation';
import { useConfirmShown, useMilestoneSeen, useTeachingRun } from './useTeachingRun';
import { lessonBody } from '../../services/teachingApi';
import { useTransport } from './transport';
import './gameMira.css';
import './teaching.css';

// The regular game's lesson with Mira (TA6.5 B6): a unit card of the learning path
// opens it. One page for every group: the game's layout (the question, the board,
// Mira and the concept bars), the server's run behind it. What the student picks is
// sent as a move; whether it was right, what Mira says, when the animation opens, the
// final hint and the next question all come from the server (Group A's rules, or the
// planner's choice checked by them in Group B). Nothing here judges an answer.
//
// A student's first lesson opens with a warm-up (TA6.5 phase D, the server's
// placement.py): two to four of the starting-point lab's diagram questions, no marks,
// "Not sure" is an answer; its first screen offers an example first and a skip. Then
// the lesson's first screen comes back and the first question is next.

const ASK_NOTE = 'Mira can say how this kind of question works, why it comes now, or give you a hint for this step.';
const MILESTONE_TITLE = { verified: 'Checked', retained: 'Still there days later', needs_check: 'Worth another look' };

// Mira's answers to typed questions, for GameMira: one at a time. Group A: the server's
// reviewed reply, in the reply box (the text is classified, never stored). Group B: the
// server asks Mira's planner (the text reaches the model, never the record) and her
// answer comes as her next turn (`in_turn`): the box then holds the question only, shown
// above her while she thinks and above her answer (lesson.askedAbove).
function useLessonConvo(run) {
  const [talk, setTalk] = useState({ question: null, at: null, seq: 0, reply: null, failed: false, notice: null,
    waiting: false, inTurn: false, rev: null });
  const seq = useRef(0);
  function ask(text, { at = null } = {}) {
    const question = String(text || '').trim();
    if (!question || talk.waiting || run.busy) return false;
    const n = ++seq.current;
    setTalk({ question, at, seq: n, reply: null, failed: false, notice: null, waiting: true, inTurn: false, rev: null });
    run.ask(question).then(reply => setTalk(cur => {
      if (cur.seq !== n) return cur;
      if (reply?.in_turn) return { ...cur, waiting: false, at: null, inTurn: true, rev: reply.revision ?? null };
      return { ...cur, waiting: false, reply: reply?.text ?? null, failed: !reply?.text };
    }));
    return true;
  }
  return { ...talk, streaming: false, ask };
}

function Banner({ banner }) {
  if (!banner?.text) return null;
  return (
    <p className={`text-xs font-semibold border rounded-lg px-2.5 py-1 mb-2 inline-block ${BANNER_STYLE[banner.kind] ?? BANNER_STYLE.review}`}>
      {BANNER_ICON[banner.kind] ?? '💡'} {banner.text}
    </p>
  );
}

function ListPair({ task, solved }) {
  const board = task.board || {};
  const cycle = task.operation === 'detectCycle';
  const current = solved && !cycle && Array.isArray(board.goalPattern) ? board.goalPattern : getCurrentPattern(board.initialNodes ?? []);
  return <>
    <div className="bg-gray-50 rounded-lg p-2.5 mb-2">
      <p className="text-gray-400 text-xs font-medium mb-1">{task.kind === 'fill_blank' && !solved ? 'Initial state' : 'Current state'}</p>
      {board.isMerge ? (
        <div className="space-y-2">
          <div>
            <p className="text-gray-400 text-[11px] font-medium mb-0.5">List 1</p>
            <LinkedListVisualiser values={board.l1Values ?? []} emptyLabel="Empty list" />
          </div>
          <div>
            <p className="text-gray-400 text-[11px] font-medium mb-0.5">List 2</p>
            <LinkedListVisualiser values={board.l2Values ?? []} emptyLabel="Empty list" />
          </div>
        </div>
      ) : (
        <LinkedListVisualiser values={current} emptyLabel="Empty list" highlight={solved} goalValues={board.goalPattern} cycleTo={board.cycleTo ?? null} />
      )}
    </div>
    <div className="bg-gray-50 rounded-lg p-2.5">
      <p className="text-gray-400 text-xs font-medium mb-1">Goal state</p>
      {cycle ? (
        board.cycleTo != null ? (
          <p className="text-sm text-amber-800">
            return <span className="font-mono font-bold">true</span> — the tail points back into the list, so a cycle exists
          </p>
        ) : (
          <p className="text-sm text-amber-800">
            return <span className="font-mono font-bold">false</span> — the list ends at NULL, so there is no cycle
          </p>
        )
      ) : (
        <LinkedListVisualiser values={board.goalPattern ?? []} emptyLabel="Empty list" nodeColor="bg-amber-50 border-amber-300 text-amber-800" />
      )}
    </div>
  </>;
}

function MilestoneCard({ run, milestone }) {
  const card = useRef(null);
  useMilestoneSeen(run, milestone.event_id, card);
  return (
    <div ref={card} className="bg-indigo-50 border border-indigo-200 rounded-xl px-4 py-3">
      <p className="text-indigo-900 text-sm font-semibold">✓ {MILESTONE_TITLE[milestone.type] ?? 'Progress'}</p>
      <p className="text-indigo-800 text-sm mt-0.5">{milestone.says}</p>
      {milestone.evidence_summary && (
        <details className="mt-1 text-xs text-indigo-700">
          <summary className="cursor-pointer font-semibold">Why?</summary>
          <p className="mt-1">{milestone.evidence_summary}</p>
        </details>
      )}
    </div>
  );
}

function MoveButton({ move, act, busy }) {
  return (
    <button type="button" data-primary-move={move.primary || undefined} disabled={busy} onClick={() => act(move.action)}
      className={`text-xs font-bold px-4 py-1.5 rounded-full transition-opacity disabled:opacity-60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600 ${
        move.primary ? 'bg-gradient-to-r from-violet-600 to-indigo-600 text-white hover:opacity-90' : 'bg-white border border-indigo-200 text-indigo-700 hover:bg-indigo-50'}`}>
      {move.label}
    </button>
  );
}

// The welcome, a pause, the recap: one card where the question and the board go.
function PageCard({ view, act, busy, onBack, headingRef }) {
  const { screen } = view;
  const unit = view.lesson?.unit;
  const done = screen === 'summary' || screen === 'ended' || view.status === 'ended';
  return (
    <div className="bg-white rounded-xl border border-gray-200 p-5 flex flex-col gap-3">
      {screen === 'welcome' && <>
        <p className="text-xs font-semibold text-indigo-600 uppercase tracking-wide">Lesson with Mira</p>
        <h1 ref={headingRef} tabIndex={-1} className="text-xl font-bold text-gray-900 outline-none">
          {unit ? `Unit ${unit.number} · ${unit.title}` : 'Your lesson'}
        </h1>
        {/* the unit's idea (and the warm-up's purpose, then its end) is Mira's line, up until
            Start: not said twice; the buttons' words are the server's (placement.labels) */}
        {welcomeMoves(view).length > 0 && <div className="flex flex-wrap gap-2">
          {welcomeMoves(view).map(m => <MoveButton key={m.action} move={m} act={act} busy={busy} />)}
        </div>}
      </>}
      {screen === 'paused' && <>
        <h1 ref={headingRef} tabIndex={-1} className="text-xl font-bold text-gray-900 outline-none">Paused</h1>
        <p className="text-sm text-gray-600">{view.message}</p>
        {view.actions.includes('resume') && <div>
          <MoveButton move={{ action: 'resume', label: 'Resume →', primary: true }} act={act} busy={busy} />
        </div>}
      </>}
      {done && <>
        <h1 ref={headingRef} tabIndex={-1} className="text-xl font-bold text-gray-900 outline-none">Lesson complete</h1>
        {recapGroups(view.summary).map(group => (
          <section key={group.key} aria-label={group.title}>
            <h2 className="text-sm font-semibold text-gray-800">{group.title} <span className="text-gray-400">· {group.items.length}</span></h2>
            <p className="text-xs text-gray-500">{group.note}</p>
            <ul className="mt-1 text-sm text-gray-700 list-disc pl-5">
              {group.items.map((item, i) => <li key={i}>{item.title}{recapKind(item) && <span className="text-gray-400"> · {recapKind(item)}</span>}</li>)}
            </ul>
          </section>
        ))}
        {/* what the server can say about each skill so far (TA4, read-only), content gaps
            included in plain words ("not enough different exercises to check this yet") */}
        <div className="ta-lab"><SkillReview /></div>
        <div>
          <button type="button" data-primary-move onClick={onBack}
            className="text-xs font-bold px-4 py-1.5 rounded-full bg-gradient-to-r from-violet-600 to-indigo-600 text-white hover:opacity-90 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600">
            Back to the learning path
          </button>
        </div>
      </>}
    </div>
  );
}

// A warm-up question: one of the lab's diagram questions, answered once, no marks.
function WarmUpCard({ view, warm, act, busy, answer, setAnswer, headingRef, cardRef }) {
  const { task } = view;
  const ready = labReady(answer);
  return (
    <div ref={cardRef} aria-busy={busy} className="ta-lab bg-white rounded-xl border border-gray-200 p-5 flex flex-col gap-2 min-w-0">
      <p className="text-xs font-semibold text-indigo-600 uppercase tracking-wide">Warm-up · question {warm.n} of up to {warm.most}</p>
      <h1 ref={headingRef} tabIndex={-1} className="text-xl font-bold text-gray-900 outline-none">{task.title}</h1>
      <p className="text-sm text-gray-700">{task.prompt}</p>
      <fieldset disabled={busy} className="ta-exercise min-w-0">
        <legend className="sr-only">{task.prompt}</legend>
        <LabExercise task={task} answer={answer} onChange={setAnswer} />
      </fieldset>
      <div className="flex flex-wrap items-center gap-2 mt-2">
        <button type="button" data-primary-move disabled={busy || !ready} onClick={() => act('submit', answer)}
          className="text-xs font-bold px-4 py-1.5 rounded-full bg-gradient-to-r from-violet-600 to-indigo-600 text-white hover:opacity-90 disabled:opacity-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600">
          {warm.submit}
        </button>
        {warm.skip && (
          <button type="button" disabled={busy} onClick={() => act('skip')}
            className="text-xs font-bold px-4 py-1.5 rounded-full bg-white border border-indigo-200 text-indigo-700 hover:bg-indigo-50 disabled:opacity-60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600">
            {warm.skip}
          </button>
        )}
      </div>
    </div>
  );
}

// The warm-up's example (before it begins): the lab's demo, run one line at a time.
function ExampleCard({ example, act, busy, headingRef, cardRef }) {
  const [after, setAfter] = useState(false);
  const { demo } = example;
  return (
    <div ref={cardRef} className="ta-lab bg-white rounded-xl border border-gray-200 p-5 flex flex-col gap-2 min-w-0">
      <p className="text-xs font-semibold text-indigo-600 uppercase tracking-wide">Warm-up · an example</p>
      <h1 ref={headingRef} tabIndex={-1} className="text-xl font-bold text-gray-900 outline-none">{demo.title}</h1>
      <p className="text-xs text-gray-500" aria-live="polite">{after ? 'After the line runs' : 'Before the line runs'}</p>
      <LabBoard board={after ? demo.board : demo.before} />
      <Code lines={demo.code} active={demo.active_line} />
      {after && <p className="text-sm text-indigo-900 bg-indigo-50 rounded-lg px-3 py-2">{demo.prompt}</p>}
      <div className="flex flex-wrap items-center gap-2 mt-1">
        <button type="button" data-primary-move onClick={() => setAfter(a => !a)}
          className="text-xs font-bold px-4 py-1.5 rounded-full bg-gradient-to-r from-violet-600 to-indigo-600 text-white hover:opacity-90 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600">
          {after ? 'Reset this line' : 'Run this line'}
        </button>
        {example.back && <MoveButton move={{ action: 'continue', label: example.back }} act={act} busy={busy} />}
      </div>
    </div>
  );
}

function LessonRun({ initialView, onBack, xp }) {
  const run = useTeachingRun(initialView);
  const { view, act, busy, problem, answer, setAnswer } = run;
  const { screen, task } = view;
  const warm = warmUpOf(view);                  // the first lesson's warm-up: a diagram question
  const example = exampleOf(view);              // its example, before it begins
  const onQuestion = (screen === 'task' || screen === 'result') && !!task && !warm;
  const convo = useLessonConvo(run);
  const turn = lessonTurn(view);
  // praise Mira said before this page opened (a reload, the lesson reopened) stays quiet
  const praise = praiseId(turn);
  const [heard] = useState(() => (praisedBefore(view.run_id, praise) ? praise : null));
  useEffect(() => { rememberPraise(view.run_id, praise); }, [view.run_id, praise]);
  const moves = resultMoves(view);
  const cards = milestonesToShow(view);
  const askable = canAskLesson(view);
  const instruction = instructionOf(task);

  // the animation: opened by the server's effect (a first wrong answer, the button); closed here
  const [closedAnimation, setClosedAnimation] = useState(null);
  const animationId = view.effect?.help_id ?? null;
  const animationOpen = !!animationId && closedAnimation !== animationId && !!task;

  // Mira's unread dot in the top bar (under 840px she scrolls away above the board)
  const boxRef = useRef(null);
  const [miraSeen, setMiraSeen] = useState({ visible: true, key: null });
  const miraKey = `${turn?.id ?? 0}:${convo.seq}`;
  const miraKeyRef = useRef(miraKey);
  useEffect(() => { miraKeyRef.current = miraKey; }, [miraKey]);
  const onMiraVisibility = useCallback(visible => setMiraSeen({ visible, key: miraKeyRef.current }), []);
  const miraUnread = !miraSeen.visible && miraSeen.key !== miraKey;

  // what the page confirms it showed (POST /shown): the question, Mira's line when it
  // holds a hint, the animation while open, the final hint once opened
  const boardRef = useRef(null);
  const miraRef = useRef(null);
  const animationRef = useRef(null);
  const finalRef = useRef(null);
  const exampleRef = useRef(null);
  const shown = lessonShownIds(view, { animationOpen, miraSeen: true });
  useConfirmShown(view.run_id, shown.task ?? null, boardRef);
  useConfirmShown(view.run_id, shown.help ?? null, exampleRef);
  useConfirmShown(view.run_id, shown.mira ?? null, miraRef);
  useConfirmShown(view.run_id, shown.animation ?? null, animationRef);
  useConfirmShown(view.run_id, shown.finalHint ?? null, finalRef);

  // leaving a finished lesson (its summary is up) ends it first: its unit card stops saying
  // Continue, and the record says when it ended
  const leave = async () => {
    if (screen === 'summary' && view.actions.includes('finish')) await act('finish');
    onBack();
  };

  // keyboard: a move that took the focused control away moves the focus to the next one
  // (the boards first: the next blank's options, the fix options), else the screen's
  // move (Start, Next, Resume), else its heading
  const headingRef = useRef(null);
  useEffect(() => {
    if (!focusLost()) return;
    const move = document.querySelector('[data-primary-move]:not([disabled])');
    (move ?? headingRef.current)?.focus({ preventScroll: true });
  }, [view.revision, screen]);

  return (
    <div className="min-h-screen bg-gray-50">
      <GameTopBar
        onBack={leave} xp={xp} showTimer={false} title="Stress-Free Mode"
        titleColor="text-indigo-600" barColor="bg-indigo-500"
        extra={<MiraTopbarButton unread={miraUnread} onClick={() => boxRef.current?.summon({ scroll: true })} />}
      />

      <div className="max-w-7xl mx-auto p-5">
        {problem && (
          <div role="alert" className="mb-4 bg-red-50 border border-red-200 rounded-xl px-4 py-2.5 text-sm text-red-700 flex items-center gap-3">
            <span className="flex-1">{problem.message}</span>
            {problem.retry && <button type="button" onClick={problem.retry} className="font-semibold underline">Retry</button>}
            {problem.blocked && <button type="button" onClick={onBack} className="font-semibold underline">Back to the learning path</button>}
          </div>
        )}
        {view.pending && (
          <p role="status" className="mb-4 text-sm text-gray-500">{pendingLine(view)}</p>
        )}

        {/* The game's layout with Mira: three columns on a wide screen, two from 840px
            (board | Mira), one below that (Mira above the board). */}
        <div className="flex flex-col gap-4 min-[840px]:grid min-[840px]:grid-cols-[minmax(0,1fr)_256px] lg:grid-cols-[minmax(0,1fr)_minmax(0,1fr)_288px] min-[840px]:items-start">
          {onQuestion ? <>
            {/* Col 1: the question */}
            <div className="order-1 flex flex-col gap-4 min-w-0 min-[840px]:col-start-1 min-[840px]:row-start-1">
              <div className="bg-white rounded-xl border border-gray-200 p-4">
                <Banner banner={view.banner} />
                {view.lesson?.unit && (
                  <p className="text-xs text-gray-400 font-medium mb-1">Unit {view.lesson.unit.number} · {view.lesson.unit.title}</p>
                )}
                <h1 ref={headingRef} tabIndex={-1} className="text-base font-semibold text-gray-900 mb-1 outline-none">{task.title}</h1>
                {instruction && <p className="text-sm text-indigo-600 font-medium mb-2">🎯 {instruction}</p>}
                <ListPair task={task} solved={screen === 'result'} />
                <div className="mt-2 flex flex-wrap gap-1.5">
                  {view.actions.includes('animate') && (
                    <button type="button" onClick={() => act('animate')}
                      className="text-xs bg-amber-400 text-white px-2 py-1 rounded-full hover:bg-amber-500 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-amber-600">
                      🎬 Animation
                    </button>
                  )}
                  {view.actions.includes('help') && (
                    <button type="button" onClick={() => act('help')}
                      className="text-xs bg-violet-500 text-white px-2 py-1 rounded-full hover:bg-violet-600 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-violet-700">
                      💡 Hint
                    </button>
                  )}
                </div>
              </div>
            </div>

            {/* Col 2: the board */}
            <div ref={boardRef} aria-busy={busy}
              className="order-3 flex flex-col gap-4 min-w-0 min-[840px]:col-start-1 min-[840px]:row-start-2 lg:col-start-2 lg:row-start-1">
              {screen === 'result' && (
                <div className="flex flex-wrap items-center gap-2.5 bg-emerald-50 border border-emerald-200 rounded-xl px-4 py-2.5">
                  <span className="text-emerald-700 font-bold text-sm">✓ Passed</span>
                  <div className="flex-1" />
                  {moves.map(m => <MoveButton key={m.action} move={m} act={act} busy={busy} />)}
                </div>
              )}
              {cards.map(m => <MilestoneCard key={m.event_id} run={view.run_id} milestone={m} />)}
              <NodeClassComment pseudocode={task.pseudocode ?? (task.blocks || []).map(b => b.label)} />
              {task.kind === 'fill_blank' && <LessonFillBlank key={task.instance_id} view={view} act={act} busy={busy} />}
              {task.kind === 'find_bug' && <LessonFindBug key={task.instance_id} view={view} act={act} busy={busy} />}
              {task.kind === 'ordering' && (
                <LessonOrdering key={task.instance_id} view={view} act={act} busy={busy}
                  placed={Array.isArray(answer) ? answer : []} setPlaced={setAnswer} />
              )}
              {screen === 'task' && view.final_hint?.available && (
                <div ref={finalRef}>
                  <FinalHintCard hint={view.final_hint} open={!!view.final_hint.answer} onOpen={() => act('reveal')} />
                </div>
              )}
            </div>
          </> : (
            <div className="order-1 min-w-0 min-[840px]:col-start-1 min-[840px]:row-start-1 lg:col-span-2">
              {warm ? (
                <WarmUpCard key={task.instance_id} view={view} warm={warm} act={act} busy={busy} answer={answer}
                  setAnswer={setAnswer} headingRef={headingRef} cardRef={boardRef} />
              ) : example ? (
                <ExampleCard key={example.helpId} example={example} act={act} busy={busy} headingRef={headingRef}
                  cardRef={exampleRef} />
              ) : (
                <PageCard view={view} act={act} busy={busy} onBack={leave} headingRef={headingRef} />
              )}
              {cards.length > 0 && <div className="mt-4 flex flex-col gap-3">
                {cards.map(m => <MilestoneCard key={m.event_id} run={view.run_id} milestone={m} />)}
              </div>}
            </div>
          )}

          {/* Col 3: the concept bars + Mira (sticky beside the board; under 840px Mira goes
              above the board and the bars to the end) */}
          <div className="contents min-[840px]:flex min-[840px]:flex-col min-[840px]:gap-4 min-[840px]:col-start-2 min-[840px]:row-start-1 min-[840px]:row-span-2 lg:col-start-3 lg:row-span-1 min-[840px]:sticky min-[840px]:top-[76px] min-[840px]:max-h-[calc(100vh-88px)] min-[840px]:overflow-y-auto min-[840px]:self-start">
            <div className="order-4 min-[840px]:order-none">
              <ConceptMasteryPanel conceptMastery={view.lesson?.concept_mastery ?? {}} />
            </div>
            <div ref={miraRef} className="order-2 min-[840px]:order-none">
              <GameMira
                turn={turn}
                thinking={!!view.pending}
                thinkingText={thinkingLine(view)}
                asked={askedAbove(convo, view, turn)}
                convo={convo}
                phase={screen === 'result' ? 'reviewing' : 'solving'}
                draftKey={`${task?.instance_id ?? screen}:${task?.active_slot ?? task?.phase ?? ''}`}
                questionKey={task?.instance_id ?? screen}
                onAction={id => act(id)}
                onVisibility={onMiraVisibility}
                boxRef={boxRef}
                paused={animationOpen || !!example}   // she waits while a demonstration is up (§8)
                calm={!!praise && praise === heard}
                askable={askable}
                busy={busy}
                askNote={ASK_NOTE}
              />
            </div>
          </div>
        </div>
      </div>

      {animationOpen && <>
        <span ref={animationRef} aria-hidden="true" className="fixed top-1/2 left-1/2 w-px h-px pointer-events-none" />
        <LinkedListHintAnimation question={boardQuestion(task)} onClose={() => setClosedAnimation(animationId)} />
      </>}
    </div>
  );
}

/**
 * The lesson for a unit card: opens (or resumes) the run of the unit `operation`
 * belongs to, then shows it. A retry resends the same request (the server answers a
 * resend with what it answered the first time).
 */
export default function LessonSession({ operation, onBack, xp }) {
  const { sendMove } = useTransport();
  const [view, setView] = useState(null);
  const [failure, setFailure] = useState(null);
  const [attempt, setAttempt] = useState(0);
  const body = useRef(null);

  useEffect(() => {
    const controller = new AbortController();
    body.current ??= lessonBody(operation);
    sendMove(null, body.current, AbortSignal.any([controller.signal, AbortSignal.timeout(20000)]))
      .then(opened => { if (!controller.signal.aborted) setView(opened); })
      .catch(err => {
        if (controller.signal.aborted) return;
        setFailure(err.status === 409 && err.message ? err.message
          : [401, 403].includes(err.status) ? 'Lessons with Mira aren’t open right now.'
          : 'Couldn’t open this lesson. Please try again.');
      });
    return () => controller.abort();
  }, [operation, sendMove, attempt]);

  if (view) return <LessonRun key={view.run_id} initialView={view} onBack={onBack} xp={xp} />;
  return (
    <div className="min-h-screen bg-gray-50">
      <GameTopBar onBack={onBack} xp={xp} title="Stress-Free Mode" titleColor="text-indigo-600" showTimer={false} />
      <div className="flex items-center justify-center h-64">
        {failure ? (
          <div role="alert" className="text-center">
            <p className="text-red-600 font-semibold mb-4">{failure}</p>
            <button type="button" onClick={() => { setFailure(null); setAttempt(a => a + 1); }}
              className="px-5 py-2 bg-indigo-600 text-white rounded-xl font-semibold mr-2">Try again</button>
            <button type="button" onClick={onBack} className="px-5 py-2 border border-gray-300 rounded-xl font-semibold text-gray-700">← Back</button>
          </div>
        ) : (
          <p role="status" className="text-gray-500 font-semibold">Opening your lesson…</p>
        )}
      </div>
    </div>
  );
}
