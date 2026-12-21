/**
 * The fill-in board's picture after each solved line = what the executor's heap
 * really is after that line (backend pseudo_exec, exported by
 * backend/export_step_fixtures.py). The tutor is told this same picture as the
 * board's "Current state", so a wrong picture misleads both (P0: the
 * insertAtTail board showed 69 in the list right after createNode).
 */
import { describe, expect, it } from 'vitest';
import cases from './fillBlankSteps.fixtures.json';
import { computeStepStates, describeStep } from './fillBlankSteps.js';

const norm = s => ({
  pointers: Object.fromEntries(Object.entries(s.pointers).sort(([a], [b]) => a.localeCompare(b))),
  nodes: s.nodes.map(n => ({ id: n.id, value: n.value, next: n.next ?? null, freed: !!n.freed })),
});

describe('fill-in board steps agree with the executor', () => {
  it.each(cases.map(c => [`${c.operation} on [${c.values}] value=${c.value} index=${c.index}`, c]))(
    '%s', (_name, c) => {
      const steps = computeStepStates(c.operation, c.values, c.value, c.index);
      expect(steps).not.toBeNull();
      expect(steps.map(norm)).toEqual(c.steps);
    });

  it('covers every operation the board draws step by step', () => {
    const ops = new Set(cases.map(c => c.operation));
    for (const op of ['insertAtHead', 'insertIntoEmpty', 'insertAtTail', 'insertAtPosition',
      'removeAtHead', 'removeAtTail', 'removeAtPosition', 'deleteEntireList']) {
      expect(ops.has(op)).toBe(true);
    }
  });
});

describe('a created node is not in the list until a line links it', () => {
  it('insertAtTail: right after createNode, 69 is outside the head chain', () => {
    const steps = computeStepStates('insertAtTail', [16, 41, 65], 69, null);
    expect(steps[2].values).toEqual([16, 41, 65]);
    expect(describeStep(steps[2])).toContain('outside the head chain: 69 → NULL');
    expect(steps[3].values).toEqual([16, 41, 65, 69]);
  });

  it('insertAtHead: the new node points at the old head before head moves', () => {
    const steps = computeStepStates('insertAtHead', [22, 40], 9, null);
    expect(steps[0].values).toEqual([22, 40]);
    expect(steps[1].values).toEqual([22, 40]);
    expect(describeStep(steps[1])).toContain('outside the head chain: 9 → 22');
    expect(steps[2].values).toEqual([9, 22, 40]);
  });

  it('removeAtPosition: unlinked and freed are two different steps', () => {
    const steps = computeStepStates('removeAtPosition', [5, 6, 7], null, 1);
    expect(steps[3].values).toEqual([5, 7]);
    expect(describeStep(steps[3])).toContain('outside the head chain: 6 → 7');
    expect(describeStep(steps[4])).toContain('temp → 6 (freed)');
  });
});
