// The second-mistake tutor push (AgenticSession): one per question, about the
// student's LATEST wrong answer. Writing a push takes the model a few seconds.
// A newer mistake in that time replaces it: the old push talks about an answer
// that is gone. Dropping it without a new one left fast guessers, who need the
// push most, with no push for the rest of the question.
//
// A submission is the object AgenticSession stores per wrong answer; the gate
// only compares identities.
export function createPushGate() {
  let pending = null;     // the submission whose push is being written
  let finished = false;   // a push ran to the end (shown, empty or failed): no second one

  return {
    // Start a push for `latest`? null = no. `replace` = cancel the one in flight first.
    begin(latest) {
      if (finished || !latest || pending === latest) return null;
      const replace = pending !== null;
      pending = latest;
      return { replace };
    },
    // The push for `submission` ended. true = it is still about the latest answer:
    // show it (if it has text). false = it was replaced, or a newer mistake came in
    // while it was written; the next begin() pushes for that one.
    end(submission, latest) {
      if (pending !== submission) return false;
      pending = null;
      if (latest !== submission) return false;
      finished = true;
      return true;
    },
    // The push failed (no reply, or an error event): no second try on this question.
    fail(submission) {
      if (pending !== submission) return;
      pending = null;
      finished = true;
    },
    // A new question.
    reset() {
      pending = null;
      finished = false;
    },
  };
}
