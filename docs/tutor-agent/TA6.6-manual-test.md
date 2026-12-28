# Try a change on localhost:5173

Use your own test account in **Singly Linked List → Stress-Free**. Draft materials await instructor review. For separate synthetic accounts see [the offline demo](TA6.6-demo.md).

## Start or reuse the app

Follow [local setup](../../README.md#getting-started). Check the backend on 8001 and the frontend on 5173. For a free Mira session start the backend with `TUTOR_AGENT_MODEL=off`. Restart after configuration changes. Preserve existing accounts and progress.

Group A is `rule`. Group B is `agent_memory` and falls back to rules with the model off. Inspect the signed-in account from `backend/` with `../venv/Scripts/python.exe teaching_tool.py assign tester@example.com`. Substitute your test email.

## Pick one interaction

| Changed behavior | What to try | What to look for |
|---|---|---|
| Conversation | Ask “What's a pointer?” then “I'm lost.” | A different way to explain the pointer. No early answer. |
| Independence | On a fresh question, say “Let me try on my own.” | A brief acknowledgment with no hint. An otherwise independent first success stays independent. |
| Placement | Use a new test learner. Miss the first two probes. | The profile distinguishes weak evidence from untested skills. Opening it starts no lesson. |
| Selection | Choose another unit or follow a suggestion. | The promised exercise opens. Leaving unfinished work requires confirmation. |
| Review | Make a mistake, get help and correct it. | Later practice uses a fresh same-skill task. Assisted success remains assisted. |
| Progress | Finish a unit or attempt a check. | Done and Checked stay separate. A check is announced, single-try and hint-free. |

For a reported issue, use the exact failing exchange first. Show what Mira said or what appeared on screen. Test a return visit, narrow screen or second tab only if relevant.

## Only for attribution or a requested comparison

From `backend/` run `../venv/Scripts/python.exe teaching_tool.py decisions tester@example.com`. Check `cost` for billed calls or `outcomes --email tester@example.com` for follow-up. A bubble alone cannot identify the source. Live Group B calls require approval. Older chat features have separate costs.
