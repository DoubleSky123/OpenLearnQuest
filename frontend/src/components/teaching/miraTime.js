/**
 * How long one of Mira's lines stays up after it is complete (GameMira): a
 * step's short praise less, a long line longer (about 280 ms a word), never
 * under the base nor over 25 s.
 */
export function dismissMsFor(text, kind = null) {
  const words = String(text ?? '').trim().split(/\s+/).filter(Boolean).length;
  const base = kind === 'step' ? 4500 : 6000;
  return Math.min(25000, Math.max(base, 2500 + words * 280));
}
