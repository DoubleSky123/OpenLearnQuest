---
paths:
  - "backend/app/services/teaching/**/*.py"
  - "backend/app/routes/teaching.py"
  - "backend/app/models/teaching.py"
  - "backend/app/data/teaching/*.json"
  - "backend/tests/test_teaching*.py"
  - "frontend/src/components/teaching/**/*"
  - "frontend/src/services/teachingApi.js"
  - "docs/tutor-agent/TA*.md"
---

# Mira and the teaching controller

## Follow one turn

- `routes/teaching.py` → `orchestrator.py` → `course.py` / `grading.py` → `events.py`. A request carries a stable ID and expected revision. Preserve duplicate replay, stale-write handling, the profile lock and atomic facts. A prepared candidate is not exposure. A closed game question records course progress once. Diagnostic probes and demo runs have separate semantics.
- `projection.py` derives learner evidence, `memory.py` builds scoped episodes and context up to the decision's sequence, `assessment.py` verifies claims from the full eligible history. A correction (`evidence_invalidated`) is one fact in one run and can name questions of several: ask `events.withdrawn`, never one run's facts alone. Never treat a chat claim, assisted retry, repeated exposure or unobserved check as independent success. Preserve evidence for and against a hypothesis.
- `assign.py` stores policy per learner and scope. `baseline.py` supplies Group A's in-question rules. `game_master.plan_next` supports Group A's selection. Group B uses `candidates.py`, `planner.py`, `lesson_teacher.py` and `decisions.py`. Check action eligibility and disclosure in `guards.py` and `delivery.py` before rendering. Preserve explicit fallback reasons and what the learner actually saw.
- Use the current board, selected answer, executor result, target and prior help. Answer direct questions. Explain a concrete consequence when the learner lacks a prerequisite. After repeated difficulty, change the strategy or demonstrate on a smaller example. Ask a focused question only if the learner has enough evidence to answer and the response informs instruction. Keep these choices adaptive in Group B. Never disclose the protected bug line, fix, blank or order early.
- The warm-up in `placement.py` reuses diagram tasks and stays as TA6.5 left it. `placement_first.py` finds a starting point before a unit (`TUTOR_AGENT_PLACEMENT=first`). Its questions and rules are data with their own versions, and their skill labels are proposals. Placement, course progress and verified mastery are different. Apply new TA6.6 requirements only within the requested phase.
- `placement_report.py` makes the learning profile and `learning_path.py` the learning map (`TUTOR_AGENT_MAP=open`), fresh on every read and without writing. A unit's access, the one suggestion, course progress and verified operations are four facts: never derive one from another. `course.opening` alone decides which unit opens, for that lesson only. While a TA6.6 switch is on, opening something else closes work only after a yes that names the run (`leaving`). A bare `restart` starts the same thing over. The choice kept with a lesson (`map`, `followed`) is a preference, and no planner reads it. What a page said goes on record from the signed `receipt` it came with (`receipts.py`), never from the present state or the request's own words. Phase E replaces `learning_path.suggestion`, keeps its shape, and changes the one neighbour that knows only the placement: Mira's opening in `mira`.

## Change checks

From `backend/` with the project interpreter, inspect fixture diffs after intentional changes. Do not refresh snapshots to silence failures. A question draws its board and wrong choices anew each time. A test whose result depends on that draw pins it (`runtime.seed`) and checks what was offered.

| Change | Version and test |
| --- | --- |
| Shared rules, teacher lines or resources | Update `policies.POLICY_VERSION` and the relevant behavior tests. |
| Group A's frozen behavior | Also update `baseline.RULE_BASELINE_VERSION` and review `python tests/test_teaching_baseline_a.py --write`. |
| Group B's lesson prompt, checks or contract | Update the affected `planner.PROMPT_VERSION`, `guards.VERSION` or `decisions.VERSION` plus policy version. Run `test_teaching_lesson_b.py` and check disclosure and fallback. |
| The warm-up | Version `placement.VERSION` and policy. Run `test_teaching_placement.py`, `test_teaching_warm_up_replay.py` and export affected views. |
| Placement first | A question or rule changes in a new `placement_bank` or `placement_rules` file, never in one learners have used. Code changes version `placement_first.VERSION` and policy. Run the four `test_teaching_placement_{bank,engine,first,views}.py` files, `test_teaching_withdrawn.py` and `python export_placement_views.py`, then read the diff. |
| Learning profile or map | New words or another order of reasons go in a new `placement_report` file once learners have read one. Code changes version `learning_path.VERSION` or `course.MAP_VERSION` and policy. Run `test_teaching_open_map.py`, `test_teaching_receipts.py`, `test_teaching_placement_report.py`, `test_teaching_placement_views.py` and `python export_placement_views.py`, then read the diff. |
| State, catalog, memory or mastery | Version the affected fold, catalog or rubric. Preserve prior study versions. Review `tests/test_teaching_memory.py --write` for context changes. Use `teaching_tool.py check` only on an appropriate local database. |
| Public lesson payload | Run `python export_lesson_views.py` and verify both backend and frontend consumers. |
