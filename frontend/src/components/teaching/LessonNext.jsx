import { useEffect, useId, useRef } from 'react';
import MiraArt from './MiraArt';
import { NotThrough, OpenButton } from './ConfirmDialog';
import { adviceMoves, adviceOf, missedCheck } from './lesson';
import { exerciseOf, moveAt } from './learningPath';
import './learning.css';

// What comes next, where a question and a lesson end (TA6.6 E-G; only while the server sends it).
// What Mira suggests, why, and what is not checked yet are the server's words. Here is only where
// they stand and what each button sends.

// She can still be choosing when the page is drawn. What she then says comes into a region that
// was there before, so a screen reader hears it once, and a press meant for the button that stood
// there a moment ago is not one for the button that is there now.
const MOMENT_MS = 500;
function useArrival(waiting) {
  const before = useRef(waiting);
  const at = useRef(null);
  useEffect(() => {
    if (before.current && !waiting) at.current = performance.now();
    before.current = waiting;
  }, [waiting]);
  return event => at.current !== null && event.detail > 0 && event.timeStamp - at.current < MOMENT_MS;
}

/**
 * A finished question: whether it was solved, what Mira advises, and the way on. The main button
 * is there from the start and can always be pressed; her advice changes its words, not its place in
 * the order. `onOpen(move, at, element)`: a button that opens another unit; `onLeave`: back to the
 * learning path, where the other units are.
 */
export function NextCard({ view, act, busy, opening, onOpen, onLeave, cardRef = null }) {
  const id = useId();
  const advice = adviceOf(view);
  const missed = missedCheck(view);
  const moves = adviceMoves(view);
  const tooSoon = useArrival(!!advice?.waiting);
  const still = busy || opening.sending;

  function press(move, at, element, event) {
    if (still) return;
    if (move.leave) onLeave();
    else if (!move.open) act(move.action);
    else if (tooSoon(event)) act('next');            // what stood there was the next question
    else onOpen(move.open, at, element);
  }
  const small = [advice?.note && id + 'n', advice?.remaining?.length > 0 && id + 'r'].filter(Boolean);
  return (
    <section ref={cardRef} className={`lm-advice${missed ? ' is-missed' : ''}${advice ? '' : ' is-plain'}`} aria-label="What comes next">
      <p className="lm-advice-mark">{missed ? 'Check finished' : '✓ Passed'}</p>
      <div role="status" aria-atomic="true" id={id} className={`lm-advice-says${advice?.waiting ? ' is-waiting' : ''}`}>
        {advice && <>
          <span className="lm-advice-who" aria-hidden="true"><MiraArt /></span>
          <div>
            <p className="lm-advice-title">{advice.title}</p>
            <p>{advice.text}</p>
          </div>
        </>}
      </div>
      {advice?.note && <p id={id + 'n'} className="lm-small">{advice.note}</p>}
      {advice?.remaining?.length > 0 && (
        <div id={id + 'r'} className="lm-small">
          <p className="font-bold">Not checked yet</p>
          <ul>{advice.remaining.map(text => <li key={text}>{text}</li>)}</ul>
        </div>
      )}
      <div className="lm-moves">
        {moves.map((m, i) => {
          const at = m.open ? moveAt('advice', m.open) : `advice:${m.label}`;
          return (
            <OpenButton key={i ? m.label : 'main'} at={at} opening={opening} primary={m.primary}
              look={m.quiet ? 'lm-link' : 'lm-btn'} aria-disabled={still || undefined} data-primary-move={m.primary || undefined}
              aria-describedby={m.primary && advice ? [id, ...small].join(' ') : undefined}
              onPress={(where, element, event) => press(m, where, element, event)}>{m.label}</OpenButton>
          );
        })}
      </div>
      <NotThrough when={opening.failed && !opening.asks && /^advice/.test(opening.at)} />
    </section>
  );
}

/**
 * The end of a lesson in four statements that are never made into one: what was finished today, how
 * far the unit is, what was checked on their own, and what Mira suggests. The first three are there
 * at once; her suggestion can come a little later.
 */
export function Outcomes({ outcomes, opening, onOpen, onBack }) {
  const { session, course, verified, suggested } = outcomes;
  const said = [session, course, verified].filter(part => part?.text);
  const waiting = !!suggested?.waiting;
  const tooSoon = useArrival(waiting);
  const moves = suggested?.moves ?? [];
  const { activity } = exerciseOf({ activity: suggested?.activity, reason: suggested?.text });
  const press = (move, at, element, event) => { if (!opening.sending && !tooSoon(event)) onOpen(move, at, element); };
  return (
    <div className="lm-outcomes">
      {said.map(part => (
        <section key={part.title} aria-label={part.title}>
          <h2>{part.title}</h2>
          <p>{part.text}</p>
        </section>
      ))}
      <section className="lm-outcome-next" aria-label={suggested?.title ?? 'What comes next'}>
        <div role="status" aria-atomic="true">
          {suggested?.text && <>
            <h2>{suggested.title}</h2>
            <p>{suggested.text}</p>
            {activity && <p className="lm-practises">{activity}</p>}
          </>}
        </div>
        {suggested?.text && suggested.note && <p className="lm-small">{suggested.note}</p>}
        <div className="lm-moves">
          {moves.map((move, i) => (
            <OpenButton key={moveAt('next', move)} at={moveAt('next', move)} primary={i === 0} opening={opening} onPress={(at, element, event) => press(move, at, element, event)}>
              {move.label}
            </OpenButton>
          ))}
          <button type="button" className={`lm-btn${moves.length || waiting ? '' : ' is-primary'}`} onClick={onBack}>Back to the learning path</button>
        </div>
        <NotThrough when={opening.failed && !opening.asks && /^next/.test(opening.at)} />
      </section>
    </div>
  );
}
