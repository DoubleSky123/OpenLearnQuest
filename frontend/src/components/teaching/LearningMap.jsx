import { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { BadgeCheck, Check, ChevronRight, Lock, NotebookText } from 'lucide-react';
import { NotThrough, OpenButton, OpenRunDialog, SignInAgain, TryAgain } from './ConfirmDialog';
import Ghost from './Ghost';
import Mira from './Mira';
import { followMap } from './follow';
import {
  SIGNED_OUT, bubbleText, longDate, moveAt, nextCard, nowHeard, placementLink, screenOf, strayPress, unitName, wasHeard,
} from './learningPath';
import { focusLost } from './lesson';
import { dismissMsFor } from './miraTime';
import { useOpenRun } from './useOpenRun';
import { askMap, readMap } from '../../services/teachingApi';
import './teaching.css';
import './learning.css';

/**
 * The learning map (TA6.6 D): the path page's Stress-Free view while the server has it on.
 * Mira says one thing and the card under her keeps it; then the learning profile, then the
 * five units. Reading it creates nothing. Four things stay apart on a unit's card: whether
 * it can be opened, whether it is suggested, what is done in it, and what was checked.
 *
 * What Mira suggests can still be on its way (TA6.6 E, `path.next`): the map is usable as it is and
 * read again until it is there (follow.js). The same message is never said twice for it.
 *
 * `ready`: the server said the map is on (until then its place is kept). `trouble`: that
 * answer did not come ({ signedOut }), `onAgain` asks for it once more. `shown`: false while the page is on
 * Competitive. Nothing opens then, and the map is read again when the learner is back.
 * `onRead(page)`: the map was read.
 * `onOpened(view)`: a lesson or a placement is open. `onProfile`: show the learning profile.
 * `onShut`: the map was switched off meanwhile.
 */
export default function LearningMap({ learner, ready, trouble, shown = true, onAgain, onRead, onOpened, onProfile, onShut }) {
  const [path, setPath] = useState(null);
  const [failed, setFailed] = useState(null);         // the last read did not come: { signedOut }, `asking` while it is tried again
  const [turn, setTurn] = useState(0);
  const readAgain = () => { setFailed(null); setTurn(t => t + 1); };
  const why = trouble ?? failed;
  // "Try again": what it stands in stays until there is an answer, so the focus does too
  const again = () => {
    setFailed({ ...why, asking: true });
    if (trouble) onAgain(); else setTurn(t => t + 1);
  };
  // a placement that was skipped has nothing to show: this page is the next one. A suggestion that
  // is gone: the server says what there is now, and the map behind its question is read again
  const opening = useOpenRun(view => (screenOf(view) === 'path' ? readAgain() : onOpened(view)), path?.receipt, readAgain);
  const { close, sending } = opening;
  useEffect(() => { if (!shown) close(); }, [shown, close]);
  const pressed = useRef(null);
  const units = useRef(null);
  const next = useRef(null);
  const box = useRef(null);
  const within = useRef(false);                       // the focus was on this page when a new one came
  const asked = useRef(false);                        // Mira was asked for what comes next, once a visit
  const opens = useRef(false);
  useEffect(() => { opens.current = sending; }, [sending]);

  useEffect(() => {
    if (!ready || !shown) return undefined;
    return followMap({
      read: readMap, ask: askMap, asked, held: () => opens.current,
      show: page => {
        within.current = !!box.current?.contains(document.activeElement);
        setPath(page);
        setFailed(null);
        onRead(page);
      },
      lost: err => {
        if (err?.status === 403) onShut();
        else setFailed({ signedOut: err?.status === 401 });
      },
    });
  }, [ready, shown, turn, onRead, onShut]);

  // the button that had the focus, or that the dialog would give it back to, is gone with the old
  // suggestion: on to what Mira says now
  const asks = !!(opening.asks || opening.says);
  const asking = useRef(asks);
  useLayoutEffect(() => {
    if ((within.current || (asking.current && !asks)) && focusLost()) next.current?.focus({ preventScroll: true });
    within.current = false;
    asking.current = asks;
  }, [path, asks]);

  if (!path) {
    return why ? <Trouble why={why} again={again} />
      : <Ghost className="lm-map" what="your learning path" shapes={[{ height: 128 }, { height: 148 }, { height: 168, marginTop: 34 }, { height: 168 }]} />;
  }

  function press(move, at, element) {
    if (opening.sending) return;
    if (opening.failed && opening.at === at) { opening.retry(); return; }
    pressed.current = element;
    if (move.do === 'profile') onProfile();
    else if (move.do === 'units') {
      units.current?.focus({ preventScroll: true });
      const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      units.current?.scrollIntoView({ behavior: still ? 'auto' : 'smooth', block: 'start' });
    } else opening.open(move, at);
  }

  return (
    <div ref={box} className="lm-map">
      {failed && (
        <div role="alert" className="lm-notice">
          <p>{failed.signedOut ? SIGNED_OUT : 'This page didn’t refresh, so it may be out of date.'}</p>
          {failed.signedOut ? <SignInAgain look="lm-link" /> : <TryAgain look="lm-link" asking={failed.asking} onClick={again} />}
        </div>
      )}
      <MapPage path={path} learner={learner} opening={opening} press={press} units={units} next={next} onProfile={onProfile} />
      {/* after a question or a sentence of the server's, what the map shows may be old */}
      {shown && <OpenRunDialog opening={opening} opener={pressed}
        onClose={() => { opening.close(); readAgain(); }} />}
    </div>
  );
}

/** The map as the server gave it (`path`). `press(move, at, element)`: one of its buttons;
 * `units`: the ref of the heading that "Choose a unit" leads to; `next`: of the one over her moves. */
export function MapPage({ path, learner, opening, press, units, next = null, onProfile }) {
  const [choosing, setChoosing] = useState(null);     // the unit whose ways in are open, one at a time
  // one filled button on the page: Mira's own when she suggests an exercise, else the unit that is
  // under way, else the one that is suggested
  const main = nextCard(path) ? null : path.units.find(u => u.under_way) ?? path.units.find(u => u.suggested);
  return (
    <>
      <Entry path={path} learner={learner} opening={opening} press={press} heading={next} />

      {path.report && (
        <div className="lm-report">
          <NotebookText size={18} aria-hidden="true" className="text-indigo-600" />
          <span><b className="font-bold text-gray-900">Your learning profile</b>{path.report.on && ` · ${longDate(path.report.on)}`}</span>
          <button type="button" className="lm-link" onClick={onProfile}>
            {path.report.label}<ChevronRight size={16} aria-hidden="true" />
          </button>
        </div>
      )}

      <div className="lm-head">
        <h3 ref={units} tabIndex={-1}>The five units</h3>
        <p className="lm-legend">
          <span><i aria-hidden="true">●</i><b>Started</b> practised, not done yet</span>
          <span><Check size={14} strokeWidth={3} className="text-emerald-600" aria-hidden="true" /><b>Done</b> the whole operation in order in a lesson or game, no mistakes. Help is fine.</span>
          <span><BadgeCheck size={15} className="lm-seal" aria-hidden="true" /><b>Checked</b> every part right on your own, in new questions, first try. No help.</span>
        </p>
      </div>
      <ol className="lm-units">
        {path.units.map(u => (
          <UnitCard key={u.id} unit={u} main={u === main} opening={opening} press={press}
            choosing={choosing === u.id} setChoosing={open => setChoosing(open ? u.id : null)} />
        ))}
      </ol>

      <p role="status" className="sr-only">{opening.sending && !opening.asks ? 'Opening…' : ''}</p>
    </>
  );
}

// Mira and the card under her. The bubble fades after its reading time; the card, with what
// she suggests and the moves, stays. A new message is said, an old one is not (`mira.key`). It is
// said by the same Mira, in the same place: what she suggests can come while the page is open, and
// a button that is still there keeps the focus.
function Entry({ path, learner, opening, press, heading }) {
  const { mira } = path;
  const card = nextCard(path);
  const says = bubbleText(path, card);
  const link = placementLink(path);
  const [said, setSaid] = useState(() => ({ key: mira.key, quiet: wasHeard(learner, mira.key) }));
  if (said.key !== mira.key) setSaid({ key: mira.key, quiet: wasHeard(learner, mira.key) });
  const { quiet } = said;
  const last = useRef(mira.key);
  useEffect(() => {
    if (last.current !== mira.key) nowHeard(learner, last.current);       // another one took its place
    last.current = mira.key;
  }, [learner, mira.key]);
  const dismissMs = dismissMsFor(`${mira.title} ${says}`);
  useEffect(() => {
    const read = setTimeout(() => nowHeard(learner, mira.key), dismissMs);
    return () => clearTimeout(read);
  }, [learner, mira.key, dismissMs]);

  function move(m, at, element) {
    if (m.do === 'units') { setSaid({ key: mira.key, quiet: true }); nowHeard(learner, mira.key); }
    press(m, at, element);
  }
  return (
    <section className="ta-entry lm-entry" aria-label="Your next step">
      <Mira pose={['suggested', 'waiting'].includes(mira.kind) ? '' : 'wave'} title={card ? mira.title : ''} text={says}
        dismissMs={dismissMs} quiet={quiet} turnKey={`${mira.key} ${quiet ? 'quiet' : 'said'}`} />
      <div className="lm-next">
        {card?.tag && <span className={`lm-tag mb-2${card.tag === 'Suggested' ? '' : ' is-open'}`}>{card.tag}</span>}
        {(!card || card.title) && <h3 ref={heading} tabIndex={-1}>{card ? card.title : mira.title}</h3>}
        {card?.activity && <p className="mt-0.5 text-sm font-semibold text-gray-600">{card.check ? 'Check' : 'Practises'}: {card.activity}</p>}
        {card?.text && <p className="mt-1.5 text-[15px] leading-relaxed">{card.text}</p>}
        {card?.note && <p className="lm-small mt-1.5">{card.note}</p>}
        <div className="lm-moves">
          {mira.moves.map((m, i) => (
            <OpenButton key={moveAt('move', m)} at={moveAt('move', m)} primary={i === 0} opening={opening} onPress={(at, el) => move(m, at, el)}>{m.label}</OpenButton>
          ))}
          {link && <OpenButton at="link" look="lm-link" opening={opening}
            onPress={(at, el) => move({ do: 'placement', begin: 'start' }, at, el)}>{link.label}</OpenButton>}
        </div>
        <NotThrough when={opening.failed && !opening.asks && /^(move|link)/.test(opening.at)} />
      </div>
    </section>
  );
}

const STATE = { new: ['○', 'not started'], started: ['●', 'started'], done: ['✓', 'done'] };

function Operation({ op }) {
  const [sign, words] = STATE[op.state] ?? STATE.new;
  return (
    <span className={`lm-op is-${op.state}`}>
      <span aria-hidden="true">{sign}</span>{op.title}<span className="sr-only">, {words}{op.verified && ', checked'}</span>
      {op.verified && <BadgeCheck size={15} className="lm-seal" aria-hidden="true" />}
    </span>
  );
}

/**
 * The ways into a unit that Mira did not suggest (TA6.6 E): a short check first, the unit itself,
 * or what she suggested after all. They come where the unit's button was, once it is pressed. It is
 * a choice, not a warning: none of them stands out, and Escape puts the button back.
 */
export function UnitChoices({ unit, opening, press, onClose }) {
  const box = useRef(null);
  const shownAt = useRef(0);
  const id = `lm-unit-${unit.id}-ways`;
  const at = `unit:${unit.id}`;
  // the words first, as in the dialog. A second tap on the button that stood here presses nothing
  useLayoutEffect(() => {
    shownAt.current = performance.now();
    box.current?.focus({ preventScroll: true });
    box.current?.scrollIntoView({ block: 'nearest' });
  }, []);
  return (
    <div ref={box} role="group" tabIndex={-1} aria-labelledby={id} className="lm-ways"
      onClickCapture={e => { if (strayPress(e, shownAt.current)) e.stopPropagation(); }}
      onKeyDown={e => { if (e.key === 'Escape' && !opening.sending) { e.stopPropagation(); onClose(); } }}>
      <p id={id}>{unit.choices.text}</p>
      <div className="lm-moves">
        {unit.choices.moves.map(m => (
          <OpenButton key={moveAt(at, m)} at={moveAt(at, m)} opening={opening} onPress={(where, el) => press(m, where, el)}>{m.label}</OpenButton>
        ))}
      </div>
      <NotThrough when={opening.failed && !opening.asks && opening.at?.startsWith(at + ':')} />
    </div>
  );
}

// "Suggested" is all a unit's card says about that: why is on Mira's card and in the profile.
// A learner who chose another unit does not meet the sentence about their miss again here.
function UnitCard({ unit, main, opening, press, choosing = false, setChoosing = () => {} }) {
  const [watch, setWatch] = useState(false);
  const start = useRef(null);
  const ways = choosing && !!unit.choices?.moves?.length;
  const closed = useRef(false);                       // put away with Escape: the focus goes back to the button
  function closeWays() {
    closed.current = true;
    setChoosing(false);
  }
  useLayoutEffect(() => {
    if (!ways && closed.current) start.current?.querySelector('.lm-btn')?.focus({ preventScroll: true });
    closed.current = false;
  }, [ways]);
  const id = `lm-unit-${unit.id}`;
  const at = `unit:${unit.id}`;
  const done = unit.progress.state === 'done';
  const byId = Object.fromEntries(unit.operations.map(o => [o.operation, o]));
  const grouped = unit.groups.flat();
  const rows = [...unit.groups, ...unit.operations.filter(o => !grouped.includes(o.operation)).map(o => [o.operation])];
  const look = [unit.suggested && 'is-suggested', unit.under_way && 'is-under', done && 'is-done', !unit.available && !done && 'is-locked'].filter(Boolean).join(' ');
  return (
    <li className={`lm-unit ${look}`}>
      <span className="lm-mark" aria-hidden="true">
        {done ? <Check size={22} strokeWidth={3} /> : unit.available ? unit.number : <Lock size={18} />}
      </span>
      <article className="lm-card" aria-labelledby={id}>
        <header>
          <h4 id={id}>{unitName(unit)}</h4>
          {unit.suggested && <span className="lm-tag">Suggested</span>}
          {unit.under_way && <span className="lm-tag is-open">Under way</span>}
          <span className="lm-progress">{unit.progress.text}</span>
        </header>
        <p className="lm-idea">{unit.big_idea}</p>
        <div className="lm-ops">
          {rows.map(row => (
            <div key={row.join('|')}>
              {row.filter(o => byId[o]).map((o, i) => (
                <span key={o} className="inline-flex items-center gap-2">
                  {i > 0 && 'then'}<Operation op={byId[o]} />
                </span>
              ))}
            </div>
          ))}
        </div>
        {unit.verified.text && <p className="lm-checked"><BadgeCheck size={16} aria-hidden="true" />{unit.verified.text}</p>}
        {unit.verified.left && <p className="lm-small lm-left">{unit.verified.left}</p>}
        <footer ref={start}>
          {unit.watch_for.length > 0 && (
            <button type="button" className="lm-more" aria-expanded={watch} aria-controls={id + '-watch'} onClick={() => setWatch(w => !w)}>
              <ChevronRight size={16} aria-hidden="true" />Watch out for
            </button>
          )}
          {!unit.available ? <p className="lm-locked">{unit.locked_text}</p> : !ways && (
            <OpenButton at={at} primary={main} opening={opening} aria-expanded={unit.choices?.moves?.length ? false : undefined}
              onPress={(a, el) => (unit.choices?.moves?.length ? !opening.sending && setChoosing(true)
                : press({ do: 'lesson', operation: unit.open.operation, ...(unit.open.choice ? { choice: unit.open.choice } : {}) }, a, el))} about={unitName(unit)}>
              {unit.open.label}
            </OpenButton>
          )}
        </footer>
        {ways && <UnitChoices unit={unit} opening={opening} press={press} onClose={closeWays} />}
        <NotThrough when={opening.failed && !opening.asks && opening.at === at} />
        <ul id={id + '-watch'} className="lm-watch" hidden={!watch}>
          {unit.watch_for.map(w => <li key={w}>{w}</li>)}
        </ul>
      </article>
    </li>
  );
}

function Trouble({ why, again }) {
  return (
    <div role="alert" className="lm-map lm-next text-center">
      <p className="lm-problem mb-4">{why.signedOut ? SIGNED_OUT : 'Your learning path didn’t load.'}</p>
      {why.signedOut ? <SignInAgain /> : <TryAgain asking={why.asking} onClick={again} />}
    </div>
  );
}
