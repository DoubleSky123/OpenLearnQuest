import Mira from './Mira';
import { lessonEntry } from './lesson';
import './teaching.css';

/**
 * The path's suggested entry while the Tutor Agent is open (TA6.5 phase D): the
 * unfinished lesson to continue, or the unit the course says is next. It opens the
 * same lesson as that unit's card (`onLesson(operation)`): one game, two ways in.
 * Read-only on mount: the status was already read by the path, and nothing is
 * created until the student presses the button.
 */
export default function LessonEntry({ teaching, units, currentIdx, onLesson }) {
  const entry = lessonEntry(teaching, units, currentIdx);
  if (!entry) return null;
  return (
    <section className="ta-entry" aria-label="Your next lesson">
      <Mira pose="wave" title={entry.title} text={entry.text} />
      <button className="ta-primary" onClick={() => onLesson(entry.operation)}>{entry.button}</button>
    </section>
  );
}
