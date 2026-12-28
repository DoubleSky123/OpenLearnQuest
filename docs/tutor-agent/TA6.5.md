# TA6.5 | Unified Teaching Controller and Adaptive Mira

Implemented baseline for Stress-Free singly linked lists. For current learning paths see [TA6.6](TA6.6.md). These are reference contracts. A small fix needs only the affected behavior.

## 1. What must change

A learner enters a single lesson from the game and works with one Mira. Keep the legacy Competitive and classroom-study paths separate.

## 2. Target architecture

The teaching API owns assignment, lesson state, eligibility, execution, grading, assistance and assessment. Policies propose teaching actions. The server validates the proposal and publishes a limited view. The UI displays that view and acknowledges what was shown.

## 3. Assignment, policy boundaries and failure behavior

- Group A uses the frozen `rule` policy with no teaching model. Group B uses `agent_memory`. The `agent` comparison omits memory. Keep the learner’s stored assignment across sessions.
- Shadow proposals cannot change the learner’s experience. For missing, invalid, late or disallowed proposals keep the eligible server response and record the reason. Never execute an obsolete decision.
- No teaching hints or solution access during protected checks. Keep private answers out of model inputs and public payloads.

## 4. Code ownership and migration

Use the [implementation reference](engineering/teaching-reference-en.md) for file ownership and version boundaries. Preserve earlier records, study isolation and resumable lessons across switch changes.

## 5. One lesson lifecycle

Open or resume the assigned lesson, serve the board, grade the actual action, deliver feedback and record the result. Retried requests cannot earn credit twice. Distinguish proposed, delivered and seen help. A lesson, a completed operation and verified skill evidence are distinct.

## 6. How Mira should teach

Explain a wrong selection using what it actually did. Answer a direct question before asking another. If a learner is still stuck, change representation or offer an appropriate resource. Allow an independent retry. Ask only a question the learner can answer with the available information.

### 6.4 Regression example from the current game

In a tail-insertion task, a learner incorrectly flags `curr = head`. Both names now point to 72 and no arrow changed. A beginner needs that distinction. Someone struggling with traversal can trace the last reachable node. An experienced learner who slipped can retry. Keep the actual bug private.

## 7. Action contracts, safe language and conversation

Use the current board, option, executor result, goal and assistance history. A suspected misconception stays tentative. Respect requests to stop helping. Never reveal an unsolved blank, protected bug, fix or correct order prematurely. Record opened solutions as assistance and check the same skill later on a fresh question.

## 8. Student experience and learning continuity

Keep the board usable, help recoverable and controls accessible. Restore progress after refresh and prevent answers, help or history from crossing learner accounts.

## 9. Teacher review and research records

Show the evidence at the decision, assigned and executed policies, actual reply and subsequent action. Separate model use, fallback, shadow, synthetic scripts and observed learning.

## 10. Delivery plan and exit checks

Phases A–E covered baseline, controller, tutoring, continuity and review. These phases are complete. Use the following only for a requested evaluation.

### 10.1 Required verification scenarios

Select the relevant case in [the replay guide](../../.claude/skills/teaching-evaluation/SKILL.md). Compare the same board, goal, choice and prior help. Inspect the delivered explanation or independent opportunity.

### 10.2 Evidence required for handoff

1. Name the behavior and affected policy.
2. Give the relevant observation and any gap.
3. For paired research, randomize blind response order, keep the key separate, and label the source and any scripted next action.
4. For human review, two independent reviewers can rate correctness, relevance, clarity, actionability, guidance level, question usefulness, personalization, repetition, answer safety and support for independence. Allow abstention and preserve disagreements.
5. Distinguish engineering checks, model quality, human review and readiness for students.

## 11. Definition of done

The requested behavior works while grading, eligibility, disclosure, learner isolation and independent evidence remain intact. An offline replay alone cannot establish a learning benefit.
