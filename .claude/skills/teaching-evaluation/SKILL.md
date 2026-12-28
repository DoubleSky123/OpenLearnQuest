---
name: teaching-evaluation
description: Evaluate the current Mira lesson, simulate synthetic students or compare rule and agent responses, including TA6.5 paired replay and offline checks.
argument-hint: "[scenario IDs or learner concern]"
---

Replay the moment in `$ARGUMENTS` with synthetic data. Pick **one** method in `backend/`.

| Question | Fastest evidence |
|---|---|
| What did Mira say? | Use the supplied exchange. For an existing pilot, run `../venv/Scripts/python.exe mira_conversation_eval.py --source recorded --only S2 --out NEW_LOCAL_DIR`. Use `rules` for fallback only. |
| Did two policies respond differently? | `../venv/Scripts/python.exe teaching_eval.py --show --only P02`. Substitute the requested case. Confirm the ID and `same moment: True`. This uses a stand-in and fixes between-question selection. |

P01–03 cover errors and pointer confusion, P04–06 requests and claims, P07–09 bugs and ordering, P10–12 return, loops and help. S1–S3 are multi-turn pilots.

Show the actual reply, its source and what the student can try next. Flag a wrong fact, repeated empty question or early answer. Scripted actions cannot prove learning.

Only for requested studies, keep blind reviews separate from keys. A live batch needs approval for inputs, model, call cap and cost. Preview without `--approve-calls`, then use the exact authorized count. `--show` is offline.
