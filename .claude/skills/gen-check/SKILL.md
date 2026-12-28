---
name: gen-check
description: Check generated find_bug or ordering questions without static fallback. Distinguish paid generator validation from Mira lesson evaluation.
---

For offline checks select the affected operation and one matching test in `test_static_generation.py`, `test_targeted_generation.py` or `test_item_quality.py`. For Mira replies use `/teaching-evaluation`.

Only for requested generator validation, preview one cell from `backend/`.

```sh
../venv/Scripts/python.exe ../.claude/skills/gen-check/gen_check.py --ops insertAtHead --types find_bug --intra 2
```

This prints the maximum calls including retries and stops. Add `--approve-calls N` only after approval of that scope, model, inputs and cost. Use `--targeted` only for remediation. Report the result or validation error. Leave the question pool untouched.
