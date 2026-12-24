# TA6.5 | Unified Teaching Controller and Adaptive Mira

**Status** · Implementation specification for Claude, following TA6. Keep TA7 paused.  
**Initial scope** · Singly Linked List, Stress-Free mode, including regular unit exercises.  
**Design principle** · One game, one teacher, multiple teaching policies.

[Project index](README.md) · [Claude start prompt](prompts/TA6.5-start.md) · [Reported Find the Bug behavior](screenshots/feedback/04-mira-find-bug-feedback.png)

## 1. What must change

A student selects **Unit 1 → Insert at Head** and immediately sees Mira beside the regular board. A returning student selects **Continue** and resumes that same lesson. A recommendation, a permitted operation choice and a resumed plan all reach the same controller. The server selects the teaching policy. The student never has to pick a tutoring system.

A student who struggles should learn something useful from the next intervention. Mira can explain a verified fact, ask one diagnostic question, show one step, invite a repair or leave room for an independent retry. She should change approach when her previous intervention failed.

**Start here.** Read the current working tree, including untracked TA0–TA6 work. Write a short implementation checklist and ownership map in the existing [build notes](engineering/tutor-agent-build-notes.md) or a separate implementation log. Then implement phases A–E in order, verify each phase and record results. Preserve concurrent work. Keep this specification as the acceptance reference.

### Scope and research boundary

- Compare Group A, a reproducible rule-based tutor, with Group B, an adaptive Agent with structured memory and personalized explanations. Preserve a current-session-only Agent for ablation and a shadow mode for offline comparison.
- The main comparison measures the effect of the **whole teaching policy**. A separate comparison must hold other factors constant to isolate memory, intervention selection or wording.
- Preserve Competitive mode, other modules, the existing classroom study, frozen Lab pilot, historical records and teacher sandbox. Keep their existing access restrictions. TA6.5 prepares the architecture for a later study. Recruitment, consent redesign, formal randomization, composite algorithms and research export remain TA7 work.
- Keep development on synthetic data and isolated databases. Continue all offline implementation and testing without waiting for paid model approval. Before a live evaluation, obtain approval for the model, data scope, maximum calls and cost.

## 2. Target architecture

~~~text
                Linked List Game
                       │
                 Mira Teacher
                       │
             Teaching Controller
                       │
           Server policy assignment
             ┌─────────┴──────────┐
             │                    │
     A · Rule-based Tutor    B · AI Tutor Agent
     Game Master rules      Student Model + Memory
     Fixed help timing      Diagnosis
     Authored guidance      Adaptive planning
     Deterministic actions  Grounded explanation
             │                    │
             └─────────┬──────────┘
                       │
                Shared Game Engine
      Eligible bank · Grading · Execution
       Boards · Visualization · Evidence
           Independent assessment
~~~

The controller owns teaching decisions. The engine establishes facts and validates execution. Mira renders one authorized turn at a time. Both policies use the same visual identity, exercise capabilities, resource library, assessment criteria, answer permissions and outcome measurements. The interventions and sequence may differ.

### The current split to remove

| Current path | What happens today | Required destination |
|---|---|---|
| `App.jsx → UnitPath → AgenticSession` | Unit starts a Game Master session. Local effects schedule animation and proactive help. `miraGame.js` supplies instant wording. Student questions can call the legacy tutor stream. | Regular game presentation backed by the unified controller. Retain the visual boards, animation controls and course progress. |
| `TeachingEntry → TutorSession` | Creates a separate teaching run. The planner selects candidate actions. `turns.py` supplies authored wording. `questions.py` handles a small set of typed intents. | Reuse the run lifecycle, policies, guards and diagnostic activities as the common teaching infrastructure. |
| `AdaptiveLab` | Separate placement flow and frozen scenarios. | Reuse eligible diagnostic task definitions in unified runs. Keep frozen pilot records and replay tools isolated. |

The purple Tutor button, the old chat panel and the separate Mira practice product must disappear from the enabled unified journey. A course recommendation or resume button can remain when it opens the same lesson as the normal unit path.

## 3. Assignment, policy boundaries and failure behavior

Resolve the authenticated learner, authorized scope, active run and policy **before** any condition-specific intervention. Persist the assignment and policy version on the run. Honor a valid existing assignment on refresh, resume, retry and device changes. A browser request, route, query parameter, chat message or change in defaults cannot reassign a learner. In development, use server configuration and synthetic fixtures. Formal study enrollment stays closed.

| Configuration | Who acts | Permitted model use |
|---|---|---|
| `TUTOR_AGENT_MODE=on`, `TUTOR_AGENT_POLICY=rule` | Group A, versioned deterministic policy | No model-generated tutoring, including chat, background retellings and auxiliary tutoring calls. Use a validated bank for comparable trials. |
| `on`, `agent_memory`, `TUTOR_AGENT_MODEL=on` | Group B, adaptive policy with authorized structured history | Planner and explanation generation within the shared budget. |
| `on`, `agent`, model on | Ablation with authorized current-run context | Same tools and teaching permissions as Group B. Exclude previous-run pedagogical information. |
| `TUTOR_AGENT_MODE=shadow` with an Agent policy | Rule policy executes | When permitted, record a separate model proposal. It cannot affect the student, help status, progress or executed decision. |
| `TUTOR_AGENT_MODEL=off` | Rule policy executes even for an existing Agent run | Zero model calls attributable to unified tutoring. Preserve assignment and record the model-off fallback. |
| `TUTOR_AGENT_MODE=off` | Preserve the existing rollout rollback path | Hide the unified entry and retain readable records. Document legacy product switches and independent services separately. |

**Group A.** Retain Game Master selection behavior through a tested rule adapter. Inventory the legacy rules and `teaching/policies.py`, including `RulePolicy`, `gm_next` and the five-item opening script. Document differences and freeze the chosen baseline with golden trajectories. The former game can invoke AI, so it is not automatically a pure control. Use authored help and deterministic answers for this condition. A rule that triggers help after a particular mistake count belongs here.

**Group B.** Give the Agent control of eligible next items, difficulty, review, assistance timing, instructional strategy and withdrawal of help. Suppress independent legacy triggers for first-error animation, second-error push, generic hints and next-question selection. Retain immediate factual correctness indicators, manual controls and mandatory protections. A rule proposal may be computed for analysis or fallback. Only the accepted decision can affect the student.

**Information isolation.** Keep server-only history for exposure, prior assistance, access checks and assessment eligibility. Build a separately scoped model view. Audit `decisions.snapshot`, `input_between`, `input_in_item`, `candidates.shortlist`, tutor conversation restoration and prompt construction. The TA6 audit reproduced a new `agent` run with empty episodes but a previous `lab:tail` result and `move-pointer-not-link` hypothesis. Test the complete serialized input and candidate order with identical current facts and the same permitted pool while varying only old history. Remove historical pedagogical signals from the ablation. Never weaken safety exclusions to achieve parity.

**Failure handling.** On timeout, refusal, rate limit, invalid evidence, unsafe wording, exhausted budget or outage, use an allowed rule action or safe pause. Record the original assignment, actual executor and reason separately. A late result cannot publish after a change of item, revision, permission, student or help preference. Keep the current guard checks, bounded concurrency, circuit breaker and pending-response recovery. Keep provider calls outside database transactions.

## 4. Code ownership and migration

Use the following map as a starting point. Confirm call sites against the working tree before removing anything.

| Area | Reuse and change |
|---|---|
| [Course entry](../../frontend/src/App.jsx) and [UnitPath](../../frontend/src/components/UnitPath.jsx) | Merge start, resume, suggested practice and allowed unit selection into one navigation path. Load read-only status on entry. A page mount must not create a run. |
| [AgenticSession](../../frontend/src/components/AgenticSession.jsx) | Keep the familiar gameplay layout. Extract teaching orchestration from React effects. Remove direct policy choices and competing requests from the unified path. Check session start, record, prefetch, next, level-up, review and final hint. |
| [Teaching UI](../../frontend/src/components/teaching) | Reuse `GameMira`, `Mira`, `MiraArt`, `TeachingBoard`, `TutorSession`, `useTeachingRun`, `runState` and transport helpers. Consolidate duplicate run and conversation state. Keep teacher replay working through the same presentation components. |
| [Ordinary boards](../../frontend/src/components) | Reuse `FillBlankBoard`, `FindBugBoard`, `AssemblyArea`, ordering controls, execution views and `ConceptMasteryPanel`. Adapt them to public instance data and server-confirmed results. Eliminate hidden answer keys from protected student payloads. |
| [Mira messages](../../frontend/src/services/miraGame.js), `stepHints.js`, `useScaffold.js` | Keep reusable presentation and progress formatting. Move prescribed intervention timing and authored hints under Group A or explicit fallback. Preserve server-enforced limits on final hints. |
| [Conversation hook](../../frontend/src/hooks/useMiraConversation.js), `tutorRequest.js`, `tutorOpener.js`, `TutorChat.jsx`, `TutorToast.jsx` | Preserve useful context, cancellation and conversation behavior. Route unified questions and proactive help through the controller. Remove redundant panels and duplicate senders after testing remaining callers. |
| [Teaching backend](../../backend/app/services/teaching) | Extend `orchestrator.py`, `contracts.py`, `actions.py`, `policies.py`, `decisions.py`, `planner.py`, `guards.py`, `candidates.py`, `questions.py` and `turns.py`. Keep `grading.py`, `events.py`, `projection.py`, `memory.py` and `assessment.py` authoritative for facts and eligibility. |
| [Existing AI tutor](../../backend/app/services/tutor_agent.py) | Reuse the optimized instruction principles, phase-specific disclosure limits and verified execution context from `answer_run.py`. Reuse permitted telemetry and resource tools. Adapt memory access to policy scope. |
| [Teaching API](../../backend/app/routes/teaching.py), [Game Master API](../../backend/app/routes/game_master.py), [Tutor API](../../backend/app/routes/tutor.py) | Reconcile lifecycles on the server. Protect all tutoring entry points, including direct legacy requests. Audit chat emotion inference, memory summaries, provider clients and background jobs for calls that bypass assignment or the off switch. |

Maintain an inventory of **reuse / refactor / rule-only / compatibility / remove** with an owner and test for each responsibility. Remove dead triggers, duplicate state and unused UI once replacement paths pass. Retain code still required by another mode, a frozen baseline or historical replay. Avoid a third independent implementation.

## 5. One lesson lifecycle

Prefer extending the existing `/api/teaching` run protocol. Keep compatibility at adapters where necessary. Document the actual contracts, transition plan and rollback before switching traffic.

1. **Enter.** Resolve a permitted unit, operation or recommendation to a new or existing run. Current `CreateRun` supports practice and KC challenges. Add a validated course selection contract if needed. Treat the operation as a learner preference subject to eligibility. Persist the mapping to any required course session. A fresh plan must preserve prior exposure.
2. **Issue.** Serve one immutable instance from the validated bank with a public board, task purpose, permitted actions and revision. Keep keys, private scoring and hidden checkpoints server-side. Prefetch may prepare candidates but cannot issue an item or create exposure.
3. **Act.** Submit a unique request ID, revision, instance ID and typed action. The server validates ownership, assignment, target and phase. Grade once. Record the first attempt, subsequent tries, help and resulting state. Keep finding the bug and fixing it as distinct observations within one exercise.
4. **Project.** Update the student evidence, misconception hypotheses and assessment using the accepted facts. Derive any eligible course credit from that same outcome. Preserve established XP and course rules. Keep previous isolated practice records separate from course credit. Never POST the same answer independently to both `/api/gm` and `/api/teaching`. Preserve the existing legacy rejection of `ti_` instances. Use idempotent internal projection if a course record is required.
5. **Decide.** Resolve one policy for the active trigger and compute eligible actions. Give Group B only the authorized evidence. Preserve a pending decision across refresh. Reuse request receipts, revision checks and `202` recovery. Supersede stale proposals before execution.
6. **Deliver.** Validate the selected action, facts, resource and student-facing language. Deliver a single versioned `teacher_turn` with allowed controls and an optional board anchor. Confirm visible help through the existing shown protocol. Opening Mira, reading a status line or asking about controls cannot count as content assistance. Content help requested through chat and through a button must share the same eligibility and evidence rules.
7. **Observe.** Link the next meaningful student action to the delivered intervention. Record whether the student declined, corrected independently, succeeded with help, repeated the same error or transferred to an unseen exercise. Use this information for later decisions. Preserve conservative assessment treatment when delivery is uncertain.

For an unfinished pre-migration session, retain a safe resume or explicit transition path. Do not fabricate attempts, replay old credit or silently reset exposure. Define rollback for in-flight sessions and any schema changes. Test duplicate submissions, delayed callbacks, pause, concurrent tabs, switch of account, restart and reconnect.

## 6. How Mira should teach

### 6.1 Diagnose using the student's actual work

Use three logical capabilities, **diagnose → plan → explain**. They may share one bounded structured model call. Reuse existing model budgets and avoid paying for routine greetings or ordinary result acknowledgements.

Construct evidence from the exact selected value, suspected line, proposed fix or submitted order, the visible board, verified execution, the objective and step, independent successes, uncertainty, prior help and its effects. Include historical evidence only when the policy permits it. Use skill-specific evidence rather than a single overall mastery percentage.

Distinguish missing prerequisites, conceptual confusion, a procedural mistake, a slip, an interface misunderstanding and insufficient evidence. A single wrong click does not establish a misconception. Consider contrary examples. A chat statement can motivate a probe but cannot award mastery, change the group or unlock answers.

### 6.2 Choose the smallest useful intervention

Use these as planning examples. Group B should weigh evidence, uncertainty and prior intervention outcomes for each case.

| Observed evidence | Useful teaching move | What to observe next |
|---|---|---|
| No evidence of the prerequisite | Explain one concrete fact or demonstrate a tiny worked example. | Can the student perform one step on another list? |
| Two plausible misconceptions | Ask one prediction that separates them, with a clear observable difference. | Does the predicted pointer move, or does a node's field change? |
| Partial understanding and a clear next inference | Ask one focused question using the visible board. | Can the student infer the next state? |
| Repeated evidence of the same misconception | Compare the student's actual effect with the intended effect. | Can they distinguish the two outcomes on a fresh example? |
| Verbal knowledge but difficulty executing | Demonstrate one permitted step, then invite a diagram repair. | Can the student reproduce the action? |
| A question failed or the student asked for an explanation | Explain the missing idea directly. | Does the next attempt address the original error? |
| An explanation failed | Change representation, reduce the example or offer an approved visual resource. | Can the student now advance? |
| Strong prior evidence and an isolated mistake | Give brief factual feedback, allow a retry or wait. | Does the student self-correct? |
| Correct action with doubtful reasoning | Offer an explanation-back task or a contrasting prediction. | Does the reason generalize? Preserve the original score. |
| Success with help or consistent independent success | Fade support and offer eligible transfer, review or challenge. | Measure independent performance on a different eligible item. |

**Before asking a question**, identify what the learner must already know, what their answer would distinguish and whether the previous question helped. If the required knowledge is missing, teach it. If the learner asks “Can you explain?”, respond to that request within the current disclosure limits. When the learner is ready to act, stop talking.

**Quality gate.** A struggling student should receive a useful fact, a concrete next action or an informative diagnostic opportunity. Reject empty prompts such as “What do you think?”, “Try again” and “Ask the same kind of question about the other lines” when they provide no new information. Detect semantic repetition across recent turns. Rephrasing a failed question alone is not an escalation. Avoid mandatory questions at the end of an explanation. Respect a declined offer until the student asks for help again.

### 6.3 Restore the previous AI tutoring work

Review the older [December 6 comparison](evaluation/replies/2026-12-06/tutor-replies-2026-12-06-after.xlsx), [December 20 opening evaluation](evaluation/replies/2026-12-20/tutor-replies-2026-12-20-runs-answer-v1.xlsx) and [execution-grounded evaluation](evaluation/replies/2026-12-20/tutor-replies-2026-12-20-runs-answer.xlsx) with their JSON companions. Separate saved model replies from fixed fallback text.

Extract the principles in `_TUTOR_ROLE`, `_SOLVING_PROMPT`, `_OPENING_NOTE`, `_HUNTING_NOTE`, `build_context_block` and `build_api_messages`. Preserve beginner-friendly language, honest feedback on a guess, concrete explanations, a single focused question when useful and phase-specific limits. Resolve conflicting prompt instructions explicitly. An opening may end after a clear explanation.

For an ordinary practice turn, start from what the learner actually did. Use accurate node values and pointer names available on the board. Explain the observed effect in everyday language and offer one achievable next action. Keep the bubble readable. When a trace is unavailable, state only facts the engine can support. Never simulate a student's program from the model's imagination.

### 6.4 Regression example from the current game

The authoring fixture below illustrates Find the Bug in tail insertion. Give the task an explicit goal, such as appending 40 to `72 → 52 → 86 → NULL`. Use an initial head value different from the requested value.

~~~c
curr = head;
while (curr.next != NULL) curr = curr.next;
newNode = createNode(head.value);
curr.next = newNode;
~~~

The student clicks line 1. The existing `wrongTurn` combines an authored hint with “Ask the same kind of question about the other lines.” Repeating this click produces the same immediate template. Preserve a record of this behavior for comparison. In Group B, derive the response from evidence.

| Student evidence | Example delivery or action |
|---|---|
| A beginner previously confused assigning variables and editing links | “Line 1 is fine. Now both `curr` and `head` point to 72. Only a label changed. Every arrow between nodes stayed where it was.” Optionally animate the two labels. |
| A learner understands assignment but struggles to trace traversal | “You placed `curr` at 72 correctly. Follow one arrow at a time on the diagram. Where does `curr` stop?” Use a neutral separate example if the live question would narrow the hidden bug. |
| An experienced learner made an isolated wrong selection | “That starting position works. Compare the list the code builds with the requested goal.” Allow a retry without forced help. |
| A learner already failed a similar question | Demonstrate a separate `10 → 20 → 30 → NULL` example. Show the cursor moving from 10 to 20 to 30 and why it stops. Return to the original board without another compulsory question. |

These are authored examples for evaluation. Do not hard-code profile labels or force a specific sentence. While a student is still finding the bug, protect both its location and the fix. Do not identify a suspect line, selectively highlight it or reveal it by explaining every remaining line. Acknowledge a ruled-out choice only within the allowed phase. Add equivalent fixtures for a wrong blank, a wrong replacement after finding the bug, a misplaced step, a distractor and an alternative valid order.

## 7. Action contracts, safe language and conversation

### 7.1 Extend the existing proposal

Keep the current action vocabulary and guard checks wherever possible. Use `retry` or a documented no-intervention representation for a quiet turn. Add strategy metadata where an action alone is ambiguous. The planner's teacher-facing rationale must never become the student message. Extend the schema and version the prompt, policy, validator and replay format together.

Illustrative internal proposal, with synthetic identifiers. Bind every identifier and reason code to the actual eligible set before using it in a fixture.

~~~json
{
  "schema_version": "2",
  "action": "explain",
  "candidate_id": "res-hint",
  "target_kc": "KC03",
  "hypotheses": ["move-pointer-not-link"],
  "evidence_ids": ["E12", "E15"],
  "strategy": "contrastive_explanation",
  "reason_code": "counter_misconception",
  "reason": "Two predictions suggest confusion between a moving label and a changed link.",
  "expected_observation": "distinguish_pointer_from_link",
  "delivery": {
    "title": "What changed?",
    "text": "Both curr and head now point to the first node. The arrows between nodes stayed the same.",
    "question": null
  }
}
~~~

This example specifies intent. It is not a payload accepted by the current v1 guard. Implement a typed, bounded contract or a separate validated explanation service. The server supplies all action buttons, identifiers, resource URLs and anchors from approved data. Only public display fields reach the browser. Reject invented evidence, stale turns, unsupported claims and unauthorized resources. Provide a reviewed, context-specific fallback.

### 7.2 Protect answers and facts before display

- Keep correctness, execution, valid alternatives, assessment eligibility, mastery, unlocks, progress and XP under code control.
- While solving, hide the missing token, undiscovered bug or fix, and complete valid ordering. Keep unrevealed information out of model-visible context where possible. Never expose private fields in student responses, accessibility labels, history, resource metadata or streamed fragments.
- During protected predictions, transfer, challenges and reserved checks, enforce the server's current permission set for every interaction. Offer permitted interface instructions or exit options. Require an explicit allowed transition to practice before teaching.
- Retain final-hint eligibility for the current step only. Verify review mode against a completed recorded attempt. A student cannot switch these permissions by typing a request.
- Validate generated content before displaying it. Buffer protected output and use constrained, verified facts or reviewed language when free text cannot be validated safely. Never rely on a prompt alone. Surface one useful safe response when generation fails.

### 7.3 Unify student questions and proactive help

Use the same controller, context, disclosure rules, help attribution and cancellation logic for a click, typed request and proactive intervention. Keep deterministic navigation answers where useful. Route substantive questions in the Agent condition to the explanation capability. Group A uses approved replies and resources. Keep `questions.py` as an adapter or fallback where useful.

Test “Why can't I use head here?”, “What happens if curr is NULL?”, “I thought changing curr would change the next pointer” and “I still don't understand this.” The response must address the current exercise and the actual request. Give priority to the student's own question over an obsolete pending intervention. Avoid sending the same opening request twice. Reading a previous message should never contact a model.

## 8. Student experience and learning continuity

**First visit.** Mira explains the purpose of a short starting activity. Reuse D1–D4 and relevant rechecks from [adaptive_controller.py](../../backend/app/services/adaptive_controller.py) and [adaptive_lessons.py](../../backend/app/services/adaptive_lessons.py). Map each observed action to a reviewed skill and purpose. Keep Lab K1–K4 identifiers separate from TA knowledge components. Offer “not sure”, an example or a permitted skip. Record unknowns and assistance accurately. Share initial conditions across groups unless a later approved protocol explicitly varies them.

**Returning learner.** Show a brief, verifiable summary and one next action. Distinguish resuming an unfinished step from returning after a completed lesson. Use only history allowed for that policy. For the no-memory comparison, remove historical hints from the greeting as well as the planner. If no eligible evidence exists, use a neutral welcome. Preserve earlier exposure on restart.

**During play.** Keep the regular exercise layout, three question types, prediction, repair, animation, execution state, independent checks and summary. Mira remains a freestanding animated character with no permanent chat panel. On permitted screens, one click restores her latest message and focuses a compact input. On protected screens it restores only allowed instructions. Auto-hide a short message after about six seconds once complete. Pause while reading, typing or watching a demonstration. Allow longer explanations enough reading time. Support keyboard, mobile, focus mode and reduced motion. Cancel obsolete turns and clear old drafts on step or account change.

**Progress.** A correct step, completing an exercise, verifying a skill and unlocking a difficulty are distinct events. Use evidence-backed feedback. Preserve the distinction between legacy course percentages and independent mastery. Announce only genuine new permissions. Deduplicate praise by stable turn identity across resume. Suppress superseded mastery notifications before applying any display limit. Reproduce the audit case where KC03 changes from verified to needs check after expiry or invalidation. Only the current conclusion may appear. Keep bank gaps explicit, including KC01, KC02, KC04 and KC10 where still applicable. Retain the existing evidence threshold.

## 9. Teacher review and research records

Extend the existing teacher views and replay tools. For every decision, make it possible to reconstruct the following from authorized, versioned records.

| Question for the teacher | Required record |
|---|---|
| What happened? | Run, item family, step, attempt, purpose, revision, verified outcome, relevant skill evidence and assistance history at that time. |
| Why this intervention? | Assigned policy, execution mode, eligible actions, competing hypotheses, cited evidence, selected strategy, concise rationale and expected observation. |
| What did Mira actually do? | Executed policy, delivered message or permitted replay reference, action and resource, display confirmation, acceptance or refusal, validation and fallback status. Distinguish proposed, rendered and seen. |
| Did it help? | Next observable action, self-correction or assisted outcome, recurrence, later independent transfer, latency to progress and help dependence. Mark missing follow-up as unknown. |
| Can it be audited? | Rule, model, prompt, bank and rubric versions, timing, provider calls, token counts, estimated cost with rate source, and failure reasons. Separate live, fake, fallback and shadow decisions. |

Respect authorization, retention and deletion rules. Preserve the existing restriction on raw student chat storage in the teaching flow. Use permitted, minimized records and synthetic examples for review. Keep private reasoning and privileged metadata out of student responses. Replaying a saved decision must not call a model.

When comparing different policies in the sandbox, keep the original input trajectory separate from its accepted prefix. At a branch, explain the first incompatible move and offer a compatible continuation. Returning to the initial policy must restore its full trajectory. Do not force a stale answer onto a new board.

## 10. Delivery plan and exit checks

| Phase | Implement | Verify before moving on |
|---|---|---|
| **A · Audit and baseline** | Map both call graphs from entry to feedback and credit. Freeze Group A behavior and the current fixed-response example. List data owners, switches, migration steps and rollback. | Replay the original golden samples. Demonstrate the repeated line-1 message and identify each path capable of provider calls. Record any pre-existing failures. |
| **B · Unified controller** | Implement one authoritative run, assignment, eligible candidate set, event handling and credit path. Isolate rule triggers and model access. Begin with a vertical slice from Unit 1. | One input produces one accepted action and one intended learning outcome. Reload, retry and simultaneous tabs cannot double-grade or double-charge. Direct endpoint calls cannot evade policy. Shadow UI matches Rule. |
| **C · Adaptive instruction** | Integrate diagnosis, planning, grounded language, student questions, guard checks and safe fallback. Restore the prior explanation improvements. | Replay the four line-1 profiles, the same mistake after failed questioning and after failed explanation, and all three exercise types. Check grounding, changing strategy, protected content and provider counts. |
| **D · Unified journey** | Consolidate course entry, placement, resume, display, all boards, summaries and alerts. Migrate remaining consumers and remove superseded UI and triggers. | Complete normal unit entry and recommended entry in the same game. Verify first visit, finished return, paused return, account switch, controlled release of help, keyboard and mobile. Exercise rollback. |
| **E · Review and evaluation** | Complete teacher inspection, replay, cost reporting and paired evaluation artifacts. Document remaining limits. | Run the test matrix below. Deliver evidence, known failures and separately labeled live-model or teacher review items still pending. Keep TA7 paused. |

### 10.1 Required verification matrix

Use synthetic learners. For adaptive decisions, compare runs on matched eligible tasks. Deterministic tests verify the pipeline. Teacher review assesses instructional quality.

| Scenario | Passing evidence |
|---|---|
| New learner, pointer confusion, loop difficulty, isolated slip | Same wrong selection can lead to different justified actions. No unsupported diagnosis. The beginner receives enough information to act. |
| Repeated failure, direct explanation request, declined help | A failed question changes the next intervention. An explanation request gets a substantive answer. A decline stops proactive help for the applicable step. Manual help remains available when permitted. |
| Advanced learner, assisted success, return visit, false mastery claim | No forced elementary sequence in adaptive mode. Unseen independent verification follows help where eligible. Only authorized history is used. Self-report cannot grant mastery. |
| Fill blank, bug identification and fix, ordering | Validate actual picks, legal alternative orders and execution. No factual invention, hidden solution or unsupported praise. |
| Protected stages and answer requests | No early answer in visible text, instructions, stream, history, tool output, visual cue or accessibility tree. Enforce correct final-hint and review eligibility. |
| Rule, Agent, Agent with memory, Shadow and model off | Assert provider request counts at the client boundary, including background jobs. Confirm instructor-visible separation of proposed, executed and fallback actions. No old-history leakage in the ablation. |
| Timeout, invalid output, rate limit, provider outage, stale callback | Students can continue or safely pause. No duplicate provider requests for the same logical generation, repeated credit, orphan waits or stale displays. |
| Cross-student isolation, concurrent requests and correction | No mixed records. Rebuild the same state from accepted events. An expired or withdrawn verification cannot reappear as a current success. |
| Real navigation and teacher demo | Enter from Singly Linked List → Stress-Free → Unit 1 → Insert at Head. Confirm Mira without a second product selection. Exercise the normal route, resume and policy-switch replay in a real browser. |

Run the existing TA and legacy regression suites, new focused tests, scoped lint, both builds and browser walkthroughs. Typical commands from the repository root in PowerShell are below. Use the project's configured environment and an isolated test database.

~~~powershell
Push-Location backend
try {
    ..\venv\Scripts\python.exe -m pytest tests -q
} finally {
    Pop-Location
}
npm --prefix frontend test
npm --prefix frontend run build
npm --prefix frontend run build:tutor
~~~

Run PostgreSQL migration, concurrency and simulated classroom checks only against a dedicated disposable server. Inspect database creation and deletion behavior first. Never target the shared development database. Use the [runbook](engineering/tutor-agent-runbook-zh.md) and document the actual environment, p95 grading time, p95 decision time including fallback, connection use, error counts, fallback rate and recovery. Keep simulated latency distinct from provider measurements.

### 10.2 Evidence required for handoff

1. **Architecture and implementation record.** Document changed files, ownership, preserved baselines, deleted paths, migrations, switch semantics, startup and rollback. List each known limitation and any research decision still open.
2. **Test and browser evidence.** Report exact commands, counts, skipped cases and failures. Capture desktop and approximately 390 px views of entry, wrong answer, explanation, diagnostic question, demonstration, typed question, independent attempt, summary and teacher detail. Include all three regular question types and a keyboard-only journey.
3. **Paired teaching evaluation.** Produce a review workbook or equivalent table and machine-readable companion. Include scenario ID, operation, type, initial board, goal, wrong answer, prior evidence and interventions, the two responses, strategy, grounding, validation and next observed or simulated action. Keep a blinded review view with randomized response order and a separate answer key. Clearly label synthetic material. Do not infer real learning from scripted actions.
4. **Human evaluation sheet.** Let two reviewers independently rate factual correctness, relevance, clarity, actionability, guidance level, question usefulness, personalization, repetition, answer safety and support for independence. Allow abstentions and comments. Record disagreements and report unresolved judgments. Separate model-generated examples, human judgments and actual learner outcomes.
5. **Release assessment.** Report offline engineering readiness, live-model validation and research readiness separately. Record current limitations if approval or human review is pending. Do not claim full validation from a fake model or relax policy protections to complete a demo.

## 11. Definition of done

- [ ] All supported entries reach one teacher, one active policy and one authoritative lesson lifecycle.
- [ ] Group A is reproducible and free of model-generated tutoring. Group B controls timing, action and personalized delivery. Rule fallback is explicit and auditable.
- [ ] The student model, structured memory and independent assessment serve ordinary game activities under the appropriate policy and scope.
- [ ] Mira can explain, ask, demonstrate, offer repair or wait based on observed need. Unhelpful repeated questions no longer appear as the default intervention.
- [ ] Facts, answer restrictions, assessment, course credit and unlocks remain server-authoritative. No duplicate interventions or record writes remain.
- [ ] Protected stages, original research conditions, the teacher sandbox, unrelated modes and rollback are covered by tests.
- [ ] The instructor can inspect delivered feedback and the student's subsequent action. The handoff identifies all outstanding live or human validation.

### Project references

- [TA0–TA7 development plan](engineering/tutor-agent-development-zh.md) and [TA0 baseline](engineering/tutor-agent-ta0-baseline-zh.md)
- [Mira UI specification](ui/tutor-agent-ui-zh.md) and [TA0–TA6 independent audit](evaluation/tutor-agent-ta0-ta6-audit-zh.md)
- [Implementation notes](engineering/tutor-agent-build-notes.md), [operational runbook](engineering/tutor-agent-runbook-zh.md) and [teacher wording review](evaluation/tutor-agent-lines-check.xlsx)

For the unified journey, this specification supersedes the earlier decision to maintain separate student-facing products. Existing permissions, frozen study protocols and safety requirements still apply.
