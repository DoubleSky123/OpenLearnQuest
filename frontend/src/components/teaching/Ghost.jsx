import { useLate } from '../shared/useLate';
import './learning.css';

/** The place of a page while it is read: after a moment a word for it and the shapes of what
 * comes (`shapes`: their styles), where they will stand. A fast answer shows none of them. */
export default function Ghost({ what, shapes, className = '' }) {
  const late = useLate();
  return (
    <div role="status" className={`lm-ghost ${className}`}>
      <span className="sr-only">Loading {what}…</span>
      {late && <>
        <p aria-hidden="true">Loading {what}…</p>
        {shapes.map((style, i) => <i key={i} style={style} />)}
      </>}
    </div>
  );
}
