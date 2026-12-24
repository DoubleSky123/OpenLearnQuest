import { useState, useEffect, useMemo } from 'react';
import { LinkedListVisualiser } from './GoalPattern';
import { getCurrentPattern } from '../utils/helpers';
import ExecutionSnapshot from './ExecutionSnapshot';
import { fillBlankState } from '../services/tutorOpener';

/**
 * Fill-in-the-blank game board.
 * As the student fills each step, the linked list animates that step's effect
 * based on the same state that the tutor receives. For operations without
 * per-line snapshots we show the inputs, then the expected final result.
 *
 * Props:
 *   question       – question object with pseudocode, blanks, initialNodes, goalPattern
 *   onComplete(errorCount) – called when all blanks are correctly filled
 *   onError(pick, board) – pass the wrong pick and its board snapshot together
 *
 * The drawing is FillBlankView (below): this board judges a pick itself; the lesson
 * page (teaching/LessonBoards.jsx) draws the same view from the server's judgement.
 */
export default function FillBlankBoard({ question, onComplete, onError, onStateChange }) {
  const [filled,   setFilled]   = useState(() => question.blanks.map(() => null));
  const [errorIdx, setErrorIdx] = useState(null);   // line index with current error
  const [lastWrong, setLastWrong] = useState(null); // { lineIdx, word } — last wrong pick
  const [errors,   setErrors]   = useState(0);

  // AgenticSession keys this component by question.id. Every item starts
  // with fresh choices and no pending completion from the previous one.
  const board = useMemo(() => fillBlankState(question, filled, lastWrong), [question, filled, lastWrong]);

  // blanks may cover only a subset of pseudocode lines (easier difficulty).
  const blankByLine = useMemo(() => {
    const m = {};
    question.blanks.forEach((b, idx) => { m[b.line ?? idx] = { ...b, idx }; });
    return m;
  }, [question.blanks]);

  const blanks = useMemo(() => Object.fromEntries(question.blanks.map((b, idx) => [b.line ?? idx, {
    options: b.options.map(o => ({ key: o, label: o })),
    filled: filled[idx],
  }])), [question.blanks, filled]);

  const activeIdx = filled.findIndex(f => f === null);
  const allFilled = activeIdx === -1;

  // Keep the result visible briefly before the non-blocking pass strip.
  useEffect(() => {
    if (!allFilled) return;
    const timer = setTimeout(() => onComplete(errors), 1100);
    return () => clearTimeout(timer);
  }, [allFilled, errors, onComplete]);

  const handleOption = (lineIdx, word) => {
    const blank = blankByLine[lineIdx];
    if (!blank) return;
    if (word === blank.answer) {
      const next = [...filled];
      next[blank.idx] = word;
      setErrorIdx(null);
      setLastWrong(null);
      setFilled(next);
    } else {
      setErrorIdx(lineIdx);
      setLastWrong({ lineIdx, word });
      setErrors(count => count + 1);
      onError({ line: lineIdx, picked: word, answer: blank.answer },
        fillBlankState(question, filled, { lineIdx, word }));
    }
  };

  useEffect(() => {
    onStateChange?.(board);
  }, [board, onStateChange]);

  return (
    <FillBlankView
      pseudocode={question.pseudocode}
      blanks={blanks}
      activeLine={allFilled ? null : (question.blanks[activeIdx].line ?? activeIdx)}
      errorLine={errorIdx}
      errorText={errorIdx === null ? null
        : `Not quite — ${question.step_hints?.[errorIdx] ?? 'give it another thought.'}`}
      onPick={handleOption}
      done={allFilled}
      execution={board.execution}
      board={question}
    />
  );
}

/**
 * The fill-in board as drawn: the lines with their blanks, the options of the open
 * blank, and the list after the solved lines (fillBlankSteps' snapshot).
 *
 *   blanks      { [line]: { options: [{ key, label }], filled: label | null } }
 *   activeLine  the open blank's line (null: every blank filled)
 *   errorLine   the line whose last pick was wrong, errorText what the board says under it
 *   onPick(line, key)
 *   board       initialNodes, goalPattern, isMerge, l1Values, l2Values, cycleTo
 */
export function FillBlankView({ pseudocode, blanks, activeLine, errorLine = null, errorText = null, onPick,
  disabled = false, done, execution, board }) {
  const stateTitle = done ? 'Result' : !execution ? 'Initial state'
    : activeLine > 0 ? `Current state after step ${activeLine}` : 'Current state before step 1';

  return (
    <div className="flex flex-col gap-4 min-w-0">
      {/* Pseudocode lines */}
      <div className="bg-white rounded-xl border border-gray-200 p-4">
        <p className="text-xs font-semibold text-gray-400 mb-3 uppercase tracking-wide">
          Fill in each blank
        </p>
        <div className="flex flex-col gap-2">
          {pseudocode.map((step, lineIdx) => {
            const blank      = blanks[lineIdx];
            const filledWord = blank?.filled ?? null;
            const isActive   = blank ? lineIdx === activeLine : false;
            const isDone     = filledWord !== null;
            const hasError   = errorLine === lineIdx;
            const parts      = step.split('___');

            return (
              <div key={lineIdx}>
                <div className={`flex items-center gap-1.5 px-3 py-2 rounded-lg font-mono text-sm transition-all border ${
                  isDone    ? 'bg-emerald-50 border-emerald-200 text-emerald-800' :
                  hasError  ? 'bg-red-50 border-red-200 text-gray-800' :
                  isActive  ? 'bg-violet-50 border-violet-300 text-gray-800' :
                              'bg-gray-50 border-gray-100 text-gray-400'
                }`}>
                  <span className="text-gray-300 text-xs w-4 shrink-0">{lineIdx + 1}</span>
                  {parts.length === 2 ? (
                    <>
                      <span>{parts[0]}</span>
                      {filledWord ? (
                        <span className="bg-emerald-200 text-emerald-800 px-1.5 py-0.5 rounded font-semibold">
                          {filledWord}
                        </span>
                      ) : (
                        <span className={`px-2 py-0.5 rounded border-b-2 min-w-[3rem] text-center ${
                          isActive ? 'border-violet-400 animate-pulse bg-violet-100' : 'border-gray-300 bg-gray-100'
                        }`}>
                          ___
                        </span>
                      )}
                      <span>{parts[1]}</span>
                    </>
                  ) : (
                    <span>{step}</span>
                  )}
                </div>

                {isActive && !isDone && (
                  <div className="flex flex-wrap gap-2 mt-1.5 ml-6">
                    {blank.options.map(opt => (
                      <button
                        key={opt.key}
                        type="button"
                        disabled={disabled}
                        onClick={() => onPick(lineIdx, opt.key)}
                        className="px-3 py-1 bg-white border-2 border-violet-300 text-violet-700 rounded-lg text-sm font-mono font-semibold hover:bg-violet-50 hover:border-violet-500 transition-all disabled:opacity-60 disabled:cursor-wait focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-violet-600"
                      >
                        {opt.label}
                      </button>
                    ))}
                  </div>
                )}

                {hasError && errorText && (
                  <p className="text-red-500 text-xs ml-6 mt-1">{errorText}</p>
                )}
              </div>
            );
          })}
        </div>
      </div>

      {/* List state */}
      <div className="bg-white rounded-xl border border-gray-200 p-4">
        <p className="text-slate-600 text-xs font-semibold mb-2">{stateTitle}</p>
        {execution ? (
          <ExecutionSnapshot state={execution} />
        ) : board.isMerge && !done ? (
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
            values={done ? board.goalPattern : getCurrentPattern(board.initialNodes ?? [])}
            emptyLabel="Empty list"
            highlight={done}
            goalValues={board.goalPattern}
            cycleTo={board.cycleTo ?? null}
          />
        )}
      </div>
    </div>
  );
}
