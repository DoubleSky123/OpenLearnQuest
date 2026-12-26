---
paths:
  - "frontend/src/**/*"
  - "frontend/package.json"
---

# React and the learning journey

- `App.jsx` controls screens and account transitions. Vite calls the API directly via `VITE_API_URL`. Keep the lesson flow in `components/teaching/` and `services/teachingApi.js`. The mock UI, teacher demo and competitive session are separate surfaces.
- Follow `LessonEntry` → `LessonSession` → `LessonBoards` / `GameMira`. Render the server's public view. Preserve pending, retry and resume through `useTeachingRun` and `runState.js`. Discard older revisions. Clear the previous learner's view on account changes.
- The TA6.6 screens (`LearningMap`, `PlacementSession`, `LearningProfile`, `learning.css`) appear only while `/status` names a `map`. Every sentence about the learner is the server's. `useOpenRun` opens a unit, shows the server's question before work closes and resends the same request after a failure. `services/teachingNav.js` keeps Back and refresh, which read and never open anything. Put a screen that loads on its own inside `shared/ScreenBoundary`, and read a 401 as signed out, never as closed.
- Keep Mira visible during a lesson. Let short bubbles fade, allow reopening the message and show the input on interaction. Preserve actionable controls, keyboard access, reduced motion, focus after transitions and the animation dialog's focus trap. Repeated renders must not duplicate praise or help events.
- Test changed behavior from `frontend/` with `npm test -- src/components/teaching` or a narrower test file. Run `npx --no-install eslint` on edited JS/JSX and `npm run build` for integration. Check desktop and narrow screens for overlapping bubbles, controls and boards. Distinguish browser observation from fixture tests.
- Regenerate `lessonViews.fixtures.json` from `backend/export_lesson_views.py` and `ta66Views.fixtures.json` from `backend/export_placement_views.py` for contract changes. Coordinate a single owner. Check `backend/tests/test_lesson_view_fixtures.py`. Do not hand-edit the generated views.
