import { useEffect, useImperativeHandle, useRef, useState } from 'react';
import Mira from './Mira';
import MiraArt from './MiraArt';
import { richText } from '../tutorText';
import { draftOn, putBack } from './draft';
import { dismissMsFor } from './miraTime';
import { Earlier, VideoCard } from './TutorCards';
import { QUESTION_CHARS } from '../../services/teachingApi';
import './gameMira.css';

const FAILED = 'I couldn’t answer just now. Please try again in a moment.';

/**
 * Mira beside a lesson's board (LessonSession, TA6.5): the regular game's layout
 * with the Tutor Agent's teacher. She says the server's turn (lesson.lessonTurn:
 * what just happened on the board, the help it carries, Group B's own words) or her
 * answer to the student's own question. (Until TA6.5 phase D she also sat beside the
 * old game's board, AgenticSession; that path was removed.)
 *
 * No input until the student taps her (UI doc 4.3): tapping shows her last message
 * again, with no new request, and opens a one-line question box with the focus in
 * it. Tapping her again, Close or Escape puts the box away; the draft stays while
 * the board is on the same step, whatever she says or thinks about meanwhile, and a question
 * that did not get through is put back into the box. An answer replaces the bubble until the
 * next game event; "Back to this step" shows the line it was asked about again.
 *
 * props: turn (lesson.lessonTurn or null), thinking (the server is waiting for her line),
 * held (a question typed now has to wait; default: while she is thinking. The lesson sends one
 * while an explanation nobody asked for is on its way: the server lets that go for it),
 * convo (LessonSession's useLessonConvo: ask, waiting, reply, inTurn), phase, draftKey
 * (the board's step), onAction (a turn's buttons), onOpenBox, onAsked,
 * onVisibility(visible), boxRef (summon({ draft, scroll })), paused (the animation is
 * open: what she is saying stays up until it closes, then gets its full time),
 * questionKey (a new exercise puts the question box away: it was opened for the last one),
 * askable (the lesson page: false where the server takes no question, e.g. the welcome or a
 * pause; tapping her then only shows her last line again), busy (a move is on its way: her
 * buttons wait), askNote (what she can answer here, under the box; default: the game's note),
 * thinkingText (what she is doing while the server waits for her line), asked (a typed
 * question she answers in her own turn: shown above her while she thinks and above her answer),
 * video (lesson.videoCard: the one under her words) with onVideo(helpId, what), earlier
 * (lesson.earlierRows: what was said before on this exercise),
 * calm (her turn is praise she already said before the page opened: she stands quiet, a
 * tap shows it again). With nothing to say (no turn, no answer) she stays quiet: no empty bubble.
 */
export default function GameMira({ turn, thinking, convo, phase, draftKey, questionKey, onAction, onOpenBox, onAsked, onVisibility, boxRef, paused = false, calm = false, askable = true, busy = false, askNote = null, thinkingText = 'Looking at what your answer does…', asked = null, held = thinking, video = null, onVideo, earlier = [] }) {
  const [box, setBox] = useState({ key: questionKey, open: false, fresh: false });
  const asking = askable && box.key === questionKey && box.open;
  const setAsking = open => setBox({ key: questionKey, open, fresh: open });
  const [draft, setDraft] = useState({ key: draftKey, text: '' });
  const [past, setPast] = useState({ key: questionKey, open: false });      // the earlier messages, open on this exercise
  const pastOpen = past.key === questionKey && past.open;
  const slow = useSlow(thinking);
  const [hidden, setHidden] = useState(null);   // the answer put away with "Back to this step" (its seq)
  const wrap = useRef(null);
  const input = useRef(null);
  const mira = useRef(null);
  const text = draftOn(draft, draftKey);
  const left = QUESTION_CHARS - text.length;

  // an answer belongs to the line it was asked about: a newer game event replaces it (one
  // Mira gives in her own turn is that turn, with `asked` above it: never a reply box)
  const reply = convo.question && !convo.inTurn && convo.at === (turn?.id ?? null) && hidden !== convo.seq
    ? convo : null;

  useEffect(() => {
    const el = wrap.current;
    if (!el || !onVisibility || typeof IntersectionObserver === 'undefined') return;
    // seen = at least 30% on screen: isIntersecting alone stays true while one pixel shows
    const watch = new IntersectionObserver(([entry]) => onVisibility(entry.isIntersecting && entry.intersectionRatio >= 0.3),
      { threshold: 0.3 });
    watch.observe(el);
    return () => watch.disconnect();
  }, [onVisibility]);

  // the answer to a question they typed is read from its top. On a narrow screen it grows over the
  // box they typed in, and its beginning can end up above the window
  const answered = !!asked && !!turn?.answersQuestion && !thinking ? turn.id : null;
  useEffect(() => {
    const top = answered && wrap.current?.getBoundingClientRect().top;
    if (answered && (top < 0 || top > window.innerHeight * 0.75)) {
      const still = window.matchMedia('(prefers-reduced-motion: reduce)').matches;
      wrap.current.scrollIntoView({ block: 'start', behavior: still ? 'auto' : 'smooth' });
    }
  }, [answered]);

  function focusBox() {
    requestAnimationFrame(() => {
      const el = input.current;
      if (!el) return;
      el.focus({ preventScroll: true });
      el.setSelectionRange(el.value.length, el.value.length);   // a typed-in question: carry on at its end
    });
  }

  function summon({ draft: preset = null, scroll = false } = {}) {
    if (!askable) {
      mira.current?.show();
      if (scroll) wrap.current?.scrollIntoView({ block: 'center', behavior: 'smooth' });
      return;
    }
    onOpenBox?.();
    if (preset) setDraft({ key: draftKey, text: preset });
    setAsking(true);
    mira.current?.show();
    if (scroll) wrap.current?.scrollIntoView({ block: 'center', behavior: 'smooth' });
    focusBox();
  }

  useImperativeHandle(boxRef, () => ({ summon }));

  function closeBox() {
    setAsking(false);
    // the focus goes back to Mira, where the box was opened
    requestAnimationFrame(() => wrap.current?.querySelector('.mira-actor')?.focus({ preventScroll: true }));
  }

  function send(event) {
    event.preventDefault();
    // one question at a time: not while an answer to the last one is on its way
    if (!text.trim() || convo.streaming || convo.waiting || held) return;
    const opener = turn && turn.source !== 'ai' ? [turn.title, turn.text].filter(Boolean).join('. ') : null;
    const sent = convo.ask(text, {
      opener,
      at: turn?.id ?? null,
      onNotice: back => setDraft(cur => putBack(cur, back)),        // it did not get through
    });
    if (!sent) return;
    setDraft({ key: draftKey, text: '' });
    onAsked?.();
    focusBox();
  }

  let title, body, pose, key, plain, kind;
  if (reply) {
    key = 'r' + reply.seq;
    title = '';
    pose = 'explain';
    kind = 'reply';
    const answer = reply.failed ? FAILED : reply.notice ?? reply.reply;
    plain = answer;
    body = <>
      <span className="gm-asked"><b>You asked:</b> {reply.question}</span>
      {reply.failed || reply.notice ? answer : richText(answer)}
    </>;
  } else {
    key = 't' + (turn?.id ?? 0);
    title = turn?.title ?? '';
    pose = turn?.pose ?? '';
    kind = turn?.kind ?? null;
    plain = [asked, turn?.text, turn?.note].filter(Boolean).join(' ');
    body = turn ? <>
      {richText(turn.text)}{turn.note ? <><br /><br />{richText(turn.note)}</> : null}
    </> : '';
  }
  const writing = !!reply?.streaming;
  // a line that asks for a choice (an unlock: try it now or keep practising) stays up until
  // the student chooses or something newer is said, as the unlock popup did. So does what she
  // says about a finished question whose buttons stand with her advice (`stays`)
  const deciding = !reply && (turn?.actions?.length > 0 || !!turn?.stays);
  // the box grows with the question (1-3 lines) so a long one stays readable in the narrow column
  const placeholder = phase === 'reviewing' ? 'Ask about this solution…' : 'Ask about this exercise…';
  // an empty box is as tall as its placeholder (one line clipped it in the narrow column)
  const rows = Math.min(3, Math.max(1, Math.ceil((text || placeholder).length / 22)));

  return (
    <div ref={wrap} className="gm-wrap">
      <Mira
        className="is-game"
        reviewRef={mira}
        turnKey={key}
        title={title && richText(title)}
        text={body}
        pose={pose}
        busy={writing}
        hold={asking || writing || thinking || paused || deciding || pastOpen}
        before={<>
          {earlier.length > 0 && <Earlier rows={earlier} open={pastOpen} onToggle={() => setPast({ key: questionKey, open: !pastOpen })} />}
          {!reply && turn && asked && <p className="gm-asked is-before"><b>You asked:</b> {asked}</p>}
        </>}
        quiet={(!turn && !reply) || (calm && !reply)}
        dismissMs={dismissMsFor(plain, kind)}
        onSummon={askable ? summon : undefined}
        summoned={asking}
        onDismiss={() => setAsking(false)}
        cue={{ idle: 'Tap to ask', open: 'Close' }}
      >
        {reply?.waiting && <p className="gm-thinking" role="status">
          <span className="gm-dots" aria-hidden="true"><i /><i /><i /></span> Mira is thinking…
        </p>}
        {thinking && !writing && <p className="gm-thinking" role="status">
          <span className="gm-dots" aria-hidden="true"><i /><i /><i /></span> {slow ? 'Still thinking. You can go on with the exercise.' : thinkingText}
        </p>}
        {!reply && !thinking && video && <VideoCard key={video.helpId ?? video.url} video={video} onVideo={onVideo} held={convo.waiting || held || busy || !askable}
          onBroken={() => convo.ask('The video doesn’t open.', { at: turn?.id ?? null })} />}
        {!reply && turn?.actions?.length > 0 && <div className="gm-actions">
          {turn.actions.map(a => <button key={a.id} type="button" className={'gm-pill' + (a.primary ? ' is-primary' : '')}
            disabled={busy} onClick={() => onAction?.(a.id)}>{a.label}</button>)}
        </div>}
        {reply && !writing && turn && <div className="gm-actions">
          <button type="button" className="gm-pill" onClick={() => setHidden(reply.seq)}>Back to this step</button>
        </div>}
        {asking && <form className="gm-ask" onSubmit={send}
          onKeyDown={e => { if (e.key === 'Escape') { e.stopPropagation(); closeBox(); } }}>
          <div className="gm-ask-row">
            {/* the focus only when the learner opened it: a box that comes back takes none */}
            <textarea ref={input} autoFocus={box.fresh} onFocus={() => { if (box.fresh) setBox({ ...box, fresh: false }); }} maxLength={QUESTION_CHARS} rows={rows} value={text}
              aria-label="Your question for Mira"
              placeholder={placeholder}
              onChange={e => setDraft({ key: draftKey, text: e.target.value })}
              onKeyDown={e => {
                // Enter sends, Shift+Enter is a new line; never while an IME is still composing
                if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) {
                  e.preventDefault();
                  e.currentTarget.form?.requestSubmit();
                }
              }} />
            <button type="submit" className="gm-send" disabled={writing || convo.waiting || held || !text.trim()} aria-label="Send">↑</button>
            <button type="button" className="gm-close" onClick={closeBox} aria-label="Close the question box">×</button>
          </div>
          {left <= 60 && <p className="gm-ask-note" role="status">{left === 0 ? 'That is as long as one message can be.' : `${left} characters left`}</p>}
          <p className="gm-ask-note">
            {askNote ?? (phase === 'reviewing'
              ? 'The answer is on screen now. Ask why it works, or what would change on another list.'
              : 'Mira helps you work it out. She won’t give the answer away.')}
          </p>
        </form>}
      </Mira>
    </div>
  );
}

/** Has the wait gone on for long? A reply that takes more than a few seconds says so. */
function useSlow(thinking, ms = 6000) {
  const [slow, setSlow] = useState(false);
  useEffect(() => {
    if (!thinking) return undefined;
    const timer = setTimeout(() => setSlow(true), ms);
    return () => { clearTimeout(timer); setSlow(false); };
  }, [thinking, ms]);
  return thinking && slow;
}

/** The top bar's small Mira (under 840px, where Mira scrolls away above the board). */
export function MiraTopbarButton({ unread = false, onClick }) {
  return (
    <button type="button" className="gm-topbar-mira" onClick={onClick}
      aria-label={unread ? 'Mira has something new for you. Ask Mira' : 'Ask Mira'}>
      <MiraArt />
      {unread && <span className="gm-unread" aria-hidden="true" />}
    </button>
  );
}
