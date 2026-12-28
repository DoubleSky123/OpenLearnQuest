import { useEffect, useRef, useState } from 'react';
import { ArrowRight, BadgeCheck, CircleDashed, Eye, Info, PencilLine, Search, TrendingUp } from 'lucide-react';
import GameTopBar from '../shared/GameTopBar';
import { NotThrough, OpenButton, OpenRunDialog, SignInAgain } from './ConfirmDialog';
import Ghost from './Ghost';
import Mira from './Mira';
import { IDLE, SIGNED_OUT, exerciseOf, longDate, startOf, unitName } from './learningPath';
import { byReason } from './placement';
import { useOpenRun } from './useOpenRun';
import { endsBy, noteProfileShown, readProfile } from '../../services/teachingApi';
import './learning.css';

// "Your learning profile" (TA6.6 C): what a few short questions showed, right after them and
// any time from the map. Every sentence is the server's, made from the answers when the page
// is read. The four groups differ by title, icon and note, not by colour, and none of them
// looks like a mark: no percentage, no bar, no tick (on the map a tick means done).
const TITLE = 'Your learning profile';
const ICON = { demonstrated: Eye, needs_practice: PencilLine, worth_checking: Search, not_assessed: CircleDashed };

// The note says what the learner did, for every topic under it: without one it would be a claim
// about nothing, and the group's own `empty` line stands alone.
function Group({ group, level = 'h2' }) {
  const Heading = level;
  const Icon = ICON[group.key] ?? CircleDashed;
  const id = `lm-group-${group.key}`;
  return (
    <section className={`lm-sheet lm-group is-${group.key}`} aria-labelledby={id}>
      <header>
        <span className="lm-group-icon" aria-hidden="true"><Icon size={20} /></span>
        <div>
          <Heading id={id}>{group.title}</Heading>
          {group.items.length > 0 && <p>{group.note}</p>}
        </div>
      </header>
      {group.items.length === 0 ? <p className="lm-none">{group.empty}</p>
        : group.key === 'not_assessed' ? <Unknown items={group.items} />
        : <ul>
          {group.items.map(item => (
            <li key={item.name}>
              <div className="lm-item"><b>{item.name}</b><span>{item.why}</span></div>
              {item.happened.map(h => (
                <p key={h.number} className="lm-happened"><b>Question {h.number} · {h.question}</b>{h.text}</p>
              ))}
            </li>
          ))}
        </ul>}
    </section>
  );
}

// What has changed since (`page.since`): each topic that needed more work at the start, where it was,
// where it is now and, once it is checked, its later review. The words are the server's and the same as
// on the map. The start never changes; whether something got better is said in words, not by colour.
function Topic({ row, columns }) {
  return (
    <li className={row.improved ? 'is-better' : ''}>
      <div className="lm-topic">
        <b>{row.name}</b>
        {row.better && <span className={`lm-better${row.improved ? '' : ' is-some'}`}><TrendingUp size={14} aria-hidden="true" />{row.better}</span>}
      </div>
      <dl className="lm-steps">
        <div><dt>{columns.start}</dt><dd>{row.start.label}</dd></div>
        <ArrowRight size={16} aria-hidden="true" />
        <div className={`is-now is-${row.now.code}`}>
          <dt>{columns.now}</dt>
          <dd>{row.now.code === 'checked' && <BadgeCheck size={16} aria-hidden="true" />}{row.now.label}</dd>
        </div>
        {row.later && <>
          <ArrowRight size={16} aria-hidden="true" />
          <div className={`is-${row.later.code}`}><dt>{columns.later}</dt><dd>{row.later.label}</dd></div>
        </>}
      </dl>
      <p className="lm-small">{row.now.text}</p>
    </li>
  );
}

function Since({ since }) {
  if (!since.rows.length && !since.also && !since.checked) return null;
  return (
    <section className="lm-sheet lm-group lm-since" aria-labelledby="lm-since">
      <h2 id="lm-since">{since.heading}</h2>
      {since.rows.length > 0 && <ul>{since.rows.map(row => <Topic key={row.name} row={row} columns={since.columns} />)}</ul>}
      {since.also && <>
        <h3>{since.also.title}</h3>
        <ul>{since.also.rows.map(row => <Topic key={row.name} row={row} columns={since.columns} />)}</ul>
      </>}
      {since.checked && <p className="lm-since-also"><BadgeCheck size={16} aria-hidden="true" />{since.checked}</p>}
    </section>
  );
}

// Up to ten topics and mostly two reasons: each reason once, over the names it is about.
function Unknown({ items }) {
  return (
    <div className="lm-unknown">
      {byReason(items).map(({ why, names }) => (
        <div key={why}>
          <p>{why}</p>
          <ul>{names.map(name => <li key={name}>{name}</li>)}</ul>
        </div>
      ))}
    </div>
  );
}

// Once the suggestion names the exercise it begins with (TA6.6 E) it can be started here. The way
// to the map stays the main one: there are the other units.
function Start({ suggestion, preferred, opening, press }) {
  const start = startOf(suggestion);
  const { activity, check } = suggestion ? exerciseOf(suggestion) : {};
  return (
    <section className="lm-sheet lm-start" aria-label="Where to begin">
      {suggestion && <>
        <span className="lm-tag">Suggested</span>
        <h2>{unitName(suggestion)}</h2>
        {activity && <p className="lm-practises">{check ? 'Check' : 'Practises'}: {activity}</p>}
        <p>{suggestion.reason}</p>
        {suggestion.note && <p className="lm-small">{suggestion.note}</p>}
        {start && <div className="lm-moves">
          <OpenButton at="start" opening={opening} onPress={(at, element) => press(start, at, element)}>{start.label}</OpenButton>
        </div>}
        <NotThrough when={opening.failed && !opening.asks && opening.at === 'start'} />
      </>}
      {preferred && <p className={suggestion ? 'lm-preferred' : ''}>{preferred}</p>}
    </section>
  );
}

function Coverage({ rows, title = 'What the questions were about' }) {
  return (
    <section className="lm-sheet lm-coverage" aria-labelledby="lm-coverage">
      <h2 id="lm-coverage">{title}</h2>
      <ul>
        {rows.map(row => (
          <li key={row.area} className={row.answered ? '' : 'is-none'}>
            <span>{row.number ? unitName(row) : row.title}</span><span>{row.text}</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** The profile as the server gave it (`page`). `press(move, at, element)`: what it suggests is started. */
export function Profile({ page, onMap, opening = IDLE, press = () => {}, about = null }) {
  const { mira, groups, coverage, suggestion, preferred, partial, primary, since, baseline } = page;
  return <>
    <div className="ta-entry lm-entry lm-saw">
      <Mira pose="explain" title={mira.title} text={mira.text} hold />
    </div>
    <div className="lm-profile">
      <aside className="lm-aside">
        {(suggestion || preferred) && <Start suggestion={suggestion} preferred={preferred} opening={opening} press={press} />}
        <div className="lm-go"><button type="button" className="lm-btn is-primary" onClick={onMap}>{primary.label}</button></div>
        <Coverage rows={coverage} title={baseline ? 'What the first questions were about' : undefined} />
      </aside>
      <div className="lm-groups">
        {since && <Since since={since} />}
        {baseline && <div className="lm-baseline"><h2>{baseline.title}</h2>{about && <p className="lm-small">{about}</p>}<p>{baseline.note}</p><p>{baseline.text}</p></div>}
        {partial && <div className="lm-notice"><Info size={18} aria-hidden="true" /><p>{partial}</p></div>}
        {groups.map(g => <Group key={g.key} group={g} level={baseline ? 'h3' : 'h2'} />)}
      </div>
    </div>
  </>;
}

function failureOf({ status }) {
  if (status === 401) return { signedOut: true, text: SIGNED_OUT };
  if (status === 403) return { text: 'Your learning profile isn’t open right now.' };
  return { again: true, text: 'Your learning profile didn’t load.' };
}

export default function LearningProfile({ xp, onMap, onOpened }) {
  const [page, setPage] = useState(null);
  const [failure, setFailure] = useState(null);
  const [turn, setTurn] = useState(0);
  const headingRef = useRef(null);
  useEffect(() => { headingRef.current?.focus({ preventScroll: true }); }, []);
  // a suggestion that is gone: the profile behind the server's question is read again too
  const opening = useOpenRun(onOpened, null, () => setTurn(t => t + 1));
  const pressed = useRef(null);
  function press(move, at, element) {
    if (opening.sending) return;
    if (opening.failed && opening.at === at) { opening.retry(); return; }
    pressed.current = element;
    opening.open(move, at);
  }

  useEffect(() => {
    const controller = new AbortController();
    readProfile(endsBy(controller.signal, 20000))
      .then(read => { if (!controller.signal.aborted) setPage(read); })
      .catch(err => { if (!controller.signal.aborted) setFailure(failureOf(err)); });
    return () => controller.abort();
  }, [turn]);

  // on screen: once each time it is shown (a page without a profile explains nothing)
  useEffect(() => { if (page?.available) noteProfileShown(page.receipt); }, [page]);

  function again() {
    headingRef.current?.focus({ preventScroll: true });      // the button goes away
    setFailure(null);
    setTurn(t => t + 1);
  }
  const about = page?.available ? [longDate(page.on), page.size.text].filter(Boolean).join(' · ') : null;
  return (
    <div className="lm-page">
      <GameTopBar onBack={onMap} xp={xp} showTimer={false} title="Stress-Free Mode" titleColor="text-indigo-600" />
      <main className="lm-sheets">
        <h1 ref={headingRef} tabIndex={-1}>{page?.title ?? TITLE}</h1>
        {about && !page.baseline && <p className="lm-about">{about}</p>}
        {page?.available && <Profile page={page} onMap={onMap} opening={opening} press={press} about={about} />}
        {page && !page.available && (
          <div className="lm-sheet">
            <p className="lm-problem">{page.text}</p>
            <div className="lm-moves mt-5"><button type="button" className="lm-btn is-primary" onClick={onMap}>{page.primary.label}</button></div>
          </div>
        )}
        {failure && (
          <div role="alert" className="lm-sheet">
            <p className="lm-problem">{failure.text}</p>
            <div className="lm-moves mt-5">
              {failure.signedOut && <SignInAgain />}
              {failure.again && <button type="button" className="lm-btn is-primary" onClick={again}>Try again</button>}
              <button type="button" className={`lm-btn${failure.again || failure.signedOut ? '' : ' is-primary'}`} onClick={onMap}>Back to the learning path</button>
            </div>
          </div>
        )}
        {!page && !failure && <Ghost what="your learning profile" shapes={[{ height: 150 }, { height: 210 }, { height: 130 }]} />}
      </main>
      <OpenRunDialog opening={opening} opener={pressed} onClose={opening.close} />
    </div>
  );
}
