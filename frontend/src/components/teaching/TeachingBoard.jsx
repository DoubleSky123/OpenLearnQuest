import { useEffect, useRef } from 'react';
import { ArrowDown, ArrowUp, X } from 'lucide-react';
import LabBoard from '../LabBoard';
import { boardLines, buttonLabel, earlierPicks, instructions, recordedOnly, taskName, videoLink } from './presentation';

export function Code({ lines, active, onLine, selected }) {
  if (!lines?.length) return null;
  return (
    <div className="ta-code" aria-label="Pseudocode">
      {lines.map((line, index) => {
        const content = <><span>{index + 1}</span><code>{line}</code></>;
        return onLine ? (
          <button key={index} aria-pressed={selected === index} onClick={() => onLine(index)}>
            {content}
          </button>
        ) : <div key={index} className={active === index ? 'ta-highlight' : ''}>{content}</div>;
      })}
    </div>
  );
}

function OperationBoard({ board }) {
  const nodes = board.initialNodes || [];
  const chain = values => [...values, 'NULL'].join(' → ');
  return (
    <div className="ta-operation">
      {board.isMerge ? <>
        <p>List 1 · {chain(board.l1Values)}</p><p>List 2 · {chain(board.l2Values)}</p>
      </> : <p>head → {nodes.map(n => n.value + ' → ')}{board.cycleTo != null ? 'cycle to index ' + board.cycleTo : 'NULL'}</p>}
      {board.operationValue != null && <p>Value · {board.operationValue}</p>}
      {board.operationPosition != null && <p>Position · {board.operationPosition}</p>}
    </div>
  );
}

function Options({ options, value, pick }) {
  return <div className="ta-options">{options.map(o =>
    <button key={o.id} aria-pressed={value === o.id} onClick={() => pick(o.id)}>{o.label}</button>
  )}</div>;
}

// Keyboard users keep their place. A line that was added or removed leaves the list it
// was in, and a moved line's button can end up disabled (or moved out from under the
// focus), so the focus goes to the next sensible control, never back to the top of
// the page: after adding, the next available line (the last line's Remove once every
// slot is full: one Tab from there is the Check button); after removing, the next
// line's Remove (the first available line when none is left); after moving, the moved
// line's button for the same direction (the other one at the top or the bottom).
function focusAfter(box, want) {
  const nth = (selector, index) => {
    const els = [...box.querySelectorAll(selector)];
    return els[Math.min(index, els.length - 1)];
  };
  const removes = '.ta-ordered [data-act="remove"]';
  const available = '.ta-options button:not(:disabled)';
  if (want.list === 'moved') {
    const row = box.querySelectorAll('.ta-ordered')[want.index];
    return row?.querySelector('[data-act="' + want.dir + '"]:not(:disabled)')
      ?? row?.querySelector('[data-act]:not(:disabled)');
  }
  if (want.list === 'available') return nth(available, want.index) ?? nth(removes, Infinity);
  return nth(removes, want.index) ?? nth(available, 0);
}

function Order({ items, count, value, onChange }) {
  const blocks = value?.blocks || [];
  const box = useRef(null);
  const refocus = useRef(null);
  useEffect(() => {
    const want = refocus.current;
    refocus.current = null;
    if (want && box.current) focusAfter(box.current, want)?.focus();
  });
  function set(ids, want) {
    refocus.current = want;
    onChange({ kind: 'order', blocks: ids });
  }
  function move(index, delta) {
    const ids = [...blocks];
    ids.splice(index + delta, 0, ids.splice(index, 1)[0]);
    set(ids, { list: 'moved', index: index + delta, dir: delta < 0 ? 'up' : 'down' });
  }
  return (
    <div className="ta-order" ref={box}>
      <h3>Your program · {blocks.length} / {count}</h3>
      {blocks.map((id, i) =>
        <div className="ta-ordered" key={id}>
          <code>{i + 1}. {items.find(item => item.id === id).label}</code>
          <button data-act="up" aria-label={'Move line ' + (i + 1) + ' up'} disabled={!i} onClick={() => move(i, -1)}><ArrowUp size={16} /></button>
          <button data-act="down" aria-label={'Move line ' + (i + 1) + ' down'} disabled={i === blocks.length - 1} onClick={() => move(i, 1)}><ArrowDown size={16} /></button>
          <button data-act="remove" aria-label={'Remove line ' + (i + 1)}
            onClick={() => set(blocks.filter(b => b !== id), { list: 'program', index: i })}><X size={16} /></button>
        </div>
      )}
      <h3>Available lines</h3>
      <div className="ta-options">
        {items.filter(o => !blocks.includes(o.id)).map((o, i) =>
          <button key={o.id} disabled={blocks.length >= count}
            onClick={() => set([...blocks, o.id], { list: 'available', index: i })}>{o.label}</button>
        )}
      </div>
    </div>
  );
}

export function LabExercise({ task, answer, onChange }) {
  const { pick, choices, board } = task;
  const link = pick === 'link';
  const choose = option_id => onChange({ kind: 'choice', option_id });
  const label = id => choices.find(o => o.id === id)?.label ?? '…';
  function select(id) {
    if (!link) return choose(id);
    if (answer?.source && !answer.target) onChange({ ...answer, target: id });
    else if (id !== 'null') onChange({ kind: 'link', source: id });
  }
  return (
    <>
      <p className="ta-caption">{task.caption}</p>
      <LabBoard board={board} mode={pick === 'node' || link ? pick : 'view'}
        link={link ? answer : null} picked={answer?.option_id} onPick={select} />
      <Code lines={task.code} active={task.active_line} />
      {link && <>
        <p>Choose the node whose arrow changes, then select its destination.</p>
        {answer?.source && <div className="ta-bar"><code>{label(answer.source)}.next → {label(answer.target)}</code>
          <button className="ta-link" onClick={() => onChange(null)}>Clear link</button></div>}
      </>}
      {pick === 'option' && <Options options={choices} value={answer?.option_id} pick={choose} />}
      {pick === 'node' && <>
        <p>{answer ? 'Your prediction · ' + label(answer.option_id) : 'Choose a node or NULL on the diagram.'}</p>
        <Options options={choices.filter(o => o.id === 'unsure')} value={answer?.option_id} pick={choose} />
      </>}
      {pick === 'order' && <Order items={choices} count={orderSize(task)} value={answer} onChange={onChange} />}
    </>
  );
}

// The single lab ordering activity currently asks for four of five lines.
// Authored ordering exercises supply their own number of slots.
function orderSize(task) {
  return task.kind === 'ordering' ? task.slots : 4;
}

function OperationExercise({ task, answer, onChange }) {
  const slot = task.kind === 'fill_blank' && task.slots.find(s => s.slot_id === task.active_slot);
  const linePhase = task.kind === 'find_bug' && task.phase === 'line';
  return (
    <>
      <OperationBoard board={task.board} />
      <Code lines={boardLines(task)} active={slot ? slot.line : task.found_line}
        selected={answer?.line} onLine={linePhase ? line => onChange({ kind: 'line', line }) : null} />
      {slot && <Options options={slot.options} value={answer?.option_id}
        pick={option_id => onChange({ kind: 'blank', slot_id: slot.slot_id, option_id })} />}
      {task.phase === 'fix' && <Options options={task.fix_options} value={answer?.option_id}
        pick={option_id => onChange({ kind: 'fix', option_id })} />}
      {task.kind === 'ordering' && <Order items={task.blocks} count={orderSize(task)} value={answer} onChange={onChange} />}
    </>
  );
}

export function TaskSnapshot({ task }) {
  const slot = task.kind === 'fill_blank' && task.slots.find(s => s.slot_id === task.active_slot);
  return <>
    {task.kind === 'lab' ? <LabBoard board={task.board} /> : <OperationBoard board={task.board} />}
    <Code lines={boardLines(task)} active={slot ? slot.line : task.active_line ?? task.found_line} />
  </>;
}

// Why this exercise is in the plan: one reviewed sentence for the decision behind it.
export function WhyThisTask({ why }) {
  if (!why?.text) return null;
  return <details className="ta-why"><summary>Why this task?</summary><p>{why.text}</p></details>;
}

export function TeachingBoard({ view, answer, onChange, act, disabled }) {
  const { task, result } = view;
  const ready = answer && (answer.kind !== 'link' || answer.target)
    && (answer.kind !== 'order' || answer.blocks.length === orderSize(task));
  const neutral = recordedOnly(task);
  const submit = ['transfer', 'assessment', 'challenge'].includes(task.purpose) ? 'Submit once'
    : neutral ? 'Record prediction' : task.purpose === 'explain' ? 'Tell Mira' : 'Check answer';
  const earlier = earlierPicks(task);
  // a side question inside a teaching step: leaving it is "I'll fix it myself" (or "never mind")
  const leave = view.side && view.actions.includes('decline');
  // The teacher's line once the student has answered here: a side question has no public
  // result (a repair that is not it yet is said only in words), and back on their own
  // exercise after help the line says what comes next.
  const said = view.message && (result || earlier.length > 0);
  return (
    <>
      {view.side?.of && <span className="ta-side">A side question for “{view.side.of}”</span>}
      <span className="ta-kind">{taskName(task)}</span>
      <h1>{task.title}</h1>
      <p>{instructions(task)}</p>
      <WhyThisTask why={view.why} />
      <fieldset disabled={disabled} className="ta-exercise">
        {task.kind === 'lab'
          ? <LabExercise task={task} answer={answer} onChange={onChange} />
          : <OperationExercise task={task} answer={answer} onChange={onChange} />}
        {earlier.length > 0 && <p className="ta-earlier">Your earlier picks: {earlier.map(c => <code key={c}>{c}</code>)}</p>}
        {said && <p role="status" className="ta-note">{view.message}</p>}
        <div className="ta-bar">
          {view.actions.includes('submit') && <button className="ta-primary" disabled={!ready} onClick={() => act('submit', answer)}>{submit}</button>}
          {view.actions.includes('skip') && <button className="ta-link" onClick={() => act('skip')}>Skip task</button>}
          {leave && <button className="ta-link" onClick={() => act('decline')}>
            {buttonLabel(view, 'decline', task.purpose === 'explain' ? 'Never mind' : 'I’ll fix it myself')}
          </button>}
        </div>
      </fieldset>
    </>
  );
}

// After a reason that is not it: the student's line and the finished program, each
// run on the same list (reviewed demos, never drawn by the page).
export function Comparison({ compare }) {
  const sides = [['Your line', compare.yours], ['The finished program', compare.right]].filter(([, d]) => d);
  return (
    <>
      <h1>Two programs, one list</h1>
      <p>{compare.say}</p>
      <div className="ta-compare">
        {sides.map(([label, demo]) => <figure key={label}>
          <figcaption>{label}</figcaption>
          <LabBoard board={demo.board} />
          <Code lines={demo.code} active={demo.active_line} />
        </figure>)}
      </div>
    </>
  );
}

// A short video from the tutor's library: its title and link only.
export function VideoHelp({ video }) {
  const url = videoLink(video);
  return (
    <>
      <h1>A short video</h1>
      {url
        ? <p><a className="ta-video" href={url} target="_blank" rel="noopener noreferrer">{video.title || 'Open the video'}</a></p>
        : <p>{video?.title || 'The video is not available right now.'}</p>}
      <p>Watch it, then come back to your exercise.</p>
    </>
  );
}

export function Demonstration({ demo, after, toggle }) {
  return (
    <>
      <h1>{demo.title}</h1>
      <p>{after ? 'After execution' : 'Before execution'}</p>
      <LabBoard board={after ? demo.board : demo.before} />
      <Code lines={demo.code} active={demo.active_line} />
      {after && <p className="ta-note">{demo.prompt}</p>}
      <button className="ta-link" onClick={toggle}>{after ? 'Reset this line' : 'Run this line'}</button>
    </>
  );
}
