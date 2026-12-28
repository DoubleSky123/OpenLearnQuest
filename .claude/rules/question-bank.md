---
paths:
  - "backend/app/services/{static_questions,question_registry,question_spec,claude_service,misconceptions,item_quality,pseudo_exec,ll_executor,curriculum}.py"
  - "backend/app/data/teaching/*.json"
  - "frontend/src/services/{fillBlankSteps,linkedListOperations}.js"
  - "frontend/src/components/LinkedListHintAnimation.jsx"
---

# Questions

- Keep `curr`, symbolic zero-based `index`, `{value}` until instantiation, and node fields `value` and `next`. A new node points to NULL. Check the changed blank, bug, hint or order against the executor, including valid alternatives.
- For a new operation, trace a similar one through curriculum, executor, concept graph, game unlocks, registry, templates, skill mappings, frontend and animation. Update only affected fixtures and the operations list.
- In `backend/`, pick the relevant check for one operation. `python item_report.py --all --ops OP` checks items. `python teaching_bank_audit.py --op OP` checks mappings. Update `bank_notes.v1.json` for a changed task.
- A template code change can expire pooled items. A hint edit needs no refill. Pool writes, paid generation and study rebuilds require separate authorization. Preview the affected operation first. Never purge as part of validation.
