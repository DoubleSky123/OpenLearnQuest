import { useEffect, useMemo, useRef, useState } from 'react';
import TutorSession from './TutorSession';
import { Decision } from './AgentDecisions';
import { StudentSummary } from './TeacherDetail';
import { TransportContext } from './transport';
import { keepTrajectory, lastView, moveLabel, originNotice, sandboxTransport } from './studio';

// The teacher's demo of the Tutor Agent (design doc TA6 item 2, 8.3). The middle is the
// student's real page; every move it sends is replayed with all the earlier ones by the
// sandbox (POST /api/teaching/admin/preview, or /teaching/preview on the local demo
// server): a throwaway database, the real orchestrator, rules and guards, no account,
// no model. Beside it: each move and the decisions it led to, in the teacher's words.
// History: choose a step to read its decisions. Another path: "Go back to here", then
// act differently, or play the same moves under another planner. The original moves
// (`origin`) are kept apart from what a replay accepted: another planner may stop where
// a clicked answer no longer fits its board (the sandbox says why and offers a move that
// fits); going back to the first planner replays all of the original moves.

const PLANNER_WORDS = {
  rule: 'The rule decides (as in class today)',
  stand_in: 'A stand-in planner proposes, the guards check (no model)',
  down: 'The planner is down: every decision falls back to the rule',
};

export default function AgentStudio({ api, onBack }) {
  const [catalog, setCatalog] = useState(null);
  const [planner, setPlanner] = useState('rule');
  const [script, setScript] = useState('');
  const [play, setPlay] = useState({ moves: [], steps: [], summary: null, branch: null, serial: 0 });
  const [origin, setOrigin] = useState(null);          // {planner, moves}: the moves as the teacher made them
  const [selected, setSelected] = useState(null);
  const [open, setOpen] = useState(() => new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const current = useRef(play);
  useEffect(() => { current.current = play; }, [play]);

  useEffect(() => {
    const controller = new AbortController();
    api.sandbox(controller.signal).then(setCatalog)
      .catch(e => { if (!controller.signal.aborted) setError(e.message); });   // a cancelled read is no error
    return () => controller.abort();
  }, [api]);

  async function load(moves, options = {}) {
    const using = options.planner ?? planner;
    setBusy(true);
    setError('');
    try {
      const out = await api.preview({ moves, planner: using });
      setPlay(p => ({ moves: out.moves, steps: out.steps, summary: out.summary, progress: out.progress,
        branch: out.branch ?? null, continued: !!options.continued, serial: p.serial + 1 }));
      if (!options.keepOrigin) setOrigin({ planner: using, moves: keepTrajectory(moves, out.moves) });
      setSelected(null);
      const last = out.steps.at(-1);
      if (last && !last.ok && !out.branch) setError('The replay stopped at a move this screen does not offer: ' + last.refused);
    } catch (e) {
      setError(e.message || 'Could not replay that.');
    } finally {
      setBusy(false);
    }
  }

  const transport = useMemo(() => sandboxTransport({
    moves: () => current.current.moves,
    steps: () => current.current.steps,
    progress: () => current.current.progress,
    replay: moves => api.preview({ moves, planner }),
    commit: out => {
      current.current = { ...current.current, moves: out.moves, steps: out.steps, summary: out.summary, progress: out.progress };
      setPlay(p => ({ ...p, moves: out.moves, steps: out.steps, summary: out.summary, progress: out.progress, branch: null }));
      setOrigin({ planner, moves: out.moves });          // a new move: these are now the original moves
      setSelected(null);
    },
  }), [api, planner]);

  const view = lastView(play.steps);
  const shownStep = selected ?? play.steps.length - 1;
  const step = play.steps[shownStep];
  const scripts = catalog?.scripts ?? [];
  const chosen = scripts.find(s => s.id === script);

  function toggle(id) {
    setOpen(prev => {
      const next = new Set(prev);
      if (next.has(id)) next.delete(id); else next.add(id);
      return next;
    });
  }

  return (
    <div className="min-h-screen bg-slate-100 p-4 text-slate-800">
      <div className="mx-auto max-w-7xl">
        <header className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold">Tutor Agent demo</h1>
            <p className="text-sm text-slate-500">Synthetic students on a throwaway database: nothing real is read or written, no model is called.</p>
          </div>
          {onBack && <button className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm" onClick={onBack}>Back</button>}
        </header>

        <section className="mb-3 flex flex-wrap items-end gap-3 rounded-lg bg-white p-3 text-sm" aria-label="Demo controls">
          <label className="flex min-w-0 max-w-full flex-col gap-1">
            <span className="font-semibold">Student</span>
            <select className="max-w-full rounded border border-slate-300 px-2 py-1" value={script} onChange={e => setScript(e.target.value)}>
              <option value="">Your own moves</option>
              {scripts.map(s => <option key={s.id} value={s.id}>{s.id} · {s.name}</option>)}
            </select>
          </label>
          <label className="flex min-w-0 max-w-full flex-col gap-1">
            <span className="font-semibold">Who decides</span>
            <select className="max-w-full rounded border border-slate-300 px-2 py-1" value={planner}
              onChange={e => {
                const next = e.target.value;
                setPlanner(next);
                if (origin?.moves.length) load(origin.moves, { planner: next, keepOrigin: true });
              }}>
              {(catalog?.planners ?? ['rule']).map(p => <option key={p} value={p}>{PLANNER_WORDS[p] ?? p}</option>)}
            </select>
          </label>
          <button className="rounded-lg bg-teal-700 px-3 py-2 font-semibold text-white disabled:opacity-50" disabled={busy}
            onClick={() => load(chosen ? chosen.moves : [{ do: 'open' }])}>
            {chosen ? 'Play this student' : 'Start with your own moves'}
          </button>
          <button className="rounded-lg border border-slate-300 px-3 py-2 disabled:opacity-50" disabled={busy || play.moves.length < 2}
            onClick={() => load(play.moves.slice(0, -1))}>Undo</button>
          {busy && <span role="status" className="text-slate-500">Replaying…</span>}
          {chosen && <p className="basis-full text-slate-500">{chosen.says}</p>}
          {error && <p role="alert" className="basis-full text-rose-700">{error}</p>}
          {originNotice(play.branch, origin, planner) && <div role="status" className="basis-full rounded border border-amber-300 bg-amber-50 p-2 text-amber-900">
            <p>{originNotice(play.branch, origin, planner, play.continued)}</p>
            <div className="mt-1 flex flex-wrap gap-2">
              {play.branch?.compatible && <button className="rounded border border-amber-400 bg-white px-2 py-1 disabled:opacity-50"
                disabled={busy} onClick={() => load([...play.moves, play.branch.compatible], { keepOrigin: true, continued: true })}>
                Continue here with: {moveLabel(play.branch.compatible)}
              </button>}
              {origin.planner !== planner && <button className="rounded border border-amber-400 bg-white px-2 py-1 disabled:opacity-50"
                disabled={busy} onClick={() => { setPlanner(origin.planner); load(origin.moves, { planner: origin.planner, keepOrigin: true }); }}>
                Back to “{PLANNER_WORDS[origin.planner] ?? origin.planner}” (all {origin.moves.length} moves)
              </button>}
            </div>
          </div>}
        </section>

        <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_420px]">
          <section aria-label="The student’s page">
            {view ? <TransportContext.Provider value={transport}>
              <TutorSession key={play.serial} initialView={view} embedded
                onOpen={() => setPlay(p => ({ ...p, serial: p.serial + 1 }))} />
            </TransportContext.Provider>
              : <p className="rounded-lg bg-white p-6 text-slate-500">Choose a student and play it, or start with your own moves: the student’s page appears here.</p>}
          </section>

          <aside className="flex flex-col gap-3" aria-label="What the tutor decided">
            {play.steps.length > 0 && <section className="rounded-lg bg-white p-3 text-sm">
              <h2 className="mb-1 font-semibold">Moves</h2>
              <ol className="max-h-72 overflow-auto">
                {play.steps.map(s => <li key={s.index}>
                  <button className={'w-full rounded px-2 py-1 text-left ' + (s.index === shownStep ? 'bg-teal-50 font-semibold' : 'hover:bg-slate-50')}
                    aria-current={s.index === shownStep} onClick={() => setSelected(s.index)}>
                    {s.index + 1}. {s.said ?? moveLabel(s.move)}
                    {s.decisions.length > 0 && <span className="text-slate-400"> · {s.decisions.length} decision{s.decisions.length > 1 ? 's' : ''}</span>}
                    {!s.ok && <span className="text-rose-700"> · not possible here</span>}
                  </button>
                </li>)}
              </ol>
              {selected !== null && selected < play.steps.length - 1 &&
                <button className="mt-2 rounded-lg border border-slate-300 px-3 py-1 disabled:opacity-50" disabled={busy}
                  onClick={() => load(play.moves.slice(0, selected + 1))}>Go back to here (drop the later moves)</button>}
            </section>}

            {step && <section className="text-sm">
              <h2 className="mb-1 font-semibold">After move {shownStep + 1}: {step.said ?? moveLabel(step.move)}</h2>
              {step.refused && <p className="text-rose-700">{step.refused}</p>}
              {step.reply?.text && <p className="mb-2 rounded bg-white p-2 text-slate-600">Mira answered: {step.reply.text}</p>}
              {step.decisions.length === 0 ? <p className="rounded-lg bg-white p-3 text-slate-500">No decision on this move: the page followed what was already decided.</p>
                : <ol className="flex flex-col gap-2">{step.decisions.map(d => <Decision key={d.id} d={d} detail={d}
                  open={open.has(d.id)} onToggle={() => toggle(d.id)} />)}</ol>}
            </section>}

            {play.summary && <StudentSummary s={play.summary} />}
          </aside>
        </div>
      </div>
    </div>
  );
}
