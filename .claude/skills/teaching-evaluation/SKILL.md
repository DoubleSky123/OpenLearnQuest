---
name: teaching-evaluation
description: Evaluate the current Mira lesson, simulate synthetic students or compare rule and agent responses, including TA6.5 paired replay and offline checks.
argument-hint: "[scenario IDs or learner concern]"
---

Use `$ARGUMENTS` to select cases. Work from `backend/` with the project interpreter. Use synthetic data and the free stand-in by default.

## Reproduce a moment

```sh
../venv/Scripts/python.exe teaching_eval.py --show --only P03,P04,P07
```

| Concern | Cases |
| --- | --- |
| First error, pointer confusion, repeated failure | P01, P02, P03 |
| Direct explanation request, hint before attempt, claimed mastery | P04, P05, P06 |
| Wrong bug line, wrong fix, advanced ordering slip | P07, P08, P09 |
| Return visit, loop condition, error after help | P10, P11, P12 |

Check each requested ID appears, each pair says `same moment: True`, and each response corresponds to the same mistake. Inspect validation, strategy and the visible reply. A successful exit alone misses skipped scenarios. `--show` always uses a stand-in. Between questions this paired tool holds selection to the rule for both groups. Use recorded decisions or a separate selection test for adaptive planning.

## Choose the evidence

- Fast contract checks — `../venv/Scripts/python.exe -m pytest -q tests/test_teaching_eval.py tests/test_teaching_lesson_b.py`. For placement use `tests/test_teaching_placement.py`. For arm isolation include `tests/test_teaching_assignment.py` and `tests/test_teaching_isolation.py`. For UI changes verify the public view and browser separately.
- Offline review files only when requested — use `teaching_eval.py --planner stand_in --out DIR` in a fresh local directory under `docs/tutor-agent/evaluation/`. Keep `review.xlsx` blind. Restrict `pairs.*` and `key.*` to the authors.
- Paid runs only with explicit authorization for the inputs, model, exact call count and cost. For a requested estimate, `--planner model --out DIR` without `--approve-calls` counts calls and intentionally refuses before creating a client. Recheck the selected cases. Only after approval supply `--approve-calls N` with that scope. Never combine a live check with `--show`.

## Report what the evidence supports

For each material issue give the scenario, selected answer, verified effect, help already seen, what Mira said, what a learner could do next and a concrete improvement. Check for empty counterquestions, invented execution, repeated failed help, early answers and unsupported mastery. Separate observed, scripted and proposed steps. A scripted correct next action is no evidence of learning. State the provider source, failures, fallback and any missing independent check.
