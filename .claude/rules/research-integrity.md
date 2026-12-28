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

# Research

- Use synthetic learners and isolated data. Keep consent, withdrawal and pseudonymization intact. Exclude credentials, identifiers and raw learner questions from artifacts, logs and commits.
- For comparisons, match board, step, goal, error and help. Keep grading and eligibility shared. Record assignment separately from what ran and what was seen. Distinguish rules, stand-in, recorded, shadow, live and fallback. Group A uses no teaching model.
- Use only evidence available to that learner at decision time. Protect answers, held-out labels and blind keys. Scripted success proves a path is reachable. Learning claims require independent evidence. Missing follow-up is unknown.
- Preserve frozen materials and assignments. No live bank changes or personal exports during QA. The classroom study uses the legacy tutor. Its settings are `STUDY_ENABLED=true`, `MISCONCEPTION_MODE=ab`, `MISCONCEPTION_CHANNELS=tutor`, `QUESTION_SOURCE=authored`, `MISCONCEPTION_TAGS=reviewed` after label import, `NPC_ENABLED=false`, `ADAPTIVE_LAB_ENABLED=false` and empty `UNLOCK_ALL_UNITS_FOR`.
