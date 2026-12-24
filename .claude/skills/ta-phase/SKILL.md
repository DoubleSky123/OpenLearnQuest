---
name: ta-phase
description: Plan, implement or review a specified Tutor Agent milestone from its development document. Use for cross-module milestones, not small fixes.
argument-hint: "[TA version] [phase or range] [plan, implement or review]"
---

Work on the requested scope in `$ARGUMENTS`. The main session owns integration, user updates and the final assessment.

1. **Scope.** Read the requested section in `docs/tutor-agent/TA<version>.md` and the relevant latest handoff. Check the working tree, including new files. Use the project's current implementation as the starting point. If the brief is absent, report the missing specification rather than guessing its acceptance criteria. For plan or review, stay read-only. If the request is ambiguous about implementation, start with a plan.
2. **Define done.** Name the learner-visible outcome, one failure case, owners, public contract and cheapest meaningful check. TA6.6 section 8 gives the exit checks for Phases A–H. Phase A audits the five-unit, twelve-operation bank, prerequisite evidence and follow-ups. List missing and unreviewed mappings. Do not certify a teacher review or implement Phase B during Phase A.
3. **Assign only useful work.** Keep one-file tasks in the parent. For ambiguous boundaries consult `lead-architect`. For evidence or pedagogy select `ai-researcher` or `learning-scientist`. Give each selected subagent the target, specific paths, assumptions, expected result and stop condition. Do not pass the whole history. If delegation is unavailable, work sequentially and identify self-review.
4. **Implement only when requested.** Split `backend-engineer` and `frontend-engineer` only after agreeing on a contract and disjoint files. One owner per path, including generated fixtures. The parent reconciles changes, runs integration checks and writes shared documentation. If a check fails twice for the same reason, isolate the cause before retrying.
5. **Verify the experience.** Pick the affected cases from `/teaching-evaluation`. Give a replay or public view to `student-simulator` for UX risks, and the claim plus evidence to `research-qa` for study risks. Use the smallest relevant subset. No automatic paid batch, deployment or study operations.
6. **Handoff.** Report the exit criterion, actual results, remaining gaps and next dependency. For a range, continue through requested phases whose prerequisites are met. Stop at the requested boundary. Record completed changes once in `CHANGELOG.md`. Keep research and release readiness separate from phase completion.
