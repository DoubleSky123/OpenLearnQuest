import { useEffect, useId, useRef, useState } from 'react';
import { richText } from '../tutorText';

// What goes with Mira's words in a lesson (Group B): what was said before, a video from the
// server's own list, and the whole solution once an exercise was tried several times.

/** What was said on this exercise before the line on screen (lesson.earlierRows), folded away until
 * it is wanted. It opens at its end: the newest is what the line on screen goes on from. */
export function Earlier({ rows, open, onToggle }) {
  const id = useId();
  const list = useRef(null);
  const count = rows.length;
  useEffect(() => { if (open && list.current) list.current.scrollTop = list.current.scrollHeight; }, [open, count]);
  if (!rows.some(r => r.who === 'mira')) return null;
  return (
    <div className="gm-earlier">
      <button type="button" className="gm-earlier-toggle" aria-expanded={open} aria-controls={id} onClick={onToggle}>
        {open ? 'Hide earlier messages' : `Earlier on this exercise (${count})`}
      </button>
      {open && <ol id={id} ref={list} tabIndex={0} aria-label="Earlier on this exercise" className="gm-thread">
        {rows.map(r => <li key={r.id} className={r.who === 'mira' ? 'is-mira' : 'is-you'}>
          <span className="sr-only">{r.who === 'mira' ? 'Mira: ' : 'You: '}</span>
          {r.title && <strong>{richText(r.title)}</strong>}
          <span className="gm-said">{r.who === 'mira' ? richText(r.text) : r.text}{r.code && <> <code>{r.code}</code></>}{r.verdict && <span className="gm-verdict"> · {r.verdict}</span>}</span>
          {r.asks && <span className="gm-said">{richText(r.asks)}</span>}
          {r.video && <a href={r.video.url} target="_blank" rel="noopener noreferrer">▶ {r.video.title}<span className="sr-only"> (on YouTube, in a new tab)</span></a>}
        </li>)}
      </ol>}
    </div>
  );
}

/**
 * A video under Mira's words (lesson.videoCard). It opens in a new tab, so the exercise stays as it
 * is. `onVideo(helpId, what)`: opened, or watched as the student says. `onBroken`: it does not
 * open; Mira is told and explains it herself. `held`: she cannot be told right now.
 */
export function VideoCard({ video, onVideo, onBroken, held = false }) {
  const [state, setState] = useState('new');            // new | opened | watched
  return (
    <div className="gm-video">
      <a href={video.url} target="_blank" rel="noopener noreferrer"
        onClick={() => { setState(s => (s === 'new' ? 'opened' : s)); onVideo?.(video.helpId, 'opened'); }}>
        <span className="gm-play" aria-hidden="true">▶</span>
        <span><b>{video.title}</b><small>YouTube, in a new tab. Your exercise stays here.</small></span>
      </a>
      {video.focus && <p>Look for this: {video.focus}</p>}
      {state === 'opened' && <div className="gm-actions">
        <button type="button" className="gm-pill" onClick={() => { setState('watched'); onVideo?.(video.helpId, 'watched'); }}>I watched it</button>
        <button type="button" className="gm-pill" disabled={held} onClick={onBroken}>It doesn’t open</button>
      </div>}
      {state === 'watched' && <p role="status">Good. Your exercise is where you left it. If one part is still unclear, tell me which.</p>}
    </div>
  );
}

const SURE = 'mt-2 text-sm font-semibold bg-white border border-sky-400 text-sky-800 px-3 py-1.5 rounded-lg hover:bg-sky-100 disabled:opacity-60 focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-sky-700';
const CODE = 'font-mono text-[13px] whitespace-pre-wrap break-words';

// Which solutions were folded away, by the exercise: a refresh leaves them as they were.
const FOLDED = 'ta-solution-folded';
const store = () => { try { return globalThis.sessionStorage ?? null; } catch { return null; } };
const isFolded = id => { try { return store()?.getItem(FOLDED) === id; } catch { return false; } };
const fold = id => { try { if (id) store()?.setItem(FOLDED, id); else store()?.removeItem(FOLDED); } catch { /* it opens again after a refresh */ } };

/**
 * The whole solution of the exercise (lesson.solutionOf), for a student who tried it several times:
 * closed until they ask, and nothing like a hint, which is about one step. Everything in it comes
 * from the server: the exercise's own right program, run on the student's own list.
 * `onShown(open)`: whether it can be read now (the page confirms what was on screen).
 */
export function SolutionCard({ solution, instance, busy, onOpen, onShown, cardRef }) {
  const { open } = solution;
  const [hidden, setHidden] = useState(() => isFolded(instance));
  const heading = useRef(null);
  const before = useRef(open);
  const shown = open && !hidden;
  useEffect(() => { onShown?.(shown); }, [shown, onShown]);
  // it was asked for just now: read from its top, not from where its button was
  useEffect(() => {
    if (open && !before.current) {
      const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      heading.current?.focus({ preventScroll: true });
      heading.current?.scrollIntoView({ block: 'start', behavior: still ? 'auto' : 'smooth' });
    }
    before.current = open;
  }, [open]);
  function toggle() {
    fold(hidden ? null : instance);
    setHidden(!hidden);
  }
  return (
    <section ref={cardRef} aria-label="The whole solution" className="ta-solution bg-sky-50 border border-sky-300 rounded-xl px-4 py-3 text-sm text-slate-800">
      <h2 ref={heading} tabIndex={-1} className="font-semibold text-sky-950 outline-none scroll-mt-24">The whole solution</h2>
      {!open && <>
        <p className="mt-0.5">Every line of this exercise, worked through on your list, with what went wrong in your last try. It counts as help, so a question like this one can come back another day.</p>
        <button type="button" disabled={busy} onClick={onOpen} className={SURE}>Show me the whole solution</button>
      </>}
      {open && hidden && <>
        <p className="mt-0.5">You opened it for this exercise.</p>
        <button type="button" aria-expanded="false" onClick={toggle} className={SURE}>Show it again</button>
      </>}
      {shown && <>
        {solution.yours?.text && <div className="mt-2 rounded-lg bg-white border border-sky-200 px-3 py-2">
          <h3 className="font-semibold">Your last try</h3>
          <p className="mt-0.5 whitespace-pre-line">{richText(solution.yours.text)}</p>
        </div>}
        {solution.bug && <div className="mt-2">
          <p>The line with the bug was line {solution.bug.line}: <code className={CODE}>{solution.bug.was}</code></p>
          {solution.bug.why && <p className="mt-0.5">{richText(solution.bug.why)}</p>}
        </div>}
        <p className="mt-2">The list at the start: <b className="font-mono font-semibold">{solution.start}</b></p>
        <ol className="mt-1 flex flex-col gap-2" aria-label="The solution, line by line">
          {solution.steps.map(s => <li key={s.n} className={`rounded-lg bg-white border px-3 py-2 ${s.asked ? 'border-sky-400' : 'border-sky-200'}`}>
            <p className="flex flex-wrap items-baseline gap-x-2">
              <span className="text-xs text-slate-500">Line {s.n}</span>
              <code className={`${CODE} font-semibold text-sky-950`}>{s.code}</code>
              {s.asked && <span className="text-xs font-semibold text-sky-800">{solution.type === 'find_bug' ? 'repaired' : 'one you were asked for'}</span>}
            </p>
            {s.why && <p className="mt-0.5"><span className="font-semibold">What it is for: </span>{richText(s.why)}</p>}
            {s.does && <p className="mt-0.5"><span className="font-semibold">On your list: </span>{richText(s.does)}</p>}
          </li>)}
        </ol>
        <p className="mt-2">Where it ends: <b className="font-mono font-semibold">{solution.end}</b></p>
        {solution.extra?.length > 0 && <p className="mt-1">Not needed: {solution.extra.map((x, i) => <span key={x}>{i > 0 && ', '}<code className={CODE}>{x}</code></span>)}</p>}
        {solution.other_orders && <p className="mt-1">Another order can be right too. This is the one closest to yours.</p>}
        {solution.idea?.text && <div className="mt-2">
          <h3 className="font-semibold">The idea behind it</h3>
          <p className="mt-0.5">{richText(solution.idea.text)}</p>
        </div>}
        <button type="button" aria-expanded="true" onClick={toggle} className={SURE}>Hide it and do the exercise</button>
      </>}
    </section>
  );
}
