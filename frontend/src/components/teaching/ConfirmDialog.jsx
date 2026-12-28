import { useId, useLayoutEffect, useRef } from 'react';
import { X } from 'lucide-react';
import { SIGNED_OUT, strayPress } from './learningPath';
import './learning.css';

/**
 * A question over the page: its title, what it means, and the choices (`children`: buttons).
 * Escape, a press beside it and the cross all mean "not now" (`onClose`): nothing happens.
 * `held`: a choice is on its way and cannot be taken back, so nothing closes it before the
 * answer.
 *
 * The focus starts on the words, not on a choice (a key still held down from the button that
 * opened it presses nothing), stays inside, and goes back to that button (`opener`, a ref).
 * The second press of a double click or tap on that button does nothing here either.
 */
export default function ConfirmDialog({ title, text, onClose, held = false, opener = null, children }) {
  const id = useId();
  const box = useRef(null);
  const words = useRef(null);
  const shownAt = useRef(0);
  const leave = () => { if (!held) onClose(); };

  useLayoutEffect(() => {
    const dialog = box.current;
    const back = opener?.current;
    dialog.showModal();
    shownAt.current = performance.now();
    words.current?.focus({ preventScroll: true });
    return () => {
      dialog.close();
      if (back?.isConnected) back.focus({ preventScroll: true });
    };
  }, [opener]);

  function onKeyDown(event) {
    if (event.key === 'Escape') {
      event.preventDefault();
      leave();
    }
    if (event.key !== 'Tab') return;
    const all = [...box.current.querySelectorAll('button:not([disabled])')];
    const at = all.indexOf(document.activeElement);
    const next = event.shiftKey ? (at <= 0 ? all.length - 1 : at - 1) : (at + 1) % all.length;
    event.preventDefault();
    all[next]?.focus();
  }

  // the browser can close it without asking the page (Chrome, a second "cancel" in a row)
  function onClosed() {
    if (!box.current || box.current.open) return;
    if (held) box.current.showModal();
    else onClose();
  }

  return (
    <dialog ref={box} className="lm-dialog" aria-labelledby={title ? id : undefined} aria-label={title ? undefined : text}
      aria-describedby={title ? id + 't' : undefined}
      onCancel={e => { e.preventDefault(); leave(); }} onClose={onClosed} onKeyDown={onKeyDown}
      onClickCapture={e => { if (strayPress(e, shownAt.current)) e.stopPropagation(); }}
      onMouseDown={e => { if (e.target === box.current && !strayPress(e, shownAt.current)) leave(); }}>
      <div className="lm-dialog-in">
        <div ref={words} tabIndex={-1} className="outline-none">
          {title && <h2 id={id} className="text-xl font-extrabold text-gray-900 leading-snug pr-10">{title}</h2>}
          <p id={id + 't'} className={`text-[15px] leading-relaxed text-gray-700 ${title ? 'mt-2.5' : 'pr-10'}`}>{text}</p>
        </div>
        {children}
        <button type="button" className="lm-dialog-x" aria-label="Close" aria-disabled={held || undefined} onClick={leave}><X size={20} aria-hidden="true" /></button>
      </div>
    </dialog>
  );
}

/**
 * What can stand between a press and an open lesson (useOpenRun): the server's question
 * before it closes work under way, with its choices, or its sentence about why not. Or the
 * suggestion that was pressed is gone (TA6.6 E): what Mira suggests now, and the unit itself.
 * Nothing has changed on the server while it is up. `onClose`: nothing will.
 */
export function OpenRunDialog({ opening, opener, onClose }) {
  const { asks, says } = opening;
  if (says) {
    return (
      <ConfirmDialog key={says} text={says} opener={opener} onClose={onClose}>
        <div className="lm-moves">
          {says === SIGNED_OUT && <SignInAgain />}
          <button type="button" className={`lm-btn${says === SIGNED_OUT ? '' : ' is-primary'}`} onClick={onClose}>Back</button>
        </div>
      </ConfirmDialog>
    );
  }
  if (!asks) return null;
  const choices = asks.moves ? asks.moves.map((move, i) => (
    <Choice key={i} id={i} label={move.label} primary={i === 0} opening={opening} />
  )) : [
    <Choice key="go" id="go" label={asks.go.label} primary={!asks.forGood} opening={opening} />,
    asks.stay
      ? <Choice key="stay" id="stay" label={asks.stay.label} primary={asks.forGood} opening={opening} />
      : <button key="stay" type="button" className={`lm-btn${asks.forGood ? ' is-primary' : ''}`} onClick={onClose}>Back</button>,
  ];
  return (
    <ConfirmDialog key={asks.text} title={asks.title} text={asks.text} opener={opener} held={opening.sending} onClose={onClose}>
      <p role="status" className="sr-only">{opening.sending ? 'Opening…' : ''}</p>
      <NotThrough when={opening.failed} />
      <div className="lm-moves">{asks.forGood ? choices.reverse() : choices}</div>
    </ConfirmDialog>
  );
}

function Choice({ id, label, opening, primary = false }) {
  const mine = opening.chosen === id;
  return (
    <button type="button" aria-disabled={opening.sending || undefined}
      className={`lm-btn${primary ? ' is-primary' : ''}${mine && opening.sending ? ' is-waiting' : ''}`}
      onClick={() => (mine && opening.failed ? opening.retry() : opening.choose(id))}>
      {mine && opening.sending ? 'Opening…' : mine && opening.failed ? 'Try again' : label}
    </button>
  );
}

/** A button that opens something: it says so while the answer is on its way, and offers the
 * same request again when none came. It keeps the focus all along (never `disabled`). */
export function OpenButton({ at, opening, onPress, children, about = null, primary = false, look = 'lm-btn', ...more }) {
  const mine = opening.at === at && !opening.asks && !opening.says;
  const waiting = mine && opening.sending;
  return (
    <button type="button" aria-disabled={opening.sending || undefined} {...more}
      className={`${look}${primary ? ' is-primary' : ''}${waiting ? ' is-waiting' : ''}`}
      onClick={e => onPress(at, e.currentTarget, e)}>
      {waiting ? 'Opening…' : mine && opening.failed ? 'Try again' : children}
      {about && <span className="sr-only"> {about}</span>}
    </button>
  );
}

/** The login has run out: loading the page again leads to the sign-in. */
export const SignInAgain = ({ look = 'lm-btn is-primary' }) => (
  <button type="button" className={look} onClick={() => window.location.reload()}>Sign in again</button>
);

/** Asks for a page once more. It stays, and keeps the focus, until there is an answer. */
export const TryAgain = ({ asking = false, onClick, look = 'lm-btn is-primary' }) => (
  <button type="button" className={`${look}${asking ? ' is-waiting' : ''}`} aria-disabled={asking || undefined}
    onClick={() => { if (!asking) onClick(); }}>{asking ? 'Loading…' : 'Try again'}</button>
);

/** Said where the request was sent from; the button there says "Try again". */
export const NotThrough = ({ when }) => (when
  ? <p role="alert" className="lm-problem mt-3">That didn’t go through. Please try again.</p> : null);
