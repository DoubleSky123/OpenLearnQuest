/**
 * The body of one tutor turn (POST /api/ai/tutor/stream), built in one place for
 * both doors to the same tutor: the chat panel (TutorChat) and Mira in the game
 * (AgenticSession + GameMira). Pure, so tutorRequest.test.js pins every field.
 *
 * `ctx` is the question and the board as the student sees them right now:
 *   sessionId, questionTitle, questionId, operation, questionType, yourAnswer,
 *   boardNote, boardFocus, answerRun, correctAnswer, errorCount, errorDiagnosis,
 *   phase ('solving' | 'reviewing'), finalHint, finalHintStep
 * `history` is the conversation so far on this question ({role, content}; notices
 * and fixed greetings are never sent); `opener` the game's own last line, sent
 * with the first message (the server uses it on the first turn only).
 */
export function buildTutorRequest(ctx, { history = [], text, opener = null }) {
  return {
    session_id:      ctx.sessionId,   // conversation memory key (backend persists by it)
    question_title:  ctx.questionTitle,
    question_id:     ctx.questionId ?? null,
    operation:       ctx.operation,
    question_type:   ctx.questionType ?? null,
    your_answer:     ctx.yourAnswer ?? [],
    board_note:      ctx.boardNote ?? null,
    board_phase:     ctx.boardFocus?.kind ?? null,
    answer_run:      ctx.answerRun ?? null,
    correct_answer:  ctx.correctAnswer ?? [],
    error_count:     ctx.errorCount ?? 0,
    // legacy fallback (the DB history is authoritative); the server keeps the last 40 anyway
    messages:        history.filter(m => m.role !== 'notice' && !m.fixed).slice(-40),
    opener:          opener ?? null,
    user_message:    text,
    error_diagnosis: history.length === 0 ? (ctx.errorDiagnosis ?? null) : null,
    phase:           ctx.phase ?? 'solving',
    final_hint:      !!ctx.finalHint,
    final_hint_step: ctx.finalHint && ctx.finalHintStep
      ? { stepNo: ctx.finalHintStep.stepNo, answer: ctx.finalHintStep.answer }
      : null,
  };
}
