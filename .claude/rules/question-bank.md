---
paths:
  - "backend/app/services/{static_questions,question_registry,question_spec,claude_service,misconceptions,item_quality,pseudo_exec,ll_executor,curriculum}.py"
  - "backend/app/data/teaching/*.json"
  - "frontend/src/services/{fillBlankSteps,linkedListOperations}.js"
  - "frontend/src/components/LinkedListHintAnimation.jsx"
---

# Linked-list questions and new operations

1. Match the unit and prerequisite in `curriculum.UNITS`. For a new operation, trace a comparable one through `OP_META`, `ll_executor`, `concept_graph.OP_CONCEPTS`, `game_master.LEVEL_OPS`, `question_registry` special cases, misconception tags and the teaching catalog, skill mappings, families and rubric. Review game unlocks separately from evidence.
2. In `static_questions.py` keep `TEMPLATES`, step hints, crux, `_BLANKS`, `_BUGS` and `CONSIDER` consistent. Use `curr`, symbolic zero-based `index`, `{value}` until instantiation and only `value` / `next` node fields. `createNode` initializes next to NULL. Avoid no-op steps. Verify each semantic blank matches its line, each bug is observable and each fix or distractor has the expected execution result. Compute valid orders, including alternatives, with the executor.
3. Trace frontend level mapping, operation display, animation and `fillBlankSteps`. Export affected step or prototype heap fixtures with `export_step_fixtures.py` or `export_heap_fixtures.py`. Review diffs against the executor, including detached versus freed nodes.
4. In `backend/` run `python item_report.py --all --ops OP` for the chosen operation and the relevant tests for item quality, pointer naming, step hints, curriculum, static generation, misconceptions and teaching catalog. Use `python misconception_report.py` for coverage. `python teaching_bank_audit.py --op OP` shows, step by step, what a lesson asks and which skill it counts for. A new or changed blank, bug, ordering question or diagram task needs its note in `app/data/teaching/bank_notes.v1.json`, or `tests/test_teaching_bank_audit.py` fails. Update the README operation list when adding one.
5. A TEMPLATES code change makes that operation's pooled questions outdated, and outdated ones are never served. `python refill_pool.py --ops OP --purge` replaces them. It is paid. It prints what it would add, delete and call, and stops until `--approve-calls` gives the approved number. Scope it to affected operations. A hint-only change does not need it. Keep live generation, pool writes and study-bank rebuilds separate from offline validation.
