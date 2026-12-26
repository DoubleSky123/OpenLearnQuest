import { useState } from 'react';
import LabBoard from '../LabBoard';
import { Code } from './TeachingBoard';

// Shared by the lesson page (its warm-up, TA6.5) and by finding a starting point before a
// unit (PlacementSession, TA6.6): both show the lab's diagrams.

const MAIN = 'bg-gradient-to-r from-violet-600 to-indigo-600 text-white hover:opacity-90';
const SIDE = 'bg-white border border-indigo-200 text-indigo-700 hover:bg-indigo-50';

/** One of the screen's moves as a button: `move` = { action, label, primary }. */
export function MoveButton({ move, act, busy }) {
  return (
    <button type="button" data-primary-move={move.primary || undefined} disabled={busy} onClick={() => act(move.action)}
      className={`text-xs font-bold px-4 py-1.5 rounded-full transition-opacity disabled:opacity-60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600 ${
        move.primary ? MAIN : SIDE}`}>
      {move.label}
    </button>
  );
}

/** The example before the questions (lesson.exampleOf): the lab's demo, run one line at a time.
 * `onward`: once the line has run, the way on is the button that stands out. */
export function ExampleCard({ example, eyebrow, onward = false, act, busy, headingRef, cardRef }) {
  const [after, setAfter] = useState(false);
  const { demo } = example;
  const seen = onward && after;
  return (
    <div ref={cardRef} className="ta-lab bg-white rounded-xl border border-gray-200 p-5 flex flex-col gap-2 min-w-0">
      <p className="text-xs font-semibold text-indigo-600 uppercase tracking-wide">{eyebrow}</p>
      <h1 ref={headingRef} tabIndex={-1} className="text-xl font-bold text-gray-900 outline-none">{demo.title}</h1>
      <p className="text-xs text-gray-500" aria-live="polite">{after ? 'After the line runs' : 'Before the line runs'}</p>
      <LabBoard board={after ? demo.board : demo.before} />
      <Code lines={demo.code} active={demo.active_line} />
      {after && <p className="text-sm text-indigo-900 bg-indigo-50 rounded-lg px-3 py-2">{demo.prompt}</p>}
      <div className="flex flex-wrap items-center gap-2 mt-1">
        <button type="button" data-primary-move={!seen || undefined} onClick={() => setAfter(a => !a)}
          className={`text-xs font-bold px-4 py-1.5 rounded-full ${seen ? SIDE : MAIN} focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-indigo-600`}>
          {after ? 'Reset this line' : 'Run this line'}
        </button>
        {example.back && <MoveButton move={{ action: 'continue', label: example.back, primary: seen }} act={act} busy={busy} />}
      </div>
    </div>
  );
}
