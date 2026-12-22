/**
 * The starting-point lab (backend services/adaptive_controller.py, /api/adaptive).
 *
 * Start card → 2-4 small tasks on a diagram (no feedback until the end, "Not
 * sure" is always fine) → one suggested first exercise with the reasons, in the
 * student's own actions → a short plan to the shared scenario (appending 69),
 * where a wrong pick gets one or two questions about what the code does, a
 * one-step demo and a change on the diagram, then back to their own blank →
 * a new problem with no hints (removing a tail) → a summary that keeps "with
 * help" and "on your own" apart. The server judges every answer and decides
 * every step; this screen only holds the pick until the student confirms it.
 * Never touches course progress: leaving, skipping or picking another exercise
 * changes nothing there. In a pilot the lab first asks for its own consent
 * (the 'consent' screen), and every move says how long its page was open.
 */
import { useCallback, useEffect, useRef, useState } from 'react';
import { adaptiveApi } from '../services/api';
import LabBoard from './LabBoard';

const ANSWERING = new Set(['diagnostic', 'trial', 'probe', 'aside']);

function Code({ lines, active, caption, activeLabel = 'runs next' }) {
  if (!lines?.length) return null;
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-3">
      {caption && <p className="text-[11px] font-semibold uppercase tracking-wide text-slate-500 mb-1.5">{caption}</p>}
      <ol className="space-y-1 font-mono text-sm">
        {lines.map((line, i) => (
          <li key={i} className={`flex gap-2 rounded-md px-2 py-1 ${i === active ? 'bg-violet-50 border border-violet-200 text-slate-900' : 'text-slate-700'}`}>
            <span className="w-4 shrink-0 text-xs text-slate-400 pt-0.5">{i + 1}</span>
            <span className="whitespace-pre-wrap break-words">{line}</span>
            {i === active && <span className="ml-auto text-[11px] font-sans text-violet-700 whitespace-nowrap">{activeLabel}</span>}
          </li>
        ))}
      </ol>
    </div>
  );
}

function Buttons({ actions, onAct, busy, extra, plain = false }) {
  return (
    <div className="flex flex-wrap gap-2 pt-1">
      {actions.map((a, i) => (
        <button key={a.id} type="button" disabled={busy} onClick={() => onAct(a.id)}
          className={`rounded-xl px-4 py-2 text-sm font-semibold transition disabled:opacity-50 ${i === 0 && !plain
            ? 'bg-violet-600 text-white hover:bg-violet-700'
            : 'border border-slate-300 bg-white text-slate-700 hover:border-violet-400'}`}>
          {a.label}
        </button>
      ))}
      {extra}
    </div>
  );
}

/** What the controller says about this step (a question coming, a demo, back to the blank). */
function Note({ text }) {
  if (!text) return null;
  return <p className="rounded-lg border border-violet-200 bg-violet-50 px-3 py-2 text-sm text-violet-900">{text}</p>;
}

/** One task the student answers: holds the pick until Confirm. */
function TaskCard({ task, progress, onAnswer, busy, actions, onAct, onBack, message, earlier, isProbe }) {
  const [pick, setPick] = useState(null);           // node id | option id
  const [link, setLink] = useState({ source: null, target: null });
  const [order, setOrder] = useState([]);
  const options = task.choices.filter(c => c.id !== 'unsure');
  const canUnsure = task.choices.some(c => c.id === 'unsure');
  const labelOf = id => task.choices.find(c => c.id === id)?.label ?? id;

  const onBoard = id => {
    if (task.pick === 'node') setPick(id);
    if (task.pick !== 'link') return;
    if (!link.source || link.target) setLink({ source: id === 'null' ? null : id, target: null });
    else setLink({ ...link, target: id });
  };
  const choice = task.pick === 'link' ? (link.source && link.target ? `${link.source}>${link.target}` : null)
    : task.pick === 'order' ? (order.length === 4 ? order.join(',') : null)
    : pick;

  return (
    <div className="space-y-3">
      <Note text={message} />
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-lg font-bold text-slate-900">
          {isProbe && <span className="mr-2 text-xs font-semibold uppercase tracking-wide text-violet-700">Question</span>}
          {task.title}
        </h2>
        {progress && (
          <span className="text-xs font-semibold text-slate-500 whitespace-nowrap">
            Task {progress.index} of {progress.max === 2 ? 2 : `at most ${progress.max}`}
          </span>
        )}
        {task.phase === 'transfer' && (
          <span className="text-xs font-semibold text-slate-500 whitespace-nowrap">New problem · no hints</span>
        )}
      </div>
      <p className="text-[15px] text-slate-800">{task.prompt}</p>
      {earlier?.length > 0 && (
        <p className="text-sm text-slate-600">
          Tried before: {earlier.map((e, i) => <span key={i} className="mr-1.5 rounded bg-slate-100 px-1.5 py-0.5 font-mono line-through decoration-slate-400">{e}</span>)}
        </p>
      )}
      <Code lines={task.code} active={task.active_line} caption={task.caption} />
      <LabBoard board={task.board} mode={task.pick === 'node' ? 'node' : task.pick === 'link' ? 'link' : 'view'}
        picked={pick} link={link} onPick={onBoard} />

      {task.pick === 'link' && (
        <p className="text-sm text-slate-700">
          {!link.source ? 'Click the node whose next arrow should change.'
            : !link.target ? `Now click where ${labelOf(link.source)}'s next arrow should point (a node or NULL).`
            : `${labelOf(link.source)}.next → ${labelOf(link.target)}`}
          {link.source && (
            <button type="button" className="ml-2 text-violet-700 underline" onClick={() => setLink({ source: null, target: null })}>reset</button>
          )}
        </p>
      )}

      {task.pick === 'option' && (
        <div className="flex flex-wrap gap-2">
          {options.map(o => (
            <button key={o.id} type="button" onClick={() => setPick(o.id)} aria-pressed={pick === o.id}
              className={`rounded-lg border-2 px-3 py-1.5 font-mono text-sm ${pick === o.id ? 'border-violet-600 bg-violet-50 text-violet-900' : 'border-slate-300 bg-white text-slate-800 hover:border-violet-400'}`}>
              {o.label}
            </button>
          ))}
        </div>
      )}

      {task.pick === 'order' && (
        <div className="grid gap-3 sm:grid-cols-2">
          <div className="space-y-1.5">
            <p className="text-xs font-semibold text-slate-500">Lines (use four)</p>
            {options.filter(o => !order.includes(o.id)).map(o => (
              <button key={o.id} type="button" disabled={order.length >= 4} onClick={() => setOrder([...order, o.id])}
                className="block w-full text-left rounded-lg border border-slate-300 bg-white px-3 py-1.5 font-mono text-sm hover:border-violet-400 disabled:opacity-50">
                {o.label}
              </button>
            ))}
          </div>
          <div className="space-y-1.5">
            <p className="text-xs font-semibold text-slate-500">Your program</p>
            {order.length === 0 && <p className="text-sm text-slate-500">Click a line to add it here.</p>}
            {order.map((id, i) => (
              <div key={id} className="flex items-center gap-2 rounded-lg border border-violet-200 bg-violet-50 px-3 py-1.5 font-mono text-sm">
                <span className="text-xs text-slate-400">{i + 1}</span>
                <span className="flex-1">{labelOf(id)}</span>
                <button type="button" aria-label="remove line" className="text-slate-500 hover:text-red-600"
                  onClick={() => setOrder(order.filter(x => x !== id))}>×</button>
              </div>
            ))}
          </div>
        </div>
      )}

      {task.pick === 'node' && pick && (
        <p className="text-sm text-slate-700">Your answer: <span className="font-semibold">{labelOf(pick)}</span>. You can still change it.</p>
      )}

      <div className="flex flex-wrap items-center gap-2 pt-1">
        <button type="button" disabled={busy || !choice} onClick={() => onAnswer(choice)}
          className="rounded-xl bg-violet-600 px-5 py-2 text-sm font-semibold text-white hover:bg-violet-700 disabled:opacity-40">
          Confirm
        </button>
        {canUnsure && (
          <button type="button" disabled={busy} onClick={() => onAnswer('unsure')}
            className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:border-violet-400">
            Not sure
          </button>
        )}
        <span className="flex-1" />
        {actions.map(a => (
          <button key={a.id} type="button" disabled={busy} onClick={() => onAct(a.id)}
            className="text-sm font-semibold text-slate-600 underline hover:text-violet-700">{a.label}</button>
        ))}
        {onBack && <button type="button" onClick={onBack} className="text-sm font-semibold text-slate-600 underline hover:text-violet-700">
          Leave for now
        </button>}
      </div>
    </div>
  );
}

function Demo({ task, actions, onAct, busy, message }) {
  return (
    <div className="space-y-3">
      <Note text={message} />
      <h2 className="text-lg font-bold text-slate-900">Example · {task.title}</h2>
      <Code lines={task.code} active={task.active_line} caption={task.caption} activeLabel="this step" />
      <div className="grid gap-3" style={{ gridTemplateColumns: 'repeat(auto-fit, minmax(min(100%, 310px), 1fr))' }}>
        {task.before && (
          <div>
            <p className="text-xs font-semibold text-slate-500 mb-1">Before the highlighted line</p>
            <LabBoard board={task.before} />
          </div>
        )}
        <div>
          <p className="text-xs font-semibold text-slate-500 mb-1">After it</p>
          <LabBoard board={task.board} />
        </div>
      </div>
      <p className="text-[15px] text-slate-800">{task.prompt}</p>
      <Buttons actions={actions} onAct={onAct} busy={busy} />
    </div>
  );
}

export default function AdaptiveLab({ onBack, initialAction = null }) {
  const [view, setView] = useState(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState(null);
  const started = useRef(false);
  const shownAt = useRef(Date.now());              // when the current page appeared (view_ms)

  useEffect(() => { shownAt.current = Date.now(); }, [view]);

  const load = useCallback(() => adaptiveApi.current().then(setView)
    .catch(e => setError(e.message || 'The lab is not available right now.')), []);

  const act = useCallback(async (action, choice = null, base = view) => {
    if (!base) return;
    setBusy(true);
    setError(null);
    const viewMs = Math.min(86_400_000, Math.max(0, Math.round(Date.now() - shownAt.current)));
    try {
      setView(await adaptiveApi.act(base.revision, action, choice, viewMs));
    } catch (e) {
      setError(e.message || 'That did not go through.');
      await load();                             // wait until the displayed revision is current
    } finally {
      setBusy(false);
    }
  }, [view, load]);

  // opened from the path card with an action ("help me pick" / "watch a demo"):
  // run it once the lab shows it (after the consent question, in a pilot)
  const arrive = useCallback(v => {
    setView(v);
    if (initialAction && !started.current && v.actions.some(a => a.id === initialAction)) {
      started.current = true;
      return act(initialAction, null, v);
    }
  }, [initialAction, act]);

  useEffect(() => {
    let active = true;
    adaptiveApi.current().then(v => { if (active) arrive(v); })
      .catch(e => { if (active) setError(e.message || 'The lab is not available right now.'); });
    return () => { active = false; };
  }, []); // eslint-disable-line react-hooks/exhaustive-deps

  const answerConsent = async agree => {
    setBusy(true);
    setError(null);
    try {
      await arrive(await adaptiveApi.consent(agree));
    } catch (e) {
      setError(e.message || 'That did not go through.');
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-50 to-slate-100">
      <div className="mx-auto max-w-3xl px-4 py-6 space-y-4">
        <div className="flex items-center justify-between">
          <button type="button" onClick={onBack} className="text-sm font-semibold text-slate-600 hover:text-violet-700">← Back to the map</button>
          <span className="text-xs font-semibold text-slate-500">Starting point · no points, no timer</span>
        </div>

        {error && <p role="alert" className="rounded-lg border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{error}</p>}
        {!view && !error && <p className="text-slate-500">Loading…</p>}

        {view && <LabScreen {...{ view, busy, act, onBack, answerConsent }} />}
      </div>
    </div>
  );
}

// The teacher sandbox renders the exact student controls against a synthetic
// replay. It cannot call the signed-in student's session or consent endpoints.
export function LabScreen({ view, busy, act, onBack, answerConsent }) {
  const actions = onBack ? view.actions : view.actions.filter(a => a.id !== 'skip');
  const answer = choice => act('answer', choice);
  return (
          <div className="rounded-2xl border border-slate-200 bg-white p-5 shadow-sm">
            {view.screen === 'consent' && view.consent && (
              <div className="space-y-3">
                {view.consent.draft && (
                  <p className="rounded-md bg-amber-50 border border-amber-200 px-2 py-1 text-xs font-semibold text-amber-800">
                    Draft text: not yet approved
                  </p>
                )}
                <h2 className="text-xl font-bold text-slate-900">{view.consent.title}</h2>
                {view.consent.paragraphs.map((p, i) => <p key={i} className="text-[15px] text-slate-700">{p}</p>)}
                <div className="flex flex-wrap gap-2 pt-1">
                  <button type="button" disabled={busy} onClick={() => answerConsent(true)}
                    className="rounded-xl bg-violet-600 px-4 py-2 text-sm font-semibold text-white hover:bg-violet-700 disabled:opacity-50">
                    {view.consent.agree}
                  </button>
                  <button type="button" disabled={busy} onClick={() => answerConsent(false)}
                    className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:border-violet-400 disabled:opacity-50">
                    {view.consent.decline}
                  </button>
                </div>
              </div>
            )}

            {view.screen === 'start' && (
              <div className="space-y-3">
                <h2 className="text-xl font-bold text-slate-900">Start where you are</h2>
                <p className="text-[15px] text-slate-700">
                  Click through a few small linked-list tasks and I'll suggest your first exercise. At most 4 tasks,
                  no points and no timer. Nothing here changes your progress on the map.
                </p>
                <p className="text-sm text-slate-600">
                  To answer, click a node (or NULL) on the diagram, then press Confirm. You can change your pick before
                  you confirm, and "Not sure" is always a fine answer.
                </p>
                <Buttons actions={actions} onAct={a => (a === 'skip' ? act('skip').then(onBack) : act(a))} busy={busy} />
              </div>
            )}

            {ANSWERING.has(view.screen) && view.task && (
              <TaskCard key={`${view.task.key}-${view.revision}`} task={view.task} progress={view.progress}
                onAnswer={answer} busy={busy} actions={actions} onAct={act} onBack={onBack}
                message={view.message} earlier={view.earlier} isProbe={view.screen === 'probe'} />
            )}

            {view.screen === 'demo' && view.task && (
              <Demo task={view.task} actions={actions} onAct={act} busy={busy} message={view.message} />
            )}

            {view.screen === 'recommend' && view.recommendation && (
              <div className="space-y-3">
                <p className="text-xs font-semibold uppercase tracking-wide text-violet-700">Suggested first exercise</p>
                <h2 className="text-xl font-bold text-slate-900">{view.recommendation.title}</h2>
                <div className="space-y-1 text-[15px] text-slate-700">
                  {view.recommendation.why.map((w, i) => <p key={i}>{w}</p>)}
                </div>
                <Buttons actions={actions} onAct={act} busy={busy} extra={onBack && (
                  <button type="button" onClick={onBack}
                    className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:border-violet-400">
                    Back to the map
                  </button>
                )} />
              </div>
            )}

            {view.screen === 'result' && view.result && (
              <div className="space-y-3">
                <h2 className="text-lg font-bold text-slate-900">{view.result.title}</h2>
                <p className={`text-[15px] font-semibold ${view.result.correct ? 'text-emerald-700' : 'text-slate-800'}`}>
                  {view.result.message}
                </p>
                {view.result.hint && <p className="text-[15px] text-slate-700">Something to check: {view.result.hint}</p>}
                <Buttons actions={actions} onAct={act} busy={busy} extra={onBack && (
                  <button type="button" onClick={onBack}
                    className="rounded-xl border border-slate-300 bg-white px-4 py-2 text-sm font-semibold text-slate-700 hover:border-violet-400">
                    Back to the map
                  </button>
                )} />
              </div>
            )}

            {view.screen === 'done' && (
              <div className="space-y-4">
                <h2 className="text-xl font-bold text-slate-900">That's the plan for now</h2>
                {[['practice', 'What you practised'], ['transfer', 'A new problem, no hints']].map(([kind, heading]) => {
                  const lines = (view.summary ?? []).filter(s => s.kind === kind);
                  return lines.length > 0 && (
                    <div key={kind} className="space-y-1">
                      <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{heading}</p>
                      {lines.map(s => (
                        <p key={s.task} className="text-[15px] text-slate-800">
                          <span className="font-semibold">{s.title}</span>: {s.says}
                        </p>
                      ))}
                    </div>
                  );
                })}
                <p className="text-sm text-slate-600">Your progress on the map is unchanged. Practice there counts as usual.</p>
                <Buttons actions={actions} onAct={act} busy={busy} plain extra={onBack && (
                  <button type="button" onClick={onBack}
                    className="rounded-xl bg-violet-600 px-4 py-2 text-sm font-semibold text-white hover:bg-violet-700">
                    Back to the map
                  </button>
                )} />
              </div>
            )}
          </div>
  );
}
