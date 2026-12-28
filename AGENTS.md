# OpenLearnQuest | Codex

**Mira must be a good teacher first and a smart agent second.** Judge a change by what the student actually sees, what they can try next, and what they can later do independently.

## Three research questions

1. **Can Mira teach?** Does the learner understand the idea well enough to solve a fresh problem independently and retain it later?
2. **Can Mira remember?** Across sessions, can Mira accurately recall a learner's difficulties, help received and progress, including evidence that an earlier difficulty has been resolved?
3. **Can Mira adapt?** With the current task held constant, does relevant remembered evidence change the explanation, level of support or next exercise the learner actually receives?

Assess each claim separately. For a focused fix, report the evidence it provides and leave untested questions open.

## Harness Engineering

Use prompts to guide language and context to supply relevant facts. The server harness controls what Mira can observe and do. Enforce rules that must survive retries, topic changes and model failures in code.

Trace the affected step in [the teaching services](backend/app/services/teaching/). Verify these expectations against the current implementation.

| Step | Responsibility |
|---|---|
| Observe | Use the actual board, selected answer, executor result, learner question and prior help. Check `grading.py` and `tutoring.py`. Treat a suspected misconception as a hypothesis. |
| Decide | `orchestrator.py` coordinates the turn. Give `lesson_teacher.py` and the rule fallback the same teaching state. Let `planner.py` propose one eligible action within the existing call budget. |
| Validate and deliver | The server owns identity, grading, disclosure and mastery. Check factual grounding and answer safety in `guards.py` and `delivery.py`. Reject stale decisions. On invalid output or timeout, provide grounded fallback and record why. |
| Observe the result | Distinguish the proposal, executed action, displayed help, opened resource and next student action. An offered video does not establish that anyone watched it. Use `decisions.py` and `events.py` to trace the result without double counting. |

When reviewing a failure, find the first broken step. A better prompt alone cannot repair wrong state, missing evidence or a rejected reply. Reuse existing tools before adding agents, model calls or infrastructure.

## Teaching Feedback Loop

**Within an exercise**, each learner action starts one decision. Connect feedback to the last explanation actually delivered for that exercise, step and concept. Teach or pause, then wait for the learner. The next response or attempt determines whether to change strategy.

- Answer a direct question immediately. After a mistake, explain one concrete consequence and give one useful next step. Ask a Socratic question only when the learner has enough information to reason and the answer will guide instruction.
- After a pointer explanation, “I'm lost” calls for a different pointer example. Move a label while keeping the arrows fixed. “I understand pointers but not NULL” moves the focus to NULL. Keep difficulties separate across topics.
- If confusion persists, change representation or offer a relevant video with a viewing cue. “Let me try on my own” gets a brief acknowledgment, no model call and no new hint. Preserve earlier help. “Explain the idea without giving the answer” still deserves an explanation.
- Protect unsolved answers. After repeated failures in ordinary practice, allow an eligible learner to request the verified walkthrough. Record the help actually shown. Keep independent checks hint-free.

**Across exercises**, use `projection.py` and `memory.py` for authorized evidence available at decision time. After an error or assisted solution, use `follow_ups.py` and `next_step.py` to serve a new item on the same skill, starting with a familiar format. Verify what reached the board. After independent success, fade support, vary the format or advance. Leave unresolved needs open if suitable items run out.

Use `assessment.py` for verification. Keep placement, course completion (Done) and verified evidence (Checked) distinct. A corrected retry or “I get it” cannot prove mastery. Look for independent first attempts on unseen questions and delayed retention.

## Research boundaries

Group A (`rule`) makes zero teaching model calls. Group B (`agent_memory`) may use memory or fall back to rules. To isolate memory, compare with `agent` under matched conditions. Label scripts, stand-ins, recorded replies, live calls, actual fallback and human review accurately. Scripted success verifies the workflow. Claims of learning require independent learner evidence.

## Working with the user

- Reply in concise Chinese. Provide independent technical judgment and review. Claude Code usually implements. Make changes directly when asked. Write short English handoffs with the problem, expected outcome and stopping point.
- Use the current working tree for progress. Preserve concurrent edits. Keep settled decisions unless the user changes direction or new evidence warrants a revision. Consult [CLAUDE.md](CLAUDE.md) only for relevant engineering conventions. Skip historical archives by default.
- Reproduce one case. Show the actual before-and-after reply or behavior early, including its source. Check only affected behavior. Expand for failures, dependencies or explicit requests. Reserve full regression for integration or release. Work solo by default and keep routine results in chat. Avoid extra plans, reports and review rounds.
- Use synthetic data. Protect credentials, learner records and private conversations. Require specific authorization for paid calls, reassignment, resets, data deletion, study operations, commits, pushes, deployment and student access.
