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

# Mira

## Conversation

- Trace the student’s message and last **delivered** explanation through `tutoring.py`, `orchestrator._ask_lesson` and `lesson_teacher.py`. Check the final text after `guards.py` and `delivery.py`, including rule fallback.
- Answer direct questions. Explain the actual consequence of a choice. If confused, change the example or method. Respect requests to try alone. Ask a question only when the learner can reason from what they have. Protect unsolved answers and hint-free checks.
- Start with the reported exchange. Show the reply and its source. If the change affects help or grading, check that event or result too.

## Only when touched

| Area | Preserve |
|---|---|
| Requests | Stable request ID, expected revision, profile lock, atomic events and replay. Preparing a question is not exposure. |
| Evidence | `projection` → `memory` → `assessment`. Use decision-time history and cross-run `events.withdrawn`. Self-reports, repeats and assisted retries cannot verify mastery. |
| Journey | Separate placement, access, recommendation, Done and Checked. Use signed receipts. Confirm before closing another lesson. Serve the selected exercise and revalidate after corrections. |
| Versions | Update only affected policy, prompt, guard, data or schema versions. Preserve frozen Group A and prior study records. Inspect fixture diffs for intentional contract changes. Never refresh snapshots to hide failures. |

For a specific contract, search the matching heading in [the reference](../../docs/tutor-agent/engineering/teaching-reference-en.md).
