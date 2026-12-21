import { Fragment } from 'react';
import { detachedNodes, nodeLabel } from '../services/fillBlankSteps';

function NodeToken({ state, id, index }) {
  const names = Object.keys(state.pointers).filter(k => state.pointers[k] === id);
  const color = names.includes('newNode') ? 'bg-emerald-50 border-emerald-500 text-emerald-800'
    : names.includes('temp') ? 'bg-rose-50 border-rose-400 text-rose-800'
    : names.includes('curr') ? 'bg-amber-50 border-amber-400 text-amber-900'
    : names.includes('head') ? 'bg-indigo-50 border-indigo-400 text-indigo-800'
    : 'bg-white border-slate-300 text-slate-700';
  return (
    <span className="inline-flex flex-col items-center shrink-0 gap-1">
      <span className="h-4 text-[11px] font-medium text-slate-700 font-mono whitespace-nowrap">
        {names.join(', ')}{names.length > 0 && ' ↓'}
      </span>
      <span className={`h-10 min-w-10 px-1 inline-flex items-center justify-center rounded-full border-2 text-sm font-semibold motion-safe:transition-colors ${color}`}>
        {nodeLabel(state, id)}
      </span>
      <span className="h-4 text-[11px] text-slate-500">{index}</span>
    </span>
  );
}

/** The chain from head and the live node outside it (if any) are independent.
 * Rendering them in one row used to invent a link at createNode and prematurely
 * hide the node held by temp before free(temp). */
export default function ExecutionSnapshot({ state }) {
  const detached = detachedNodes(state);
  const inactive = Object.entries(state.pointers)
    .filter(([name, id]) => name !== 'head' && (id == null || state.nodes[id].freed));

  return (
    <div aria-live="polite" className="min-w-0">
      <div className="bg-slate-50 rounded-xl border border-slate-200 px-3 py-2">
        <div className="flex items-center gap-1 overflow-x-auto min-h-[72px]">
          {state.path.map((id, index) => (
            <Fragment key={id}>
              <NodeToken state={state} id={id} index={index} />
              <span className="text-slate-400">→</span>
            </Fragment>
          ))}
          <span className="text-slate-600 text-xs font-mono whitespace-nowrap">
            {state.path.length ? 'NULL' : `head → ${nodeLabel(state, state.pointers.head)}`}
          </span>
        </div>

        {detached.map(n => (
          <div key={n.id} className="flex flex-wrap items-center gap-x-3 border-t border-dashed border-slate-300 pt-1">
            <span className="text-slate-500 text-xs">Outside the head chain</span>
            <span className="inline-flex items-center gap-1">
              <NodeToken state={state} id={n.id} />
              <span className="text-slate-600 font-mono text-xs">→ {nodeLabel(state, n.next)}</span>
            </span>
          </div>
        ))}
        {inactive.length > 0 && (
          <p className="text-slate-600 text-xs font-mono">
            {inactive.map(([k, id]) => `${k} → ${nodeLabel(state, id)}`).join(', ')}
          </p>
        )}
      </div>
      <p className="text-sm text-indigo-700 text-center mt-2">{state.note}</p>
    </div>
  );
}
