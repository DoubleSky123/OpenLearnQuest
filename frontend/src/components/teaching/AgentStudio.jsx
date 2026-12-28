import { Suspense, lazy, useCallback, useEffect, useMemo, useRef, useState } from 'react';
import TutorSession from './TutorSession';
import { Decision } from './AgentDecisions';
import { StudentSummary } from './TeacherDetail';
import TeacherPath from './TeacherPath.jsx';
import { TransportContext } from './transport';
import { keepTrajectory, lastView, moveLabel, onScreen, originNotice, playable, sandboxTransport, unplayed } from './studio';

const LessonSession = lazy(() => import('./LessonSession'));
const PlacementSession = lazy(() => import('./PlacementSession'));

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
//
// Two sets of stories (TA6.6 H), each with its own room (student, planner, moves), so a look
// at the other one loses nothing. `lesson`: one lesson, as before. `path`: Mira's next steps,
// from the starting point over the learning map into a lesson; its map and profile are drawn as a
// card (`page`) with what can be played from there, and under it stands what a teacher can read
// back about that student (TeacherPath). A server without the second set shows the first alone.

const PLANNER_WORDS = {
  lesson: {
    rule: 'The rule decides (as in class today)',
    stand_in: 'A stand-in planner proposes, the guards check (no model)',
    down: 'The planner is down: every decision falls back to the rule',
  },
  path: {
    rule: 'Group A: the rule decides (no model)',
    stand_in: 'Group B with a stand-in planner that is shown the earlier lessons too (no model)',
    stand_in_run: 'The same stand-in planner, shown this lesson only, no history (no model)',
    down: 'Group B with the planner down: every decision falls back to the rule',
  },
};
const SETS = [['lesson', 'One lesson'], ['path', 'Mira’s next steps']];
const FIRST = { lesson: { do: 'open' }, path: { do: 'map' } };
const ROOM = {
  planner: 'rule', script: '', origin: null, selected: null, open: [], busy: false, error: '',      // origin {planner, moves}: the moves as the teacher made them
  play: { moves: [], steps: [], summary: null, branch: null, serial: 0 },
};
const NOTHING = { moves: [], steps: [], progress: null };

// While a replay runs its buttons do nothing, but they stay where they are and keep the focus.
function Control({ off = false, onClick, className = '', children }) {
  return (
    <button type="button" aria-disabled={off || undefined} onClick={off ? undefined : onClick}
      className={className + ' focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-violet-700'
        + (off ? ' cursor-default opacity-50' : '')}>
      {children}
    </button>
  );
}
const PLAIN = 'rounded-lg border border-slate-300 bg-white px-3 py-2';

const nobodyHasFocus = () => !document.activeElement || document.activeElement === document.body;

// A page of the app told in a few lines: a heading that takes the focus when the page before it went.
function PageSheet({ eyebrow, title, children }) {
  const heading = useRef(null);
  useEffect(() => { if (nobodyHasFocus()) heading.current?.focus({ preventScroll: true }); }, []);
  return (
    <div className="ts-sheet">
      <p className="ts-eyebrow">{eyebrow}</p>
      <h3 ref={heading} tabIndex={-1} className="text-lg font-bold text-slate-900 outline-none">{title}</h3>
      {children}
    </div>
  );
}

function Moves({ label, moves, busy, onPlay }) {
  if (!moves.length) return null;
  return <>
    <p className="mt-3 font-semibold">{label}</p>
    <div className="mt-1 flex flex-wrap gap-2">
      {moves.map((m, i) => <Control key={m.label} off={busy} onClick={() => onPlay(m.move)}
        className={i === 0 ? 'rounded-lg bg-teal-700 px-3 py-2 font-semibold text-white' : PLAIN}>{m.label}</Control>)}
    </div>
  </>;
}

/** The learning map or the learning profile as the sandbox tells it. `profile`: there is one to
 * read, and the map's few lines do not say so. */
export function PageCard({ page, busy = false, profile = false, onPlay }) {
  const map = page.kind === 'map';
  const { suggested } = page;
  const moves = map && profile ? [...playable(page), { label: 'Read the learning profile', move: { do: 'profile' } }] : playable(page);
  const left = unplayed(page);
  return (
    <PageSheet eyebrow={map ? 'The learning map, in short' : 'The learning profile, in short'} title={page.title}>
      <p className="mt-1">{page.text}</p>
      {suggested && (
        <p className="mt-2 rounded-lg border border-violet-300 bg-violet-50 p-2">
          <b>Suggested: Unit {suggested.number} · {suggested.title}.</b> {suggested.activity && `“${suggested.activity}”. `}{suggested.reason}{suggested.note && ` ${suggested.note}`}
        </p>
      )}
      {map && <ul className="mt-2 flex flex-col gap-1">
        {page.units.map(u => (
          <li key={u.number}>Unit {u.number} · {u.title} <span className="text-slate-600">· {u.progress}</span>{u.suggested && <b className="text-violet-800"> · suggested</b>}</li>
        ))}
      </ul>}
      {!map && page.groups.map(g => (
        <p key={g.title} className="mt-2"><b>{g.title}:</b> {g.items.length ? g.items.join('; ') : 'none'}</p>
      ))}
      <Moves label="What the student can press here" moves={moves} busy={busy} onPlay={onPlay} />
      {map && left.length > 0 && <p className="mt-2 text-slate-600">Also on their page, with no move of its own in this demo: {left.map(l => `“${l}”`).join(', ')}.</p>}
    </PageSheet>
  );
}

/** The short questions are over: the app goes on by itself. Here that would be a move nobody made. */
export function PlacedCard({ skipped, busy = false, onPlay }) {
  const moves = [{ label: 'Read the learning profile', move: { do: 'profile' } }, { label: 'Look at the learning map', move: { do: 'map' } }];
  return (
    <PageSheet eyebrow="Finding a starting point" title="The short questions are over">
      <p className="mt-1">{skipped ? 'They were skipped, so the app goes back to the learning map.' : 'The app now opens the learning profile by itself, and the learning map after it.'} Choose where to go on.</p>
      <Moves label="Go on to" moves={skipped ? moves.slice(1) : moves} busy={busy} onPlay={onPlay} />
    </PageSheet>
  );
}

// Mounted after the student's page, so what it does comes after that page took the focus.
function Settled({ then }) {
  useEffect(() => { then(); }, [then]);
  return null;
}

export default function AgentStudio({ api, onBack }) {
  const [catalog, setCatalog] = useState(null);
  const [unread, setUnread] = useState('');
  const [set, setSet] = useState('lesson');
  const [rooms, setRooms] = useState({ lesson: ROOM, path: ROOM });
  const room = rooms[set];
  const { planner, script, play, origin, selected, busy, error } = room;
  const onPath = set === 'path';
  const words = PLANNER_WORDS[set];

  // a replay that comes back after a look at the other set goes to the room it was started in
  const put = useCallback((which, change) => setRooms(all => ({ ...all, [which]: { ...all[which], ...(typeof change === 'function' ? change(all[which]) : change) } })), []);
  const [live] = useState(() => new Map([['lesson', NOTHING], ['path', NOTHING]]));      // the last accepted replay of each room, for the page's next move
  const turn = useRef({ lesson: 0, path: 0 });                  // of two replays under way only the newer one counts

  useEffect(() => {
    const controller = new AbortController();
    api.sandbox(controller.signal).then(setCatalog)
      .catch(e => { if (!controller.signal.aborted) setUnread(e.message); });   // a cancelled read is no error
    return () => controller.abort();
  }, [api]);

  // Where the focus goes once a replay is drawn: it stays on the control that was used; when that
  // one is gone, to the words about the new last move (`to: 'after'`), or to where the new page put it.
  const controls = useRef(null);
  const after = useRef(null);
  const next = useRef(null);
  const settled = useCallback(() => {
    const at = next.current;
    next.current = null;
    const target = at?.keep?.isConnected ? at.keep : at?.to === 'after' ? after.current : null;
    if (target && target !== document.activeElement) target.focus({ preventScroll: true });
  }, []);

  async function load(moves, options = {}) {
    const using = options.planner ?? planner;
    const mine = ++turn.current[set];
    const held = document.activeElement;
    const keep = controls.current?.contains(held) ? held : null;
    put(set, { busy: true, error: '' });
    try {
      const out = await api.preview({ moves, planner: using, ...(onPath ? { path: true } : {}) });
      if (mine !== turn.current[set]) return;
      next.current = { keep, to: options.to };
      live.set(set, { moves: out.moves, steps: out.steps, progress: out.progress });
      const last = out.steps.at(-1);
      put(set, r => ({
        play: { moves: out.moves, steps: out.steps, summary: out.summary, progress: out.progress, way: out.way ?? null,
          branch: out.branch ?? null, continued: !!options.continued, serial: r.play.serial + 1 },
        ...(options.keepOrigin ? {} : { origin: { planner: using, moves: keepTrajectory(moves, out.moves) } }),
        selected: null, busy: false,
        error: last && !last.ok && !out.branch ? 'The replay stopped at a move this screen does not offer: ' + last.refused : '',
      }));
    } catch (e) {
      if (mine === turn.current[set]) put(set, { busy: false, error: e.message || 'Could not replay that.' });
    }
  }

  const transport = useMemo(() => sandboxTransport({
    moves: () => live.get(set).moves,
    steps: () => live.get(set).steps,
    progress: () => live.get(set).progress,
    replay: moves => api.preview({ moves, planner, ...(set === 'path' ? { path: true } : {}) }),
    commit: out => {
      live.set(set, { moves: out.moves, steps: out.steps, progress: out.progress });
      put(set, r => ({
        play: { ...r.play, moves: out.moves, steps: out.steps, summary: out.summary, progress: out.progress, way: out.way ?? null, branch: null },
        origin: { planner, moves: out.moves },          // a new move: these are now the original moves
        selected: null,
      }));
    },
  }), [api, planner, set, put, live]);

  const view = lastView(play.steps);
  const screen = onScreen(play.steps);
  const shownStep = selected ?? play.steps.length - 1;
  const step = play.steps[shownStep];
  const scripts = (onPath ? catalog?.path?.scripts : catalog?.scripts) ?? [];
  const planners = (onPath ? catalog?.path?.planners : catalog?.planners) ?? ['rule'];
  const chosen = scripts.find(s => s.id === script);
  const again = () => put(set, r => ({ play: { ...r.play, serial: r.play.serial + 1 } }));
  const toggle = id => put(set, r => ({ open: r.open.includes(id) ? r.open.filter(x => x !== id) : [...r.open, id] }));

  /** One more move after those on screen, by the teacher or by a link of the student's page. */
  const playOn = move => { if (!busy) load([...live.get(set).moves, move]); };
  // The page calls this for its links back to the map, and also by itself once skipped questions
  // are over: then the card with both ways on stands there already.
  const toMap = () => { if (onScreen(live.get(set).steps).kind !== 'placed') playOn({ do: 'map' }); };

  const notice = originNotice(play.branch, origin, planner, play.continued);
  const profile = !!play.way?.placements.some(p => p.questions.length > 0 && p.status === 'ended');

  const studentPage = (
    <section aria-labelledby="ts-page" className="min-w-0">
      <h2 id="ts-page" className={onPath ? 'mb-1 font-semibold' : 'sr-only'}>The student’s page</h2>
      {screen.kind === 'page' ? <PageCard key={play.serial} page={screen.page} busy={busy} profile={profile} onPlay={playOn} />
        : screen.kind === 'placed' ? <PlacedCard key={play.serial} skipped={screen.skipped} busy={busy} onPlay={playOn} />
        : view ? <TransportContext.Provider value={transport}>
          {onPath && ['lesson', 'placement'].includes(screen.kind) ? (
            <div className="ts-page">
              <Suspense fallback={<p role="status" className="p-6 text-slate-600">Opening the student’s page…</p>}>
                {screen.kind === 'lesson' ? <LessonSession key={play.serial} opened={view} xp={0} onBack={toMap} onOpened={again} />
                  : <PlacementSession key={play.serial} opened={view} xp={0} onMap={toMap} onProfile={() => {}} onLesson={again} />}
                <Settled key={'settled ' + play.serial} then={settled} />
              </Suspense>
            </div>
          ) : <TutorSession key={play.serial} initialView={view} embedded onOpen={again} onBack={onPath ? toMap : undefined} />}
        </TransportContext.Provider>
          : <p className="rounded-lg bg-white p-6 text-slate-600">Choose a student and play it, or start with your own moves: the student’s page appears here.</p>}
      {!(onPath && ['lesson', 'placement'].includes(screen.kind)) && <Settled key={'settled ' + play.serial} then={settled} />}
    </section>
  );

  const movesList = play.steps.length > 0 && <section className="rounded-lg bg-white p-3 text-sm" aria-labelledby="ts-moves">
    <h2 id="ts-moves" className="mb-1 font-semibold">Moves</h2>
    <ol className="max-h-72 overflow-auto">
      {play.steps.map(s => <li key={s.index}>
        <button type="button" className={'w-full rounded px-2 py-1 text-left ' + (s.index === shownStep ? 'bg-teal-50 font-semibold' : 'hover:bg-slate-50')}
          aria-current={s.index === shownStep} onClick={() => put(set, { selected: s.index })}>
          {s.index + 1}. {s.said ?? moveLabel(s.move)}
          {s.decisions.length > 0 && <span className="text-slate-500"> · {s.decisions.length} decision{s.decisions.length > 1 ? 's' : ''}</span>}
          {!s.ok && <span className="text-rose-700"> · not possible here</span>}
        </button>
      </li>)}
    </ol>
    {selected !== null && selected < play.steps.length - 1 &&
      <Control className="mt-2 rounded-lg border border-slate-300 px-3 py-1" off={busy}
        onClick={() => load(play.moves.slice(0, selected + 1), { to: 'after' })}>Go back to here (drop the later moves)</Control>}
  </section>;

  const decisions = step && <section className="min-w-0 text-sm" aria-labelledby="ts-after">
    <h2 id="ts-after" ref={after} tabIndex={-1} className="mb-1 font-semibold outline-none">After move {shownStep + 1}: {step.said ?? moveLabel(step.move)}</h2>
    {step.refused && <p className="text-rose-700">{step.refused}</p>}
    {step.reply?.text && <p className="mb-2 rounded bg-white p-2 text-slate-600">Mira answered: {step.reply.text}</p>}
    {step.decisions.length === 0 ? <p className="rounded-lg bg-white p-3 text-slate-600">No decision on this move: the page followed what was already decided.</p>
      : <ol className="flex flex-col gap-2">{step.decisions.map(d => <Decision key={d.id} d={d} detail={d}
        open={room.open.includes(d.id)} onToggle={() => toggle(d.id)} />)}</ol>}
  </section>;

  return (
    <div className="min-h-screen bg-slate-100 p-4 text-slate-800">
      <div className="mx-auto max-w-7xl">
        <header className="mb-3 flex flex-wrap items-center justify-between gap-3">
          <div>
            <h1 className="text-xl font-bold">Tutor Agent demo</h1>
            <p className="text-sm text-slate-600">Synthetic students on a throwaway database: nothing real is read or written, no model is called.</p>
          </div>
          {onBack && <button className="rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm" onClick={onBack}>Back</button>}
        </header>

        {catalog?.path && <div className="ts-tabs mb-3 flex flex-wrap gap-2 text-sm" role="group" aria-label="Which stories">
          {SETS.map(([id, label]) => <button key={id} type="button" aria-pressed={set === id} onClick={() => setSet(id)}
            className={'rounded-lg border px-3 py-2 font-semibold ' + (set === id ? 'border-teal-700 bg-teal-700 text-white' : 'border-slate-300 bg-white')}>{label}</button>)}
        </div>}

        <section ref={controls} className="mb-3 flex flex-wrap items-end gap-3 rounded-lg bg-white p-3 text-sm" aria-label="Demo controls">
          <label className="flex min-w-0 max-w-full flex-col gap-1">
            <span className="font-semibold">Student</span>
            <select className="max-w-full rounded border border-slate-300 px-2 py-1" value={script} onChange={e => put(set, { script: e.target.value })}>
              <option value="">Your own moves</option>
              {scripts.map(s => <option key={s.id} value={s.id}>{s.id} · {s.name}</option>)}
            </select>
          </label>
          <label className="flex min-w-0 max-w-full flex-col gap-1">
            <span className="font-semibold">Who decides</span>
            <select className="max-w-full rounded border border-slate-300 px-2 py-1" value={planner}
              onChange={e => {
                const chose = e.target.value;
                put(set, { planner: chose });
                if (origin?.moves.length) load(origin.moves, { planner: chose, keepOrigin: true });
              }}>
              {planners.map(p => <option key={p} value={p}>{words[p] ?? p}</option>)}
            </select>
          </label>
          <Control className="rounded-lg bg-teal-700 px-3 py-2 font-semibold text-white" off={busy}
            onClick={() => load(chosen ? chosen.moves : [FIRST[set]])}>
            {chosen ? 'Play this student' : 'Start with your own moves'}
          </Control>
          <Control className="rounded-lg border border-slate-300 px-3 py-2" off={busy || play.moves.length < 2}
            onClick={() => load(play.moves.slice(0, -1))}>Undo</Control>
          {busy && <span role="status" className="text-slate-600">Replaying…</span>}
          {chosen && <p className="basis-full text-slate-600">{chosen.says}</p>}
          {onPath && planner.startsWith('stand_in') && <p className="basis-full text-slate-600">The stand-in is a fixed rule that reads what a model would be sent. What it picks is not what a model would pick.</p>}
          {(error || unread) && <p role="alert" className="basis-full text-rose-700">{error || unread}</p>}
          {notice && <div role="status" className="basis-full rounded border border-amber-300 bg-amber-50 p-2 text-amber-900">
            <p>{notice}</p>
            <div className="mt-1 flex flex-wrap gap-2">
              {play.branch?.compatible && <Control className="rounded border border-amber-400 bg-white px-2 py-1"
                off={busy} onClick={() => load([...play.moves, play.branch.compatible], { keepOrigin: true, continued: true, to: 'after' })}>
                Continue here with: {moveLabel(play.branch.compatible)}
              </Control>}
              {origin.planner !== planner && <Control className="rounded border border-amber-400 bg-white px-2 py-1"
                off={busy} onClick={() => { put(set, { planner: origin.planner }); load(origin.moves, { planner: origin.planner, keepOrigin: true, to: 'after' }); }}>
                Back to “{words[origin.planner] ?? origin.planner}” (all {origin.moves.length} moves)
              </Control>}
            </div>
          </div>}
        </section>

        {!onPath ? <div className="grid gap-4 lg:grid-cols-[minmax(0,1fr)_420px]">
          {studentPage}
          <aside className="flex min-w-0 flex-col gap-3" aria-label="What the tutor decided">
            {movesList}
            {decisions}
            {play.summary && <StudentSummary s={play.summary} />}
          </aside>
        </div> : <div className="flex flex-col gap-4">
          {/* the student's page takes the whole width: it is laid out for one */}
          {studentPage}
          {step && <div className="grid gap-4 lg:grid-cols-2 lg:items-start" role="group" aria-label="What the tutor decided">{movesList}{decisions}</div>}
          {play.way && <section aria-labelledby="ts-back" className="rounded-lg border-t-4 border-teal-700 bg-slate-50 p-3">
            <h2 id="ts-back" className="text-lg font-bold">What the teacher can read back</h2>
            <p className="mb-3 text-sm text-slate-600">The same page a teacher has for a real student, here made from the records of this replay alone. It shows what was decided and why, not that anybody learned something.</p>
            <TeacherPath way={play.way} level={3} />
          </section>}
        </div>}
      </div>
    </div>
  );
}
