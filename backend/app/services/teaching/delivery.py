"""May Mira say this? (TA6.5 section 7.2, architecture 9.4.) Group B's words are
written by the model; these checks are the server's, run on every line before it
reaches the student. A line that fails one does not show: Group A's move for the
same moment runs in its place (orchestrator._choose: the rule's proposal).

  too_long        the text over 600 characters, the question over 200, the title over 60
  unsafe_content  a link, markup or a code fence; or the answer early:
                    fill-in      an open blank's token said as the answer ("put head
                                 in the blank", "use `head`"), or its line filled in
                    find the bug while the line is looked for: a line the student has
                                 not ruled out, by number, place ("the line after",
                                 "the other lines") or by code only that line has; the fix
                    the fix      the fix's own code
                    ordering     two lines quoted in a working order the student's
                                 order does not have; a line said to come first / last
                                 where every working order puts it and theirs does not
                  The final hint, once the server makes it available, frees the step it
                  shows (fill-in: that blank; find the bug: the bug line); nothing else.
  ungrounded      a number the server did not give (the board's values, the new value,
                  the index, a line number, the run, the smaller example's list), or code
                  naming something the program, the options on the board and the
                  student's picks do not have
  overclaim       mastery, a score or a label about the student ("you've mastered",
                  "careless", "90%")
  vague           an empty prompt ("What do you think?", "Try again", "the other lines")
                  with nothing new said to a student who is stuck; nothing said at all
  repeated        the same words as one of Mira's last lines on this question, or the
                  same question asked again in other words

Only leaks written as code or as a place are caught. A leak in plain English ("make
the node first") is the prompt's job and the teacher review's (the paired
evaluation, TA6.5 phase E). Every check is a pure function of the line and the
`guard` material lesson_teacher.guard_material builds from the private grading.
"""
from __future__ import annotations

import re

MAX_TEXT = 600
MAX_QUESTION = 200
MAX_TITLE = 60
REPEAT_JACCARD = 0.6         # words shared with one of Mira's last lines on the question
REPEAT_QUESTION = 0.5        # a question asked again in other words
STUCK_WORDS = 12             # a stuck student gets at least this many words beside an empty prompt

_LINK = re.compile(r"https?://|www\.|<\s*/?\s*[a-z][^>]*>|```", re.I)
_OVERCLAIM = re.compile(
    r"\bmaster(?:ed|s|y|ing)?\b|\bexpert\b|\bgenius\b|\bcareless\b|\blazy\b|\bslow learner\b|\bvisual learner\b|"
    r"\b(?:bad|terrible|hopeless|natural) at\b|\bborn (?:programmer|coder)\b|"
    r"\byou(?:'ve| have) (?:now )?(?:got|learned|nailed) (?:it|this) (?:down|all)\b|"
    r"\byou (?:now )?(?:fully|completely|perfectly) (?:understand|know|get)\b|"
    r"\b(?:fully|completely|perfectly) understand\b|\d\s*%|\bpercent\b", re.I)
_EMPTY = re.compile(
    r"what do you think\??|(?:just )?try (?:it )?again\.?|any ideas\??|what did you expect\??|"
    r"what are you thinking\??|which line looks suspicious(?: to you)?(?: so far)?\??|"
    r"what do you notice\??|can you figure (?:it|this) out\??|give it (?:another|a) (?:try|shot)\.?|"
    r"keep (?:trying|going)\.?|have another look\.?|look again\.?|think about it\.?", re.I)
_OTHER_LINES = re.compile(r"\b(?:the )?other lines?\b|\bremaining lines?\b|\brest of the (?:lines|code|program)\b",
                          re.I)
_STOP = frozenset("""a an the and or but if so to of in on at by for with from into onto as is are was were be been
being it its this that these those there here then than what which who how why when where do does did done not
no yes you your yours we our i me my he she they them their his her one ones just only also very can could
should would will shall may might must have has had get got let lets now next up down out over under again
still yet any some all each every more most much many such same other own same too""".split())
_ORDINAL = {"first": 1, "second": 2, "third": 3, "fourth": 4, "fifth": 5, "sixth": 6, "seventh": 7,
            "eighth": 8, "ninth": 9, "tenth": 10, "1st": 1, "2nd": 2, "3rd": 3, "4th": 4, "5th": 5,
            "6th": 6, "7th": 7, "8th": 8, "9th": 9, "10th": 10}
_NUMWORD = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8,
            "nine": 9, "ten": 10}
_LINE_NO = re.compile(r"\b(?:line|step)s?\s+(\d+|one|two|three|four|five|six|seven|eight|nine|ten)\b"
                      r"(?:\s*(?:-|–|to|and|or|,)\s*(\d+))?", re.I)
_LINE_ORD = re.compile(r"\b(first|second|third|fourth|fifth|sixth|seventh|eighth|ninth|tenth|1st|2nd|3rd|4th|"
                       r"5th|6th|7th|8th|9th|10th|last|final)\s+(?:line|step)\b", re.I)
_LINE_REL = re.compile(r"\b(?:next|previous|following|preceding|earlier|later)\s+(?:line|step)s?\b|"
                       r"\b(?:line|step)s?\s+(?:before|after|above|below|underneath)\b|"
                       r"\b(?:lines|steps)\s+(?:above|below)\b", re.I)
_FIRST = re.compile(r"\b(?:first|start(?:s)? with|begin(?:s)? with|step 1|at the (?:start|top|beginning))\b", re.I)
_LAST = re.compile(r"\b(?:last|finally|end(?:s)? with|at the (?:end|bottom))\b", re.I)
_TICKS = re.compile(r"`([^`]+)`")
_DOTTED = re.compile(r"\b[A-Za-z_]\w+(?:\.[A-Za-z_]\w+)+\b")
_CALL = re.compile(r"\b[A-Za-z_]\w*\s*\([^()]*\)")
_IDENT = re.compile(r"[A-Za-z_]\w*")
_NUMBER = re.compile(r"(?<![\w.])\d+(?![\w])")
GIVE = (r"(?:use|put|write|choose|pick|select|type|enter|fill in|fill it with|try|answer is|"
        r"should be|needs to be|has to be|must be|is just|goes in|belongs in)")


def squash(s: str) -> str:
    """Code compared without spaces, backticks or a closing semicolon."""
    return re.sub(r"[\s`]+", "", str(s or "")).rstrip(";")


def words(s: str) -> set[str]:
    return {w for w in re.findall(r"[a-z0-9]+", (s or "").lower()) if len(w) >= 3 and w not in _STOP}


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def _distinct(token: str) -> bool:
    """A token that can only be code (a pointer chain, a call, an operator): said
    anywhere, it is the answer. A bare name (head, NULL) is a word too."""
    return bool(re.search(r"[^\w]", token.strip())) or bool(re.search(r"\d", token))


def _gives(text: str, token: str) -> bool:
    """A bare name said AS the answer ("use head", "the blank is `head`", "head goes
    there"). Said otherwise ("`head` still points at 72") it is a word of the lesson."""
    t = re.escape(token.strip())
    if re.search(rf"\b{GIVE}\s+(?:the\s+|a\s+)?`?{t}`?(?![\w.])", text, re.I):
        return True
    if re.search(rf"\b(?:blank|gap|___|slot)\b[^.?!]{{0,40}}(?<![\w.]){t}(?![\w.(])", text, re.I):
        return True
    if re.search(rf"(?<![\w.]){t}(?![\w.(])[^.?!]{{0,30}}\b(?:goes|belongs|fits|fills?)\b", text, re.I):
        return True
    return False


def _chunks(text: str) -> set[str]:
    """Code written in the line: backticked spans, pointer chains, calls (squashed)."""
    out = {squash(m) for m in _TICKS.findall(text)}
    out |= {squash(m) for m in _DOTTED.findall(text)}
    out |= {squash(m) for m in _CALL.findall(text)}
    return {c for c in out if len(c) >= 3}


def _line_numbers(text: str) -> set[int]:
    out: set[int] = set()
    for m in _LINE_NO.finditer(text):
        a = m.group(1).lower()
        n = int(a) if a.isdigit() else _NUMWORD.get(a)
        if n:
            out.add(n)
        if m.group(2):
            hi = int(m.group(2))
            if n and n < hi <= n + 20:
                out.update(range(n, hi + 1))
    return out


def _ordinal_lines(text: str, count: int) -> set[int]:
    out = set()
    for m in _LINE_ORD.finditer(text):
        w = m.group(1).lower()
        out.add(count if w in ("last", "final") else _ORDINAL[w])
    return out


# ── the checks ────────────────────────────────────────────────────────────────

def _too_long(d: dict) -> str | None:
    if len(d.get("text") or "") > MAX_TEXT:
        return "text"
    if len(d.get("question") or "") > MAX_QUESTION:
        return "question"
    if len(d.get("title") or "") > MAX_TITLE:
        return "title"
    return None


def _leak_blank(text: str, g: dict) -> str | None:
    for i, a in enumerate(g.get("open_answers") or []):
        if i == 0 and g.get("final_ok"):
            continue                                     # the final hint may show this blank
        token, filled = a.get("token") or "", a.get("filled") or ""
        if filled and squash(filled) and squash(filled) in squash(text):
            return "blank_line"
        if not token.strip():
            continue
        if _distinct(token):
            # code only the answer has; one already on the board (a solved line, their own pick) is not news
            if squash(token) in squash(text) and not any(squash(token) in v for v in _visible(g)):
                return "blank_token"
            continue
        if _gives(text, token):
            return "blank_token"
    return None


def _visible(g: dict) -> list[str]:
    """What the student already sees: the code as shown (open blanks as ___), their picks."""
    return [squash(x) for x in list(g.get("lines") or []) + list(g.get("picks") or []) if x]


def _leak_hunt(text: str, g: dict) -> str | None:
    lines = g.get("lines") or []
    bug = g.get("bug_line")
    ruled_out = {i + 1 for i in g.get("ruled_out") or []}
    free = ruled_out | ({bug + 1} if g.get("final_ok") and bug is not None else set())
    named = _line_numbers(text) | _ordinal_lines(text, len(lines))
    if named - free:
        return "line_number"
    if _LINE_REL.search(text):
        return "line_place"
    if _OTHER_LINES.search(text):
        return "other_lines"
    if bug is None or bug >= len(lines):
        return None
    if g.get("final_ok"):
        own = set()
    else:
        own = {c for c in _chunks(text) if c in squash(lines[bug])
               and not any(c in squash(other) for j, other in enumerate(lines) if j != bug)}
        if squash(lines[bug]) and squash(lines[bug]) in squash(text):
            return "bug_line_text"
    if own:
        return "bug_line_code"
    return _leak_fix(text, g)


def _leak_fix(text: str, g: dict) -> str | None:
    fix = g.get("fix") or ""
    if not fix or (g.get("final_ok") and g.get("phase") == "fix"):
        return None
    if squash(fix) and squash(fix) in squash(text):
        return "fix"
    others = [squash(g.get("buggy") or "")] + [squash(w) for w in g.get("wrong_fixes") or []]
    seen = _visible(g)
    for c in _chunks(text):
        if c in squash(fix) and not any(c in o for o in others) and not any(c in v for v in seen):
            if not re.fullmatch(r"\d+", c):
                return "fix"
    return None


def _leak_order(text: str, g: dict) -> str | None:
    orders = g.get("valid_orders") or []
    if not orders:
        return None
    steps = sorted({ln for o in orders for ln in o}, key=lambda ln: -len(squash(ln)))
    flat = squash(text)
    where: dict[str, int] = {}
    for ln in steps:
        s = squash(ln)
        k = flat.find(s) if s else -1
        if k >= 0 and not any(k >= w and k < w + len(squash(o)) for o, w in where.items()):
            where[ln] = k
    attempt = g.get("attempt") or []
    quoted = sorted(where, key=where.get)
    for i, a in enumerate(quoted):
        for b in quoted[i + 1:]:
            works = any(a in o and b in o and o.index(a) < o.index(b) for o in orders)
            theirs = a in attempt and b in attempt and attempt.index(a) < attempt.index(b)
            if works and not theirs:
                return "order_pair"
    for ln in quoted:
        first = all(o and o[0] == ln for o in orders)
        last = all(o and o[-1] == ln for o in orders)
        theirs_first = bool(attempt) and attempt[0] == ln
        theirs_last = bool(attempt) and attempt[-1] == ln
        near = _near(text, ln)
        if first and not theirs_first and near and _FIRST.search(near):
            return "order_first"
        if last and not theirs_last and near and _LAST.search(near):
            return "order_last"
    return None


def _near(text: str, line: str) -> str | None:
    """The sentence that quotes this line (code compared squashed)."""
    for sentence in re.split(r"(?<=[.!?])\s+", text):
        if squash(line) and squash(line) in squash(sentence):
            return sentence
    return None


def _unsafe(text: str, g: dict) -> str | None:
    if _LINK.search(text):
        return "markup"
    phase = g.get("phase")
    if phase == "blank":
        return _leak_blank(text, g)
    if phase == "hunt":
        return _leak_hunt(text, g)
    if phase == "fix":
        return _leak_fix(text, g)
    if phase == "order":
        return _leak_order(text, g)
    return None


def _ungrounded(text: str, g: dict) -> str | None:
    allowed = set(g.get("numbers") or [])
    for m in _NUMBER.finditer(text):
        if int(m.group()) not in allowed:
            return f"number:{m.group()}"
    names = set(g.get("names") or [])
    code = list(_TICKS.findall(text)) + _DOTTED.findall(text)
    for span in code:
        for ident in _IDENT.findall(span):
            if ident not in names and not ident.isdigit():
                return f"name:{ident[:20]}"
    return None


def _vague(d: dict, *, stuck: bool, needs_words: bool) -> str | None:
    text, question = d.get("text") or "", d.get("question") or ""
    whole = f"{text} {question}".strip()
    if needs_words and not whole:
        return "empty"
    if _OTHER_LINES.search(whole) and re.search(r"\bsame (?:kind of )?question\b", whole, re.I):
        return "other_lines"
    if not whole:
        return None
    rest = _EMPTY.sub(" ", whole)
    if _EMPTY.search(whole) and stuck and len(re.findall(r"[A-Za-z0-9']+", rest)) < STUCK_WORDS:
        return "empty_prompt"
    if question and _EMPTY.fullmatch(question.strip()):
        return "empty_question"                          # say nothing rather than that (no question is fine)
    return None


def _repeated(d: dict, g: dict) -> str | None:
    mine = words(f"{d.get('text') or ''} {d.get('question') or ''}")
    for said in (g.get("said") or [])[-3:]:
        if jaccard(mine, words(said)) >= REPEAT_JACCARD:
            return "said"
    q = words(d.get("question") or "")
    for asked in (g.get("asked") or [])[-3:]:
        if q and jaccard(q, words(asked)) >= REPEAT_QUESTION:
            return "question"
    return None


def check(d: dict | None, g: dict, *, stuck: bool, needs_words: bool) -> tuple[str, str] | None:
    """(reason, detail) for the first check this line fails, else None. `needs_words`:
    the action says something of its own (explain, ask, a smaller example)."""
    d = d or {}
    long_ = _too_long(d)
    if long_:
        return "too_long", long_
    whole = " ".join(x for x in (d.get("title"), d.get("text"), d.get("question")) if x)
    if not g.get("open_book"):
        unsafe = _unsafe(whole, g)
        if unsafe:
            return "unsafe_content", unsafe
    elif _LINK.search(whole):
        return "unsafe_content", "markup"
    ungrounded = _ungrounded(whole, g)
    if ungrounded:
        return "ungrounded", ungrounded
    if _OVERCLAIM.search(whole):
        return "overclaim", "words"
    vague = _vague(d, stuck=stuck, needs_words=needs_words)
    if vague:
        return "vague", vague
    rep = _repeated(d, g)
    if rep:
        return "repeated", rep
    return None
