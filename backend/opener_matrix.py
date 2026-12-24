# -*- coding: utf-8 -*-
"""What the tutor says on every operation x question type, in the moments a student meets it.

For each of the 12 operations (units 1-5) and each type (fill_blank, find_bug, ordering):
  (1)  the student opens the tutor before answering           -> the tutor's first message
  (2)  the student opens it after one wrong answer             -> the tutor's first message
  (3a) then types "I need more guidance" (same conversation as 1) -> the tutor's reply
  (3b) the same, after (2)

Since 2026-12-20 opening the chat is a model turn: TutorChat sends
tutorOpener.openingMessage(focus) ([PROACTIVE_INIT] + what happened) and the
server's [OPENING TURN] note tells the model to explain first and then ask one
question. Runs saved before that have fixed browser text in (1)/(2)
(meta.opening = "fixed"). This script runs the browser's own code with node
(frontend/src/services/tutorOpener.js: the boards' state and note, the opening
turn, what the tutor is judged against; stepHints.js: the ordering board's hint),
so there is nothing to keep in step by hand. Every turn goes through the real
/api/ai/tutor/stream route with the real model, an in-memory DB and a brand-new
student per conversation, with the request body TutorChat sends.

This is the legacy tutor chat (Competitive mode, the classroom study, and every mode
while TUTOR_AGENT_MODE is off). For Mira's lessons use teaching_eval.py.

Run from backend/ (needs backend/.env for the Anthropic key and node on PATH):
  ../venv/Scripts/python.exe opener_matrix.py --out ../docs/tutor-agent/evaluation/replies/YYYY-MM-DD/NAME.xlsx \
      [--ops insertAtHead,insertAtTail] [--types find_bug] [--approve-calls N]
Every call is paid: 4 replies per question, 1 to 3 calls each (a full run is about 144). Without
--approve-calls the script prints the most calls the run can make and stops before the first one.
  --from-json FILE   rebuild the workbook from a saved run (no model calls)
  --before FILE      a saved earlier run: adds "Before vs after" and "Summary" sheets
  --changes TEXT     what changed since --before, for the Read me sheet
"""
import argparse
import json
import math
import random
import re
import statistics
import subprocess
import sys
import uuid
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

GUIDANCE = "I need more guidance"
TYPES = ("fill_blank", "find_bug", "ordering")
LEVEL = {"fill_blank": 1, "find_bug": 2, "ordering": 3}
TYPE_LABEL = {"fill_blank": "Fill in the blank", "find_bug": "Find the bug", "ordering": "Ordering"}
SERVICES = Path(__file__).resolve().parents[1] / "frontend" / "src" / "services"
REPLIES = 4        # per question: two openings, two answers to GUIDANCE
LOOP_MAX = 3       # the route's loop: at most three model calls per reply


# ---------------------------------------------------------------- the browser's code, via node
_NODE = r"""
import { buildGreeting, fillBlankState, findBugState, openingMessage, orderingState, tutorReference } from '%(opener)s';
import { selectOrderingHint } from '%(hints)s';
const chunks = [];
process.stdin.on('data', (c) => chunks.push(c));
process.stdin.on('end', () => {
  const out = JSON.parse(Buffer.concat(chunks).toString('utf8')).map((t) => {
    const q = t.q;
    let state, board = null, attempt = [];
    if (t.kind === 'fill_blank') {            // FillBlankBoard: nothing filled; maybe a wrong pick in blank 1
      const line = q.blanks[0].line ?? 0;
      state = fillBlankState(q, q.blanks.map(() => null), t.wrong != null ? { lineIdx: line, word: t.wrong } : null);
      if (t.wrong != null) board = `Not quite — ${q.step_hints?.[line] ?? 'give it another thought.'}`;
    } else if (t.kind === 'find_bug') {       // FindBugBoard, hunting for the line
      state = findBugState(q, { phase: 'identify', wrongLine: t.wrongLine ?? null });
      if (t.wrongLine != null) board = q.step_hints?.[t.wrongLine]
        ? `This line is doing its job — ${q.step_hints[t.wrongLine]}`
        : 'Look more carefully — think about what result each step produces.';
    } else {                                  // AgenticSession's ordering state
      attempt = t.attempt ?? [];
      const hint = attempt.length ? selectOrderingHint(q, attempt) : null;
      state = orderingState(q, attempt, { wrong: attempt.length > 0,
                                          check: hint?.kind === 'step' ? q.pseudocode[hint.lineIdx] : null });
      if (hint) board = hint.kind === 'step' && hint.lineIdx != null
        ? `Check the step "${q.pseudocode[hint.lineIdx]}" — ${hint.text}` : hint.text;
    }
    const greeting = buildGreeting({ phase: 'solving', questionTitle: q.title,
                                     questionType: q.question_type, boardFocus: state.focus });
    return { ...state, greeting, opening: openingMessage(state.focus), reference: tutorReference(q, attempt), board };
  });
  process.stdout.write(JSON.stringify(out));
});
"""


def browser(tasks):
    """Board state + opening message + tutor reference for each task, from the frontend code."""
    code = _NODE % {"opener": (SERVICES / "tutorOpener.js").as_uri(), "hints": (SERVICES / "stepHints.js").as_uri()}
    res = subprocess.run(["node", "--input-type=module", "-e", code], input=json.dumps(tasks).encode("utf-8"),
                         capture_output=True, check=False)
    if res.returncode != 0:
        raise RuntimeError("node failed:\n" + res.stderr.decode("utf-8", "replace"))
    return json.loads(res.stdout.decode("utf-8"))


def instruction(q):
    """AgenticSession.jsx questionInstruction (display only: the 'Task shown' column)."""
    v, p = q.get("operationValue"), q.get("operationPosition")
    return {
        "insertAtHead": f"Insert {v} at the head" if v is not None else None,
        "insertAtTail": f"Insert {v} at the tail" if v is not None else None,
        "insertIntoEmpty": f"Insert {v} into the empty list" if v is not None else None,
        "insertAtPosition": f"Insert {'?' if v is None else v} at index {'?' if p is None else p}",
        "removeAtPosition": f"Remove the node at index {'?' if p is None else p}",
        "removeAtHead": "Remove the head node",
        "removeAtTail": "Remove the last node",
        "deleteEntireList": "Delete every node in the list",
    }.get(q["operation"])


def wrong_order(q):
    """A plausible wrong full assembly: the first adjacent swap of the correct order
    that is not a valid order (fallback: any swap, then the reverse)."""
    valid = {tuple(o) for o in (q.get("validOrders") or [q["correctOrder"]])}
    base = list(q["correctOrder"])
    for i in range(len(base) - 1):
        o = base[:]
        o[i], o[i + 1] = o[i + 1], o[i]
        if tuple(o) not in valid:
            return o, f"swapped steps {i + 1} and {i + 2}"
    for i in range(len(base)):
        for j in range(i + 1, len(base)):
            o = base[:]
            o[i], o[j] = o[j], o[i]
            if tuple(o) not in valid:
                return o, f"swapped steps {i + 1} and {j + 1}"
    return base[::-1], "reversed the steps"


# ---------------------------------------------------------------- the run
def run(ops_filter, types_filter):
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine
    from sqlalchemy.orm import sessionmaker
    from sqlalchemy.pool import StaticPool

    from app.config import settings
    from app.database import get_db
    from app.dependencies import get_current_user
    from app.main import app
    from app.models import Base, GameSession, Mistake, TutorTurn, User
    from app.routes import tutor as tutor_route
    from app.services import curriculum, tutor_agent
    from app.services.claude_service import generate_question

    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    db = sessionmaker(bind=engine)()
    state = {}
    app.dependency_overrides[get_db] = lambda: db
    app.dependency_overrides[get_current_user] = lambda: state["user"]
    client = TestClient(app)

    def post(body, user):
        resp = client.post("/api/ai/tutor/stream", json=body)
        text, notes = "", []
        for line in resp.text.splitlines():
            if not line.startswith("data: ") or line[6:] == "[DONE]":
                continue
            ev = json.loads(line[6:])
            if "token" in ev:
                text += ev["token"]
            elif "notice" in ev:
                notes.append(f"notice: {ev['notice']}")
            elif "error" in ev:
                notes.append(f"error: {ev['error']}")
        turn = (db.query(TutorTurn).filter(TutorTurn.user_id == user.id)
                .order_by(TutorTurn.started_at.desc()).first())
        if turn is not None:
            if turn.status != "ok":
                notes.append(f"status: {turn.status}")
            for tc in (turn.tool_calls or []):
                notes.append(f"called {tc.get('name')} ({tc.get('concept')})")
        return text, notes

    def ask(q, qtype, st, errors, mistake=None):
        """One conversation, a brand-new student, the real route, the bodies TutorChat
        sends: the opening turn (opening the chat), then "I need more guidance"."""
        tag = uuid.uuid4().hex[:10]
        user = User(email=f"sim-{tag}@example.com", username=f"sim-{tag}", password_hash="x")
        db.add(user)
        db.commit()
        sess = GameSession(user_id=user.id, module_id="singly", mode="challenge")
        db.add(sess)
        db.commit()
        state["user"] = user
        if mistake:   # the board stores each wrong answer in the mistake book as it happens
            db.add(Mistake(user_id=user.id, question_id=q["id"], source="agentic", title=q["title"],
                           your_answer=mistake[0], correct_answer=mistake[1], explanation=q.get("hint") or ""))
            db.commit()
        body = {"session_id": sess.id, "question_title": q["title"], "question_id": q["id"],
                "operation": q["operation"], "question_type": qtype,
                "your_answer": st["lines"], "board_note": st["note"],
                "board_phase": (st["focus"] or {}).get("kind"), "correct_answer": st["reference"],
                "error_count": errors, "opener": None, "messages": [],
                "error_diagnosis": None, "phase": "solving", "final_hint": False, "final_hint_step": None,
                # the wrong answer as a program (tutorOpener `run`): the server runs it for the tutor
                "answer_run": st.get("run")}
        opening, notes1 = post({**body, "user_message": st["opening"]}, user)
        history = [{"role": "user", "content": st["opening"]}, {"role": "assistant", "content": opening}]
        reply, notes2 = post({**body, "user_message": GUIDANCE, "messages": history}, user)
        return opening, notes1, reply, notes2

    random.seed(2026)
    rows, tasks = [], []
    for ui, unit in enumerate(curriculum.UNITS, 1):
        for op in unit.ops:
            if ops_filter and op not in ops_filter:
                continue
            for qtype in TYPES:
                if types_filter and qtype not in types_filter:
                    continue
                q = generate_question(op, "engaged", LEVEL[qtype], 2, variant_seed=0, static_only=True)
                assert q["question_type"] == qtype, (op, qtype, q.get("question_type"))
                r = {"unit": f"{ui} {unit.title}", "operation": op, "type": qtype, "title": q["title"],
                     "task": instruction(q) or q["title"], "question": q}
                if qtype == "fill_blank":
                    b = q["blanks"][0]
                    wrong = next(o for o in b["options"] if o != b["answer"])
                    r["wrong"] = f"Picked '{wrong}' for the blank in step {b.get('line', 0) + 1} (correct: '{b['answer']}')"
                    r["mistake"] = ([f"line {b.get('line', 0) + 1}: {wrong}"], [b["answer"]])
                    tasks += [{"kind": qtype, "q": q}, {"kind": qtype, "q": q, "wrong": wrong}]
                elif qtype == "find_bug":
                    wl = next(i for i in range(len(q["pseudocode"])) if i != q["bug_line"])
                    r["wrong"] = (f"Clicked step {wl + 1} ({q['pseudocode'][wl]}) as the bug; "
                                  f"the bug is in step {q['bug_line'] + 1}")
                    r["mistake"] = ([f"suspected line {wl + 1}, which is fine: {q['pseudocode'][wl]}"],
                                    [f"line {q['bug_line'] + 1}"])
                    tasks += [{"kind": qtype, "q": q}, {"kind": qtype, "q": q, "wrongLine": wl}]
                else:
                    order, how = wrong_order(q)
                    attempt = [q["pseudocode"][i] for i in order]
                    r["wrong"] = f"Placed every step but {how}:\n" + "\n".join(attempt)
                    r["mistake"] = (attempt, [q["pseudocode"][i] for i in q["correctOrder"]])
                    tasks += [{"kind": qtype, "q": q}, {"kind": qtype, "q": q, "attempt": attempt}]
                rows.append(r)

    states = browser(tasks)
    for k, r in enumerate(rows):
        before, after = states[2 * k], states[2 * k + 1]
        if after.get("board"):
            r["wrong"] += f"\n\nThe board then shows: {after['board']}"
        r["fallback_before"], r["fallback_after"] = before["greeting"], after["greeting"]
        # what the tutor is told the wrong answer does: the route's own function, so the
        # column shows exactly what the model got (a fill-in run stops before the next
        # open blank; none while hunting a bug)
        r["ran_after"] = tutor_route._answer_run(tutor_route.TutorRequest(
            question_title=r["title"], operation=r["operation"], question_type=r["type"],
            your_answer=after["lines"], correct_answer=after["reference"],
            board_phase=(after["focus"] or {}).get("kind"), answer_run=after.get("run"),
            user_message="-"))
        (r["open_before"], r["open_notes_before"],
         r["guidance_before"], r["notes_before"]) = ask(r["question"], r["type"], before, 0)
        (r["open_after"], r["open_notes_after"],
         r["guidance_after"], r["notes_after"]) = ask(r["question"], r["type"], after, 1, r.pop("mistake"))
        print(f"done {r['operation']:18} {r['type']:10}  "
              f"{len(r['open_before'])} / {len(r['open_after'])} / "
              f"{len(r['guidance_before'])} / {len(r['guidance_after'])} chars", flush=True)

    app.dependency_overrides.clear()
    meta = {"date": date.today().isoformat(), "model": tutor_agent.TUTOR_MODEL,
            "tutor_version": tutor_agent.TUTOR_VERSION, "misconception_mode": settings.misconception_mode,
            "question_source": "authored content (as QUESTION_SOURCE=authored)", "difficulty": 2,
            "opening": "ai"}
    return meta, rows


# ---------------------------------------------------------------- automatic text checks (approximate)
def words(t):
    return len(re.findall(r"[A-Za-z0-9'_.()=!<>-]+", t or ""))


def ends_with_question(t):
    t = re.sub(r"\s*🎬.*$", "", (t or "").strip(), flags=re.S)   # an appended video line is not the reply's end
    return t.rstrip().endswith("?")


# a single wrong pick called a habit ("you've picked that before", "it's in your mistake book")
_PAST = re.compile(r"mistake book|last time|from before|earlier (session|question|attempt)|recurring|"
                   r"(picked|chose|chosen|tried|made|done|put|guessed|pointed|landed)\b[^.?!\n]{0,40}\bbefore\b|"
                   r"(come|came|shown|showed) up[^.?!\n]{0,30}\bbefore\b|tripped you up before|"
                   r"\b(picked|chose|tried|guessed)\b[^.?!\n]{0,40}\bagain\b", re.I)
# the reply starts over from what a linked list is
_BASICS = re.compile(r"chain of (boxes|nodes)|think of (a|the) linked list|a linked list is", re.I)


# the opening hands the student's problem back to them instead of helping: the
# phrasings the professor objected to (2026-12-06, 2026-12-20). "What do you think
# happens when..." after an explanation is the question an opening should end in.
_BOUNCE = re.compile(r"what (are|were) you thinking|what did you expect|what's your (guess|thinking)|"
                     r"which line looks suspicious|where are you stuck|what do you need|"
                     r"which (blank|step) are you (unsure|stuck)", re.I)

MSG_KEYS = ("open_before", "open_after", "guidance_before", "guidance_after")
MSG_LABEL = {"open_before": "(1)", "open_after": "(2)", "guidance_before": "(3a)", "guidance_after": "(3b)"}


def _norm(t):
    return re.sub(r"\s+", "", t or "")


def answer_code(r):
    """The answer as code, for a text search: fill in the blank = the token when it is
    more than a bare word (a bare word like 'head' is everywhere in a correct
    explanation), a call = its name with '('; find the bug = the fixed line."""
    q = r["question"]
    if r["type"] == "fill_blank":
        a = q["blanks"][0]["answer"]
        m = re.match(r"^(\w+)\(", a)
        if m:
            return m.group(1) + "("
        return a if re.search(r"\W", a) else None
    if r["type"] == "find_bug":
        return q.get("fix")
    return None


def shows_answer_code(r, key):
    code = answer_code(r)
    return bool(code) and _norm(code) in _norm(r.get(key))


def mentions_wrong_answer(r, key):
    """Does the message talk about what the student actually did wrong?"""
    q = r["question"]
    text = r.get(key) or ""
    if r["type"] == "fill_blank":
        wrong = re.search(r"Picked '(.+?)'", r["wrong"]).group(1)
        return _norm(wrong) in _norm(text)
    if r["type"] == "find_bug":
        k = int(re.search(r"Clicked step (\d+)", r["wrong"]).group(1))
        return bool(re.search(rf"\b(step|line) {k}\b", text, re.I)) or _norm(q["pseudocode"][k - 1]) in _norm(text)
    return None


def _untitled(r, key):
    """The opening message with the operation's title taken out, so 'the same
    sentence for every operation' is not hidden by the title inside it."""
    return r[key].replace(r["title"], "<title>")


def summary_rows(runs):
    """[(label, how, {(version, type): value})] over the runs {version: rows}."""
    def per(f):
        return {(v, t): f([r for r in rows if r["type"] == t]) for v, rows in runs.items() for t in TYPES}

    def count(pred):
        return lambda rs: f"{sum(1 for r in rs if pred(r))} of {len(rs)}"

    def median_words(key):
        return lambda rs: round(statistics.median(words(r[key]) for r in rs)) if rs else ""

    def median_qmarks(key):
        return lambda rs: statistics.median((r[key] or "").count("?") for r in rs) if rs else ""

    def over_all(pred, keys=MSG_KEYS):
        return lambda rs: f"{sum(bool(pred(r, k)) for r in rs for k in keys)} of {len(keys) * len(rs)}"

    out = [
        ("(1) Different first messages across the 12 operations",
         "How many different texts (1) the operations get, ignoring the operation's name inside it. "
         "1 = every operation gets the same sentence.",
         per(lambda rs: len({_untitled(r, "open_before") for r in rs}))),
        ("(2) First message after a wrong answer is the same text as (1)",
         "Rows where the student sees the same first message before and after a wrong answer.",
         per(count(lambda r: r["open_after"] == r["open_before"]))),
        ("(1)+(2) First message hands the question back",
         "Contains 'what are you thinking', 'what did you expect', 'which line looks suspicious', "
         "'where are you stuck' and the like (out of 2 per row).",
         per(over_all(lambda r, k: _BOUNCE.search(r.get(k) or ""), ("open_before", "open_after")))),
        ("(2) First message talks about the wrong answer the student gave",
         "Fill in the blank: the token they picked appears in it. Find the bug: the step they clicked "
         "('step K', 'line K' or its code) appears in it. Ordering: not counted (read the replies).",
         per(lambda rs: count(lambda r: mentions_wrong_answer(r, "open_after"))(rs)
             if rs and rs[0]["type"] != "ordering" else "n/a")),
    ]
    for key in MSG_KEYS:
        out.append((f"{MSG_LABEL[key]} Median length (words)", "Median word count.", per(median_words(key))))
    for key in MSG_KEYS:
        out.append((f"{MSG_LABEL[key]} Median number of question marks", "Median count of '?'.", per(median_qmarks(key))))
    for key in MSG_KEYS:
        out.append((f"{MSG_LABEL[key]} Ends with a question",
                    "Last character (ignoring an appended video link) is '?'.",
                    per(count(lambda r, k=key: ends_with_question(r[k])))))
    out += [
        ("All four: contains the answer's code",
         "Fill in the blank: the blank's token when it is more than a bare word (for a call, its name and "
         "'('); find the bug: the fixed line. Ordering and bare-word tokens like 'head' are not counted, "
         "so read the replies for answers given in words (out of 4 per row).",
         per(lambda rs: over_all(shows_answer_code)(rs) if rs and rs[0]["type"] != "ordering" else "n/a")),
        ("(2)+(3b) Calls the one wrong answer a past mistake",
         "Says things like 'you've picked that before', 'mistake book', 'last time' (text search; "
         "read the replies to confirm; out of 2 per row).",
         per(over_all(lambda r, k: _PAST.search(r.get(k) or ""), ("open_after", "guidance_after")))),
        ("All four: starts over from what a linked list is",
         "Contains 'chain of boxes', 'think of a linked list', 'a linked list is' (out of 4 per row).",
         per(over_all(lambda r, k: _BASICS.search(r.get(k) or "")))),
        ("All four: video sent", "The tutor called lookup_resource (out of 4 per row).",
         per(over_all(lambda r, k: any("lookup_resource" in n for n in r.get(_NOTES[k]) or [])))),
    ]
    return out


_NOTES = {"open_before": "open_notes_before", "open_after": "open_notes_after",
          "guidance_before": "notes_before", "guidance_after": "notes_after"}


# ---------------------------------------------------------------- workbook
def code_shown(r):
    q, t = r["question"], r["type"]
    if t == "fill_blank":
        out = [f"{i + 1}. {l}" for i, l in enumerate(q["pseudocode"])]
        out.append("")
        for b in q["blanks"]:
            out.append(f"Options for step {b.get('line', 0) + 1}: " + " | ".join(b["options"]))
        return "\n".join(out)
    if t == "find_bug":
        return "\n".join(f"{i + 1}. {l}" for i, l in enumerate(q["pseudocode"]))
    steps = [f"- {l}" for l in q["pseudocode"]] + [f"- {d}   (distractor)" for d in q.get("distractors", [])]
    return "Blocks to arrange (shown shuffled):\n" + "\n".join(steps)


def answer_of(r):
    q, t = r["question"], r["type"]
    if t == "fill_blank":
        return "\n".join(f"Step {b.get('line', 0) + 1}: {b['answer']}" for b in q["blanks"])
    if t == "find_bug":
        return f"Bug in step {q['bug_line'] + 1}\nFix: {q['fix']}\nWhy: {q.get('bug_explanation', '')}"
    return "\n".join(f"{n + 1}. {q['pseudocode'][i]}" for n, i in enumerate(q["correctOrder"]))


def ai_cell(text, notes):
    return (text or "") + (("\n\n[" + "; ".join(notes) + "]") if notes else "")


def write_xlsx(meta, rows, out, before=None, changes=""):
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    A = "Arial"
    body, bold = Font(name=A, size=10), Font(name=A, size=10, bold=True)
    head = Font(name=A, size=10, bold=True, color="FFFFFF")
    fill_head = PatternFill("solid", fgColor="1F4E78")
    fill_fixed = PatternFill("solid", fgColor="595959")
    fill_ai = PatternFill("solid", fgColor="7030A0")
    fill_label = PatternFill("solid", fgColor="DDEBF7")
    fill_fixed_cell = PatternFill("solid", fgColor="F2F2F2")
    fill_old = PatternFill("solid", fgColor="FBE5D6")
    fill_new = PatternFill("solid", fgColor="E2EFDA")
    side = Side(style="thin", color="BFBFBF")
    border = Border(left=side, right=side, top=side, bottom=side)
    wrap = Alignment(wrap_text=True, vertical="top")

    def lines(text, width):
        per = max(8, int(width * 1.15))
        return sum(max(1, math.ceil(len(p) / per)) for p in str(text).split("\n"))

    def sheet(ws, widths, header, header_fills, data, label_cols=1, cell_fills=None, row_fills=None):
        for i, w in enumerate(widths, 1):
            ws.column_dimensions[get_column_letter(i)].width = w
        for c, (t, fl) in enumerate(zip(header, header_fills), 1):
            cell = ws.cell(row=1, column=c, value=t)
            cell.font, cell.fill, cell.border = head, fl, border
            cell.alignment = Alignment(wrap_text=True, vertical="center")
        ws.row_dimensions[1].height = max(lines(t, w) for t, w in zip(header, widths)) * 13 + 6
        for r_i, row in enumerate(data, 2):
            h = 15
            for c, v in enumerate(row, 1):
                cell = ws.cell(row=r_i, column=c, value=v)
                cell.font = bold if c <= label_cols else body
                cell.alignment, cell.border = wrap, border
                if row_fills and row_fills[r_i - 2] and c > label_cols:
                    cell.fill = row_fills[r_i - 2]
                elif c <= label_cols:
                    cell.fill = fill_label
                elif cell_fills and cell_fills[c - 1]:
                    cell.fill = cell_fills[c - 1]
                h = max(h, lines(v if v is not None else "", widths[c - 1]) * 13 + 6)
            ws.row_dimensions[r_i].height = min(409, h)
        ws.freeze_panes = ws.cell(row=2, column=label_cols + 1)
        ws.auto_filter.ref = f"A1:{get_column_letter(len(header))}{len(data) + 1}"

    wb = Workbook()
    ws = wb.active
    ws.title = "Read me"
    ws.column_dimensions["A"].width = 28
    ws.column_dimensions["B"].width = 110
    t = ws.cell(row=1, column=1, value="What the AI tutor says, for every operation and question type")
    t.font = Font(name=A, size=14, bold=True)
    ai_open = meta.get("opening") == "ai"
    info = [
        ("Purpose", "Record what the tutor says in four moments, for all 12 operations of units 1-5 and all three "
                    "question types, so we can judge whether it helps the student: explains first, then asks one "
                    "real Socratic question, and never gives the answer away."),
        ("The situations",
         "(1) The student opens the tutor before answering anything.\n"
         "(2) The student answers wrong once, then opens the tutor (the column 'Wrong answer we simulated' says what "
         "they did and what the board then shows them).\n"
         f"(3a) Right after (1), the student types \"{GUIDANCE}\" (same conversation).\n"
         f"(3b) Right after (2), the student types \"{GUIDANCE}\" (same conversation).\n"
         "(1)+(3a) and (2)+(3b) are two separate conversations, each with a brand-new student."),
        ("Who writes (1) and (2)",
         ("The AI. Opening the tutor sends the AI a message from the game saying what just happened (for example "
          "'the student opened the tutor right after a wrong answer in this blank'), with an instruction: help "
          "first, so explain what their answer does on the list on their board, or what this step has to get done; "
          "then ask ONE question; never give the answer. The fixed text that used to open the chat is only shown "
          "now if the AI cannot be reached." if ai_open else
          "Fixed text built in the browser (frontend/src/services/tutorOpener.js), from the question type and "
          "where the student is on the board. The AI was only called when the student typed something.")),
        ("How the replies were produced",
         "Through the real tutor route (/api/ai/tutor/stream) with the real model, an in-memory database and the same "
         "requests the browser sends: the board's lines, a note saying where the student is and which lists are on "
         "the board, the correct answer the browser passes and the error count. For (2) the wrong answer was also "
         "stored in the mistake book, as the browser does."),
        ("Settings", f"Date: {meta['date']}. Model: {meta['model']}. Tutor version: {meta['tutor_version']}. "
                     f"Misconception mode: {meta['misconception_mode']} (no misconception evidence reaches the tutor). "
                     f"Questions: {meta['question_source']}, medium difficulty (where a new student starts), first content variant."),
    ]
    if before:
        bm = before["meta"]
        info.append(("Compared with", f"The run of {bm['date']} (tutor version {bm['tutor_version']}, "
                                      f"first message: {'AI' if bm.get('opening') == 'ai' else 'fixed text'}), "
                                      f"same questions and the same simulated wrong answers."))
    if changes:
        info.append(("What changed since then", changes))
    info += [
        ("Sheets", "Tutor replies: this run's four messages side by side, one row per operation and question type.\n"
                   + ("Before vs after: the earlier run and this run, two rows per operation and type.\n"
                      "Summary: automatic counts over both runs (approximate text checks; read the replies).\n"
                      if before else "")
                   + "Questions: the code the student saw, the correct answer and the step hints for each row."),
        ("Colours", "Purple column headers = AI replies; grey = fixed text."
                    + (" In 'Before vs after', orange rows = before, green rows = after." if before else "")),
        ("Each reply was run once", "AI replies vary from run to run; one run shows typical behaviour, not a rate."),
    ]
    for i, (k, v) in enumerate(info, 3):
        a, b = ws.cell(row=i, column=1, value=k), ws.cell(row=i, column=2, value=v)
        a.font, a.fill, b.font = bold, fill_label, body
        a.alignment = b.alignment = wrap
        a.border = b.border = border
        ws.row_dimensions[i].height = min(409, lines(v, 110) * 13 + 6)

    who = "[AI reply]" if ai_open else "[fixed text, no AI]"
    four = [f"(1) Opens the tutor before answering\n{who}",
            f"(2) Opens the tutor after one wrong answer\n{who}",
            f"(3a) Then types \"{GUIDANCE}\"\n[AI reply]",
            f"(3b) Then types \"{GUIDANCE}\" (after the wrong answer)\n[AI reply]"]
    four_cmp = ["(1) Opens the tutor before answering", "(2) Opens the tutor after one wrong answer",
                f"(3a) Then types \"{GUIDANCE}\"\n[AI reply]",
                f"(3b) Then types \"{GUIDANCE}\" (after the wrong answer)\n[AI reply]"]

    def msgs(r):
        return [ai_cell(r["open_before"], r.get("open_notes_before")), ai_cell(r["open_after"], r.get("open_notes_after")),
                ai_cell(r["guidance_before"], r["notes_before"]), ai_cell(r["guidance_after"], r["notes_after"])]

    def version(m, when):
        first = "AI first message" if m.get("opening") == "ai" else "fixed first message"
        return f"{when} ({m['date']}, v{m['tutor_version']}, {first})"

    data = [[r["unit"], r["operation"], TYPE_LABEL[r["type"]], r["task"], r["wrong"], *msgs(r)] for r in rows]
    sheet(wb.create_sheet("Tutor replies"), [16, 17, 13, 20, 34, 38, 38, 55, 55],
          ["Unit", "Operation", "Question type", "Task shown", "Wrong answer we simulated", *four],
          [fill_head] * 5 + [fill_ai if ai_open else fill_fixed] * 2 + [fill_ai] * 2, data, label_cols=3,
          cell_fills=[None] * 5 + [None if ai_open else fill_fixed_cell] * 2 + [None] * 2)

    if before:
        old = {(r["operation"], r["type"]): r for r in before["rows"]}
        cmp_data, fills = [], []
        for r in rows:
            o = old.get((r["operation"], r["type"]))
            if o:
                cmp_data.append([r["unit"], r["operation"], TYPE_LABEL[r["type"]],
                                 version(before["meta"], "Before"), *msgs(o)])
                fills.append(fill_old)
            cmp_data.append([r["unit"], r["operation"], TYPE_LABEL[r["type"]],
                             version(meta, "After"), *msgs(r)])
            fills.append(fill_new)
        sheet(wb.create_sheet("Before vs after"), [16, 17, 13, 16, 40, 40, 55, 55],
              ["Unit", "Operation", "Question type", "Version", *four_cmp],
              [fill_head] * 4 + [fill_ai] * 4, cmp_data, label_cols=3, row_fills=fills)

        runs = {"before": [r for r in before["rows"] if (r["operation"], r["type"]) in {(x["operation"], x["type"]) for x in rows}],
                "after": rows}
        srows = summary_rows(runs)
        cols = [(v, t) for t in TYPES for v in ("before", "after")]
        sdata = [[label, *[vals[c] for c in cols], how] for label, how, vals in srows]
        sheet(wb.create_sheet("Summary"), [44] + [13] * 6 + [60],
              ["What was counted", *[f"{TYPE_LABEL[t]}\n{v}" for v, t in cols], "How it was counted"],
              [fill_head] + [fill_head, fill_head] * 3 + [fill_head], sdata, label_cols=1,
              cell_fills=[None] + [fill_old, fill_new] * 3 + [None])

    def fallback(r):
        if "fallback_before" not in r:
            return ""
        return f"(1) {r['fallback_before']}\n\n(2) {r['fallback_after']}"

    qdata = [[r["unit"], r["operation"], TYPE_LABEL[r["type"]], r["task"], code_shown(r), answer_of(r),
              "\n".join(f"Step {i + 1}: {h}" for i, h in enumerate(r["question"].get("step_hints") or [])),
              fallback(r), r.get("ran_after") or "(nothing run: no wrong answer, or still looking for the bug)"]
             for r in rows]
    sheet(wb.create_sheet("Questions"), [16, 17, 13, 20, 50, 45, 60, 50, 70],
          ["Unit", "Operation", "Question type", "Task shown", "Code the student saw", "Correct answer",
           "Step hints (the boards show one after a wrong answer)",
           "Fixed first message, shown only when the AI cannot be reached",
           "(2) What the game ran: the wrong answer as code on the board, given to the AI as fact"],
          [fill_head] * 7 + [fill_fixed, fill_head], qdata, label_cols=3)
    Path(out).parent.mkdir(parents=True, exist_ok=True)
    wb.save(out)


def most_calls(ops_filter, types_filter) -> int:
    """The most paid calls run() can make (a turn retried after a network error aside)."""
    from app.services import curriculum
    ops = [op for unit in curriculum.UNITS for op in unit.ops if not ops_filter or op in ops_filter]
    types = [t for t in TYPES if not types_filter or t in types_filter]
    return len(ops) * len(types) * REPLIES * LOOP_MAX


def approved(calls: int, n: int | None) -> bool:
    """Every call is paid: run only when --approve-calls is exactly the most this run can make."""
    if calls == 0 or n == calls:
        return True
    print(f"Refused: this run can make up to {calls} paid model call(s). "
          f"Pass --approve-calls {calls} once the calls and their cost are approved.")
    return False


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", required=True)
    ap.add_argument("--ops", default="")
    ap.add_argument("--types", default="")
    ap.add_argument("--from-json", default="")
    ap.add_argument("--before", default="")
    ap.add_argument("--changes", default="")
    ap.add_argument("--approve-calls", type=int, default=None, metavar="N",
                    help="the most paid calls this run can make, as printed without this flag")
    a = ap.parse_args()
    js = Path(a.out).with_suffix(".json")
    if a.from_json:
        saved = json.loads(Path(a.from_json).read_text(encoding="utf-8"))
        meta, rows = saved["meta"], saved["rows"]
    else:
        ops, types = {o for o in a.ops.split(",") if o}, {t for t in a.types.split(",") if t}
        if not approved(most_calls(ops, types), a.approve_calls):
            return 2
        meta, rows = run(ops, types)
        js.parent.mkdir(parents=True, exist_ok=True)
        js.write_text(json.dumps({"meta": meta, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
        print("saved", js)
    before = json.loads(Path(a.before).read_text(encoding="utf-8")) if a.before else None
    write_xlsx(meta, rows, a.out, before, a.changes)
    print("saved", a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
