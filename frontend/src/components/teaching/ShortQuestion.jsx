import LabBoard from '../LabBoard';
import { ExampleCard, MoveButton } from './DiagramCards';
import { Code, LabExercise } from './TeachingBoard';
import { labWhole } from './lesson';
import { earlierPicks } from './presentation';

// The lab's diagram questions inside a lesson (TA6.6 E): a short exercise with hints, or a check
// without them. The lesson's other questions have the game's boards (LessonBoards); these have the
// card of the warm-up.

export const ACTIVITY_ID = 'lesson-activity';

/** What this question is for, over it: practice, or a check (`view.activity`). What that means
 * (one try, no hints) stands there while it is open. */
export function Activity({ view }) {
  const { activity, screen } = view;
  if (!activity?.title) return null;
  return (
    <div id={ACTIVITY_ID} className="mb-1.5">
      <p className="text-xs font-semibold border rounded-lg px-2.5 py-1 inline-block text-violet-800 bg-violet-50 border-violet-200">{activity.title}</p>
      {screen === 'task' && activity.note && <p className="mt-1 text-[13px] leading-snug text-gray-600">{activity.note}</p>}
    </div>
  );
}

/** What was answered, once it is over: the lines of a program under each other, anything else as a word. */
function Answer({ choice }) {
  if (!choice) return null;
  const lines = String(choice).split('\n');
  if (lines.length > 1) return <><p className="ta-caption">Your answer</p><Code lines={lines} /></>;
  return <p className="text-sm text-gray-700">Your answer: <code className="font-mono font-semibold text-gray-900">{choice}</code></p>;
}

/** `short`: lesson.shortQuestionOf. `unit`: the lesson's, over the title. */
export function ShortQuestion({ view, short, unit, act, busy, answer, setAnswer, headingRef, cardRef }) {
  const { result, screen, actions } = view;
  // some have their own title as the line over the diagram: it is said once
  const task = view.task.caption === view.task.title ? { ...view.task, caption: '' } : view.task;
  const over = screen === 'result';
  const wrong = !over && result?.outcome === 'wrong';
  const picks = over ? [] : earlierPicks(task);
  return (
    <div ref={cardRef} aria-busy={busy} className="ta-lab lm-quiz bg-white rounded-xl border border-gray-200 p-5 flex flex-col gap-2 min-w-0">
      <Activity view={view} />
      {unit && <p className="text-xs text-gray-500 font-medium">Unit {unit.number} · {unit.title}</p>}
      <h1 ref={headingRef} tabIndex={-1} aria-describedby={view.activity?.title ? ACTIVITY_ID : undefined}
        className="text-xl font-bold text-gray-900 outline-none">{task.title}</h1>
      <p className="text-sm text-gray-700">{task.prompt}</p>
      {over ? <>
        {task.caption && <p className="ta-caption">{task.caption}</p>}
        <LabBoard board={task.board} />
        <Code lines={task.code} active={task.active_line} />
        <Answer choice={result?.choice} />
      </> : <>
        <fieldset disabled={busy} className="ta-exercise min-w-0">
          <legend className="sr-only">{task.prompt}</legend>
          <LabExercise task={task} answer={answer} onChange={setAnswer} />
        </fieldset>
        {wrong && <p className="text-sm font-semibold text-red-700">Not quite.</p>}
        {picks.length > 0 && (
          <p className="text-sm text-gray-600">Your earlier picks: {picks.map(c => <code key={c} className="mr-1.5 font-mono font-semibold">{c}</code>)}</p>
        )}
        <div className="lm-moves mt-2">
          <button type="button" data-primary-move disabled={busy || !labWhole(task, answer)} onClick={() => act('submit', answer)}
            className="lm-btn is-primary">{short.submit}</button>
          {actions.includes('help') && <button type="button" disabled={busy} onClick={() => act('help')} className="lm-btn">💡 Hint</button>}
          {actions.includes('skip') && <button type="button" disabled={busy} onClick={() => act('skip')} className="lm-link">Skip this question</button>}
        </div>
      </>}
    </div>
  );
}

/** Help on one of them, in the question's place (`help`: lesson.shortHelpOf): its hint in words, or
 * the one line to watch run. */
export function ShortHelp({ help, title, act, busy, headingRef, cardRef }) {
  if (help.demo) {
    return <ExampleCard example={help} eyebrow="A hint · watch one line run" onward act={act} busy={busy} headingRef={headingRef} cardRef={cardRef} />;
  }
  return (
    <div ref={cardRef} className="ta-lab bg-white rounded-xl border border-gray-200 p-5 flex flex-col gap-3 min-w-0">
      <p className="text-xs font-semibold text-indigo-600 uppercase tracking-wide">A hint</p>
      <h1 ref={headingRef} tabIndex={-1} className="text-xl font-bold text-gray-900 outline-none">{title}</h1>
      <p className="text-[15px] leading-relaxed text-gray-800">{help.text}</p>
      {help.back && <div><MoveButton move={{ action: 'continue', label: help.back, primary: true }} act={act} busy={busy} /></div>}
    </div>
  );
}
