---
name: gen-check
description: Check generated find_bug or ordering questions without static fallback. Distinguish paid generator validation from Mira lesson evaluation.
---

For offline coverage use the question-bank rule and `tests/test_static_generation.py`, `tests/test_targeted_generation.py` and `tests/test_item_quality.py`. For Mira use `/teaching-evaluation`.

`gen_check.py` calls the real model. Without `--approve-calls` it prints the most calls the run can make and stops. Confirm the approved data, model, scope and spend, then pass that number. Use the smallest relevant operation/type combination. Each cell can take up to `MAX_RETRIES` generation attempts. Check targeted cells separately. Avoid an unscoped sweep.

From `backend/`, an example of an approved single cell is

```sh
../venv/Scripts/python.exe ../.claude/skills/gen-check/gen_check.py --ops insertAtHead --types find_bug --intra 2 --approve-calls 3
```

Optional `--targeted gaps` or a specific misconception ID selects remediation checks. Report the cells attempted, first-try successes, retries, validation failures and any untested scope. This script validates generated content without modifying the question pool.
