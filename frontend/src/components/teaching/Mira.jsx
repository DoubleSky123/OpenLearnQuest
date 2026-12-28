import { useEffect, useId, useImperativeHandle, useRef, useState } from 'react';
import MiraArt from './MiraArt';
import './mira.css';

// The parent keys this component by the public teaching turn. Replaying a
// bubble is entirely local and never counts as a request for new help.
// `hold` keeps the bubble up (the question box is open: UI doc 4.1).
//
// The regular game (GameMira) uses a few more props, all optional, so the Tutor
// Agent's page is unchanged without them:
//   turnKey     a new message without remounting (the question box and its draft stay);
//               it speaks again and restarts the timer
//   dismissMs   how long a message stays up after it is complete (longer replies, longer)
//   busy        a reply is still being written: the status region waits for all of it
//   onSummon    clicking Mira with the box closed: show the last message and open the box
//   summoned    the box is open; clicking Mira again closes it (onDismiss) and Mira goes quiet
//   cue         { idle, open } labels under Mira
//   before      what stands over the message in the bubble (what was said earlier), outside the
//               status region: it is not read out again with every new line
export default function Mira({
  title, text, pose = '', quiet = false, hold = false, children, reviewRef,
  turnKey, dismissMs = 6000, busy = false, onSummon, summoned = false, onDismiss, cue, className = '', before = null,
}) {
  const id = useId();
  // A new turnKey speaks again: the state set for an older key no longer counts.
  const resting = quiet ? 'idle' : 'speaking';
  const [manual, setManual] = useState({ key: turnKey, state: resting });
  const state = manual.key === turnKey ? manual.state : resting;
  function setState(next) { setManual({ key: turnKey, state: next }); }
  const [reading, setReading] = useState(false);
  const [focused, setFocused] = useState(false);
  const idle = state === 'idle';
  // Opening the message on purpose (Mira, or the header's Review button) moves the focus
  // into it: the bubble comes before Mira in the page, and it fades again after a few
  // seconds unless the focus is inside, so a keyboard user could never reach its buttons.
  const bubble = useRef(null);
  const focusIn = useRef(false);
  // a new message is read from its first line, however far the last one was scrolled
  const words = useRef(null);
  useEffect(() => { if (words.current) words.current.scrollTop = 0; }, [turnKey]);
  useEffect(() => {
    if (idle || !focusIn.current) return;
    focusIn.current = false;
    bubble.current?.focus({ preventScroll: true });
  }, [idle]);

  useImperativeHandle(reviewRef, () => ({
    review() {
      focusIn.current = true;
      setState('review');
      window.scrollTo(0, 0);
    },
    // the game: show the last message where Mira stands (no focus move: the question
    // box that opens with it takes the focus)
    show() {
      if (state === 'idle') setState('review');
    },
  }));

  useEffect(() => {
    if (idle || reading || focused || hold) return;
    let timer;
    function schedule() {
      clearTimeout(timer);
      if (!document.hidden) timer = setTimeout(() => setManual({ key: turnKey, state: 'idle' }), dismissMs);
    }
    schedule();
    document.addEventListener('visibilitychange', schedule);
    return () => {
      clearTimeout(timer);
      document.removeEventListener('visibilitychange', schedule);
    };
  }, [idle, reading, focused, hold, state, turnKey, dismissMs]);

  function toggle() {
    setReading(false);
    if (onSummon) {
      if (summoned) {
        focusIn.current = false;
        setState('idle');
        onDismiss?.();
      } else {
        // the question box takes the focus, not the bubble
        focusIn.current = false;
        if (idle) setState('review');
        onSummon();
      }
      return;
    }
    focusIn.current = idle;
    setState(idle ? 'review' : 'idle');
  }

  const cueText = onSummon
    ? (summoned ? cue?.open ?? 'Hide' : cue?.idle ?? 'Tap to ask')
    : (idle ? 'Tap to review' : 'Hide message');
  const label = onSummon
    ? (summoned ? 'Close the question box' : 'Ask Mira about this exercise')
    : (idle ? 'Review Mira’s last message' : 'Hide Mira’s message');

  return (
    <aside className={'mira-teacher' + (idle ? ' is-idle' : '') + (className ? ' ' + className : '')} aria-label="Mira, AI tutor">
      <div id={id} ref={bubble} tabIndex={-1} className="mira-bubble" inert={idle}
        onPointerMove={e => { if (e.pointerType === 'mouse') setReading(true); }}
        onPointerLeave={() => setReading(false)}
        onFocus={() => setFocused(true)} onBlur={() => setFocused(false)}>
        <svg className="mira-tail" viewBox="0 0 40 29" fill="white" aria-hidden="true">
          <path d="M1 1Q8 18 33 27Q24 14 27 1" stroke="#bbd7ce" strokeWidth="1.5" strokeLinejoin="round" />
        </svg>
        {before}
        <div ref={words} role="status" aria-atomic="true" aria-busy={busy || undefined}>
          {title ? <strong>{title}</strong> : null}
          <p>{text}</p>
        </div>
        {children}
      </div>
      <button type="button" className="mira-actor" onClick={toggle}
        aria-expanded={onSummon ? summoned : !idle} aria-controls={id}
        aria-label={label}>
        <span className={'mira ' + (state === 'speaking' ? pose : '')}><MiraArt /></span>
        <span className="mira-name"><b>Mira</b> <span>AI tutor</span></span>
        <span className="mira-cue">{cueText}</span>
      </button>
    </aside>
  );
}
