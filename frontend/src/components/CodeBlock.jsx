import React from 'react';
import { blockText } from './blockText';

/**
 * Single code block — click to place/remove, no drag.
 * source='pool'     → click adds to assembly
 * source='assembly' → click returns to pool
 * A block from the lesson page carries its own text (blockText.js).
 */
export default function CodeBlock({ item, index, source, onClick, currentLevel, isCorrect = false, disabled = false }) {
  const text = blockText(item, currentLevel);

  const base = 'w-full text-left p-3 rounded-lg border font-mono text-xl transition-all cursor-pointer disabled:cursor-wait focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-violet-600';

  if (source === 'assembly') {
    return (
      <button
        type="button"
        disabled={disabled}
        onClick={() => onClick(index)}
        className={`${base} ${
          isCorrect
            ? 'bg-emerald-50 border-emerald-300 text-emerald-900'
            : 'bg-white border-gray-200 text-gray-800 hover:border-red-300 hover:bg-red-50'
        }`}
      >
        {text}
      </button>
    );
  }

  // pool block
  return (
    <button
      type="button"
      disabled={disabled}
      onClick={() => onClick(index)}
      className={`${base} bg-white border-gray-200 text-gray-800 hover:border-violet-400 hover:bg-violet-50`}
    >
      {text}
    </button>
  );
}
