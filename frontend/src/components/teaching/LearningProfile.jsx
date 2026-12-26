import { useEffect, useRef, useState } from 'react';
import { CircleDashed, Eye, Info, PencilLine, Search } from 'lucide-react';
import GameTopBar from '../shared/GameTopBar';
import { SignInAgain } from './ConfirmDialog';
import Ghost from './Ghost';
import Mira from './Mira';
import { SIGNED_OUT, longDate, unitName } from './learningPath';
import { byReason } from './placement';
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
function Group({ group }) {
  const Icon = ICON[group.key] ?? CircleDashed;
  const id = `lm-group-${group.key}`;
  return (
    <section className={`lm-sheet lm-group is-${group.key}`} aria-labelledby={id}>
      <header>
        <span className="lm-group-icon" aria-hidden="true"><Icon size={20} /></span>
        <div>
          <h2 id={id}>{group.title}</h2>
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

function Start({ suggestion, preferred }) {
  return (
    <section className="lm-sheet lm-start" aria-label="Where to begin">
      {suggestion && <>
        <span className="lm-tag">Suggested</span>
        <h2>{unitName(suggestion)}</h2>
        {suggestion.activity && <p className="lm-practises">Practises: {suggestion.activity}</p>}
        <p>{suggestion.reason}</p>
      </>}
      {preferred && <p className={suggestion ? 'lm-preferred' : ''}>{preferred}</p>}
    </section>
  );
}

function Coverage({ rows }) {
  return (
    <section className="lm-sheet lm-coverage" aria-labelledby="lm-coverage">
      <h2 id="lm-coverage">What the questions were about</h2>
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

/** The profile as the server gave it (`page`). */
export function Profile({ page, onMap }) {
  const { mira, groups, coverage, suggestion, preferred, partial, primary } = page;
  return <>
    <div className="ta-entry lm-entry lm-saw">
      <Mira pose="explain" title={mira.title} text={mira.text} hold />
    </div>
    <div className="lm-profile">
      <aside className="lm-aside">
        {(suggestion || preferred) && <Start suggestion={suggestion} preferred={preferred} />}
        <div className="lm-go"><button type="button" className="lm-btn is-primary" onClick={onMap}>{primary.label}</button></div>
        <Coverage rows={coverage} />
      </aside>
      <div className="lm-groups">
        {partial && <div className="lm-notice"><Info size={18} aria-hidden="true" /><p>{partial}</p></div>}
        {groups.map(g => <Group key={g.key} group={g} />)}
      </div>
    </div>
  </>;
}

function failureOf({ status }) {
  if (status === 401) return { signedOut: true, text: SIGNED_OUT };
  if (status === 403) return { text: 'Your learning profile isn’t open right now.' };
  return { again: true, text: 'Your learning profile didn’t load.' };
}

export default function LearningProfile({ xp, onMap }) {
  const [page, setPage] = useState(null);
  const [failure, setFailure] = useState(null);
  const [turn, setTurn] = useState(0);
  const headingRef = useRef(null);
  useEffect(() => { headingRef.current?.focus({ preventScroll: true }); }, []);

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
        {about && <p className="lm-about">{about}</p>}
        {page?.available && <Profile page={page} onMap={onMap} />}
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
    </div>
  );
}
