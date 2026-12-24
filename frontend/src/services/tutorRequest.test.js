import { describe, expect, it } from 'vitest';
import { buildTutorRequest } from './tutorRequest';

// One tutor turn's body, for both doors (TutorChat and Mira in the game).
const ctx = {
  sessionId: 's-1', questionTitle: 'Insert at Head', questionId: 'q-9', operation: 'insertAtHead',
  questionType: 'fill_blank', yourAnswer: ['line 1: head'], boardNote: 'Current state: 42 → 20',
  boardFocus: { kind: 'blank', stepNo: 1 }, answerRun: { code: ['newNode = head;'] },
  correctAnswer: ['newNode = createNode(7);'], errorCount: 2, errorDiagnosis: { error_type: 'wrong_value' },
  phase: 'solving', finalHint: false, finalHintStep: { stepNo: 1, answer: 'createNode(7)', extra: 'x' },
};

describe('buildTutorRequest', () => {
  it('sends the question and the board as the student sees them', () => {
    expect(buildTutorRequest(ctx, { history: [], text: 'why?' })).toEqual({
      session_id: 's-1', question_title: 'Insert at Head', question_id: 'q-9', operation: 'insertAtHead',
      question_type: 'fill_blank', your_answer: ['line 1: head'], board_note: 'Current state: 42 → 20',
      board_phase: 'blank', answer_run: { code: ['newNode = head;'] },
      correct_answer: ['newNode = createNode(7);'], error_count: 2,
      messages: [], opener: null, user_message: 'why?',
      error_diagnosis: { error_type: 'wrong_value' }, phase: 'solving',
      final_hint: false, final_hint_step: null,
    });
  });

  it('the diagnosis goes with the first message only', () => {
    const history = [{ role: 'user', content: 'a' }, { role: 'assistant', content: 'b' }];
    expect(buildTutorRequest(ctx, { history, text: 'c' }).error_diagnosis).toBeNull();
  });

  it('never sends notices or fixed greetings, and at most the last 40 messages', () => {
    const history = [
      { role: 'assistant', content: 'fixed hello', fixed: true },
      { role: 'notice', content: 'slow down' },
      ...Array.from({ length: 45 }, (_, i) => ({ role: i % 2 ? 'assistant' : 'user', content: `m${i}` })),
    ];
    const { messages } = buildTutorRequest(ctx, { history, text: 'x' });
    expect(messages).toHaveLength(40);
    expect(messages[0].content).toBe('m5');
    expect(messages.some(m => m.fixed || m.role === 'notice')).toBe(false);
  });

  it('the step’s answer is sent only while the final hint is on, and only {stepNo, answer}', () => {
    const on = buildTutorRequest({ ...ctx, finalHint: true }, { text: 'x' });
    expect(on.final_hint).toBe(true);
    expect(on.final_hint_step).toEqual({ stepNo: 1, answer: 'createNode(7)' });
    expect(buildTutorRequest({ ...ctx, finalHint: true, finalHintStep: null }, { text: 'x' }).final_hint_step).toBeNull();
  });

  it('missing board facts are sent as the server’s defaults; reviewing is passed through', () => {
    const bare = buildTutorRequest(
      { sessionId: 's', questionTitle: 'T', operation: 'insertAtHead', phase: 'reviewing' },
      { text: 'x', opener: 'Hi, I’m Mira. Insert 7 at the head.' },
    );
    expect(bare).toMatchObject({
      question_id: null, question_type: null, your_answer: [], board_note: null, board_phase: null,
      answer_run: null, correct_answer: [], error_count: 0, error_diagnosis: null,
      phase: 'reviewing', final_hint: false, final_hint_step: null,
      opener: 'Hi, I’m Mira. Insert 7 at the head.',
    });
    expect(buildTutorRequest({ sessionId: 's', questionTitle: 'T', operation: 'o' }, { text: 'x' }).phase).toBe('solving');
  });
});
