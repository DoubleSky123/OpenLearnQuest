"""May Mira say this? (TA6.5 section 7.2, architecture 9.4; the disclosure policy of the TA6.6
conversation remediation.) Group B's words are written by the model; these checks are the
server's, run on every line before it reaches the student. A line that fails one does not
show: the teaching line made without a model does (tutoring.teach).

What is kept back is a DIRECT answer, and nothing else. A sentence from which a student could
work the answer out is teaching: what their pick does, why it is a problem, what the line has to
bring about, how a name and an arrow behave, another list, one option after the other.

  too_long        the text over 900 characters, the question over 240, the title over 60
                  (guards.settle shortens what can be shortened first)
  unsafe_content  a link, markup or a code fence; or the answer early:
                    fill-in      the option of an open blank said AS the answer ("put head in
                                 the blank", "`head` is right", "it has to lead to `head`"), its
                                 line filled in, in code or in words, or its code singled out.
                                 Naming the options side by side, or the one the student
                                 proposed with a reason, is no leak
                    find the bug while the line is looked for: the bug line by number, unless
                                 they asked about that line; a line they have not clicked judged
                                 or pointed at ("look at line 3", "line 2 is fine"), by number or
                                 place; the bug line's own code; the fix
                    the fix      the fix's own code, or what only it has said as the answer
                    ordering     three steps quoted in a working order the student's order does
                                 not have; two of them told as an instruction ("put `a` and then
                                 `b`"); a line said to come first / last where every working order
                                 puts it and theirs does not
                  The final hint, once the server makes it available, frees the step it
                  shows (fill-in: that blank; find the bug: the bug line); nothing else.
  ungrounded      a number the server did not give (the board's values, the new value,
                  the index, a line number, the run, the lists of the teaching notes), or code
                  naming something the program, the options on the board, the notes and the
                  student's picks do not have; or a place that was never true: "head points
                  to 20", "10 → 30", "the last node is 20" on a list where, in no program
                  that was run for this question, a name or an arrow ever led there (TA6.6 F).
                  A sentence with "if", "should", "not" and the like is not read as a claim.
                  Or a statement about lists in general that the catalog rules out: "NULL is
                  another node", "the order does not matter" (misstatements.contradicts)
  overclaim       mastery, a score or a label about the student ("you've mastered",
                  "careless", "90%")
  vague           an empty prompt ("What do you think?", "Try again", "the other lines")
                  with nothing new said to a student who is stuck; nothing said at all;
                  to a typed question: only questions back, whatever the move is called, no
                  fact of this exercise, or none about what they asked about (TA6.6 F)
  repeated        the same words as one of Mira's last lines on this question, or the
                  same question asked again in other words; after a question that did not
                  help, one about the same thing

Only leaks written as code or as a place are caught. A leak in plain English ("make
the node first") is the prompt's job and the teacher review's (the paired
evaluation, TA6.5 phase E). Every check is a pure function of the line and the
`guard` material lesson_teacher.guard_material builds from the private grading.
"""
from __future__ import annotations

import re

from . import concepts, misstatements

MAX_TEXT = 900
MAX_QUESTION = 240
MAX_TITLE = 60
REPEAT_JACCARD = 0.6         # words shared with one of Mira's last lines on the question
REPEAT_QUESTION = 0.5        # a question asked again in other words
REPEAT_ABOUT = 0.6           # after a question that did not help: how much of the new one it may share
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
_LINE_REL = re.compile(r"\b(?:next|previous|following|preceding|earlier|later)\s+lines?\b|"
                       r"\blines?\s+(?:before|after|above|below|underneath)\b", re.I)
# a line pointed at, or judged. Without one of these a sentence only says what a line does
_POINTED = re.compile(r"\b(?:look|check|focus|examine|inspect|watch|consider|compare|worth|attention|suspicious|suspect|click|pick|choose|"
                      r"start (?:with|at|from))\b", re.I)
_JUDGED = re.compile(r"\b(?:bugs?|buggy|wrong|mistakes?|problems?|broken|errors?|incorrect|culprit|issue|faulty?|fine|correct|right|okay|ok|"
                     r"innocent|clean|does (?:its|the) job|works|should|instead)\b", re.I)
_A_RULE = re.compile(r"\b(?:first|last|only|one)\s+line\s+(?:that|which|where|whose)\b", re.I)    # how to look, not where
_THING = r"(?!\s+(?:node|box|value|element|item|arrow|number|half|name|one|pass|place|position|list)s?\b)"
_FIRST = re.compile(rf"\b(?:first{_THING}|start(?:s)? with|begin(?:s)? with|step 1|at the (?:start|top|beginning)(?! of the list))\b", re.I)
_LAST = re.compile(rf"\b(?:last{_THING}|finally|end(?:s)? with|at the (?:end|bottom)(?! of the list))\b", re.I)
_TOLD_ORDER = re.compile(r"\b(?:put|place|move|swap|drag|goes|go|comes?|should|must|has to|have to|needs? to|first|then|before|after|"
                         r"followed by|followed directly|next comes|directly)\b|→|->", re.I)
_TICKS = re.compile(r"`([^`]+)`")
_DOTTED = re.compile(r"\b[A-Za-z_]\w+(?:\.[A-Za-z_]\w+)+\b")
_CALL = re.compile(r"\b[A-Za-z_]\w*\s*\([^()]*\)")
_IDENT = re.compile(r"[A-Za-z_]\w*")
_NUMBER = re.compile(r"(?<![\w.])\d+(?![\w])")
# a claim about where something points (TA6.6 F): `head` points to 20, 10 → 30, the arrow out of 10 leads to NULL
_SPOT = r"`?(NULL|null|itself|\d+)`?(?!\w|\.\w)"
_HOW = r"(?:(?:now|still|then|already|only|just)\s+)*"
_POINTS = re.compile(rf"`?(?<![\w.])([A-Za-z_]\w*(?:\.next)?|\d+)`?\s+{_HOW}(?:is\s+{_HOW}(?:pointing|leading)|points?|leads?)\s+{_HOW}"
                     rf"(?:back\s+)?(?:to|at)\s+(?:the\s+)?(?:node\s+)?{_SPOT}")
_IS_AT = re.compile(rf"`?(?<![\w.])([A-Za-z_]\w*(?:\.next)?)`?\s+is\s+{_HOW}(?:(?:at|on)\s+(?:the\s+)?(?:node\s+)?)?{_SPOT}")
_OUT_OF = re.compile(rf"\barrow\s+(?:out\s+of|from|of)\s+(?:node\s+)?`?(\d+)`?\s+{_HOW}(?:points?|leads?|goes)\s+{_HOW}(?:to|at)\s+(?:node\s+)?{_SPOT}")
_TERM = r"`?\w+(?:\.[A-Za-z_]\w*)*`?"
_ARROWS = re.compile(rf"{_TERM}(?:\s*(?:→|->)\s*{_TERM})+")
_END = re.compile(r"\b(first|last)\s+node\s+is\s+(?:now\s+|still\s+)?(?:node\s+)?`?(\d+)`?(?!\w|\.\w)", re.I)
_NO_CLAIM = re.compile(r"\b(?:if|would|should|could|must|might|may|can|needs?|wants?|ha(?:s|ve) to|not|never|no longer|nothing|instead|"
                       r"until|unless|suppose|imagine|goal|wanted)\b|n['’]t\b|\?\s*$", re.I)
CONCEPT = re.compile(r"\b(?:null|nodes?|arrows?|links?|pointers?|lists?|loops?|value|memory|end of the list)\b", re.I)
_SAME = {"points": "point", "pointing": "point", "pointed": "point", "leads": "lead", "leading": "lead", "stops": "stop",
         "stopped": "stop", "moves": "move", "moved": "move", "moving": "move", "nodes": "node", "arrows": "arrow", "lists": "list",
         "lines": "line", "runs": "run", "happens": "happen", "goes": "go", "lead": "point", "end": "stop", "ends": "stop",
         "finish": "stop", "finishes": "stop", "halt": "stop", "go": "move"}
# words of the lesson a line may set in code type although no program has them
PLAIN = frozenset("node nodes list lists arrow arrows pointer pointers box boxes link links name names null None free".split())
ANSWER_WORDS = 6             # a typed question gets at least this many words that are not a question
GIVE = (r"(?:use|using|put|putting|write|choose|choosing|pick|picking|select|selecting|type|enter|fill in|fill it with|try|answer is|"
        r"should be|needs to be|has to be|must be|is just|goes in|belongs in)")
_A_FEW = r"(?:(?:the|a|an|option|value|name|pointer|here|just|simply|only|word|variable|in|with|it|to|be)\s+){0,4}"
_HAS_TO = r"(?:should|needs?|has|have|must|ought|want|wants|supposed|going)"
_LEAD = (r"(?:point|lead|go|hold|be|become|equal|store|take|attach|connect|link|return|get|copy|start|begin|set|refer|join|assign|move|stop|end)"
         r"(?:s|es|ed|ing)?")
_TO = r"(?:(?:to|at|with|from|as|in|on|onto|back|up|equal|the|a|value|node|old|first|current|of|now|then|again|directly|instead|just|be|set)\s+){0,5}"
_DO_IT = (r"^\W*(?:(?:so|then|now|first|next|just|here|and|you can|please|let[’']?s)\W+){0,3}(?:set|point|link|connect|make|let|have|attach|join|hook|aim|"
          r"direct|move|assign|give)\b")                  # a sentence that tells them what to do
_SAME_AS = r"(?:the\s+same\s+(?:node|box|place|thing)\s+(?:as|that|which|where)\s+)|(?:what(?:ever)?|where(?:ver)?)\s+|the\s+(?:node|box)\s+(?:that\s+|which\s+)?"
_RIGHT = r"(?:right|correct|the answer|the one|the missing|the solution|what (?:it|you|the line|this line|line \d+) needs?|the best|a good (?:choice|pick))"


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
    """Code that can only be code (a pointer chain, a call, an operator): named alone, it points at
    the answer. A bare name (head, NULL) or a number is a word of the lesson too."""
    return bool(re.search(r"[^\w]", token.strip()))


def _has(code: str, text: str) -> bool:
    """Is this code in the text, whole (spaces and backticks aside)? `head` is not in `head.next`."""
    rx = _code(code)
    return bool(rx) and re.search(rx, str(text or "").replace("`", "")) is not None


def _code(code: str) -> str:
    """The pattern of this code, whole; empty for none."""
    atoms = re.findall(r"\w+|[^\w\s]", str(code or "").replace("`", "").rstrip("; "))
    return r"(?<![\w.])" + r"\s*".join(map(re.escape, atoms)) + r"(?![\w(])(?!\.\w)" if atoms else ""


def _gives(text: str, token: str) -> bool:
    """A token said AS the answer ("use head", "the blank is `head`", "head goes there", "`head` is
    right", "it has to lead to `head`"). Said otherwise ("`head` still points at 72", "a walk
    starts at `head`") it is a word of the lesson."""
    t = rf"(?<![\w.])`?{re.escape(token.strip())}`?(?![\w(])(?!\.\w)"
    for sentence in _sentences(text):
        if any(re.search(rx, sentence, re.I) for rx in (
                rf"\b{GIVE}\s+{_A_FEW}{t}",
                rf"(?:\b(?:blank|gap|slot)\b|___)[^.?!]{{0,40}}{t}",
                rf"{t}[^.?!]{{0,30}}\b(?:goes (?:there|here|in|into|next|on line)|belongs|fits|fills?)\b",
                rf"{t}\s+(?:is|would be|must be|has to be|looks)\s+(?:exactly\s+|just\s+)?{_RIGHT}\b",
                rf"\b(?:answer|solution|correct (?:option|choice|one|value)|right (?:option|choice|one|value)|missing \w+)\b[^.?!]{{0,20}}?"
                rf"(?:\bis\b|\bwould be\b|:)\s*{_A_FEW}{t}",
                rf"\b{_HAS_TO}\b[^.?!]{{0,45}}?\b{_LEAD}\s+{_TO}{t}",
                rf"{_DO_IT}[^.?!]{{0,60}}?\b(?:to|at|be|hold|become|with)\s+{_TO}{t}",          # "point the new node's arrow at `head`"
                rf"(?:{_DO_IT}|\b{_HAS_TO}\b)[^.?!]{{0,60}}?\b(?:to|at)\s+(?:{_SAME_AS}){t}\s+(?:points?|leads?|does|is|holds?)\b",
                rf"^\W*(?:it[’']?s|it is|that[’']?s|that is|yes,?|namely|so)?\W*{t}\W*$")):
            return True
    return False


_ASSIGN = re.compile(r"^\s*(?:[A-Za-z_]\w*\s+)?([A-Za-z_][\w.]*)\s*=(?!=)\s*(.+?);?\s*$")


_PUT = r"(?:set(?:s|ting)?|mov(?:e|es|ing)|mak(?:e|es|ing)|point(?:s|ing)?|lets?|(?:re)?assign(?:s|ing)?|updat(?:e|es|ing)|chang(?:e|es|ing))"
_ONTO = r"(?:(?:to|at|be|equal|point|hold|become|refer|lead|onto|over|the)\s+|=\s*){1,4}"
_SUPPOSED = re.compile(r"\b(?:if|suppose|imagine|would|could)\b", re.I)


def _in_words(text: str, line: str) -> bool:
    """`newNode.next = head;` said in words: "`newNode.next` points to `head`", or as something to
    do: "line 3 moves head to the new node". What the line has to bring about ("the list has to
    begin at the new node") is no such thing, and neither is "if head moved to the new node"."""
    m = _ASSIGN.match(line or "")
    if not m:
        return False
    left, right = (re.escape(x) for x in m.groups())
    if m.group(1).endswith(".next"):                       # `newNode.next`: also "newNode's arrow", "the arrow of the new node"
        who = m.group(1)[:-5]
        called = rf"(?:{re.escape(who)}{'|new node' if who.lower() == 'newnode' else ''})"
        part = r"(?:next|arrow|link)(?:\s+(?:pointer|field|arrow))?"
        left = rf"(?:{left}|{called}[’']s\s+{part}|{part}\s+(?:of|out of|from|in|inside)\s+(?:the\s+)?{called})"
    text = str(text or "").replace("`", "")
    if re.search(rf"(?<![\w.]){left}\s+(?:[a-z]+\s+){{0,3}}?(?:points?|leads?|holds?|equals?|gets?|becomes?|is|be|go|refers?)\s+{_TO}{right}(?![\w(])(?!\.\w)", text, re.I):
        return True
    there = r"(?:newNode|new node)" if m.group(2).lower() == "newnode" else right
    return any(re.search(rf"\b{_PUT}\s+(?:the\s+)?{left}\s+{_ONTO}{there}(?![\w(])(?!\.\w)", s, re.I) and not _SUPPOSED.search(s) for s in _sentences(text))


def _sentences(text: str) -> list[str]:
    return [x for x in re.split(r"(?<=[.!?;])\s+|\n+", text or "") if x.strip()]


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
        if _has(filled, text):
            return "blank_line"
        if not token.strip() or any(squash(token) == squash(x) for x in g.get("theirs") or []):
            continue                                     # they said it themselves, with a reason: it may be talked about
        # a later blank's answer that they chose, wrongly, for this step: "picking it here ..." is about this step
        about = text if i == 0 or not any(squash(token) == squash(x) for x in g.get("picks") or []) else " ".join(
            s for s in _sentences(text) if _line_numbers(s) & {(a.get("line") if a.get("line") is not None else -2) + 1}
            or re.search(r"\b(?:next|last|other|later|following|second|third)\s+(?:line|blank|step|one|gap)\b", s, re.I))
        if _gives(about, token) or _in_words(text, filled):
            return "blank_token"
        # code only the answer has, and named alone: that singles it out. One on the board already, or
        # one option among others, does not
        if _distinct(token) and _has(token, text) and not any(_has(token, v) for v in _visible(g)) and \
                not any(_has(o, text) for o in a.get("others") or []):
            return "blank_token"
    return None


def _visible(g: dict) -> list[str]:
    """What the student already sees: the code as shown (open blanks as ___), their picks."""
    return [x for x in list(g.get("lines") or []) + list(g.get("picks") or []) if x]


def _leak_hunt(text: str, g: dict) -> str | None:
    lines = g.get("lines") or []
    bug = g.get("bug_line")
    if g.get("final_ok"):
        return _leak_fix(text, g)
    free = {i + 1 for i in g.get("ruled_out") or []}
    asked = g.get("asked_line")
    for sentence in _sentences(text):
        told = bool(_POINTED.search(sentence) or _JUDGED.search(sentence))
        named = _line_numbers(sentence) | _ordinal_lines(_A_RULE.sub(" ", sentence), len(lines))
        if named - free and told or bug is not None and bug + 1 in named and asked != bug + 1:
            return "line_number"
        if told and _LINE_REL.search(sentence):
            return "line_place"
    if bug is None or bug >= len(lines):
        return None
    if asked != bug + 1:
        if _has(lines[bug], text):
            return "bug_line_text"
        if any(_distinct(c) and _has(c, lines[bug]) and not any(_has(c, o) for j, o in enumerate(lines) if j != bug) for c in _chunks(text)):
            return "bug_line_code"
    return _leak_fix(text, g)


_ATOM = re.compile(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)*")


def _leak_fix(text: str, g: dict) -> str | None:
    fix = g.get("fix") or ""
    if not fix or (g.get("final_ok") and g.get("phase") == "fix"):
        return None
    if any(squash(fix) == squash(x) for x in g.get("theirs") or []):
        return None
    if _has(fix, text) or _in_words(text, fix):
        return "fix"
    others = [g.get("buggy") or "", *(g.get("wrong_fixes") or [])]
    seen = _visible(g)
    for c in _chunks(text):
        if _distinct(c) and not re.fullmatch(r"\d+", c) and _has(c, fix) and not any(_has(c, o) for o in others) \
                and not any(_has(c, v) for v in seen):
            return "fix"
    # what only the fix has, in one word: `head` for `NULL`
    was = set(_ATOM.findall(g.get("buggy") or ""))
    if any(a not in was and _gives(text, a) for a in _ATOM.findall(fix)):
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

    def theirs(a: str, b: str) -> bool:
        return a in attempt and b in attempt and attempt.index(a) < attempt.index(b)

    def works(run: list[str]) -> bool:
        return any(all(x in o for x in run) and [o.index(x) for x in run] == sorted(o.index(x) for x in run) for o in orders)
    if len(quoted) >= 3 and works(quoted) and not all(theirs(a, b) for a, b in zip(quoted, quoted[1:])):
        return "order"
    for i, a in enumerate(quoted):
        for b in quoted[i + 1:]:
            if works([a, b]) and not theirs(a, b) and _told_order(text, a, b):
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


def _told_order(text: str, a: str, b: str) -> bool:
    """Two steps in one sentence that says how to place them. "`a` uses what `b` made" explains;
    "put `a` and then `b`" tells."""
    return any(squash(a) in squash(x) and squash(b) in squash(x) and
               _TOLD_ORDER.search(x.replace("`", " ").replace(a.rstrip(";"), " ").replace(b.rstrip(";"), " "))
               for x in re.split(r"(?<=[.!?])\s+|\n+", text))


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


def leaks(text: str, g: dict) -> str | None:
    """What of the answer this text gives away, or None. For words the server puts together itself."""
    return None if g.get("open_book") else _unsafe(text, g)


def unknown(text: str, g: dict) -> str | None:
    """A number or a name in code that is nowhere on this turn: not on their board, not in its small list."""
    allowed = set(g.get("numbers") or [])
    for m in _NUMBER.finditer(text):
        if int(m.group()) not in allowed:
            return f"number:{m.group()}"
    names = set(g.get("names") or []) | PLAIN
    code = list(_TICKS.findall(text)) + _DOTTED.findall(text)
    for span in code:
        for ident in _IDENT.findall(span):
            if ident not in names and not ident.isdigit():
                return f"name:{ident[:20]}"
    return None


def _wrong_claim(text: str, g: dict) -> str | None:
    """A sentence that says a name or an arrow leads somewhere it never did (`g["true"]`)."""
    true = g.get("true") or {}
    points, links = true.get("points") or {}, true.get("links") or {}
    if not points:
        return None

    def places(who: str) -> list | None:
        if who.isdigit():
            return links.get(who)
        name, _, rest = who.partition(".")
        if name not in points:
            return None
        if not rest:
            return points[name]
        return [x for v in points[name] if v is not None for x in links.get(str(v), [])]

    def wrong(who: str, where: str) -> bool:
        have = places(who)
        if have is None:
            return False
        if where == "itself":
            return who.isdigit() and int(who) not in have
        return (None if where.upper() == "NULL" else int(where)) not in have
    for sentence in re.split(r"(?<=[.!?;])\s+", text):
        if _NO_CLAIM.search(sentence):
            continue
        for rx in (_POINTS, _IS_AT, _OUT_OF):
            for m in rx.finditer(sentence):
                if wrong(m.group(1), m.group(2)):
                    return f"claim:{m.group(1)}→{m.group(2)}"
        for m in _ARROWS.finditer(sentence):
            spots = [x.strip("` ") for x in re.split(r"→|->", m.group())]
            for a, b in zip(spots, spots[1:]):
                if (b.isdigit() or b.upper() == "NULL") and wrong(a, b):
                    return f"claim:{a}→{b}"
        for m in _END.finditer(sentence):
            n = int(m.group(2))
            ok = n in points.get("head", [n]) if m.group(1).lower() == "first" else None in links.get(m.group(2), [None])
            if not ok:
                return f"claim:{m.group(1).lower()}={n}"
    return None


_EARLIER = re.compile(r"^\W*first\b|\bat first\b|\bfirst\s+(?:is|points?|goes|on|at)\b|\bat the (?:start|beginning)\b|\b(?:before|starts?|started|began|begins?|was|were|had)\b", re.I)
_BOX = r"(?:the\s+)?(?:node\s+|box\s+)?"


def _wrong_step(text: str, g: dict) -> str | None:
    """A sentence about this turn's small list that its run does not bear out (`g["example"]`). Its steps are
    put into the reply by the server (guards.settle). What she says of them is held against the list as it
    stood after the step quoted on that line, else from the step reached so far on: `_wrong_claim` only knows
    that a name was there at some time, so two steps told the wrong way round would pass."""
    ex = g.get("example") or {}
    run, mine, numbers = ex.get("run") or [], set(ex.get("names") or []), {str(n) for n in ex.get("numbers") or []}
    if not run:
        return None
    names = "|".join(sorted({k for f in run for k in f["points"]}, key=len, reverse=True))
    goes = re.compile(rf"(?<![\w.])`?({names})`?\s+(?:[a-z]+\s+){{0,3}}?(?:from\s+{_BOX}{_SPOT}\s+)?(?:to|at|on|onto)\s+{_BOX}{_SPOT}"
                      rf"(?:,?\s+(?:and\s+)?then\s+(?:[a-z]+\s+)?(?:to|at|on|onto)\s+{_BOX}{_SPOT})?") if names else None
    holds = re.compile(rf"(?<![\w.])`?((?:{names})(?:\.next)?)`?\s+{_HOW}(?:holds?|gets?|becomes?|equals?|=)\s+{_SPOT}") if names else None

    def at_step(f: dict, who: str):
        """Where it leads then: a value, None for NULL, "" when it is not there yet."""
        name, _, rest = who.partition(".")
        spot = f["links"].get(who, "") if who.isdigit() else f["points"].get(name, "")
        return f["links"].get(str(spot), "") if rest and spot not in ("", None) else "" if rest else spot

    def claims(s: str):
        for rx in (_POINTS, _IS_AT, _OUT_OF, *([holds] if holds else [])):
            yield from ((m.start(), m.group(1), m.group(2), False) for m in rx.finditer(s))
        for m in goes.finditer(s) if goes else ():
            yield from ((m.start(k), m.group(1), m.group(k), k == 2) for k in (2, 3, 4) if m.group(k))      # "from" there: where it was
        for m in _ARROWS.finditer(s):
            spots = [x.strip("` ") for x in re.split(r"→|->", m.group())]
            yield from ((m.start(), a, b, False) for a, b in zip(spots, spots[1:]) if b.isdigit() or b.upper() == "NULL")
    at = 0
    for line in text.split("\n"):
        quoted = [(m.start(), i) for i, f in enumerate(run) if f["code"] for m in re.finditer(_code(f["code"]), line)]
        begin = 0
        for s in _sentences(line):
            begin = line.find(s, begin)
            early = bool(_EARLIER.search(s))
            for pos, who, where, was in sorted(claims(s)):
                known = who.partition(".")[0]
                if not (known in mine or who in numbers or where in numbers and re.fullmatch(names or "(?!)", known)):
                    continue                             # about their own list
                if s.rstrip("`\"' ").endswith("?") or _NO_CLAIM.search(s[:pos]):
                    continue
                want = int(who) if where == "itself" and who.isdigit() else None if where.upper() == "NULL" else int(where) if where.isdigit() else where
                before = [q for q in quoted if q[0] < begin + pos]
                spots = [at_step(f, who) for f in run]
                there = [i for i, x in enumerate(spots) if x == want and x != ""]
                if was:
                    there = [i for i in there if i < len(run) - 1]
                elif before:                             # the step quoted last (the same code can stand there twice)
                    code = run[max(before)[1]]["code"]
                    there = [i for i in there if run[i]["code"] == code]
                elif early and len({x for x in spots if x != ""}) > 1:       # "first", "before": not where it is only at the end
                    there = [i for i in there if i < len(run) - 1]
                else:
                    there = [i for i in there if i >= at]
                if not there:
                    return f"step:{who}→{where}"
                at, early = there[0], False
        if quoted:
            at = max(at, max(i for _, i in quoted))
    return None


# moves that show the student's own exercise, or none at all: no answer to "show me on other numbers"
NOT_ANOTHER_LIST = ("demonstrate", "hint", "offer")
_KIND_WORDS = r"(?:(?:that(?:[’']?s| is)\s+)?(?:an?\s+)?(?:really\s+|very\s+)?(?:good|great|nice|fair|excellent|sharp)\s+(?:question|thinking|point|idea|thought)|sure|ok|okay|hi|let[’']?s see)"
_YES_OR_NO = re.compile(rf"^\W*(?:{_KIND_WORDS}\W+)*(?:(yes|yep|yeah|correct|exactly|you (?:can|could) still)|(no|nope|not (?:any ?more|once|if|when|from|after)|you (?:can(?:not|[’']t)|could(?: not|n[’']t))))\b", re.I)
_STILL_CAN = re.compile(r"\b(?:can|could|would)\s+still\s+(?:be\s+)?(?:reach(?:ed|able)?|get to|find|walk to)\b", re.I)
_UNLESS = re.compile(r"\b(?:not|never|no|only|before|until|unless|if|when|first|as long as|while|other|another)\b|n[’']t\b", re.I)
_IS_LOST = re.compile(r"\b(?:unreachable|out of reach|los(?:e|es|t|ing)|gone|no way|only way|cut off|no longer|not (?:be )?reach\w*|can(?:not|[’']t) (?:be )?reach\w*|"
                      r"nothing (?:\w+ )?(?:leads|points|holds)|never (?:meet|reach|get)\w*|stops? (?:at|there))\b", re.I)
_COUNTING = re.compile(r"^\s*\d+[.)]\s|\b(?:line|step|slot|position)\s+\d+", re.I | re.M)


def names_list(text: str, values) -> bool:
    """Does it speak of this small list: two of its numbers? That is no example yet (`explains`)."""
    said = {int(n) for n in _NUMBER.findall(_COUNTING.sub(" ", text))}
    return len(said & set(values)) >= 2


_GOES_ON = re.compile(r"^\W*(?:it|its|that|this|there|they|from (?:there|it)|follow (?:it|that))\b", re.I)
_LIKENED = re.compile(r"\b(?:is|are|it[’']s|works?|just|bit)\s+like\b|^like\b|\bthink of\b|\bimagine\b|\bpicture\s+(?:a|an|two|the|it)\b|\bas if\b", re.I)
_SETS_APART = re.compile(r"\b(?:not|no|never|nothing|but|different\w*|instead|whereas|while|only|two|arrays?)\b|n[’']t\b", re.I)


def explains(text: str, topic: str, method: str, shows: dict) -> bool:
    """Is this idea really explained in this way in these words? Used for the way that was chosen, for the
    list they asked to see and for what goes on record. `shows` (lesson_teacher.shows): what there
    was to show, the server's own.
      example   every step of the small list stands there with what it did, as it was run; numbers of
                it, however many, are not the example
      board     each thing looked up on their own list is said, who and where in one sentence (or in the next,
                when that goes on about it), and the idea is spoken of
      contrast  the two sides that get mixed up, set apart in one sentence or two that follow each other
      picture   something of everyday life that it is likened to
      definition  always: every other way says what it is, too"""
    if method == "example":
        ex = shows.get("example") or {}
        return ex.get("idea") == topic and bool(ex["rows"]) and all(row in text for row in ex["rows"])
    said = _sentences(text)
    if method == "board":
        pairs = (shows.get("board") or {}).get(topic)
        near = [x if i + 1 == len(said) or not _GOES_ON.search(said[i + 1]) else f"{x} {said[i + 1]}" for i, x in enumerate(said)]
        return bool(pairs) and bool(re.search(concepts.TOPICS[topic].asks, text, re.I)) and all(
            any(_spoken(who, x) and _spoken(where, x) for x in near) for who, where in pairs)
    if method == "contrast":
        a, b = concepts.APART[topic]
        near = [" ".join(said[i:i + 2]) for i in range(len(said))]
        return any(_SETS_APART.search(x) and re.search(rf"(?<!\w)(?:{a})(?!\w)", x, re.I) and re.search(rf"(?<!\w)(?:{b})(?!\w)", x, re.I) for x in near)
    if method == "picture":
        return any(_LIKENED.search(x) for x in said) or len(concepts.pictured(topic) & set(re.findall(r"[a-z]+", text.lower()))) >= 2
    return True


def _spoken(what: str, text: str) -> bool:
    return bool(re.search(rf"(?<![\w.]){re.escape(what)}(?![\w])", _COUNTING.sub(" ", text), re.I if what == "NULL" else 0))


def explained(text: str, topic: str, shows: dict) -> str:
    """The way this idea was explained in these words: what they add to saying what it is."""
    return next((m for m in ("example", "board", "contrast", "picture") if explains(text, topic, m, shows)), "definition")


def keeps(d: dict | None, must: dict) -> tuple[str, str] | None:
    """Does the reply keep to what the server knows it has to say (lesson_teacher.must_hold)? None, or
    (reason, detail). It is held against their own list and against what they asked to see, so a fluent
    line that says the opposite, or shows something else, never reaches them."""
    text = " ".join(x for x in ((d or {}).get("text"), (d or {}).get("question")) if x)
    moved = must.get("moved")
    if moved:
        m = _YES_OR_NO.match(text)
        if m and moved.get("answer") and moved["answer"] != ("yes" if m.group(1) else "no"):
            return "ungrounded", "other_answer"
        said = re.split(r"(?<=[.!?])\s+", text)
        if moved["gone"]:                                # what no name leads to any more has to be said, and never denied
            if any(_STILL_CAN.search(s) and not _UNLESS.search(s) for s in said):
                return "ungrounded", "other_answer"
            if not any(_IS_LOST.search(s) for s in said):
                return "vague", "what_happens"
    shows, how = must.get("shows") or {}, must.get("how")
    if must.get("other_list") and not explains(text, shows["example"]["idea"], "example", shows):
        return "vague", "no_other_list"
    if how and not (explains(text, how["topic"], how["method"], shows) and (how["level"] != "light" or len(text.split()) <= LIGHT_WORDS)):
        return "vague", "not_the_way_chosen"
    return None


LIGHT_WORDS = 70             # less help is short as well


def answers(d: dict | None, g: dict, about=(), ideas=()) -> str | None:
    """Does this answer a typed question? None when it does; else what is missing. `about`: the
    names and values of the exercise the question spoke of; `ideas`: patterns of the ideas it was
    about. Speaking of one of either is speaking of the question."""
    whole = f"{(d or {}).get('text') or ''} {(d or {}).get('question') or ''}"
    said = " ".join(s for s in re.split(r"(?<=[.!?])\s+", whole.strip()) if s and not s.rstrip("`\"' ").endswith("?"))
    if len(re.findall(r"[A-Za-z0-9_']+", said)) < ANSWER_WORDS:
        return "question_only"
    names = {n for n in g.get("names") or [] if len(n) > 2}
    if not (CONCEPT.search(said) or any(re.search(rx, said, re.I) for rx in ideas) or names & set(_IDENT.findall(said)) or
            {int(n) for n in _NUMBER.findall(said)} & set(g.get("numbers") or [])):
        return "no_fact"
    if (about or ideas) and not any(re.search(rf"(?<!\w){re.escape(a)}(?!\w)", said, re.I if a == "NULL" else 0) for a in about) \
            and not any(re.search(rx, said, re.I) for rx in ideas):
        return "off_topic"
    return None


def _asks(s: str) -> set[str]:
    return {_SAME.get(_SAME.get(w, w), _SAME.get(w, w)) for w in re.findall(r"[a-z0-9_]+", (s or "").lower())
            if (len(w) >= 3 or w.isdigit()) and w not in _STOP}


def _same_question(q: str, asked: str) -> bool:
    """The same thing asked in other words: most of what the shorter one is about."""
    a, b = _asks(q), _asks(asked)
    return bool(a and b) and len(a & b) / min(len(a), len(b)) >= REPEAT_ABOUT


def _vague(d: dict, *, stuck: bool, needs_words: bool) -> str | None:
    text, question = d.get("text") or "", d.get("question") or ""
    whole = f"{text} {question}".strip()
    if needs_words and not whole:
        return "empty"
    if _OTHER_LINES.search(whole) and re.search(r"\bsame (?:kind of )?question\b", whole, re.I):
        return "other_lines"                             # no place and no fact: nothing to go on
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
    if g.get("failed_question") and g.get("asked"):         # it did not help: not again in other words
        now = [s for s in re.split(r"(?<=[.!?])\s+", f"{d.get('text') or ''} {d.get('question') or ''}".strip()) if s.endswith("?")]
        if any(_same_question(s, g["asked"][-1]) for s in now):
            return "question_again"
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
    ungrounded = unknown(whole, g)
    if ungrounded:
        return "ungrounded", ungrounded
    claim = _wrong_claim(whole, g) or _wrong_step(d.get("text") or "", g)
    if claim:
        return "ungrounded", claim
    false = misstatements.contradicts("\n".join(x for x in (d.get("title"), d.get("text"), d.get("question")) if x))
    if false:                                               # of lists in general, not of this one: "NULL is another node"
        return "ungrounded", f"false:{false}"
    if _OVERCLAIM.search(whole):
        return "overclaim", "words"
    vague = _vague(d, stuck=stuck, needs_words=needs_words)
    if vague:
        return "vague", vague
    rep = _repeated(d, g)
    if rep:
        return "repeated", rep
    return None
