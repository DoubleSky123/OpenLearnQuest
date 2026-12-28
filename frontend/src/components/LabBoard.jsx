/**
 * The starting-point lab's diagram (board JSON from backend adaptive_boards.board:
 * { nodes: [{ id, value, next }], pointers: { name: id | null } }).
 *
 * The one reusable interaction the design asks for: click a node (or NULL) as
 * an answer, or change one arrow (click the node whose arrow changes, then where
 * it should point). Nodes are told apart by id, never by value: two nodes with
 * one value also show their id (65 B, 65 C), as the server's labels do. The
 * chain from head is drawn as a row; nodes outside it are drawn as their own
 * chains below ("not in the list"), so creating a node never looks like linking
 * it, and moving head away leaves the old nodes visibly chained together.
 */
const isNull = id => id == null;

function chainFrom(board) {
  const byId = Object.fromEntries(board.nodes.map(n => [n.id, n]));
  const path = [];
  for (let id = board.pointers.head; id && byId[id] && !path.includes(id); id = byId[id].next) path.push(id);
  return { byId, path };
}

/** Nodes outside the head chain, as chains: each starts at a node no other outside node points to. */
function detachedChains(board, byId, path) {
  const outside = board.nodes.filter(n => !path.includes(n.id));
  const ids = new Set(outside.map(n => n.id));
  const pointedAt = new Set(outside.map(n => n.next).filter(id => ids.has(id)));
  const used = new Set();
  const chains = [];
  for (const start of [...outside.filter(n => !pointedAt.has(n.id)), ...outside]) {   // a loop has no start: any node
    if (used.has(start.id)) continue;
    const chain = [];
    for (let id = start.id; id && ids.has(id) && !used.has(id); id = byId[id].next) {
      chain.push(id);
      used.add(id);
    }
    chains.push(chain);
  }
  return chains;
}

/** Without a head there is no "the list": a question about two lists (l1, l2) names each of them. */
const severalLists = board => !('head' in board.pointers);

/** A node's id, shown only when its value appears twice (the server's labels match). */
function twinsOf(board) {
  const count = {};
  board.nodes.forEach(n => { count[n.value] = (count[n.value] ?? 0) + 1; });
  return id => {
    const n = board.nodes.find(x => x.id === id);
    return n && count[n.value] > 1 ? id.toUpperCase() : null;
  };
}

function Node({ node, tag, names, state, onClick, disabled }) {
  const ring = state === 'picked' ? 'border-violet-600 bg-violet-50 ring-4 ring-violet-200'
    : state === 'source' ? 'border-amber-500 bg-amber-50 ring-4 ring-amber-200'
    : 'border-slate-400 bg-white';
  return (
    <span className="inline-flex flex-col items-center gap-1 shrink-0">
      <span className="h-4 text-[11px] font-mono font-semibold text-slate-700 whitespace-nowrap">
        {names.length > 0 && `${names.join(', ')} ↓`}
      </span>
      <button
        type="button" disabled={disabled} onClick={onClick}
        aria-label={`node ${node.value}${tag ? ` ${tag}` : ''}${names.length ? `, ${names.join(' and ')} ${names.length > 1 ? 'point' : 'points'} here` : ''}`}
        aria-pressed={state === 'picked' || state === 'source'}
        className={`h-11 min-w-11 px-2 rounded-full border-2 text-sm font-bold text-slate-800 transition
          ${ring} ${disabled ? 'cursor-default' : 'cursor-pointer hover:border-violet-500 focus-visible:outline focus-visible:outline-2 focus-visible:outline-violet-500'}`}
      >
        {node.value}
        {tag && <sub className="ml-0.5 text-[10px] font-semibold text-violet-700">{tag}</sub>}
      </button>
    </span>
  );
}

function NullBox({ state, onClick, disabled }) {
  return (
    <button
      type="button" disabled={disabled} onClick={onClick} aria-label="NULL"
      aria-pressed={state === 'picked'}
      className={`self-end mb-1.5 h-8 px-2 rounded-md border-2 border-dashed text-xs font-mono font-semibold transition
        ${state === 'picked' ? 'border-violet-600 bg-violet-50 text-violet-800 ring-4 ring-violet-200' : 'border-slate-300 text-slate-500'}
        ${disabled ? 'cursor-default' : 'cursor-pointer hover:border-violet-500'}`}
    >NULL</button>
  );
}

const Arrow = () => <span className="mb-3 text-slate-500" aria-hidden>→</span>;

/**
 * mode: 'view' | 'node' | 'link'
 * picked: node id / 'null' (node mode); link: { source, target } (link mode)
 */
export default function LabBoard({ board, mode = 'view', picked = null, link = null, onPick }) {
  const { byId, path } = chainFrom(board);
  const tagOf = twinsOf(board);
  const label = id => `${byId[id].value}${tagOf(id) ? ` ${tagOf(id)}` : ''}`;
  const arrowText = next => (next === '?' ? '?' : isNull(next) ? 'NULL' : byId[next] ? label(next) : '?');
  const names = id => Object.entries(board.pointers).filter(([, v]) => v === id).map(([k]) => k);
  // Grouping a node as detached would implicitly answer the question.
  // Keep the same neutral heap layout regardless of the masked edge's value.
  if (board.nodes.some(n => n.next === '?')) {
    return (
      <ul aria-label="Node fields" className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {board.nodes.map(n => (
          <li key={n.id} className="rounded-xl border border-slate-200 bg-slate-50 p-3 text-center">
            <div className="min-h-5 text-xs font-medium text-violet-700">{names(n.id).join(', ')}</div>
            <div className="font-mono text-lg font-bold text-slate-900">{label(n.id)}</div>
            <div className={`font-mono text-sm ${n.next === '?' ? 'font-bold text-violet-700' : 'text-slate-600'}`}>
              next → {arrowText(n.next)}
            </div>
          </li>
        ))}
      </ul>
    );
  }
  const several = severalLists(board);
  const chains = detachedChains(board, byId, path);
  const nullPointers = Object.entries(board.pointers).filter(([, v]) => isNull(v));
  const clickable = mode !== 'view';
  const stateOf = id => (mode === 'node' && picked === id ? 'picked'
    : mode === 'link' && link?.source === id ? 'source'
    : mode === 'link' && link?.target === id ? 'picked' : null);
  const nodeProps = n => ({
    node: n, tag: tagOf(n.id), names: names(n.id), state: stateOf(n.id), disabled: !clickable, onClick: () => onPick?.(n.id),
  });
  const last = path.length ? byId[path[path.length - 1]] : null;
  const loopsBack = last && !isNull(last.next) && last.next !== '?' && path.includes(last.next);
  const nullState = mode === 'node' && picked === 'null' ? 'picked' : mode === 'link' && link?.target === 'null' ? 'picked' : null;

  return (
    <div className="bg-slate-50 rounded-xl border border-slate-200 px-3 py-3 space-y-2 min-w-0">
      <div className={several ? 'hidden' : 'flex items-end gap-1.5 overflow-x-auto pb-1'}>
        {path.length === 0 && !several && (
          <span className="text-xs font-mono text-slate-600 self-center">head → NULL (an empty list)</span>
        )}
        {path.map((id, i) => (
          <span key={id} className="inline-flex items-end gap-1.5">
            <Node {...nodeProps(byId[id])} />
            {i < path.length - 1 && <Arrow />}
          </span>
        ))}
        {last && (
          <>
            <Arrow />
            {loopsBack ? (
              <span className="mb-3 text-xs font-mono text-slate-600">back to {label(last.next)}</span>
            ) : last.next === '?' ? (
              <span className="mb-2.5 h-8 px-2 inline-flex items-center rounded-md border-2 border-dashed border-amber-400 text-xs font-mono text-amber-700">?</span>
            ) : (
              <NullBox state={nullState} disabled={!clickable || (mode === 'link' && !link?.source)} onClick={() => onPick?.('null')} />
            )}
          </>
        )}
      </div>

      {chains.map(chain => {
        const end = byId[chain[chain.length - 1]].next;
        return (
          <div key={chain[0]} className={several ? '' : 'border-t border-dashed border-slate-300 pt-1.5'}>
            {!several && <p className="text-[11px] text-slate-500">not in the list</p>}
            <div className="flex items-end gap-1.5 overflow-x-auto pb-1">
              {chain.map((id, i) => (
                <span key={id} className="inline-flex items-end gap-1.5">
                  <Node {...nodeProps(byId[id])} />
                  {i < chain.length - 1 && <Arrow />}
                </span>
              ))}
              <Arrow />
              <span className="mb-3 text-xs font-mono text-slate-600 whitespace-nowrap">{arrowText(end)}</span>
            </div>
          </div>
        );
      })}

      {path.length === 0 && clickable && (
        <NullBox state={picked === 'null' ? 'picked' : null} disabled={!clickable} onClick={() => onPick?.('null')} />
      )}
      {nullPointers.length > 0 && (
        <p className="text-xs font-mono text-slate-600">{nullPointers.map(([k]) => `${k} → NULL${several ? ' (an empty list)' : ''}`).join(', ')}</p>
      )}
    </div>
  );
}
