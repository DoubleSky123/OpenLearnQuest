# Mira implementation reference

Find the one behavior you are changing. Product intent lives in [TA6.6](../TA6.6.md). Paths below refer to [backend services](../../../backend/app/services/teaching/) or [React lesson components](../../../frontend/src/components/teaching/).

## Regular Stress-Free lessons

### Assignment and course records

`assign.py` stores one policy per learner and scope. Check authenticated status and the stored policy before attributing behavior. `TUTOR_AGENT_POLICY` supplies the initial value. A reassignment can end open work. Ordinary troubleshooting uses read-only inspection.

`routes/teaching.py` → `orchestrator.py` → `course.py` / `grading.py` → `events.py`. Authenticate the caller. The request ID and expected revision guard against duplicate and stale writes. Lock the profile for atomic facts. A prepared question is not exposure. Award course progress once on completion. Demo, diagnostic, placement and check records have separate purposes.

### Rule policy and lesson entry

`baseline.py` owns Group A’s frozen interventions. Group A never calls a teaching model. Group B uses `agent_memory`. The `agent` comparison excludes memory. Competitive mode, classroom studies and disabled entry use the legacy path. A legacy route cannot grade an active teaching game.

### Agent decisions and disclosure

1. Start with the visible board, actual choice, executor result, help history and student question. `tutoring.py` and `concepts.py` track the topic and teaching strategy in the lesson. `lesson_teacher.py` builds the model input.
2. `candidates.py` limits actions. `planner.py` proposes a decision. `guards.py` checks eligibility, answer disclosure and grounding. `delivery.py` controls the response. Follow `orchestrator._ask_lesson` for typed questions.
3. `decisions.py` distinguishes proposal, rejection, fallback, executor and reason. Shadow, blocked and stale proposals cannot count as help. Relate feedback to what the learner actually received. Distinguish a resource offered, displayed, opened and watched.
4. `LessonSession`, `GameMira` and `TutorCards` render the public view. A requested explanation should supply a usable idea. Stop after an unambiguous request to try alone. Keep full solutions within the existing practice eligibility in `solution.py`. No help during independent checks.

### The conversation in a Group B lesson

| Part | What it holds |
|---|---|
| `tutoring.read` | What a typed message does: asks for a definition, states a belief, says it is still unclear, wants to go first. Patterns, English only. |
| `_BELIEFS`, `_same_there` | A belief that is simply true or false, and one the learner's own board settles ("I thought `head.next` was the new node"). Neither is used where the sentence may be the answer to the step on screen. |
| `state.game.talk` | Labels only: ideas in play, ways already used, whether they helped, confusion per idea. The learner's words stay in process memory for 30 minutes and are never stored. |
| `concepts.py` | Each idea in several ways. Every small example is run, not written. |
| `tutoring.teach` | The server's own reply when there is no usable model reply. It follows the same brief the model gets. |
| `tutoring.quiet` | The step back after "let me try" or "thanks". No model call and no help event. |
| `choose_video`, `solution_due` | When a video or the whole solution may come. The server decides, never the model. |
| `solution.py` | The whole solution, for practice only. Opening it is recorded as help and leaves the review open. |

`backend/mira_conversation_eval.py` plays whole conversations and writes the workbook. `--source rules`, `recorded` and `template` are free. `--source model` prints the calls and the cost, and stops without `--approve-calls`.

### Placement, return visits and rollback

| Switch | Behavior |
|---|---|
| `TUTOR_AGENT_MODE` | Entry and shadow. Turning entry off preserves the lesson for later resumption. |
| `TUTOR_AGENT_MODEL` | Off gives Group B rule fallback, recorded as `model_off`. Other AI features have separate controls. |
| `TUTOR_AGENT_PLACEMENT` | `on` uses `placement.py` warm-up, `first` enables standalone placement, `off` disables new entry. |
| `TUTOR_AGENT_MAP` | `ordered` uses course prerequisites. `open` allows a chosen unit without overriding other modes. |
| `TUTOR_AGENT_PATH` | `on` enables next steps with placement first and open map. Turning it off preserves prior records and permits an active check to finish. |

### Placement first (TA6.6 Phase B)

`placement_first.py`, `placement_engine.py` and `placement_bank.py` handle `intent=placement`. Retain the attempt’s versioned questions and rules, explicit exit reason and answers. No XP, grade or automatic mastery. A correction changes eligible evidence without rewriting the attempt. Consider only available, authorized evidence in later decisions. A warm-up already started follows its original rules.

### The learning profile and the open map (TA6.6 Phases C and D)

`placement_report.py` derives the profile. `learning_path.py` reads the map. Access, suggestion, progress and verification are independent. `course.opening` authorizes the selected unit for this lesson. Record the choice without treating it as mastery. Confirm leaving a different open run by identity. Keep a restart distinct.

`receipts.py` binds what was shown to a signed snapshot. A client cannot supply its own evidence. `useOpenRun` preserves request identity on retry. Back and refresh read the current view. Discard old revisions and clear cross-account UI.

### Done and checked, then and now, and the next unit

`standing.py` separates course completion with help allowed from rubric verification. Keep the original profile result alongside current evidence. An unseen or unanswered check is unknown. A missed check can change verification without erasing course progress. A later single-step success cannot complete a whole-exercise requirement retroactively.

`check_bank.py` supplies checks only. Keep them unseen, unassisted and announced. A check allows one try. The bank and rubric determine coverage. A shortage leaves an unresolved need. See [bank findings](../TA6.6-bank-audit.md) for context.

### What Mira suggests next, checks and follow-ups (TA6.6 Phases E to G)

- `next_record.read` → `next_step.on_map / in_lesson / quick` → `pathway.py` → `orchestrator.py`. The UI uses opaque handles. `next_step.serves` checks the exercise actually issued.
- Both groups can use the record. Group A takes the first rule card. Group B can choose an eligible card and supported reason. The server writes the reason. While the planner is pending, do not show the rule suggestion as final.
- `follow_ups.py` and `tally.py` track unresolved needs per skill. Use the complete eligible history, never a truncated log. A repeated question cannot settle an independent requirement. Explanations can defer checks by `limits.taught_hours`.
- `orchestrator._outdated` revalidates prepared selections and late answers after withdrawal. A dropped suggestion leaves a fact. Preserve past decisions. `next_step._due` handles later review. A move to a new unit does not confer mastery.

### Teacher view, sandbox, load tests and evaluation

`teacher_path.py` reconstructs the path. `outcomes.py` measures what happened after a mistake. Use `teaching_tool.py decisions EMAIL` for attribution and `cost` for billed calls. Keep synthetic sandbox, recorded, live, shadow and fallback output distinct. Use the [evaluation guide](../../../.claude/skills/teaching-evaluation/SKILL.md) only for requested comparisons.

## Evidence and assessment

| Question | Authority |
|---|---|
| What happened? | `events.py` preserves ordered facts. Use `events.withdrawn` for corrections across runs. |
| What was known then? | `projection.py` folds facts at the original sequence. `memory.py` retrieves the authorized learner’s episodes, including contrary evidence. Exclude future answers and raw typed messages. |
| What counts independently? | `assessment.py` applies the appropriate rubric to eligible history. Exclude assistance, unseen outcomes, repeated exposure and self-report. Check steps and whole-operation requirements separately. |
| What survives a schema change? | Keep frozen bank and rubric versions. `projection.KEPT` versions stored summaries. Rebuild from facts rather than editing historical decisions. |

## When a contract changes

Version only the behavior that changed. Check `policies.POLICY_VERSION` for teaching behavior, `baseline.RULE_BASELINE_VERSION` for frozen rule changes and the affected `planner.PROMPT_VERSION`, `guards.VERSION` or `decisions.VERSION` for model contracts. For placement, map, path, evidence or conversation changes use the owning module’s version and preserve prior data versions.

A public payload change may require its matching `export_lesson_views.py`, `export_placement_views.py`, `export_path_views.py` or `export_teacher_views.py`. Review that diff against its consumer. Never rewrite expected output to conceal a failure.

## Selected data records

See backend/app/models/teaching.py for the complete schema, including the stored assignment.

| Table | Selected fields and semantics |
| --- | --- |
| `teaching_runs` | id, user_id, module_id, scope, assigned_policy, revision (compare-and-set), screen, state (JSON, server-owned), current_instance_id, status (active / ended), active_slot ("1" while active: one active run per user + module + scope) — a Tutor Agent learning plan |
| `teaching_instances` | id (`ti_`), run_id, user_id, item_key, exposure_key, bank_version, board_seed, board_json, public_payload (what the page may show), private_grading (answers, tags; never sent), purpose, status (prepared / issued / shown / closed / discarded) + timestamps |
| `teaching_events` | id, user_id, module_id, scope, run_id, seq (gap-free per user + module + scope), revision, ordinal, request_id, request_digest, instance_id, episode_id, kind, payload, decision_id — the facts, append-only; unique (run, revision, ordinal) and (user, module, scope, seq) |
| `teaching_requests` | user_id + request_id (unique), run_id, digest, accepted_revision, response — a resend gets the stored response |
| `learner_profiles` | user_id + module_id + scope (unique), last_seq (the seq counter, row-locked), projected_seq + state_version (how far, under which projection, the state below is folded), kc_states / misconception_states / recent_exposures (exposures, per-item memory, taught families), **memory_state** (the episode fold's checkpoint: version, last_seq, open episodes, closed ones still taking followups), **assessment_state** (the judgements' checkpoint: version, point, the subjects' last judgements, a ledger) — always rebuildable from the facts; next_goals (TA5+) |
| `learning_episodes` | id (`ep_`, from the facts), user_id, module_id, scope, run_id, instance_id, item_key, operation, target_id, kc_id, family_id, status (open / resolved / unresolved / interrupted), recurred, opened/closed seq + at, trigger, hypotheses, observations, followups, summary (template), model_summary (optional, checked), source_version — one difficulty, derived from the facts; replaced wholesale on a re-fold |
| `mastery_assessments` | id (`ma_`), event_id (its `assessment_recorded` fact, CASCADE, unique), user_id, module_id, scope, kc_id (the subject: KC.., `op:<op>`, `scope:<id>`), kind (skill / operation / scope), as_of_seq, recorded_seq, assessed_at, accepted_ids, counter_ids, missing_requirements, result, previous, detail (retention, coverage, next allowed), rubric_version, validator_version, source_version, supersedes_id, trigger (facts / clock) — a judgement that changed; unique (user, module, scope, subject, as_of_seq, rubric_version); only added |
| `teaching_decisions` | id (`td_`), user_id, module_id, scope, run_id (CASCADE), instance_id, trigger, kind (between / in_item), mode (on / shadow), policy, executor (script / rule / agent / none), status (requested / calling / executed / stale / superseded / shadow / shadowed), base_revision, as_of_seq, candidates, input + trace (what the model was shown and what each alias means; NULL for a rule decision), rule_proposal, proposal, verdict ({ok, reason, detail}), executed, error, fallback_reason, model, versions, latency_ms, usage, replaces_id, created_at, resolved_at — one decision about what comes next (TA5) |
| `learning_evidence` | id (`le_`, deterministic), event_id (CASCADE), user_id, module_id, scope, run_id, instance_id, seq, kc_id, target_id, family_id, misconception_id, direction (+1/-1/0), classification, is_primary, eligible, counted, exclusion_reason, opportunity, support_before, detail, source_version — what each fact says about a skill or a misconception; unique (event, skill, target, version); only added |
