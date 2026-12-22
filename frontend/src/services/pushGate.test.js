import { describe, expect, it } from 'vitest';
import { createPushGate } from './pushGate';

describe('the second-mistake tutor push', () => {
  it('pushes once for a mistake and shows it when it is still the latest', () => {
    const gate = createPushGate();
    const second = {};
    expect(gate.begin(second)).toEqual({ replace: false });
    expect(gate.begin(second)).toBeNull();            // the same mistake re-renders: no second stream
    expect(gate.end(second, second)).toBe(true);
    expect(gate.begin({})).toBeNull();                // one push per question
  });

  it('a newer mistake while the push is written replaces it instead of losing it', () => {
    const gate = createPushGate();
    const second = {}, third = {};
    gate.begin(second);
    expect(gate.begin(third)).toEqual({ replace: true });   // cancel the old stream, push for the third
    expect(gate.end(second, third)).toBe(false);            // a late end of the old one shows nothing
    expect(gate.end(third, third)).toBe(true);
  });

  it('a push that ends after a newer mistake is not shown, and the newer one still gets a push', () => {
    // e.g. the third mistake came while the hint animation was open, so no new push could start yet
    const gate = createPushGate();
    const second = {}, third = {};
    gate.begin(second);
    expect(gate.end(second, third)).toBe(false);
    expect(gate.begin(third)).toEqual({ replace: false });
    expect(gate.end(third, third)).toBe(true);
  });

  it('a failed push is not retried on later mistakes, and a new question starts fresh', () => {
    const gate = createPushGate();
    const second = {};
    gate.begin(second);
    gate.fail(second);
    expect(gate.end(second, second)).toBe(false);     // [DONE] after an error event changes nothing
    expect(gate.begin({})).toBeNull();
    gate.reset();
    expect(gate.begin({})).toEqual({ replace: false });
  });
});
