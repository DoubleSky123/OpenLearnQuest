import { useState, useEffect, useRef } from 'react';
import { LinkedListVisualiser } from './GoalPattern';
import { getCurrentPattern } from '../utils/helpers';
import { executeLinkedListOperation } from '../services/linkedListOperations';
import { findBugState } from '../services/tutorOpener';

/**
 * Find-the-bug game board.
 * Phase 1: Student clicks the buggy line.
 * Phase 2: Student selects the correct fix from options.
 * Props same as FillBlankBoard.
 *
 * The drawing is FindBugView (below): this board judges a pick itself; the lesson
 * page (teaching/LessonBoards.jsx) draws the same view from the server's judgement.
 */
export default function FindBugBoard({ question, onComplete, onError, onStateChange }) {
  const [phase,       setPhase]       = useState('identify');  // 'identify' | 'fix' | 'done'
  const [selectedLine, setSelectedLine] = useState(null);
  const [wrongLine,   setWrongLine]   = useState(null);
  const [wrongFix,    setWrongFix]    = useState(null);
  const [nodes,       setNodes]       = useState(question.initialNodes ?? []);
  const [errors,      setErrors]      = useState(0);
  const timer = useRef(null);
  // The parent keys the board by question. Never complete the next question
  // from an animation started on the previous one.
  useEffect(() => () => clearTimeout(timer.current), []);

  // Lift board state for the tutor (services/tutorOpener.js): the buggy code as
  // shown, where the student is, and the `focus` the tutor panel opens on.
  useEffect(() => {
    if (!onStateChange) return;
    onStateChange(findBugState(question, { phase, selectedLine, wrongLine, wrongFix }));
  }, [phase, wrongLine, wrongFix]); // eslint-disable-line

  const handleLineClick = (lineIdx) => {
    if (phase !== 'identify') return;
    if (lineIdx === question.bug_line) {
      setSelectedLine(lineIdx);
      setWrongLine(null);
      setPhase('fix');
    } else {
      setWrongLine(lineIdx);
      const next = errors + 1;
      setErrors(next);
      // kind 'suspect': a correct line was taken for the bug (no option was chosen)
      onError({ kind: 'suspect', line: lineIdx, picked: question.pseudocode[lineIdx],
                answer: `line ${question.bug_line + 1}` },
              findBugState(question, { phase, selectedLine, wrongLine: lineIdx }));
    }
  };

  const handleFixChoice = (fix) => {
    if (phase !== 'fix') return;
    if (fix === question.fix) {
      setWrongFix(null);
      setPhase('done');
      // Execute correct operation to show result
      timer.current = setTimeout(() => {
        try {
          const r = executeLinkedListOperation(
            question.operation,
            question.initialNodes ?? [],
            question.operationValue,
            question.operationPosition,
          );
          setNodes(r.nodes);
        } catch {
          // A missing visualization should not discard a correct fix.
        }
        timer.current = setTimeout(() => onComplete(errors), 600);
      }, 400);
    } else {
      setWrongFix(fix);
      const next = errors + 1;
      setErrors(next);
      onError({ line: question.bug_line, picked: fix, answer: question.fix },
              findBugState(question, { phase, selectedLine, wrongFix: fix }));
    }
  };

  const wrongLineText = wrongLine !== null && question.step_hints?.[wrongLine]
    ? `This line is doing its job — ${question.step_hints[wrongLine]}`
    : 'Look more carefully — think about what result each step produces.';
  const wrongFixText = `That's not right — ${question.step_hints?.[selectedLine]
    ?? 'think about what pointer gets lost with the buggy version.'}`;

  return (
    <FindBugView
      pseudocode={question.pseudocode}
      phase={phase}
      foundLine={selectedLine}
      wrongLine={wrongLine}
      wrongLineText={wrongLineText}
      fixOptions={(question.options ?? []).map(o => ({ key: o, label: o }))}
      wrongFix={wrongFix}
      wrongFixText={wrongFixText}
      onLine={handleLineClick}
      onFix={handleFixChoice}
      explanation={question.bug_explanation}
      listValues={getCurrentPattern(nodes)}
      board={question}
    />
  );
}

/**
 * The find-the-bug board as drawn.
 *
 *   phase       'identify' (looking for the line) | 'fix' | 'done'
 *   foundLine   the bug's line once found
 *   wrongLine   the line last taken for the bug that is fine; wrongLineText under it
 *   fixOptions  [{ key, label }]; wrongFix the key of the last wrong fix, wrongFixText under them
 *   onLine(line), onFix(key)
 *   fixedText   (optional) the repaired line, shown in its place when done
 *   over        (optional) no more tries here: nothing is asked for any more (with `disabled`)
 *   listValues  the list drawn under the code; board: isMerge, l1Values, l2Values, goalPattern, cycleTo
 *
 * While the line is looked for, each line is a button (the keyboard can pick one).
 */
export function FindBugView({ pseudocode, phase, foundLine = null, wrongLine = null, wrongLineText = null,
  fixOptions = [], wrongFix = null, wrongFixText = null, onLine, onFix, disabled = false, fixedText = null,
  explanation = null, over = false, listValues, board }) {
  const isDone = phase === 'done';
  const focusRing = 'focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-violet-600';

  return (
    <div className="flex flex-col gap-4">
      {/* Phase instructions */}
      <div className="bg-amber-50 border border-amber-200 rounded-xl px-4 py-2.5">
        <p className="text-amber-800 text-sm font-semibold">
          {over && 'This question is over'}
          {phase === 'identify' && !over && '🐛 Click the line that contains the bug'}
          {phase === 'fix'      && !over && '🔧 Now choose the correct fix for line ' + (foundLine + 1)}
          {phase === 'done'     && '✅ Bug found and fixed!'}
        </p>
      </div>

      {/* Pseudocode */}
      <div className="bg-white rounded-xl border border-gray-200 p-4">
        <div className="flex flex-col gap-1.5">
          {pseudocode.map((step, lineIdx) => {
            const isBugLine    = lineIdx === foundLine;
            const isWrong      = lineIdx === wrongLine;
            const isClickable  = phase === 'identify';

            let lineClass = 'bg-gray-50 border-gray-100 text-gray-700';
            if (isDone && isBugLine) {
              lineClass = 'bg-emerald-50 border-emerald-300 text-emerald-800';
            } else if (isBugLine) {
              lineClass = 'bg-violet-50 border-violet-300 text-violet-800';
            } else if (isWrong) {
              lineClass = 'bg-red-50 border-red-200 text-red-700';
            } else if (isClickable) {
              lineClass = 'bg-gray-50 border-gray-200 text-gray-700 hover:bg-violet-50 hover:border-violet-300 cursor-pointer';
            }
            const inner = <>
              <span className="text-gray-300 text-xs w-4 shrink-0">{lineIdx + 1}</span>
              <span className="flex-1">{isDone && isBugLine && fixedText ? fixedText : step}</span>
              {isDone && isBugLine && <span className="text-emerald-600 text-xs font-sans">← fixed</span>}
              {isWrong && <span className="text-red-500 text-xs font-sans">← not here</span>}
            </>;
            const cls = `flex items-center gap-2 px-3 py-2 rounded-lg font-mono text-sm border transition-all ${lineClass}`;

            return (
              <div key={lineIdx}>
                {isClickable ? (
                  <button type="button" disabled={disabled} onClick={() => onLine(lineIdx)}
                    className={`w-full text-left ${cls} disabled:cursor-wait ${focusRing}`}>
                    {inner}
                  </button>
                ) : (
                  <div className={cls}>{inner}</div>
                )}
                {isWrong && wrongLineText && (
                  <p className="text-red-400 text-xs ml-6 mt-0.5">{wrongLineText}</p>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* Fix options (phase 2) */}
      {phase === 'fix' && (
        <div className="bg-white rounded-xl border border-violet-200 p-4">
          <p className="text-xs font-semibold text-violet-600 mb-3">
            What should line {foundLine + 1} say?
          </p>
          <div className="flex flex-col gap-2">
            {fixOptions.map(opt => (
              <button
                key={opt.key}
                type="button"
                disabled={disabled}
                onClick={() => onFix(opt.key)}
                className={`px-3 py-2 rounded-lg border font-mono text-sm text-left transition-all disabled:cursor-wait ${focusRing} ${
                  wrongFix === opt.key
                    ? 'bg-red-50 border-red-300 text-red-700'
                    : 'bg-white border-gray-200 text-gray-700 hover:border-violet-400 hover:bg-violet-50'
                }`}
              >
                {opt.label}
              </button>
            ))}
          </div>
          {wrongFix !== null && wrongFixText && (
            <p className="text-red-400 text-xs mt-2">{wrongFixText}</p>
          )}
        </div>
      )}

      {/* Bug explanation (after done) */}
      {isDone && explanation && (
        <div className="bg-white rounded-xl border border-emerald-200 p-4">
          <p className="text-xs font-semibold text-emerald-600 mb-1">Why was this a bug?</p>
          <p className="text-emerald-800 text-sm">{explanation}</p>
        </div>
      )}

      {/* List state */}
      <div className="bg-white rounded-xl border border-gray-200 p-4">
        <p className="text-gray-400 text-xs font-medium mb-1">
          {isDone ? 'Correct result' : 'Current state'}
        </p>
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
          <LinkedListVisualiser
            values={listValues}
            emptyLabel="Empty list"
            highlight={isDone}
            goalValues={board.goalPattern}
            cycleTo={board.cycleTo ?? null}
          />
        )}
      </div>
    </div>
  );
}
