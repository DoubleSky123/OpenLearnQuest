// How the tutor's words are drawn. The chat panel (TutorChat) shows plain text with
// its video links as buttons; Mira's bubble also draws `code` and **bold** (the model
// writes both, and the bubble is too small for raw markdown).

const YT_REGEX = /https?:\/\/(?:www\.)?youtube\.com\/watch\?v=[A-Za-z0-9_-]+/g;

/** TutorChat: text with each YouTube link drawn as a button. */
export function linkify(text) {
  const parts = [];
  let last = 0;
  let m;
  YT_REGEX.lastIndex = 0;
  while ((m = YT_REGEX.exec(text)) !== null) {
    if (m.index > last) parts.push(text.slice(last, m.index));
    const url = m[0];
    parts.push(
      <a
        key={m.index}
        href={url}
        target="_blank"
        rel="noopener noreferrer"
        className="inline-flex items-center gap-1.5 bg-red-50 border border-red-200 text-red-700 rounded-lg px-3 py-1.5 my-1 text-sm font-semibold hover:bg-red-100 transition-colors no-underline"
        style={{ display: 'inline-flex' }}
      >
        <span style={{ fontSize: 13 }}>▶</span>
        Watch on YouTube ↗
      </a>
    );
    last = m.index + url.length;
  }
  if (last < text.length) parts.push(text.slice(last));
  return parts;
}

const RICH = /(`[^`\n]+`)|(\*\*[^*\n]+\*\*)|(https?:\/\/(?:www\.)?youtube\.com\/watch\?v=[A-Za-z0-9_-]+)/g;

/** Mira's bubble: `code`, **bold** and video links. */
export function richText(text) {
  const s = String(text ?? '');
  const parts = [];
  let last = 0;
  let m;
  RICH.lastIndex = 0;
  while ((m = RICH.exec(s)) !== null) {
    if (m.index > last) parts.push(s.slice(last, m.index));
    if (m[1]) parts.push(<code key={m.index}>{m[1].slice(1, -1)}</code>);
    else if (m[2]) parts.push(<b key={m.index}>{m[2].slice(2, -2)}</b>);
    else {
      parts.push(
        <a key={m.index} href={m[3]} target="_blank" rel="noopener noreferrer"
          className="inline-flex items-center gap-1 bg-red-50 border border-red-200 text-red-700 rounded-lg px-2.5 py-1 my-1 text-xs font-semibold hover:bg-red-100 no-underline"
          style={{ display: 'inline-flex' }}>
          <span aria-hidden="true">▶</span> Watch on YouTube ↗
        </a>
      );
    }
    last = m.index + m[0].length;
  }
  if (last < s.length) parts.push(s.slice(last));
  return parts;
}
