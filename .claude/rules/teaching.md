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
- `projection.py` derives learner evidence, `memory.py` builds scoped episodes and context up to the decision's sequence, `assessment.py` verifies claims from the full eligible history. Never treat a chat claim, assisted retry, repeated exposure or unobserved check as independent success. Preserve evidence for and against a hypothesis.
- `assign.py` stores policy per learner and scope. `baseline.py` supplies Group A's in-question rules. `game_master.plan_next` supports Group A's selection. Group B uses `candidates.py`, `planner.py`, `lesson_teacher.py` and `decisions.py`. Check action eligibility and disclosure in `guards.py` and `delivery.py` before rendering. Preserve explicit fallback reasons and what the learner actually saw.
- Use the current board, selected answer, executor result, target and prior help. Answer direct questions. Explain a concrete consequence when the learner lacks a prerequisite. After repeated difficulty, change the strategy or demonstrate on a smaller example. Ask a focused question only if the learner has enough evidence to answer and the response informs instruction. Keep these choices adaptive in Group B. Never disclose the protected bug line, fix, blank or order early.
- The existing warm-up in `placement.py` reuses diagram tasks. Placement, course progress and verified mastery are different. Apply new TA6.6 requirements only within the requested phase.

## Change checks

From `backend/` with the project interpreter, inspect fixture diffs after intentional changes. Do not refresh snapshots to silence failures. A question draws its board and wrong choices anew each time. A test whose result depends on that draw pins it (`runtime.seed`) and checks what was offered.

| Change | Version and test |
| --- | --- |
| Shared rules, teacher lines or resources | Update `policies.POLICY_VERSION` and the relevant behavior tests. |
| Group A's frozen behavior | Also update `baseline.RULE_BASELINE_VERSION` and review `python tests/test_teaching_baseline_a.py --write`. |
| Group B's lesson prompt, checks or contract | Update the affected `planner.PROMPT_VERSION`, `guards.VERSION` or `decisions.VERSION` plus policy version. Run `test_teaching_lesson_b.py` and check disclosure and fallback. |
| Placement | Version `placement.VERSION` and policy. Run `test_teaching_placement.py` and export affected views. |
| State, catalog, memory or mastery | Version the affected fold, catalog or rubric. Preserve prior study versions. Review `tests/test_teaching_memory.py --write` for context changes. Use `teaching_tool.py check` only on an appropriate local database. |
| Public lesson payload | Run `python export_lesson_views.py` and verify both backend and frontend consumers. |
