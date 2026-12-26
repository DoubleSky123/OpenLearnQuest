# OpenLearnQuest

A linked-list learning game and research project. Learners fill blanks, find bugs and reorder code. Mira teaches through the board, feedback and conversation. Keep developer agents separate from the learner-facing Tutor Agent.

## Start here

- Read the latest relevant entry at the top of [CHANGELOG.md](CHANGELOG.md) and check the working tree. Preserve in-progress edits, including untracked files. Use [TODOS.md](TODOS.md) for earlier review follow-ups only.
- TA6.5 Phases A–E are implemented. Offline checks, real-model evaluation, instructor review and classroom readiness are distinct. TA6.6 Phase A, the question bank audit, is done and waits for instructor review (`docs/tutor-agent/TA6.6-bank-audit.md`). Phases B, C and D are done and off by default: the questions that find a starting point, the learning profile and the open learning map. Their questions, rules and words are unreviewed drafts, so do not open them to students. Phases E–H are not started. TA7 remains paused. Use the requested scope and the latest handoff for status.
- Milestone briefs are in `docs/tutor-agent/`. Git tracks `TA*.md` and `engineering/teaching-reference-en.md`. The rest of `docs/` is local. Start with `TA6.6.md` section 8 for phase exits or `TA6.5.md` for the baseline. Look up individual contracts in `engineering/teaching-reference-en.md`, results in `engineering/ta6.5-implementation-log.md` and `engineering/ta6.6-implementation-log.md`, and recovery in `engineering/tutor-agent-runbook-zh.md`. Read only the relevant sections. If a local file is absent, report it instead of assuming it shipped with the repo.

## Workflows

| Need | Project command |
| --- | --- |
| Deliver a bounded milestone | `/ta-phase TA6.6 A implement` |
| Review a milestone without edits | `/ta-phase TA6.5 E review` |
| Replay Mira on synthetic learner errors | `/teaching-evaluation P03,P04,P07` |
| Start local services | `/dev` |
| Check generated questions, with a separate paid-call boundary | `/gen-check` |

Handle routine edits directly. For multi-part work, the main session owns scope, integration, final checks and updates. Delegate only when useful and allowed. Give each worker a narrow brief and a distinct file set. Do not have all roles repeat the same review.

- `lead-architect` defines interfaces and exit cases. `ai-researcher` examines evidence and planning. `learning-scientist` checks the teaching move.
- `backend-engineer` and `frontend-engineer` implement their assigned changes. Coordinate generated fixtures before parallel work.
- `student-simulator` traces visible learner friction. `research-qa` independently tests the strength of the claim against supplied evidence. These and the three planning roles have read-only tools.

## Boundaries that apply across the project

- Stress-Free singly linked lists use `/api/teaching` when enabled. One server assignment, one controller and one Mira per lesson. The comparison has two groups. Group A uses `rule` with no teaching model. Group B uses `agent_memory`. `agent` is the memory ablation. Competitive mode, the classroom study and a switched-off Tutor Agent use the legacy tutor. Shared code owns facts, grading, disclosure and verified mastery. Never let chat or the browser set those facts.
- Check `backend/app/config.py`, the authenticated teaching status and stored assignment when diagnosing behavior. `TUTOR_AGENT_MODE` controls entry and shadow, `TUTOR_AGENT_MODEL` controls calls and `TUTOR_AGENT_POLICY` supplies the initial assignment. `TUTOR_AGENT_PLACEMENT` chooses the warm-up, placement first or neither. `TUTOR_AGENT_MAP` chooses the ordered or the open learning map. A visible bubble does not establish that a model ran.
- Use synthetic data for development. Keep secrets and raw learner messages private. Do not run billable model batches, change study assignments, reset progress or deploy without authorization for that operation.

## Development and handoff

- Backend from `backend/` uses `../venv/Scripts/python.exe -m pytest -q tests/`. Frontend from `frontend/` uses `npm test` and `npm run build`. Start with the smallest relevant check.
- Path-specific guidance lives in `.claude/rules/` for backend, frontend, teaching, question bank and research. Teach new conventions there or update the relevant skill when its underlying interface changes.
- Report changed behavior, actual checks, failures and remaining uncertainty. Update the newest-first Chinese changelog once per coherent change with date, rationale, paths, evidence and next work. Write Group A or B for the comparison and Phase A to H for milestone steps, never the bare letter. Keep history and report tables out of this file.
