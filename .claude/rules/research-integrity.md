---
paths:
  - "backend/teaching*.py"
  - "backend/app/services/teaching/{assign,assessment,decisions,events,memory,projection,sandbox,teacher}.py"
  - "backend/app/data/teaching/*.json"
  - "backend/app/routes/study.py"
  - "backend/app/services/{study,quiz_bank,misconception_model,adaptive_research}.py"
  - "backend/{study_tool,build_quiz_bank,lab_tool}.py"
  - "backend/tests/test_teaching_{assignment,eval,isolation,record}.py"
  - "docs/tutor-agent/evaluation/**/*.md"
  - "docs/tutor-agent/TA*.md"
---

# Evidence and experimental validity

- Use synthetic learners and isolated databases for development. Respect consent, scope, withdrawal and pseudonymization for authorized research. Exclude credentials, real identifiers and raw typed questions from commits, fixtures, persistent prompts, reports and logs.
- Match board, goal, error, step and assistance history across Group A/B comparisons. Keep verified grading, disclosure and assessment eligibility shared. Record assigned policy separately from actual delivery. Separate shadow proposals, stand-ins, live calls, blocked output and rule fallback. Verify Group A never calls the model for teaching.
- Reconstruct decisions at their original sequence. Do not leak future attempts, hidden answers, another learner's evidence or held-out labels into model input. Keep blind keys separate from instructor sheets.
- A fake model tests plumbing. Scripted next steps test reachability. Real model transcripts support output review. A learning claim needs independent learner evidence with appropriate comparison and uncertainty. Report missing follow-up separately from failure.
- For an authorized study, preserve frozen materials and versions. Do not rebuild a live quiz bank, change assignments, withdraw learners or export personal data as a side effect of QA.
- The classroom study needs these switches together in `backend/.env`. `STUDY_ENABLED=true`, `MISCONCEPTION_MODE=ab`, `MISCONCEPTION_CHANNELS=tutor`, `QUESTION_SOURCE=authored`, `MISCONCEPTION_TAGS=reviewed` (once the teacher labels are imported), `NPC_ENABLED=false`, `ADAPTIVE_LAB_ENABLED=false` and an empty `UNLOCK_ALL_UNITS_FOR`. `backend/app/config.py` explains each one. The study closes the Tutor Agent. Learners get the legacy tutor, and the groups differ only in whether it knows their misconceptions.
