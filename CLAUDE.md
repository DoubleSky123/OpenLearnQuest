# OpenLearnQuest — CLAUDE.md

## Project Overview

AI-driven linked-list learning game. Students answer questions (fill-in-the-blank, find-the-bug, ordering) about linked-list operations. An adaptive engine adjusts question type and difficulty based on mastery and emotional state.

## Change Log (`CHANGELOG.md`)

`CHANGELOG.md` at the repo root records every change (code, content, research, docs), newest first, in plain language.
- At the start of a session, read its latest entries before doing anything else.
- After each change, add an entry at the top: date, what changed, why, where, and what's left.
- Local-only files under `docs/` are recorded by path.

## Tech Stack

- **Backend**: FastAPI + SQLAlchemy (PostgreSQL) + Alembic migrations + Anthropic SDK
- **Frontend**: React 19 + Vite + Tailwind CSS (no router — state-machine navigation)
- **AI**: Claude Haiku 5.5 (`claude-haiku-5-5`, since 2026-10-27) for question generation, tutor chat (ReAct loop with tool use), chat emotion inference and memory summaries. One constant: `anthropic_client.MODEL`. Haiku 5.5 thinks by default (`effort` per purpose in `anthropic_client.EFFORT`, thinking counts toward `max_tokens` → `THINKING_HEADROOM`), rejects `temperature`/`top_p`/`top_k` and assistant prefill, can start a response with thinking blocks (read replies with `anthropic_client.text_of()`, never `content[0].text`) and can decline (`stop_reason: "refusal"` → `RefusedError`, not retried). `tests/test_model_contract.py` pins all of it.

## Dev Environment

### Prerequisites
- Python venv at `d:/openLearnquest/venv/`
- PostgreSQL running locally (`openlearnquest` database)
- Node.js for frontend

### Start Backend
```bash
cd backend
d:/openLearnquest/venv/Scripts/uvicorn main:app --reload --port 8001
```

### Start Frontend
```bash
cd frontend
npm run dev        # runs on http://localhost:5173
```

### Environment Files
- `backend/.env` — DB URL, secret key, Anthropic API key, admin key; optional `MISCONCEPTION_MODE`, `MISCONCEPTION_CHANNELS`, `MISCONCEPTION_TAGS`, `QUESTION_SOURCE`, `NPC_ENABLED`, `ADAPTIVE_LAB_ENABLED` / `ADAPTIVE_LAB_TEACH` / `ADAPTIVE_LAB_PILOT`, `STUDY_ENABLED` / `STUDY_DESIGN` / `STUDY_TESTS` (all below) and `UNLOCK_ALL_UNITS_FOR` (testing only: comma-separated account emails that see every unit unlocked; progress stays real, a warning is logged at startup)
- `frontend/.env` — `VITE_API_URL=http://localhost:8001`

**Note**: Port 8000 may be occupied by another project. Always use `--port 8001` for this backend.

### Reset User Data
```bash
d:/openLearnquest/venv/Scripts/python.exe backend/clear_user_data.py --apply
```

### Refill Question Pool
```bash
cd backend
d:/openLearnquest/venv/Scripts/python.exe refill_pool.py --ops all   # scope with --ops/--types/--intra — full run costs many Haiku calls
```
Serving also self-heals: when a (operation, type, intra) combo drops to the low-water mark, a background thread tops it up. Pool-empty serving falls back to live generation (warning logged). `fill_blank` is never pooled (static, instant). **`QUESTION_SOURCE=authored`** (study setting; default `any`) skips the pool AND live generation: find_bug/ordering come from authored content only (`_BUGS`: 3 bugs per op; TEMPLATES: 3 ordering distractors per op), so every option a student can pick is one a teacher can label. A struggling student sees repeats sooner. An unknown value refuses to start.

**Pool staleness rule**: pool payloads embed TEMPLATES content (pseudocode) at generation time. After editing an operation's TEMPLATES pseudocode, regenerate its pool rows: `refill_pool.py --ops <op> --purge`. (Step hints are put back from TEMPLATES on every served copy, so a hint edit needs no purge.) Until you do, `question_pool.is_current` refuses to serve rows whose pseudocode no longer matches the template (and doesn't count them toward the low-water mark, so self-heal replaces them), and `_sanitize` runs the item harness on every served copy (drops wrong fixes that are actually correct, unusable distractors; recomputes `validOrders`). Rows are never edited (their payload; after changing the `content_hash` formula, `refill_pool.py --rehash` recomputes the key for free, or old rows stop deduplicating).

### Item harness — is the question worth asking? (`pseudo_exec.py`, `item_quality.py`)
The tutor harness guards the tutor's OUTPUT; this guards the INPUT. Every rule is decided by RUNNING the pseudocode (`pseudo_exec`: explicit heap, C semantics, outcomes `ok` / `compile_error` / `runtime_error`, leaks and dangling nodes, sortList must halve), never by a model:
- **R1** a fill_blank blank is a SEMANTIC slot (which pointer / node / condition). Never a fresh variable's name (`___ = head` → curr/temp/prev: any name works — the alpha-rename test), a field name, a function name or the payload.
- **R2** exactly one option is correct on every board (`curr.next.next` IS `temp.next` when temp == curr.next).
- **R3** no distractor can be ruled out by reading: it must fail by crashing or building the wrong list, not by naming a variable/field/function the program doesn't have (`.val`, `makeNode`, `newNode` in reverseList).
- Ordering: `validOrders` are COMPUTED (every permutation run; a step after an unconditional return doesn't count); a distractor must not be able to take any step's place in any order (the board has exactly n slots).
- Serve time: the generators re-check on the board the student actually sees — distractors that happen to work there are dropped, a find_bug board is re-rolled until the bug is visible (detectCycle boards are cyclic half the time).
- Gate: `tests/test_item_quality.py` (every authored item in `_BLANKS` / `_BUGS` / TEMPLATES `distractors`). AI find_bug/ordering output goes through the same checks in `question_registry` before it can enter the pool.
- Review: `python item_report.py [--all] [--ops <op>] [--pool]` prints what every option DOES when run — the teacher-readable review. `--pool` audits pool rows read-only.

When authoring content: answers blank their FIRST occurrence in the step (str.replace contract); order `w` strongest-first (intra 1 shows only `w[0]`); `None` = this set never blanks that step; TEMPLATES `crux` lists the steps blanked first when only a few are. TEMPLATES `step_hints` are QUESTIONS that never name what fills their step's blank: a hint shows while the blank is open (the tutor's opening message, under the line after a wrong pick, the ordering board's hint, find_bug's fix phase), and "start at the head" for `curr = ___;` was the answer (`tests/test_step_hints.py`).

### Misconception diagnosis & remediation (`misconceptions.py`, `misconception_model.py`)
Design: `docs/designs/misconception-adaptivity-and-teachable-npc.md`; build plan: `docs/designs/misconception-npc-implementation.md` (local, gitignored).
- **Catalog** (`misconceptions.CATALOG`, 24 entries): each misconception = what a student holding it WRITES — a canonical mutant of the template per operation (`replace`/`swap`/`delete`; extra forms after the first). An option is tagged m iff its program's **behaviour fingerprint** (outcome, fault, final list, leaks, dangling, on every harness board) equals m's mutant. Execution decides, never a model; ~60% of authored wrong options are tagged, the rest are untagged (no evidence). `belief`/`correction` are student-facing prose with **no code** (they are the classmate's explanation choices too). Two misconceptions with the same fingerprint on an op are indistinguishable from an answer — the test fails; drop one (`curr = head.next` on the position ops IS stop-on-target).
- **Evidence is server-side**: every served item is upserted into `served_items` with its tags (`_generate_with_fallback` is the single exit). A wrong pick (`POST /api/progress/mistakes` + `pick_line`/`pick_option`, or parsed from `your_answer`) is tagged by looking the item up — never trust a client tag; one question counts once per misconception (`uq_misconception_events_once`; `_write_evidence` locks the state row with `SELECT ... FOR UPDATE` BEFORE checking "already counted?", so two quick picks neither double-count nor lose an update — misconceptions are locked in sorted order). The client prefetches, so not every served row was seen: `/next` with `prefetched` records without serving, and `misconception_eval` counts only items with an attempt or a board mistake. A finished question writes `avoided` for every offered m not picked. Per-misconception BKT-style update with fixed constants; **active** needs p ≥ 0.6 AND picks on 2 different questions; **resolved** needs clean answers on TARGETED items on 2 different ops (twice on the one op for single-op misconceptions).
- **Remediation** (`plan_next`: stuck → **remediate** → review → practice): an active m that applies to an op in play in the unit and can be targeted without a live model call (authored item, or a tagged pool row this student hasn't done — `question_pool.can_serve_targeted` applies serve()'s filters); prefers an op where the student hasn't shown it (transfer); never twice in a row. Targeted authored items force the m option in and may leave the difficulty knob's list length so the misconception is visibly wrong on the board (`_board_sizes`). No target available → plain practice, logged as `shadow_plan.unmet`. `remediate` counts as practice for mastery; the server accepts it only for an item it targeted.
- **`MISCONCEPTION_MODE`** (config/.env): `off` (default — nothing recorded), `shadow` (record + diagnose + log what remediation would do; serving unchanged), `ab` (stable hash: half the students are treated), `on`. **`MISCONCEPTION_CHANNELS`** (default `tutor,remediation,feedback`) is what a treated student gets — `misconception_model.targeting(user_id, channel)`; a study that varies only what the tutor knows sets `tutor`.
- **Execution tags behaviour, not belief** (offline check `docs/diagnosis-check-2026-11-18/`: two beliefs can behave alike on every board, one belief written two ways can behave differently; a same-line/same-statement "form" filter fixed many wrong tags but dropped right ones, so it is not a gate). A **teacher label per edit** — (operation, line, the line as it now reads), or a distractor's text — in `app/data/misconception_labels.json` overrides execution (`misconceptions.label_for`); **`MISCONCEPTION_TAGS=reviewed`** keeps only labelled tags (study setting). Labels come from `python misconception_labels_sheet.py blind|review|import|compare` (Excel out, labels in; `blind` hides both automatic answers so the teacher can grade them). Authored content = 239 distinct edits; the AI pool adds ~450 more, so a study sets `QUESTION_SOURCE=authored` (or serves a frozen, labelled pool slice — not built).
- **Tutor channel**: `[MISCONCEPTION EVIDENCE]` (`tutor_evidence` + `tutor_note`) goes into the first-turn context AND every refresh (before the video nudge and phase note): this question's misconception picks (belief prose; not what the pick did on their board: since 2026-12-20 every student's tutor gets that, `[WHAT THEIR ANSWER DOES]`, so the arms differ only by the diagnosis) and how often the same belief showed on earlier questions, plus up to 3 unresolved earlier beliefs that apply to this op. Never the `correction` (that is the answer in plain English). Every recorded turn stores `tutor_turns.misconception_context` = {arm, sent, items}; control turns store what WOULD have been sent (manipulation check + dose). The analysis card's "What your choice did" is the `feedback` channel.
- **AI**: a targeted spec (`QuestionSpec.target_misconception`) aims the find_bug/ordering prompt at the mutant's line; **R4** in the validators rejects output that does not show m when run. Pool rows carry `misconception_id` (set on insert by execution); `serve(..., misconception=m)`; `refill_pool.py --tag-existing` (free) / `--misconceptions gaps` (Haiku); `/gen-check --targeted gaps` measures R4 first.
- Tools: `python misconception_report.py [--all] [--ops <op>]` (tag coverage, labelled edits, gaps, untagged candidates — the teacher's review), `python misconception_labels_sheet.py` (teacher labels), `python misconception_llm_check.py` (an LLM guessing the misconception vs execution tags; ~130 Haiku calls), `python -m app.analytics.misconception_eval` (recurrence by arm, resolution, shadow plans). Tests: `test_misconceptions.py`, `test_misconception_model.py`, `test_targeted_generation.py`, `test_misconception_study.py` (labels, channels, tutor evidence).

### Teach Quinn — the teachable classmate (`npc_agent.py`, `routes/npc.py`, `TeachSession.jsx`)
An **elective**, not a unit: always open from the unit path (dashed card after the 5 units), never needed for mastery or the city. Behind `NPC_ENABLED` (config/.env, default off — it shows students a new screen). Hybrid NPC (ESS level E3): **everything Quinn knows is code state**, the model only words Quinn's replies and (free text) translates an explanation into an edit.
- **A case** = one operation + 1–2 misconceptions Quinn holds; Quinn's program = template + those canonical mutants (`program_for`). Drawn at random from the operations the student has **learned** (`best_perfect_type >= 2`, a zero-error find_bug pass); none yet → unit 1's ops, and the student is told so. Recent (op, misconception) pairs are avoided; after a first solved case, 35% get a second misconception — only a `compatible` one (different lines, not `related`, and each one VISIBLY changes behaviour: `stop-on-target` hides `forget-free` on removeAtTail, so they are never paired).
- **Tests**: the student builds boards inside the operation's precondition (`board_spec` — not the generator's minNodes: sortList's base case lives on 0/1-node lists). The template is correct on every buildable board and the harness boards (the "hidden tests") are buildable, both pinned by tests. Explaining needs a currently failing test of the student's own.
- **Explanations**: choice cards = held corrections + distractors that are true statements about something else (same op → same kind of op → same unit → any), never one `related` to a held misconception (same line on some op, or a hand-listed family in `_FAMILIES` — read every correction against every bug when the catalog grows). A held correction reverts exactly that mutant (deterministic); anything else changes nothing and the card is spent. Free text → `translate` (Haiku, JSON edit) → `adjudicate` by fingerprint: `fixed` only if it behaves exactly like "Quinn without m" on every harness board; `overfix` (two at once), `no_change`, `wrong`, `not_understood` all leave Quinn as is. After two wrong tries Quinn's voice gets its belief (`[WHAT YOU WERE THINKING]`).
- **Voice**: `voice()` — `interactive` client, 12 s, the persona never sees the correct code; the guard (`voice_ok`: `=`, braces, `.next`/`.value`, a call, `index-1`, any template line) regenerates once, then uses a fixed line. Model errors and the rate limit (8 explanations / 60 s) also fall back — Quinn never errors. Test reactions and the intro are fixed lines (no model call).
- **Coach**: computed, no model — per situation, first a way of thinking, then something concrete (the simplest buildable board that breaks the code, or the line that differs, shifted for other held deletions).
- **Evidence**: an accepted fix writes a `taught` misconception event (`record_taught`, weaker than `avoided`) when `MISCONCEPTION_MODE` records. `npc_events` keeps every test (with which held misconceptions it exposes), explanation (verdict, edit, voice/translate telemetry) and coach hint — the data for the second paper (selective flip, over-fix, break-character, test construction).
- Bump `NPC_VERSION` whenever what Quinn says or accepts changes. Tests: `test_npc.py` (fake model). Fidelity with the real model: `.claude/skills/tutor-sim/npc_sim.py` (costs Haiku calls).

### Classroom study (`study.py`, `quiz_bank.py`, `routes/study.py`, `StudyConsent.jsx`, `StudyTest.jsx`)
RQ: does the tutor knowing the student's misconception help them learn more? The only manipulation is the `tutor` channel. Behind **`STUDY_ENABLED`** (default off: nothing changes).
- **Flow**: consent (`app/data/study/consent.json`; a DRAFT until the IRB text replaces it; bumping `version` asks everyone again) → pre-test → assignment → practice → post / delayed when **`STUDY_TESTS`** opens them (`pre` → `pre,post` → `pre,post,delayed`). `App.jsx` shows the due step before home (re-checked on menu screens); the server refuses `/api/gm/session/start` with 409 while a step is due (`study.blocks_practice`). A student who **declines** plays as normal: no tests, no assignment (control tutor), never exported.
- **Assignment** is made once, when the pre-test is submitted, and STORED (`study_participants`): stratified by pre-test band (low < 50% ≤ mid < 80% ≤ high), the arm with fewer students in the band gets the next one, ties are a coin (`pg_advisory_xact_lock` serialises it). **`STUDY_DESIGN`** `between` (one arm) or `crossover` (the arm alternates by unit: targeted-first = units 1, 3, 5). In a study `misconception_model.arm()` reads the stored assignment and needs `db` (+ `operation` for the unit; the tutor route uses the SERVED item's operation, never the client's); it raises without `db`. Arms only differ under `MISCONCEPTION_MODE=ab`.
- **Tests** = "which program does this correctly?": the template + canonical mutants of 1-3 misconceptions, so every wrong option IS one misconception (verified by execution: `quiz_bank.verify`; each wrong option visibly fails on the item's board, two boards when one can't expose all — detectCycle). Forms A/B test the same 50 (operation, misconception) pairs on parallel boards (21 items each); pre and delayed on the student's form, post on the other (forms balanced across students). Option order shuffled per student; no line highlighting (it marked the right option); the client never gets `correct`/`misconception`/`code`; answers are judged on the server and saved per pick (resumable; changes counted).
- **Bank rule**: `app/data/study/quiz_items.json` is generated — after editing TEMPLATES or the catalog run `python build_quiz_bank.py` (`--check`, `--sheet x.xlsx` for the teacher's review); `test_the_shipped_bank_matches_a_fresh_build` fails until you do. Never rebuild in the middle of a study (attempts store `bank_built`).
- **Researcher**: `python study_tool.py status | withdraw <email> | export <dir>` — consented students only, pseudonyms (HMAC of the id), no chat text; `student_unit.csv` is the analysis table (arm per unit, test scores per unit, practice, tutor turns and the dose `tutor_turns_with_evidence`, misconception recurrence also counted only on item content not seen before). Admin dashboard: a Study panel (counts only, `/api/study/admin/summary`).
- **Class settings**: `STUDY_ENABLED=true`, `MISCONCEPTION_MODE=ab`, `MISCONCEPTION_CHANNELS=tutor`, `QUESTION_SOURCE=authored`, `MISCONCEPTION_TAGS=reviewed` (once the teacher labels are imported), `NPC_ENABLED=false`, `ADAPTIVE_LAB_ENABLED=false` (closed during a study anyway), `UNLOCK_ALL_UNITS_FOR=` empty. Tests: `test_study.py`, `test_quiz_bank.py`, `studyTest.test.js`.

### Starting-point lab: the AI Tutor Controller's P1-P3 (`adaptive_controller.py`, `routes/adaptive.py`, `AdaptiveLab.jsx`, `adaptive_research.py`, `lab_tool.py`, `lab_inspector.py`)
Design: `docs/designs/ai-tutor-controller-zh.md` (local; GPT-written proposal, P0 = correct facts, P1 = starting point, P2 = teaching loop, P3 = research pilot). Behind **`ADAPTIVE_LAB_ENABLED`** (default off: it shows students a new screen) and always closed while `STUDY_ENABLED` is on (it would change what one arm sees).
- **Flow**: a card on the unit path (Stress-Free) → 2 or 4 small diagram tasks (D1-D4 + one re-check D1a/D2a/D3a; "Not sure" is an answer; no feedback until the end; the student can stop) → ONE suggested first exercise, its reasons in the student's own actions (`REASONS`: never a label, score or percentage) → one trial, a harder / easier one, or an example first. Routing is the design's section-4 table as a pure function (`next_entry`, `route`); stopping early gives `basic`.
- **P2, the teaching loop** (`next_task`): after the trial, the route's practice (`Route.plan`) → the shared scenario `tail` (append 69, the blank `___ = newNode;`; skipped after an own whole tail insertion in `order`) → the transfer `unlink` (cut removeAtTail's link, no hints, no help) → a done page. A wrong pick in the scenario starts an episode (`_teach_wrong` / `_teach_probe`, the design's sections 6-7): `curr` → Q1 on a NEW list (9 → 17 → 26, `newNode = createNode(32)`: the exercise's own diagram already showed the list after creating 69, so asking about it there tests memory, not prediction) "just after creating 32, where does 26.next lead?" (32 → the creation demo, back on the original list; NULL → Q2 "now run your assignment": 32 → the move demo, NULL → straight back, "you traced both steps right"; Not sure → a one-node list). The arrow to predict is hidden, and a diagram with a hidden arrow is drawn as a plain row of nodes with their `next` (`LabBoard`): grouping a node as "not in the list" answered the question. `head` → what moving head does. After a demo the student changes the arrow on the diagram (`repair`), then is back on THEIR blank with their earlier picks shown. Wrong again after help: name the arrow in code (`edgeName`), then the finished program (`linked`). **At most 2 questions per episode**, kept across retries; a prediction is never a mistake on the exercise. **"I'll fix it myself"** (on a question, a demo, a diagram step) ends automatic help until they press **"Show me one step"** (the demo for their last pick). A missed transfer → an example on another list → a NEW list with two 65s (`unlink2`: nodes are picked by id, the two 65s are labelled 65 B / 65 C by `node_label` and `LabBoard`). `finished_tasks` records how each exercise went: `independent` (first try, no help, never answered before) / `corrected` (solved with no help after an earlier try: the scenario after two right predictions or after "I'll fix it myself", or an exercise answered in an earlier plan or run) / `assisted` (any demo, example, diagram step, or a hint on the result page: **a hint counts as help** (decided 2026-12-21), and every practice exercise shows one after a wrong answer, so a retry after a wrong answer is `assisted`) / `missed` + the re-check (`after_example`) / `skipped`. Attempts and help are kept per exercise in `exposure`, which survives choosing another suggestion, redo and restart: re-choosing an exercise after its example is still `assisted`, and an exercise answered before is never `independent` again. After "I'll fix it myself" a wrong answer shows no hint either. The done page lists the exercises in the order tried (including `fix`, head_bug's follow-up), each said apart (practice vs the new problem), never one grade. Every controller line is in `SAY` (facts about the board, never the token). Bump `POLICY_VERSION` (now `p3-demo-2026-12-21.1`) when teaching, routing or anything shown changes, then refreeze (P3 below).
- **Everything is code**: the lesson bank (`adaptive_lessons.TASKS`, boards built by `adaptive_boards.board` = `pseudo_exec` on the given prefix) judges on the server; `public_view` never sends an answer key; no model call. `adaptive_help.clarify` (a model call that classifies a student's question) is NOT wired (a pilot's behaviour must not depend on a model). The scenario is the lab's own exercise, not the main game's: bringing the episode into AgenticSession is later work.
- **Own evidence, never course data**: `adaptive_practice` (one server-owned state per student, `revision` = compare-and-set) and `adaptive_events` (every accepted move: task, skill K1-K4, choice, server-judged outcome, trial detail: which suggestion, attempt, first try (false after an earlier try or help on the same exercise), example seen, `helped_before`, `how`; the episode: trial number, errors, asked, q1/q2, hypothesis (create / move / head / slip), declined, helped, phase probe/aside; what came next and why is the event's `decision`, see P3; `policy` = `POLICY_VERSION`). A resend of any landed move (`event_id`, unique per student) changes nothing; a move from an old page is 409. The lab never reads or writes mastery, attempts, XP, misconceptions or the study: skipping, resuming or changing the suggestion cannot change old progress, and a trial unlocks nothing (`test_adaptive_lab.py` snapshots every other table around a whole session).
- **P3, the research pilot** (`adaptive_research.py`, `lab_tool.py`): **`ADAPTIVE_LAB_PILOT`** (default off) = the lab asks for its OWN consent first (`app/data/adaptive/consent.json`, not the classroom study's; a DRAFT until the IRB text replaces it; bumping `version` asks everyone again; a student who declines still uses the lab and is never exported; `/act` is 409 until answered) and the server refuses to start on code that is not frozen (`pilot_startup_check`, called from both `main.py`s). **Frozen** = `app/data/adaptive/frozen.json` lists (policy, bank, trace): `bank` = a hash of every task, `trace` = a hash of what the controller does on every entry path, the teaching scripts (`SCRIPTS`) and 300 seeded random students per teaching mode (`golden_trace`). **After ANY lab change** (a `SAY` line, a task, a rule): bump `POLICY_VERSION`, then `python lab_tool.py freeze` (`test_the_lab_is_the_frozen_version` fails until you do; `freeze` refuses a policy already frozen with other content; never during a pilot). Every event also stores `bank`, `purpose` (entry / practice / probe / aside / transfer / support / navigate: a prediction or the transfer is never practice), `decision` = {act, rule, basis, teach} (`ACTS`; `RULES`, each with a plain description; `basis` = the inputs the rule read), `shown` (what the screen then showed: screen, actions, task, message key, the result), `view_ms` (how long the previous screen was up, client-sent, capped at a day) and `base_state` (the state before the move, only on a student's first move under a new (policy, bank)). `replay` rebuilds every state from the logged moves and compares each logged field (`lab_tool.py check`, which also compares the stored state); `reconstruct` turns a log into practice / tests / episodes (trigger, the steps as act:rule, questions, demos and how long each was watched, declined, how it ended, whether the next transfer was right first try). **`ADAPTIVE_LAB_TEACH=shadow`** shows a wrong scenario pick or a missed transfer only as a result (retry / example) and logs what the episode WOULD have done (`teach.shadow` / `transfer.missed.shadow`, `basis.would`), so the rules can be checked before they teach; `on` (default) teaches; an unknown value refuses to start. No comparison arms yet (they wait for the professor). Export: `lab_tool.py export <dir>` (consented, not withdrawn; pseudonyms = HMAC with a `lab:` prefix, so they never match the study's; no ids or emails; `episodes.csv` is the analysis table).
- **Teacher view** (`lab_inspector.py`, `ControllerStudio.jsx`; only while the lab is open): the admin dashboard shows a selected student's last lab decisions in plain words (what they did, the act and rule, why, the hypothesis; `GET /api/adaptive/admin/decisions/{user_id}`, admin only, refreshed every 3 s; refused while the study or a pilot runs, and for any student who answered the pilot consent). Its "Controller demo" button replays five scripted students, or the teacher's own answers with undo, through the real controller (`POST /api/adaptive/admin/preview`: synthetic moves only, at most 100, nothing read or written, teaching always `on`). `npm run demo:tutor` from the repo root builds the same page alone (`vite build --mode tutor-demo` → `frontend/dist-tutor-demo`) and serves it from `backend/lab_demo.py` on http://127.0.0.1:8013 (loopback only; no account, database or model). The teacher payload never goes to the student's `/current` or `/act`. The five students in `ControllerStudio.jsx` are move scripts that no test runs: after a lab change, step each one to the done page.
- Tests: `test_adaptive_lab.py` (all 2,187 answer combinations against the table written out independently, the acceptance scripts of P1 and P2, at most two questions over 400 random students, every route's way to the scenario and the transfer, answer keys and demo captions checked by running the code — walks compared by node, so on 30 → 65 → 65 the arrow that keeps the wrong 65 is wrong — the routes: a resent pick after the question appeared counts once, an old page is 409, no course table changes, help kept across re-choosing, head insertion's find and fix both in the summary, the teacher view read-only and identical to what the student saw, never during the study or a pilot); `test_adaptive_pilot.py` (the frozen check catches a changed line or task, every move names a rule and every rule is reachable, an episode reads back from its log, shadow teaching never teaches, consent first, the DB log replays to the stored state across a version boundary, the export holds consented students only).

**Fill-in board step oracle**: the fill-in board draws the list after each solved line with `fillBlankSteps.computeStepStates` (heap with stable node ids: created / unlinked / freed are different events, a created node is outside the list until a line links it) and the tutor gets that same picture as "Current state". `frontend/src/services/fillBlankSteps.fixtures.json` = the executor's heap after every line on every harness board (`backend/export_step_fixtures.py`); `fillBlankSteps.test.js` holds every step to it. After editing TEMPLATES of those 8 ops, re-run the export (`test_step_fixtures.py` fails until you do).

**Heap fixtures rule** (the Memory City prototype, `frontend/src/prototype/`): `frontend/src/prototype/fixtures.json` is generated from TEMPLATES/_BLANKS/_BUGS for the ops in `PHASE0_OPS` and is both the prototype's content and the interpreter's test oracle. After editing those ops' content, from `backend/` run `d:/openLearnquest/venv/Scripts/python.exe export_heap_fixtures.py` — `test_heap_fixtures_match_current_templates` fails until you do. Design + decisions: `docs/designs/memory-city.md` (local, gitignored).

### Run Migrations
```bash
cd backend
d:/openLearnquest/venv/Scripts/alembic upgrade head
```

### Run Tests
```bash
cd backend
d:/openLearnquest/venv/Scripts/python.exe -m pytest tests/ -q
```
In-memory SQLite fixtures (no Postgres needed); covers the deterministic core: `ll_executor`, the item harness (`test_item_quality.py`: every authored question passes R1–R3), the misconception catalog / diagnosis / remediation (`test_misconceptions.py`, `test_misconception_model.py`, `test_targeted_generation.py`), Teach Quinn (`test_npc.py`), the curriculum (`test_curriculum.py`), mastery/unlock rules, recording races (`test_recording_races.py`: a resend that got past the check, a failure halfway, a duplicate pick, two first inserts of one state row — SQLite has no row locks, so the real lock was checked once with concurrent threads on Postgres), `select_spec`, `error_analyzer`, the ZPD controller contract, scaffold clamp + closed-loop telemetry, and the tutor stream route end to end with a fake Claude client (`test_tutor_harness.py`: retry / partial / generic error / rate limit / `tutor_turns`). `scaffold_level` from the client is clamped server-side (`game_master.clamp_scaffold`) — never trust client-computed telemetry.

Frontend (Vitest, node environment — the fill-in board's steps against the executor (`fillBlankSteps.test.js`), the Memory City heap interpreter, the home city's traffic, the final hint, the tutor's opening messages, the second-mistake push (`pushGate.test.js`) and the study test screen's helpers):
```bash
cd frontend
npm test
```
Parity of `heapInterpreter.runProgram` against `goalPattern` (computed by `ll_executor`), plus every wrong line the Phase 0 content can show (compile_error / runtime_error / ok, never "unsupported"). Data comes from `frontend/src/prototype/fixtures.json`. `city/traffic.test.js`: no rear-ending, never two directions inside one crossroads, nobody stuck, cars wait at red. `services/finalHint.test.js`: the final hint comes after the animation (1st mistake) and the tutor (2nd), never for experts, shows one step's answer per question type, and chat-only "I don't know" never counts toward it.

## Architecture

### Backend Structure
```
backend/
  main.py                     # uvicorn entry point (run from backend/)
  app/
    routes/                   # FastAPI routers (all prefixed /api/*)
      auth.py                 # /api/auth — register, login, me
      game_master.py          # /api/gm  — session start/next/hint/mastery
      progress.py             # /api/progress — XP, mistakes, leaderboard
      tutor.py                # /api/ai/tutor — ReAct tutor (non-streaming + streaming)
      emotion.py              # /api/emotion — behavioral + self-report
      admin.py                # /api/admin — admin dashboard
      city.py                 # /api/city — the student's home city (GET state, POST /place)
      npc.py                  # /api/npc — Teach Quinn (status, case, test, explain, coach)
      study.py                # /api/study — the classroom study (status, consent, tests, admin summary)
      adaptive.py             # /api/adaptive — the starting-point lab (status, current, act, consent; admin: preview, decisions)
    services/
      game_master.py          # orchestrates the multi-agent loop
      claude_service.py       # calls Claude API, retries, fallback
      question_registry.py    # per-type prompt builders + validators
      question_spec.py        # maps type_unlocked + emotion → QuestionSpec
      static_questions.py     # TEMPLATES dict: correct pseudocode for all 12 ops; _BLANKS / _BUGS content
      question_pool.py        # class-shared pool: serving (is_current, _sanitize), dedup, self-heal refill
      curriculum.py           # the 5 teaching units, mastery rules, transfer probe, next op in a unit
      pseudo_exec.py          # item-harness oracle: runs student-visible pseudocode on a heap
      answer_run.py           # the tutor's account of a wrong answer: run on the student's board, step by step
      adaptive_controller.py  # starting-point lab: routing table, suggestions, the teaching episode, decisions + rules (AI Tutor Controller P1-P3)
      adaptive_lessons.py     # the lab's hand-reviewed tasks (D1-D4, trials, demos, P2 probes / asides / transfer)
      adaptive_boards.py      # the lab's diagrams: pseudo_exec on a trusted prefix, node ids kept
      adaptive_research.py    # the lab's pilot: frozen versions, replay, reconstruction from logs, its own consent (P3)
      lab_inspector.py        # the lab's teacher view: decisions in plain words (dashboard + demo), synthetic replay
      item_quality.py         # item harness rules R1-R3 + serve-time board checks
      misconceptions.py       # misconception catalog: canonical mutants + execution fingerprints + tagging
      misconception_model.py  # served-item tags, evidence (picked/avoided), per-misconception diagnosis
      npc_agent.py            # Teach Quinn: case state, test boards, explanation adjudication, voice guard, coach
      study.py                # the classroom study: consent, tests, stored stratified assignment, arm per unit
      quiz_bank.py            # the study's tests: built from the misconception catalog, verified by execution
      emotion_agent.py        # behavioral signal → emotion label
      tutor_agent.py          # ReAct Socratic tutor (see Tutor Agent section)
      tutor_memory.py         # tutor memory: persistence + view compaction + episodic recall
      tutor_telemetry.py      # tutor_turns writes + per-student rate limit (see Classroom Harness)
      anthropic_client.py     # the only place Anthropic clients are built (timeout profiles)
      error_analyzer.py       # structured error diagnosis
      ll_executor.py          # simulates linked-list ops for goalPattern
      concept_graph.py        # concept dependency graph per operation
      city.py                 # home city: buildings earned from mastery, placement on lots
    analytics/                # offline evaluators: difficulty_eval.py, misconception_eval.py
    models/                   # SQLAlchemy ORM models
    schemas/                  # Pydantic request/response schemas
```

### Frontend Structure
```
frontend/src/
  App.jsx                     # state-machine router (no react-router); home = lazy 3D city
  city/                       # 3D home city (React Three Fiber, Kenney CC0 models in city/models/)
    CityHome.jsx              # home page: HUD, backpack, placement flow, "Enter the school"
    HomeScene.jsx             # school, roads, empty lots, earned buildings
    CityCanvas.jsx            # shared canvas: sky/lights, orbit + reset, quality, DOM labels, GL-failure fallback
    homeLayout.js             # lot positions (must match backend LOT_COUNT), lake, mountains, camera, labels
    HomeNature.jsx            # mountains, lake + campsite, instanced forests/meadows, birds (layout: countryside.js)
    HomeTraffic.jsx           # cars + traffic lights, driven by traffic.js (pure, unit-tested)
    Instanced.jsx             # one Kenney model drawn many times (forests, roads) as instanced meshes
  contexts/
    AuthContext.jsx            # user auth state + login/register/logout
    EmotionContext.jsx         # current emotion state
  hooks/
    useScaffold.js            # scaffold level + final-hint timing (see Scaffold orchestrator)
  services/
    api.js                    # all fetch calls — authApi, gameMasterApi, etc.
    adaptiveEngine.js         # client-side emotion + difficulty helpers
    finalHint.js              # final-hint content from the question data (never the model)
    tutorOpener.js            # the boards' tutor state + board picture + the wrong answer to run, the opening turn (key, message), fallback greeting, tutorReference (pure; node runs it too)
  components/
    UnitPath.jsx              # the learning path: 5 units in teaching order (replaced the 12-card skill tree) + the Teach Quinn elective card
    AdaptiveLab.jsx           # the starting-point lab: entry tasks, suggestion, the tail episode, transfer, summary (LabBoard.jsx: click a node / change one arrow)
    ControllerStudio.jsx      # the lab's teacher demo (scripted students + decision panel) and the dashboard's live decisions
    ExecutionSnapshot.jsx     # the fill-in board's list after the solved lines (head chain + nodes outside it)
    TeachSession.jsx          # Teach Quinn: Quinn's code, test builder, tests, explanation cards / free text, coach
    StudyConsent.jsx          # the study's consent screen (+ optional background questions)
    StudyTest.jsx             # a study test: one question at a time, no tutor/hints/feedback, saved per pick
    AgenticSession.jsx        # main game loop (prefetch, timing, question flow)
    LinkedListHintAnimation.jsx  # always-visible animation hint modal (CSS transitions)
    FillBlankBoard.jsx        # fill-in-the-blank question UI
    FindBugBoard.jsx          # find-the-bug question UI
    AssemblyArea.jsx          # ordering question UI (drag/drop)
    FinalHintCard.jsx         # level-4 final hint: the current step's answer, closed until asked
    TutorChat.jsx             # streaming tutor sidebar
    AuthPage.jsx              # login + register form
    AdminDashboard.jsx        # admin view
```

## Home City (`city/`, `services/city.py`)

Home is the student's 3D city: the school plus 8 empty lots. **Entering the school is the unchanged learning flow** (ModuleSelector → unit path (`UnitPath`) → AgenticSession); nothing in the lesson, tutor or scaffolding depends on the city.

- **Earned is derived, never stored.** `city.BUILDINGS` maps a building to a module; it is earned when `mastery_summary` reports every curriculum unit of that module mastered (`units_mastered == total_units`). Today: all 5 singly units → Linked List Tower. Only the placement is stored (`city_buildings`, unique per user+building and per user+lot); placing an already-placed building moves it.
- `homeLayout.LOTS` index i is backend lot i — change both together (`LOT_COUNT`).
- three.js loads only in the lazy `CityHome` chunk. No WebGL, a failed chunk, or a lost GL context → home falls back to the plain ModuleSelector (`App.jsx` `cityOk`).
- Labels are DOM spans projected in `useFrame` (`city/Labels.jsx`), not drei `<Html>` (React 19 unmount errors).
- Scenery is decoration only and seeded (same land for every student). Anything placed many times goes through `Instanced.jsx` (~1,500 trees/props cost ~60 draw calls); animation (tree sway, traffic, birds) runs only on High quality — Low renders on demand.
- **Windows resolves imports case-insensitively, `.js` before `.jsx`**: a data module must not share a component's name in another case (`homeNature.js` shadowed `HomeNature.jsx` → "no default export"; hence `countryside.js`).

## Tutor Agent (`tutor_agent.py`)

The tutor uses a **ReAct (Reason + Act) loop** — Claude reasons about the student's error, optionally calls a tool, then responds.

### Tool: `lookup_resource`
When the student is stuck (error_count ≥ 2 or 3+ stalled exchanges), Claude autonomously calls `lookup_resource(concept, reason)`. The tool queries `CONCEPT_RESOURCE_LIBRARY` — a static dict of NeetCode videos organised by **concept** (not operation):

| Concept | What it covers |
|---|---|
| `pointer_assignment` | Pointer reassignment order, lost-node bugs |
| `traversal` | While-loop stop conditions, stop-before-target |
| `memory_management` | Null-out pointers, dangling references |
| `node_creation` | New node fields, initialisation |
| `list_structure` | Reverse, merge, cycle, sort patterns |

Claude decides WHEN to call the tool — this is the agentic behaviour (not a hardcoded threshold).

### Prompt design rule: stay lean, do NOT add a rule per failure
The whole tutor is **"a simple Socratic guide, plus a video when guiding stalls"**. `_TUTOR_ROLE` (shared) + a short phase paragraph is the entire prompt — keep it that way. An earlier version grew one rule per observed failure and became brittle in ways that were worse than the bugs they fixed:

- Mandating a `"Right —"` / `"Not quite —"` opener made the tutor **grade the student's questions** ("Not quite —" in reply to a question), then deflect them.
- Over-stressing "never answer with a video" stopped `lookup_resource` firing **at all** (0/4 on a stuck student), killing a deliberate feature.
- A "≤ 2 sentences" cap was the *cause* of the unreadable phrasing — everything got crammed into one clause-stacked sentence. Tighter limit, more complex output.

When behaviour is off, prefer restating the *principle* over adding a clause. Tangents are explicitly allowed: a student wandering onto "why not just use an array?" should get a real answer, not a redirect.

**The one exception is tool use.** Models reliably under-call tools from descriptive guidance, so the per-turn note in `build_api_messages()` keeps an imperative ("stop re-explaining and CALL lookup_resource on this turn"). Style guidance belongs in the system prompt; the tool policy has to be operationalised per turn, because the first-turn prompt is forgotten by turn 3. The video policy is enforced in code, not prompt wording:
- the nudge appears only once the tutor has **replied ≥ 2 times** (the proactive opener counts) and no video was shared yet — on from the first follow-up, a student who just said "I don't get it" to the opener got a bare video before any explanation;
- the nudge goes **before** the per-turn phase note in the refresh (the phase note comes last) — measured 6/6 fire when stuck vs 3/6 with the phase note last-but-one; 0/3 when the student is progressing;
- `missing_video_link()` appends a fetched video's URL when the reply leaves it out (both `chat()` and the stream route) — `TutorChat` only renders links that are in the reply text, and Haiku dropped it ~1 in 5.

### Three modes: `solving`, final hint, `reviewing`
`TutorRequest.phase` (client-sent, default `solving`; unknown values fall back to `solving` so a stale client can never unlock answer reveal) plus `final_hint` pick the prompt via `tutor_agent.system_prompt_for(phase, final_hint)`:

| | `solving` (exercise open) | final hint (open, scaffold level 4) | `reviewing` (analysis card up) |
|---|---|---|---|
| Concepts, tangents, casual chat | free | free | free |
| This exercise's answer (step order / blank token / bug line) | withheld — **including in plain English**; "first create it, then connect it, then move head" is as much a leak as the code | the answer for the **current step** may be stated (the board's `FinalHintCard` shows it too); later steps stay withheld | already on the student's screen, so explain it outright |

`AgenticSession` sets `phase='reviewing'` when the tutor is opened from the analysis card's "Ask the tutor" (the Consider follow-up). Without this the tutor answered that follow-up with "let's focus on..." — it was withholding an answer the student could already see. It sends `final_hint=true` while the level-4 final hint is available; the server honours it only with `FINAL_HINT_MIN_ERRORS` (3) board mistakes it saw — `Mistake` rows for this `question_id` and title, capped by the client's `error_count` (`routes/tutor._final_hint`) — and never in `reviewing` (`final_hint_allowed`). `reviewing` itself is honoured only once the question's attempt is recorded by the game master (`_honoured_phase`: a row with the server-derived `question_type` and the same `operation` — a legacy `/progress/.../attempts` row can't unlock it); before that the server treats it as `solving`. The final hint is refused for a question that already has an attempt (an answered question can't lend its mistakes to a new one).

The withholding principle (`_SOLVING_NOTE`, or `_FINAL_HINT_NOTE`) is restated in **every** context refresh, not just the first turn: students who kept saying "I don't know" used to get the order in plain English by turn 2–3 (diagnosis: 12/18 stuck replies leaked → 4–7/18 after; explicit "just tell me" 5/9 → 2/9). Naming the final hint gives the tutor something true to say instead of caving: keep trying, the game will show you this step.

**Verdicts are substance, not format**: give the honest read up front when the student *asserts* something, in whatever words; a student *question* just gets answered. `tests`/`tutor_sim.py` therefore assert that a verdict is PRESENT (a broad synonym list), never that it is phrased a particular way — extend the synonym list rather than constraining the prompt.

### Type-aware context
`build_context_block()` adapts its wording to the question type (passed as `question_type`): `fill_blank` → "the blank / value that belongs here", `find_bug` → "the line", `ordering` → "assembly / step order". This prevents the tutor from saying "assembly" on a fill-in-the-blank question. The proactive push (in `AgenticSession.jsx`) is an opening turn (`stuckMessage`), see below.

The client sends `tutorReference` (`services/tutorOpener.js`; find_bug = the board's code with the bug line fixed) but **while solving the model gets no answer key** (`tutor_agent._analysis`, P0 of the controller design, 2026-12-20; first turn and refresh alike): fill_blank = "step N is the active blank" (an open `___` is work in progress, never "the first error": the ordering analyzer used to call all 12 opening states `wrong_order`; `test_fill_replay.py` replays every operation's real first blanks), plus the rejected pick when the run proves it (`routes/tutor._wrong_blank`: their token, never `___`); find_bug = nothing about the bug while hunting (`[FINDING THE LINE]`: finding it IS the exercise; don't name it, point toward any line, or say what each line is supposed to do: in 5/5 reruns the shorter note let the tutor say "look at the line before it"), "they identified step N" once found, the fix only under the final hint; ordering = placed-so-far is work in progress, a full wrong order gets its first difference from the closest valid order. The final hint adds the current step's answer; reviewing gets the whole solution. Verdicts on claims come from the model's own reasoning plus `[WHAT THEIR ANSWER DOES]` (tutor-sim verdict scenarios pass).

### Opening turn (the model writes it; `services/tutorOpener.js` + `[OPENING TURN]`)
Opening the chat while solving is a **model turn**, not fixed text (professor, 2026-12-20: a fixed opener that met a stuck student with "what are you thinking?" / "what did you expect?" left them more frustrated; a teacher explains first, then asks). TutorChat restores the conversation, then — if this board situation (`openingKey(focus)`: step, last wrong pick, steps placed, wrong order) has no opening yet — sends `openingMessage(focus)` (`[PROACTIVE_INIT]` + what happened: "opened before answering" / "right after a wrong answer in this blank" / "after clicking a line that is not the bug" / "after their full order failed"). The server swaps "Student says" for `tutor_agent._OPENING_NOTE`: help first; if the last answer was wrong, explain what that value / line / order does when it runs on the list on their board; otherwise what this part of the code has to achieve and what makes that tricky, NOT the steps or lines that achieve it (first run: "make the box, then point head at it" was a two-step ordering's answer); then ONE question answerable from the board; never which value, line or order is right (the current step's answer may be stated under the final hint). While hunting, `[FINDING THE LINE]` also forbids saying what each line is supposed to do (that shows which one doesn't). The board note passes the step hint as "a question for the student to answer (lead them to it, don't answer it)" — labelled "teaching point", the model answered it (detectCycle: "both pointers start at the same place"). No video nudge on an opening turn. The request and reply are stored (reopening shows them; the opening counts as a tutor reply for the video nudge) and are rate-limited as proactive. The second-mistake push (`stuckMessage`) is the same kind of turn, so opening the chat from its toast asks for no second one (`AgenticSession` keeps `tutorOpenKeyRef` per question). The boards' `note` now carries the lists on the board (`boardPicture`: Current state, Goal state, the new value, the index) — the tutor never saw the values before. **What their answer does is computed, never worked out by the model** (`answer_run.py`, 2026-12-20: the tutor traced wrong answers itself and sometimes got it wrong — removeAtPosition "99 is freed"; a tutor that explains a mistake wrongly is worse than none). Each board state carries `run` = the wrong answer as a whole program (a wrong blank with the other blanks answered, a wrong fix in the found line, a full order that failed; never while hunting for the bug line — a trace shows where it goes wrong, which is the exercise) + the board as `pseudo_exec.Instance` JSON (`boardOf`). TutorChat and the push send it as `answer_run`; the route checks it against the board (`_answer_run`: fill = exactly their pick in the active blank; find_bug = only in the fix phase; ordering = exactly the placed order) and runs it — a fill-in run stops before the next blank still open on their board (`stop_before`: later lines would be the reference's answers, never theirs; the board's own lines up to it still run, so a crash their pick causes is kept) — (`pseudo_exec.run(trace=True)`: after each top-level step, every pointer and every node's link; a crash names its top-level step and what failed (inside a recursive call it says so: naming the inner line blamed sortList's loop for a recursion that never bottoms out); the result against the goal; leaks, freed nodes still linked) and puts `[WHAT THEIR ANSWER DOES]` in the first-turn context and every refresh, for every student (it is the board, not a diagnosis). An answer that happens to work on their board says so, plus the smallest of the game's test lists where it fails (sortList with the base case after the split only fails on an empty list). The block tells the model the student has NOT seen this run (worded "the game ran their answer", it said "that's why the game stopped on step 2" in 7/24 replies) and spells a loop out (`back to 62 (62 points to itself)`: a bare `62 → back to 62` was read as "62 points back at 92"). Size-capped (20 lines, 30 values); a run that can't be read is dropped and never fails the turn. `test_answer_run.py` pins that the account agrees with `px.judge` for every catalogued mistake on every harness board. `buildGreeting` (fixed text, every solving one ends in one question) is only the fallback when the model can't be reached or the rate limit answers, and the reviewing greeting; when it stands in, TutorChat sends it with the first student message (`opener` → `[OPENING MESSAGE]`, never stored). "Which line looks suspicious to you so far?" was the professor's first example of an opener that guides nobody (2026-12-06). The boards, TutorChat and `opener_matrix.py` (tutor-sim skill: the opening and the "I need more guidance" reply, before and after a wrong answer, on 12 ops × 3 types, in Excel, with what the game ran for each wrong answer) all run this one file.

### Cross-Session History Injection (context engineering)
On every first turn, `build_context_block()` injects a `[STUDENT HISTORY]` block:
- Past mastery stats for the current operation (attempts, passes, pass rate, streak) — from `mastery` table
- Wrong answers from earlier questions — from `mistakes` table (filtered by `title == question_title`, last 5, skipping empty `your_answer`). This question's own picks (same `question_id`) are listed apart as THIS question: the board stores each pick as it happens, and mixed in with the mistake book a student who missed once was told "you've picked that before"
- `[PAST TUTOR CONVERSATIONS]` — episodic memories from `tutor_memory.episodic_block()` (see below)

This lets Claude say "I see you've made this mistake before" without the student having to explain.

### Tutor Memory (`tutor_memory.py`) — three layers
1. **Working memory (per question)**: every turn is persisted to `tutor_messages` (clean text, append-only). The DB is the authoritative history when `session_id` is present — `body.messages` from the client is a legacy fallback only. `POST /api/ai/tutor/stream`'s reply is saved *before* `[DONE]` (the client's onDone immediately calls infer-chat, which reads the DB). Window restore: `GET /api/ai/tutor/history?session_id&question_title`.
2. **Compaction (view, not storage)**: when a conversation's uncompacted messages exceed 20, the oldest are compressed into `compact_summary` keeping the last 8 verbatim (`maybe_compact`, runs after `[DONE]`). What Claude receives = recap pair + verbatim tail; storage stays complete.
3. **Episodic memory (cross-question)**: after a question attempt is recorded (`/session/record` and `/session/next` add a BackgroundTask), `summarize_pending` writes `summary` + `key_struggles` (concepts validated against the concept graph) + `resolved` (backfilled from the attempt, never LLM-guessed). Retrieval (`episodic_block`) is deterministic with decay: concept overlap via `OP_CONCEPTS` → mastery fading (skip if all concepts ≥ 0.75) → unresolved first → LIMIT 3. Conversations with no real student message get `summary=""` (sentinel: summarised, nothing to remember).

**Memory design rules**: forgetting happens at read time (filters), never by deleting rows; `summary=NULL` means "not yet summarised" and is retried, `summary=""` means "nothing worth remembering"; memory belongs to the user — `session_id` FK is SET NULL so memories survive session deletion.

### ReAct Loop (max 3 iterations)
```
1. build_api_messages()  →  first turn includes [STUDENT HISTORY] + [TUTOR CONTEXT]
2. Claude call with tools
   a. stop_reason == "end_turn"  →  return text (done)
   b. stop_reason == "tool_use"  →  execute lookup_resource, append result, loop
3. Streaming: text_stream yields tokens; tool call = ~500ms pause then streaming resumes
```

### Classroom Harness (`routes/tutor.py`, `tutor_telemetry.py`, `anthropic_client.py`)
Built for ~30 students at once. Design + open items: `docs/designs/tutor-harness.md` (local, gitignored).
- **Clients**: every Anthropic client comes from `anthropic_client.get_client(purpose)` — `interactive` (tutor, chat emotion: 20 s, 1 retry), `generation` (30 s, 2), `background` (60 s, 2). The SDK default is a 10-minute timeout; `test_every_anthropic_client_comes_from_the_factory` fails on any direct `Anthropic(...)`. Streams also get a per-turn budget (`TURN_DEADLINE_S` = 45 s across the ReAct loop).
- **Failures**: before any token reached the student, the whole turn retries once — only for transient errors (`_worth_retrying`: overload/5xx/408/409/timeouts; a 400 like "credit balance too low" is not retried, nor a 429 — the SDK already waited out its retry-after, and a whole class retrying at once prolongs the limit; an error event in the middle of a stream arrives on the 200 response, so it is judged by its error type — `overloaded_error` / `api_error` retry). After text was shown it can't be taken back: `PARTIAL_TAIL` closes the reply and it is stored as `partial`. Students only ever see `GENERIC_ERROR`; the real exception goes to the log. Never send `str(e)` to the client.
- **Model is server config** (`tutor_agent.TUTOR_MODEL` = `anthropic_client.MODEL`); `TutorRequest` has no `model` field. Bump `TUTOR_VERSION` whenever tutor behaviour changes — it is stamped on every telemetry row.
- **Rate limit**: 6 student messages / 60 s per user, counted from `tutor_messages` (holds across workers). `[PROACTIVE_INIT]` pushes are free up to `PROACTIVE_FREE` (2) per window, then count like any message — the prefix is plain text a client can type. Chat emotion inference (`/api/emotion/infer-chat`, one model call after each tutor reply) is capped at 8 per minute per student; over it, a neutral label comes back with no model call. `/api/gm/test-generation` (up to 60 model calls) is admin-only. Request fields are size-capped; the legacy `messages` history is trimmed to its last 40, never rejected (TutorChat resends the whole conversation). A limited request is not stored and the model is not called; the stream returns an SSE `{"notice": ...}` event, which `TutorChat` shows as a grey system line and puts the text back in the input box.
- **Telemetry**: one `tutor_turns` row per request, inserted as `started` and finished in a `finally` (`ok` / `partial` / `error` / `rate_limited` / `cancelled`). A student closing the reply mid-stream: Starlette finalizes the generator after `get_db` closed the session, so `finish_turn` sees the turn detached and writes it through its own session (`_finish_detached`) — otherwise the row stayed `started` and the study's dose was undercounted. It stores derived labels + question/board state, **never chat text** (`tool_calls` keeps name + concept, never the model's `reason`). Join to attempts on `(session_id, question_id)`; the client sends `question_id`, `board_phase` (`boardFocus.kind`) and `final_hint_step`.
- **Load test** (before each class, costs nothing — Claude is stubbed, a throwaway `openlearnquest_loadtest` Postgres DB is rebuilt each run):
  ```bash
  cd backend
  d:/openLearnquest/venv/Scripts/python.exe load_test.py --students 30 --seconds 90   # steady class
  d:/openLearnquest/venv/Scripts/python.exe load_test.py --students 30 --burst        # whole class hits the tutor at once
  ```
  2026-10-20, one uvicorn worker: both pass (burst TTFT p95 5.4 s against 5 s of fake model latency; `/api/auth/me` probe max 0.4 s). It does not simulate Anthropic 429s.

## Adaptive Learning System

### Curriculum — progress by idea, not by operation (`curriculum.py`, `UnitPath.jsx`)
Twelve operations are a few reusable ideas. The student moves through 5 units in teaching order; operations are the contexts each idea is practised in:

| Unit | Idea | Ops (group = primary → variants; every op required) |
|---|---|---|
| 1 Change the front | link before you move head; save before you cut | [insertAtHead → insertIntoEmpty] + [removeAtHead] |
| 2 Walk to the node before | stand on the predecessor; pick the stop condition | [insertAtTail → insertAtPosition] + [removeAtTail → removeAtPosition] |
| 3 Save next, then go | save curr.next before destroying/rewiring it | [deleteEntireList] + [reverseList] |
| 4 Two pointers | fast catches slow only in a loop; dummy head | [detectCycle] + [mergeSortedLists] |
| 5 Put it together | slow/fast split + cut + recurse + merge | [sortList] |

- **An op is mastered by a zero-error ORDERING pass** (`mastery.best_perfect_type >= 3`). fill_blank/find_bug are the scaffolding on the way; a 3-way blank can be guessed. "Mastered ✓" used to be any one perfect pass.
- A unit is mastered when ALL its ops are; units unlock in order. A primary climbs the full ladder; a variant (same idea, another form) joins once its primary is mastered and starts at `transfer_start` — one clean ordering question.
- **Block, then interleave**: the unit's anchor (first op) is practised alone until it passes fill_blank cleanly; then every op in play (`curriculum.active_ops`: unmastered primaries + variants whose primary is mastered or that were started) takes turns, LEAST RECENTLY PRACTISED first (ties in unit order), each at its own level. Two ops alternate; 3–4 ops rotate; a newly joined variant (never practised) goes next.
- **Stuck → detour**: 3 questions in a row on one op with mistakes → one question of another op in the unit (`curriculum.detour_op`), then back. A unit with one op (sortList) has no detour.
- **Review**: every 4 unit questions, the 5th is an ORDERING question on an op of an earlier mastered unit (badly-answered reviews come back first, then least recently seen). Recorded with `question_attempts.purpose = 'review'`, never applied to mastery; the server only accepts `review` for an op that is already mastered.
- A student who struggles (2+ errors or a fail) on a level they SKIPPED (a variant's probe) steps down one level; a level they earned is never taken away.
- The question type answered is server-derived (`game_master.played_level`: the type served, clamped by the client's claim — never above). Stored on `question_attempts.question_type`. Recording is idempotent per (session, question): `/session/next` re-sending a result whose `/session/record` landed returns the existing attempt instead of applying mastery twice. A unique index (`uq_question_attempts_session_question`) settles a race, and the attempt, its intervention outcome and its mastery update are one transaction (`update_mastery(commit=False)`) — a failure halfway leaves nothing, so the resend records it in full.
- A session started from a unit is pinned to the unit: `game_master.plan_next` decides stuck → remediate → review → practice from the attempt history (+ misconception state, see "Misconception diagnosis") only (deterministic, so the prefetch and the background `/next` agree). The question carries `purpose`; `AgenticSession` shows a banner for review/detour/remediate and echoes it back.
- Blank-set rotation is offset per student (`_variant_offset`) so set order is counterbalanced across a class; wrong picks are logged (`mistakes.your_answer = ["line 3: curr.next.next"]`) for item analysis.
- Full course for a perfect student: 30 practice questions (7 + 8 + 6 + 6 + 3), all 12 ops covered, plus a review every 5th question from unit 2 on (`tests/test_curriculum.py::test_the_whole_course`). Review recency comes from attempt times (a review never touches `mastery.last_seen` — keying on it re-picked the same op forever).

### Question Type Progression
Each operation has a `type_unlocked` (int, 1–3) stored in `mastery` table — **never decreases**.

| `type_unlocked` | Question type |
|---|---|
| 1 | `fill_blank` |
| 2 | `find_bug` |
| 3 | `ordering` |

**Unlock rules** (in `game_master.py → update_mastery()`):
- `consecutive_passes` only increments when `error_count == 0`
- Any error resets `consecutive_passes` to 0, but does NOT lower `type_unlocked`
- `consecutive_passes >= 1` → unlock level 2 (`find_bug`)
- `consecutive_passes >= 2` → unlock level 3 (`ordering`)
- a perfect pass at level L also unlocks L+1 (a transfer probe that starts at find_bug)

**Student-controlled progression (`active_type_level`)**: `type_unlocked` is the *ceiling* (what's earned); `active_type_level` (≤ ceiling, in `mastery`, persisted) is what the student is *practicing* and is what actually drives the question type. Unlocking does NOT auto-advance — on unlock a non-dismissing popup (`UnlockPopup.jsx`) offers *advance* or *stay*, and a persistent 🔓 Level Up button (`POST /api/gm/session/level-up`, `gm.level_up`) lets them advance any time.

### State Axis — within-type difficulty + scaffolding (emotion-driven)
**Two-axis design**: the competence axis above owns the question *type*; emotion drives two orthogonal channels that never change the type:
- **ZPD difficulty controller** (`game_master._intra_from_history`, pure; DB wrapper `compute_intra_difficulty`): targets ~25–30% error rate via **EMA + hysteresis** (dead zone 0.22–0.40, 2 consecutive confirmations, one level per move — replaced the windowed-rate version that oscillated). Emotion only scales the gain (frustrated → eases sooner, bored → ramps sooner, confused → neutral). Behavioural contract in `tests/test_intra_controller.py`. Output `intra_difficulty` (1–3) drives `select_spec` params + `INTRA_KNOBS` (node count, distractor count/similarity, blanks, bug subtlety) in `question_spec.py` / `static_questions.py`.
- **Scaffold orchestrator** (`hooks/useScaffold.js`): `scaffold_level = emotion baseline + per-error climb − mastery fading cap`; what fires on a question (`AgenticSession`): error-highlight always; **1st mistake → animation auto-opens, 2nd mistake → proactive tutor push** (needs level ≥2, waits while the animation is open; the animation never opens over an open chat; about the LATEST wrong answer: the board hands its state over with the mistake (`onError(pick, board)`; its own `onStateChange` arrives a render later), and a newer mistake while the push is still being written replaces it, one push per question — `services/pushGate.js`); **level 4 + ≥3 mistakes → final hint** (`FinalHintCard`, closed until the student asks; the answer for the current step only, built by `services/finalHint.js` from the question data — never from the model; engaged/bored at the 4th mistake, confused/frustrated at the 3rd; never for experts, whose cap is 2). **Only board tries count**, by design (gaming guard): saying "I don't know" in the tutor chat never triggers it, and an emotion inferred from the chat (`setEmotion(..., 'chat')`) never brings it forward — `EmotionContext.boardEmotion` / `countsForFinalHint`; the tutor is told the same, so it sends a chat-only student back to the board. `confused` raises scaffolding but keeps difficulty; `frustrated` lowers difficulty.

Emotion is inferred **every question** (`emotion_agent.infer_from_behavior`, instant rules) + from tutor chat (`infer_from_chat`, LLM), each with a confidence. Per-question telemetry (`intra_difficulty`/`scaffold_level`/`emotion`) is recorded on `question_attempts`; `app/analytics/difficulty_eval.py` is the offline evaluator.

> Note: the old "emotion shifts difficulty ±1 on the type ladder" behaviour was **replaced** by this two-axis system — emotion no longer changes the question type.

### Question Generation Flow
1. `select_spec()` → `QuestionSpec` (type + difficulty + params)
2. `fill_blank` → static template, no AI call
3. `find_bug` / `ordering` → Claude Haiku generates **minimal fields only**:
   - `find_bug`: AI returns `{bug_line, buggy_line, wrong_options, bug_explanation, hint}`
   - `ordering`: AI returns `{distractors, hint}`
4. Python assembles full question from `TEMPLATES` in `static_questions.py`
5. Validator checks semantic correctness; retries up to 3× on failure

**Key principle**: correct pseudocode always comes from `TEMPLATES`, never from AI. AI only generates wrong options.

### Animation Hint (`LinkedListHintAnimation.jsx`)
Always-visible hint button; also auto-opens once on the student's first mistake of a question (before the tutor push, see Scaffold orchestrator). Click → modal with a per-node CSS transition animation showing the operation step-by-step (cursor traversal, nodes appearing/disappearing). Has a Replay button. Does not use AI — purely deterministic based on `question.operation`.

### Per-step animation in fill_blank (`fillBlankSteps.js` + `FillBlankBoard.jsx`)
`fill_blank` animates **each step as the student fills it** (not one animation at the end). `computeStepStates(operation, ...)` returns the list state after each pseudocode step (aligned to TEMPLATES); the board reuses `AnimNode`/`Arrow` (exported from `LinkedListHintAnimation.jsx`). Operations not modelled fall back to executing once at the end.

## Database Schema (key tables)

| Table | Key columns |
|---|---|
| `users` | id, email, username, xp, is_admin |
| `game_sessions` | id, user_id, module_id, mode |
| `question_attempts` | session_id + question_id (unique), difficulty, passed, error_count, error_type, error_concept, **intra_difficulty, scaffold_level, emotion** (state-axis telemetry), **variant** (content-variant tag: `blanksN`/`bugN-sK`/`pool:<hash8>`, null for live-AI questions), **question_type** (server-clamped), **purpose** (practice / detour / review / remediate), **target_misconception** |
| `question_pool` | operation, question_type, intra_difficulty, payload (JSON), content_hash (unique, pedagogical identity — not node values), times_served, **misconception_id** (what its bug/distractor shows, by execution) — class-shared pre-generated AI questions; serving excludes only the student's own attempted question_ids |
| `served_items` | user_id + question_id (unique; pool ids are shared), session_id (SET NULL), operation, question_type, variant, purpose, target_misconception, arm, tags (JSON, per option, server-computed), board, shadow_plan — what the server handed this student |
| `misconception_events` | user_id, misconception_id, kind (picked / avoided / taught), question_id, operation, line, option, targeted, p_after — the evidence stream; unique per (user, question, misconception, kind) |
| `misconception_state` | user_id + misconception_id (unique), p_hold, n_picked, n_avoided, picked_items, picked_ops, resolved_ops, status (unknown / suspected / active / resolved) |
| `npc_cases` | user_id, operation, held_initial / held (misconception ids), program (Quinn's code, symbolic), changed, choices ([{id, mid}]), tried, tests (the student's boards), coach, policy, status (open / solved / abandoned), n_wrong, arm, npc_version |
| `npc_events` | case_id (CASCADE), user_id, kind (start / test / explain / coach), payload (board + what it exposes; advice, edit, verdict, Quinn's line + voice/translate telemetry; hint) |
| `adaptive_practice` | user_id (PK), revision (compare-and-set), state (JSON, server-owned: screen, entry answers + picks, route, trial = the episode, finished_tasks, exposure), updated_at, **consent_version, consented, consent_at, withdrawn_at** (the lab's own pilot consent) — the starting-point lab's checkpoint |
| `adaptive_events` | user_id + event_id (unique), revision, policy, screen, action, task, skill (K1-K4), choice, outcome (correct / wrong / unsure, server-judged), detail (trial: route, chosen, attempt, first_try, saw_example, helped_before, how; episode: trial, errors, asked, q1, q2, hypothesis, declined, helped), **bank, purpose, decision** ({act, rule, basis, teach}), **shown, view_ms, base_state** (only at a version boundary) — the lab's own evidence, never course data |
| `study_participants` | user_id (unique), consent_version, consented (null = not answered), consent_at, withdrawn_at, background (JSON), pre_form, design, sequence (targeted / control, or targeted-first / control-first), stratum, pre_score, assigned_at, assign_detail |
| `quiz_attempts` | user_id + kind (unique; pre / post / delayed), form, items (item ids + the option order shown), started_at, submitted_at, n_items, n_correct, bank_built |
| `quiz_responses` | attempt_id + item_id (unique), user_id, operation, unit, option_id, correct, misconception (server-judged), time_ms, changes |
| `mastery` | user_id, operation, module_id, attempts, passes, consecutive_passes, perfect_pass, type_unlocked, **active_type_level**, **best_perfect_type** (0–3; mastered at 3 = ordering) |
| `city_buildings` | user_id, building_key, lot, placed_at — where the student put each earned building (earned-ness itself is derived from `mastery`) |
| `concept_mastery` | user_id, concept, mastery (0–1 float), attempts — Bayesian-style per-concept posterior |
| `mistakes` | user_id, question_id, source, title, your_answer (JSON), correct_answer (JSON), explanation, created_at |
| `emotion_logs` | user_id, session_id (SET NULL on session delete), emotion, source, confidence, signals (JSON), action_taken, **outcome (JSON)** — closed-loop: the question result is written back onto interventions when the attempt is recorded; tutor_chat rows carry `signals.last_message_id` linking the label to the stored transcript |
| `tutor_conversations` | user_id, session_id (SET NULL on session delete), operation, question_title, message_count, **summary/key_struggles/resolved** (episodic layer), **compact_summary/compacted_through_id** (working-memory view); UNIQUE (session_id, question_title) |
| `tutor_messages` | conversation_id, role, content, created_at — verbatim append-only transcript (clean text; prompt wrappers are never stored) |
| `tutor_turns` | user_id, conversation_id (CASCADE), session_id (SET NULL), question_id, status, phase, final_hint(_step), board/question state, guard_* (off until the answer guard ships), tutor_version, arm, model, tokens, ttft_ms/ttfv_ms/total_ms, tool_calls, **misconception_context** ({arm, sent, items}: what the tutor was — or would have been — told) — per-request telemetry, no chat text |

**Note**: `mistakes.title` matches `q.title` sent from the frontend. Filter by `title == question_title` to get operation-specific history. `your_answer` may be an empty list for early-stage wrong attempts — skip these when building tutor context.

## Key Conventions

- **Pseudocode naming** (`tests/test_pointer_naming.py` locks all of it in; `question_registry._sll_reject_reason` hard-rejects violations in AI output — code fields only, so "the last node" in an explanation is fine):
  - Traversal pointer is `curr` everywhere a student can see code — TEMPLATES, distractors, blanks, bugs, the hint animation's cursor label, tutorial slides. Never `node` / `cur` / `current` / `p`. `newNode` / `createNode` are unaffected.
  - Target position is `index`, never `position` / `pos` / `k`. Indices are **0-based**, matching the labels under the nodes.
  - `{value}` in TEMPLATES is a **placeholder** for the operation's payload, substituted by `static_questions.instantiate()` at payload assembly (`_enrich` for AI paths, the return of each static generator) so students read `createNode(35)`. `index` deliberately stays symbolic — `index-1` is the off-by-one rule being taught, and `3-1` lets them compute the answer without learning it.
  - Everything upstream of `instantiate` (prompts, validators, alias analysis, `content_hash`) works on the symbolic form. `question_pool.content_hash` masks `createNode(<n>)` before hashing — the payload literal is re-rolled per build and would otherwise defeat pool dedup.
  - Node fields are `value` and `next` only (the Node reference students see). `instantiate` never touches `.value`. `createNode(v)` sets `next = NULL` (shown in the reference), so templates have no `newNode.next = NULL;` no-op step — that line made a dozen orders "valid" and let distractors stand in for it.
- All API routes use `/api/<prefix>/` pattern
- Frontend calls backend directly (no Vite proxy) — `VITE_API_URL` sets the base
- Frontend uses `/api/ai/tutor/stream` (SSE) for tutor chat, not the non-streaming endpoint
- `consecutive_passes` in `Mastery` = consecutive **perfect** passes (error_count == 0)
- When creating a new `Mastery` record, always pass `type_unlocked` and `active_type_level` explicitly — SQLAlchemy `default=` doesn't apply at Python object creation. Both are `curriculum.entry_level(op, mastery_map)`: 1 for a primary, 3 for a variant whose primary is mastered (its transfer probe); `best_perfect_type=0`
- `backend/main.py` (root level) is the uvicorn entry point; `backend/app/main.py` is the same app for import use
- Alembic migrations live in `backend/alembic/versions/` — run from `backend/` directory

## Supported Operations (12 total)

`insertAtHead`, `insertAtTail`, `removeAtHead`, `removeAtTail`, `insertIntoEmpty`, `deleteEntireList`, `insertAtPosition`, `removeAtPosition`, `reverseList`, `mergeSortedLists`, `detectCycle`, `sortList`

## Skill Routing

### Project skills (`.claude/skills/`)

| Situation | Skill |
|---|---|
| Need the app running (start backend/frontend, before QA or manual testing) | `/dev` |
| Edited `question_registry.py` prompts/validators, `static_questions.py` TEMPLATES, or `question_spec.py` | `/gen-check` (scope with `--ops`/`--types` — full sweep costs 24–72 Haiku calls) |
| Edited `_BLANKS` / `_BUGS` / TEMPLATES content, or want the teacher-readable review | `python item_report.py --all --ops <op>` (free) + `pytest tests/test_item_quality.py`; after a TEMPLATES edit also `python build_quiz_bank.py` (not during a running study) |
| Edited the misconception catalog, or want to see what the content can target | `python misconception_report.py` (free) + `pytest tests/test_misconceptions.py`; before stocking targeted pool rows, `/gen-check --targeted gaps`; then `python build_quiz_bank.py` (the study's tests are built from the catalog) |
| Running the classroom study (consent / test progress, a withdrawal, the data for analysis) | `python study_tool.py status`, `withdraw <email>`, `export <dir>` (free; consented students only, pseudonymised) |
| Changed the starting-point lab, or running its pilot | after a change: bump `POLICY_VERSION`, `python lab_tool.py freeze`, then step the Controller demo's five students to the done page (`npm run demo:tutor`); during a pilot: `status`, `check` (replays every log through this code), `withdraw <email>`, `export <dir>` (free; consented only, pseudonymised) |
| A teacher labelled misconceptions (filled sheet back) | `python misconception_labels_sheet.py import <xlsx> --dry-run`, then without `--dry-run`; `compare` for the blind sheet; `pytest tests/test_misconception_study.py` (the label file is checked) |
| Adding a new linked-list operation (touches ~10 files; never do this ad hoc) | `/add-operation` |
| Edited `tutor_agent.py` (system prompt, context block, tools, ReAct loop) | `/tutor-sim` (`--show-context` is free; full run = 19 scenarios ≈ 19–23 Haiku calls) |
| Edited `npc_agent.py` (Quinn's persona, the guard, `translate`, `adjudicate`, choices) | `pytest tests/test_npc.py` (free) + `npc_sim.py` in the tutor-sim skill (≈ 30–50 Haiku calls at `--repeat 2`) |
| Tuned the adaptive system (`compute_intra_difficulty`, `useScaffold.js`, `emotion_agent`) or collected new play data | `/eval-adaptivity` (DB read-only, free) |

**Skill maintenance rule**: project skills reference real code. When a change touches a surface a skill depends on, update the skill **in the same change**:
- Renaming/moving per-op registries (`TEMPLATES`/`_BLANKS`/`_BUGS`, `OP_META`, `LEVEL_OPS`, `_opLevel()`, animation/step switches) → edit `/add-operation`'s checklist
- Changing signatures in `claude_service.py`/`question_registry.py`/`question_spec.py` or `tutor_agent.chat()` → run `/gen-check` / `/tutor-sim` (they import the real code, so drift fails loudly) and fix the script
- Adding a question type, emotion label, or tutor rule → extend `gen_check.py` `AI_TYPES` / `tutor_sim.py` `SCENARIOS` / `/eval-adaptivity`'s interpretation table

### gstack skills (globally installed at `~/.claude/skills/gstack/`)

- Bugs, 500 errors, "why is this broken" → `/investigate`
- Test the site, find bugs, browser QA against localhost:5173 → `/qa` (report-only: `/qa-only`); web browsing → `/browse`
- Ship, push, create PR → `/ship`; check my diff → `/review`
- Docs out of sync after shipping → `/document-release`
- Save/resume work across sessions → `/context-save` / `/context-restore`

## Backend Identity Rule

Every route that needs the caller's identity MUST take it from `Depends(get_current_user)` (`app/dependencies.py`). NEVER read `user_id` from the request body, query params, or URL path — a client can send anyone's id there. Admin-only routes use `Depends(require_admin)` (`app/routes/admin.py`).

## Schema Change Rule

Any edit to `app/models/` requires an Alembic migration in the same change: from `backend/`, run `alembic revision --autogenerate -m "..."`, review the generated diff by hand (autogenerate misses renames), then `alembic upgrade head`. Never alter tables directly in the DB.

## Skill routing

When the user's request matches an available skill, invoke it via the Skill tool. Route only to skills in the session's available-skills list; answer directly for quick questions or small scoped edits.

Key routing rules:
- Product ideas/brainstorming → invoke /office-hours
- Strategy/scope → invoke /plan-ceo-review
- Architecture → invoke /plan-eng-review
- Design system/plan review → invoke /design-consultation or /plan-design-review
- Full review pipeline → invoke /autoplan
- Bugs/errors → invoke /investigate
- QA/testing site behavior → invoke /qa or /qa-only
- Code review/diff check → invoke /review
- Visual polish → invoke /design-review
- Ship/deploy/PR → invoke /ship or /land-and-deploy
- Save progress → invoke /context-save
- Resume context → invoke /context-restore
- Author a backlog-ready spec/issue → invoke /spec
