---
paths:
  - "frontend/src/**/*"
  - "frontend/package.json"
---

# React

- `App.jsx` owns account changes. Use `teachingApi.js` and the server’s public view. Clear prior accounts, reject older revisions and preserve request identity on retry. A 401 means signed out.
- Lesson flow runs through `LessonEntry`, `LessonSession`, `LessonBoards` and `GameMira`. Keep help recoverable, accessible by keyboard and recorded once. Respect reduced motion and dialog focus.
- Show map screens when status supplies a map. Preserve confirmation in `useOpenRun`. Back and refresh only read. `follow.js` lets a learner continue while waiting. Use `ScreenBoundary` for independent screens.
- Verify the affected interaction or run one matching Vitest file from `frontend/`. Check narrow screens for layout changes. For a public payload change, regenerate only affected fixtures with the backend exporter and inspect both consumers. Never edit generated views by hand.
