"""Mira as a teacher on a lesson question: what a message is read as, what an answer does when it
is run, what may be said, when a video or the whole solution comes, and the lines she says when
no model answers (tutoring.py, concepts.py, solution.py, delivery.leaks).

No model and no database here. The whole conversation through the real endpoints, with the
pilot's failed messages, is in test_teaching_conversation.py. The student sentences are made up;
none of them is matched word for word anywhere in the code."""
import itertools
import random
import re
import time

import pytest

from app.services import item_quality as iq
from app.services import pseudo_exec as px
from app.services.static_questions import TEMPLATES
from app.services.teaching import baseline, concepts, delivery, grading, lesson_teacher, solution, tasks, tutoring

OPS = list(TEMPLATES)
FORMATS = ("fill_blank", "find_bug", "ordering")


class Talk:
    """One exercise with a student who answers and types: the fallback's side of the controller,
    without the controller (orchestrator._mira_rule does the same with its state)."""

    def __init__(self, key, seed=7):
        b = tasks.build(key, intra=2, seed=seed, rng=random.Random(seed))
        self.priv = dict(b.private, target_keys=b.target_keys, targets=b.targets)
        self.prog = {"picks": [], "wrong": {}, "solved": {}, "helps": [], "attempts": {}}
        self.talk, self.rev, self.lines, self.videos = tutoring.fresh(), 1, [], []

    @property
    def target(self):
        return grading.open_target(self.priv, self.prog)

    def scene(self):
        return tutoring.scene(self.priv, self.prog)

    def _say(self, trigger, r=None, pick=None, hint=None):
        s = tutoring.scene(self.priv, self.prog, hint)
        wrong = self.prog["wrong"].get(self.target, 0)
        video = tutoring.choose_video(r, s, self.talk, self.videos, wrong_here=wrong)
        due = tutoring.solution_due(self.priv, self.prog, self.talk, video is not None)
        line = tutoring.teach(trigger, r, s, self.talk, pick=pick or lesson_teacher.last_wrong(self.prog, self.target), priv=self.priv,
                              prog=self.prog, video=video, solution=due)
        self.rev += 1
        if video and (line.video or r is not None and r.has("video")):
            self.videos.append(video["id"])
        else:
            video = None
        tutoring.told(self.talk, self.rev, self.target, by="rule", what=[list(x) for x in line.what], video=video and video["id"], job=line.job,
                      example=line.example)
        g = lesson_teacher.guard_material(self.priv, self.prog, final_ok=False, said=[], runs=[], example=None, asked_line=r.line if r else None,
                                          theirs=(r.proposes,) if r and r.proposes and r.reasoned else ())
        said = " ".join(x for x in (line.title, line.text, line.question) if x)
        self.lines.append({"line": line, "leak": delivery.leaks(said, g), "video": video, "solution": due, "read": r})
        return line

    def ask(self, text):
        g = lesson_teacher.guard_material(self.priv, self.prog, final_ok=False, said=[], runs=[], example=None)
        r = tutoring.read(text, lesson_teacher.asked_about(text, g), lesson_teacher.options_shown(self.priv, self.prog), tutoring.shown_last(self.talk))
        self.rev += 1
        tutoring.heard(self.talk, self.rev, self.target, r)
        return self._say("question", r)

    def help(self, hint=None):
        self.rev += 1
        tutoring.pressed(self.talk, self.rev, self.target)
        return self._say("help", hint=hint)

    def wrong(self, n=None):
        """Another wrong answer on the step on screen (`n`: which of them; None: the next one)."""
        p, t = self.priv, self.target
        k = self.prog["wrong"].get(t, 0) if n is None else n
        if p["qtype"] == "ordering":
            code = p["question"]["pseudocode"]
            good = [[code[i] for i in o] for o in p["valid_orders"]]
            bad = [list(x) for x in itertools.islice((x for x in itertools.permutations(good[0]) if list(x) not in good), 6)]
            pick = {"target": t, "choice": "\n".join(bad[k % len(bad)])}
        elif t == "line":
            others = [i for i in range(len(p["question"]["pseudocode"])) if i != p["bug_line"]]
            i = others[k % len(others)]
            pick = {"target": t, "choice": p["question"]["pseudocode"][i], "line": i}
        else:
            labels = p["labels"] if t == "fix" else p["slots"][t]["labels"]
            right = p["fix_text"] if t == "fix" else p["slots"][t]["answer_text"]
            wrong = [x for x in labels.values() if x != right]
            pick = {"target": t, "choice": wrong[k % len(wrong)]}
        self.rev += 1
        self.prog["picks"].append(dict(pick, outcome="wrong"))
        self.prog["wrong"][t] = self.prog["wrong"].get(t, 0) + 1
        tutoring.answered(self.talk, self.rev, t, pick["choice"], "wrong")
        return self._say("wrong_answer", pick=pick)

    def right(self):
        p, t = self.priv, self.target
        text = ("\n".join(p["question"]["pseudocode"][i] for i in p["valid_orders"][0]) if p["qtype"] == "ordering" else
                p["question"]["pseudocode"][p["bug_line"]] if t == "line" else p["fix_text"] if t == "fix" else p["slots"][t]["answer_text"])
        self.rev += 1
        self.prog["picks"].append({"target": t, "choice": text, "outcome": "correct"})
        self.prog["solved"][t] = {"text": text}
        tutoring.answered(self.talk, self.rev, t, text, "correct")

    def upto(self, line):
        while self.target and self.priv["slots"][self.target]["line"] < line:
            self.right()
        return self

    def last(self):
        return self.lines[-1]


# ── what a message is ──────────────────────────────────────────────────────────

@pytest.mark.parametrize("text, kind, idea", [
    ("What does NULL mean here?", "definition", "null"), ("wdym by pointer, what is a pointer", "definition", "pointer"),
    ("I don't understand what a pointer is. What does the arrow on one box mean?", "definition", "pointer"),
    ("explain what a node is", "definition", "node"), ("what is temp for?", "definition", "save"),
    ("Could I see that with fewer nodes, maybe a simpler example?", "example", None), ("walk me through it with other numbers", "example", None),
    ("I don't know", "unsure", None), ("no idea tbh", "unsure", None), ("idk", "unsure", None),
    ("huh?", "confused", None), ("this makes no sense", "confused", None), ("I'm lost", "confused", None), ("that did not help", "still_confused", None),
    ("I still don't understand", "still_confused", None), ("still lost, sorry", "still_confused", None), ("I'm still confused about the arrow", "still_confused", "link"),
    ("Just tell me the answer", "answer_demand", None), ("which option is right?", "answer_demand", None), ("can you solve it for me", "answer_demand", None),
    ("show me the full solution please", "solution", None), ("can I see the whole solution", "solution", None),
    ("do you have a video about this?", "video", None), ("is there something I can watch", "video", None), ("send me a youtube link", "video", None),
    ("the video won't play", "video_broken", None), ("that video is unavailable", "video_broken", None),
    ("why is that wrong?", "why_wrong", None), ("what did I do wrong", "why_wrong", None),
    ("ah ok, that makes sense now", "understood", None), ("got it, thanks", "understood", None),
    ("what did we do last time with this?", "recall", None), ("where do I start?", "hint", None),
    ("I think head has to move last because the list would get lost", "claim", None),
    ("nope", "confused", None), ("still nothing, sorry", "still_confused", None),
    ("just say which one it is", "answer_demand", None), ("tell me which line is wrong pls", "answer_demand", None), ("omg just give it to me", "answer_demand", None),
    ("enough videos, tell me in words", "no_video", None), ("please skip the video", "no_video", None),
    ("could you put it in simpler words", "plain", None), ("eli5 please", "plain", None), ("explain it like I'm a beginner", "plain", None),
    ("hi again, what were we doing?", "back", None), ("where did we stop", "back", None), ("why doesn't that work?", "why_wrong", None),
    ("ohhh ok", "understood", None), ("perfect, thx", "understood", None), ("let's do a tiny one together", "example", None),
])
def test_a_message_is_read_for_what_it_asks(text, kind, idea):
    r = tutoring.read(text)
    assert r.has(kind), r
    assert idea is None or idea in r.topics, r


@pytest.mark.parametrize("text, not_kind", [
    ("How can I check without being told which option to pick?", "answer_demand"), ("please don't give me the answer", "answer_demand"),
    ("don't show me the whole solution, just a hint", "solution"), ("no video please, explain it here", "video"),
    ("tell me what a node is", "answer_demand"), ("can you give me an example", "answer_demand"), ("say it again in other words", "answer_demand"),
    ("could you put it in simpler words", "example"), ("tell me which line moves head and why", "answer_demand"),
    ("I don't get it, thanks anyway", "understood"), ("I understand nothing", "definition"), ("what do I do now?", "definition"),
])
def test_a_message_is_not_read_for_what_it_does_not_ask(text, not_kind):
    assert not tutoring.read(text).has(not_kind)


@pytest.mark.parametrize("text, side", [
    # the same true or false ideas, said in different ways
    ("I thought moving head also changed the arrow inside the new node", "wrong"), ("so if I reassign curr the arrows change too, right?", "wrong"),
    ("moving head does not change any arrow", "right"), ("ok so only the name moves and the arrows stay", None),
    ("ok I see, so the arrow has to lead to the old first node before head moves?", "right"),
    ("So I should connect the new node first and then move head, right?", "right"), ("I would link it before moving head", "right"),
    ("I think I have to move head first and then link the new node", "wrong"), ("we must not move head before linking the new node", "right"),
    ("I think setting it to NULL deletes the node", "wrong"), ("I think NULL does not delete anything", "right"),
    ("the order of the lines doesn't matter I think", "wrong"), ("I think the order matters", "right"),
    ("I think temp = curr.next creates a new node", "wrong"), ("I guess you can just go back to the node before it", "wrong"),
    ("ooh so temp keeps the node before the arrow is cut", "right"), ("so 9 still exists, it's just that nothing leads there?", "right"),
    ("I guess slow gets closer to fast by one each time", "right"), ("I think fast could jump over slow", "wrong"), ("I think fast never jumps over slow", "right"),
    ("so if head had been moved first the rest would be lost?", "right"),
    ("so newNode has to hold a new box with the value, and head keeps the old list until the end", "right"),
    ("I think we need a new node for the value first", "right"), ("does newNode need to be a new node?", "yes"),
    # what a thing is and what a line does: the mix-ups a course on lists meets every year
    ("i thought NULL was the new node", "wrong"), ("so NULL is not a node?", "right"), ("I thought head is a node", "wrong"), ("i thought temp was a new node", "wrong"),
    ("I think a pointer stores the value", "wrong"), ("I think next is the number after it", "wrong"), ("i thought createNode also links it", "wrong"),
    ("so createNode doesn't put it in the list?", "right"), ("so when next is NULL it is the last node?", "right"), ("I thought moving curr also moves head", "wrong"),
    ("I thought curr changes the list when it moves", "wrong"), ("I thought head walks to the end", "wrong"), ("I thought we can jump to the last node", "wrong"),
    ("I thought reversing swaps the values", "wrong"), ("I thought deleting head deletes the whole list", "wrong"), ("i thought free(temp) deletes the pointer", "wrong"),
    ("I thought the list grows by itself", "wrong"), ("so it does not get linked automatically?", "right"), ("I thought the arrows go both ways", "wrong"),
    ("i thought curr was a copy of the list", "wrong"), ("I thought we lose the list if we turn the arrow", "right"), ("is NULL a node?", "asked"), ("is head a node?", "asked"),
    # close to one of these, and something else
    ("I think when next is NULL we are past the last node", None), ("so the last node points to NULL", None), ("I think head moves to the next node", None),
    ("I think createNode and then link it", None), ("I think slow moves one and fast moves two", None), ("I think curr has the value 9", None),
    ("I thought temp.next = NULL makes it the last node", None), ("so newNode is a new node?", "right"), ("we walk to the last node I think", None),
    # asked, and answered with the same fact
    ("can fast skip past slow?", "asked"),
    ("does moving head change the arrows?", "asked"), ("Is it true that the list is lost if head moves first?", "yes"),
    # nothing to settle: no yes and no no may be made up for these
    ("why does the order matter?", None), ("what happens before head moves?", None), ("can I move head before I connect the new node?", None),
    ("newNode does not need a new node I think", None), ("where does the new node go?", None),
    ("I saved the next node", None), ("I think it is the second line", None), ("p.next.next jumps over a node I think", None),
    ("I think the node still exists after free", None),
])
def test_an_idea_is_called_right_or_wrong_only_where_that_is_certain(text, side):
    r = tutoring.read(text)
    assert (r.verdict and r.verdict[0]) == side, r.verdict


def test_one_more_is_one_more_of_what_was_shown_last():
    assert tutoring.read("another one?", last="video").has("video") and tutoring.read("one more please", last="example").has("example")
    assert not tutoring.read("another one?").has("video", "example") and not tutoring.read("why another one of these lines at the end of it?", last="video").has("video")
    c = Talk("op:insertAtTail:fill_blank")
    c.ask("got a video?")
    first = c.last()["video"]["id"]
    assert c.ask("got a different one?").text.startswith("Here is another one, below.") and c.last()["video"]["id"] != first
    c.ask("no more videos please")
    for text in ("I don't get it", "still lost", "no, still lost"):
        c.ask(text)
        assert c.last()["video"] is None                         # they said so


def test_the_name_they_ask_about_is_what_is_explained():
    c = Talk("op:removeAtPosition:fill_blank")
    assert c.ask("what is curr?").text.startswith("`curr` is short for “current”")
    assert c.ask("ok and what's curr again?").text.startswith("To walk a list")          # asked again: more than the name
    assert c.ask("what's a node?").text.startswith("A node is one box")
    for op in OPS:                                                                         # a name on a board is never left without words
        c = Talk(f"op:{op}:fill_blank")
        shown = set(re.findall(r"\b(curr|temp|prev|newNode|slow|fast|mid|dummy|l1|l2|head)\b", " ".join(c.priv["question"]["pseudocode"])))
        for name in shown:
            line = Talk(f"op:{op}:fill_blank").ask(f"what does {name} mean")
            assert line.kind == "definition" and f"`{name}`" in line.text or name == "dummy", (op, name, line)


def test_what_they_say_about_the_board_is_looked_up_on_the_board():
    c = Talk("op:insertIntoEmpty:fill_blank")
    assert c.ask("so head is NULL right now?").text.startswith("Yes, that is right.")
    c = Talk("op:insertAtHead:fill_blank", seed=5).upto(1)
    first = c.priv["question"]["initialNodes"][0]["value"]
    assert c.ask(f"so head points to {first}?").text.startswith("Yes, that is right.")
    assert c.ask("I think head is NULL now").text.startswith("Not quite. On your list, just before line")
    assert c.ask("what if head is NULL then?").kind != "claim"                            # not about now


def test_a_belief_about_two_places_on_the_board_is_told_to_be_right_or_wrong():
    """"I thought head.next was the new node": what the last walk in the browser heard, and other
    ways to say such a thing. She used to answer "check your idea" and leave them with it."""
    first = Talk("op:insertAtHead:fill_blank", seed=5)
    for said in ("are you sure?? i thought head.next was the new node", "is head the new node?", "I guess head.next is newNode",
                 "ok so the first node is the new node?"):
        line = first.ask(said)
        assert line.kind == "claim" and line.text.startswith("Not quite. On your list, just before line 1 runs,"), said
        assert "there is no new node yet, because no line has made one" in line.text and "createNode" not in line.text
    second = Talk("op:insertAtHead:fill_blank", seed=5).upto(1)
    a, b = [n["value"] for n in second.priv["question"]["initialNodes"][:2]]
    assert f"`head.next` is {b}, and that is the second node." in second.ask("so head.next is the second node?").text
    assert f"`head.next` is {b}, and the first node is {a}." in second.ask("I think head.next is the first node").text
    assert second.ask("the last node points to NULL right?").text.startswith("Yes, that is right.")
    # "already": about the list as it is, and no choice for the line on screen
    assert "the arrow out of" in (said := second.ask("I thought newNode already points to the old list").text) and said.startswith("Not quite.")
    assert "leads to NULL, and the list begins at " in said
    assert second.ask("I thought the new node is already first").text.startswith("Not quite.")
    third = Talk("op:insertAtHead:fill_blank", seed=5).upto(2)
    assert third.ask("I think newNode.next is head").text.startswith("Yes, that is right.")
    assert third.ask("so newNode points to head now?").text.startswith("Yes, that is right.")       # its box's arrow does


@pytest.mark.parametrize("said", ["so head is the new node?", "I think head is newNode", "i think head should be newNode", "what if head is the new node?",
                                  "why is head.next the new node", "I thought head is not the first node"])
def test_what_may_be_their_answer_is_not_judged_as_the_board(said):
    """`head = newNode` is the line on screen: "head is newNode" can be the answer they mean, and
    before the line runs it is not so on the board. Neither yes nor no is said of it."""
    c = Talk("op:insertAtHead:fill_blank", seed=5).upto(2)
    text = c.ask(said).text
    assert not text.startswith(("Not quite.", "Yes, that is right."))


def test_an_arrow_that_is_the_answer_is_neither_confirmed_nor_denied():
    c = Talk("op:removeAtTail:fill_blank", seed=1).upto(1)
    assert "curr.next" in tutoring.answer_of(c.priv, c.target)
    for said in ("I think curr.next is head.next", "I thought head points to curr.next"):
        assert not c.ask(said).text.startswith(("Not quite.", "Yes, that is right.")), said


def test_who_comes_back_is_told_where_things_stand():
    c = Talk("op:insertAtTail:find_bug", seed=3)
    c.wrong()
    n = c.prog["picks"][-1]["line"] + 1
    text = c.ask("hey I'm back, where were we").text
    assert text.startswith("Welcome back. You are looking for the line with the bug.") and f"You tried line {n}, and that is not the bug." in text
    c = Talk("op:insertAtHead:fill_blank", seed=5).upto(1)
    c.wrong()
    c.ask("what is a pointer")
    text = c.ask("what were we doing?").text
    assert "You are at line 2." in text and "Your last try: with `" in text and "we looked at what a pointer is" in text and c.last()["leak"] is None


def test_asking_for_the_answer_twice_brings_another_explanation():
    c = Talk("op:deleteEntireList:fill_blank")
    a, b = c.ask("just tell me the answer").text, c.ask("come on, tell me the answer").text
    assert a != b and "I still won’t pick it for you" in b and c.last()["leak"] is None


def test_why_after_the_line_that_said_what_it_does_begins_with_the_idea():
    for key in ("op:removeAtTail:ordering", "op:insertAtHead:fill_blank"):
        c = Talk(key, seed=2)
        was = c.wrong().text
        now = c.ask("why is that wrong?").text
        assert now[:60] != was[:60] and c.last()["leak"] is None


def test_a_program_that_stops_is_told_in_plain_words():
    for op in OPS:
        for t in FORMATS:
            c = Talk(f"op:{op}:{t}")
            for _ in range(3):
                text = c.wrong().text
                assert "dereference" not in text and "crashes" not in text, (op, t, text)


def test_an_option_they_speak_of_is_theirs_and_a_what_if_is_no_choice():
    options = ["head", "head.next", "NULL"]
    assert tutoring.read("I picked head.next because it is the next node", options=options).proposes == "head.next"
    assert tutoring.read("can't I just put NULL there?", options=options).proposes == "NULL"
    assert tutoring.read("is it head or NULL?", options=options).proposes is None
    assert tutoring.read("where does head point now?", options=options).proposes is None
    what_if = tutoring.read("If I move head to the new node, can I still reach the old list? How can I check without being told which option to pick?", options=options)
    assert what_if.proposes is None and what_if.if_moved == ("head", "newNode") and what_if.on_their_own


# ── what is said is true ───────────────────────────────────────────────────────

def test_every_tiny_list_is_run_and_says_what_the_run_shows():
    """The sentences beside a tiny list name values: each of them is on that list, and a walk that is
    told is the walk the run leaves."""
    seen = 0
    for topic in concepts.TOPICS.values():
        for tiny in topic.tiny:
            ex = concepts.steps(tiny)
            values = set(ex["values"])
            counted = {0, 1} if topic.id == "place" else {0}                # a position, the dummy's 0
            assert {int(n) for n in re.findall(r"\b\d+\b", ex["see"])} <= values | counted, (topic.id, ex["see"])
            if ex["steps"]:
                assert all(s["then"] and s["then"] != "nothing changes" for s in ex["steps"]), (topic.id, ex)
                last = ex["frames"][-1]
                m = re.match(r"(?:A walk|Walk) from `head`(?: now)?(?: meets|:) (\d+)", ex["see"])
                if m:
                    assert concepts.walk(last)[0][0] == int(m.group(1)), (topic.id, ex["see"])
            seen += 1
    assert seen >= 25


def test_no_idea_is_without_an_example_or_without_words():
    for t in concepts.TOPICS.values():
        assert t.words and t.picture and t.contrast and t.tiny, t.id
    for op in OPS:
        assert len(concepts.JOBS[op]) == len(TEMPLATES[op]["pseudocode"]), op
        assert all(i in concepts.TOPICS for _, ideas in concepts.JOBS[op] for i in ideas), op


@pytest.mark.parametrize("op", OPS)
def test_what_an_answer_does_is_read_off_a_run(op):
    """Every wrong option of every blank: "`x` now points to 9" is where the run left it."""
    c = Talk(f"op:{op}:fill_blank", seed=3)
    while c.target:
        slot = c.priv["slots"][c.target]
        for label in slot["labels"].values():
            if label == slot["answer_text"]:
                continue
            e = tutoring.effect(c.priv, c.prog, {"target": c.target, "choice": label})
            assert e and (e["did"] or e["why"]), (op, c.target, label)
            lines = baseline.program(c.priv, c.target, label)
            got, _ = concepts.frames(op, lines[:slot["line"] + 1], baseline.board(c.priv["question"]))
            now = next((f for f in got if f["line"] == slot["line"]), None)
            value = {n["id"]: n["value"] for n in now["nodes"]} if now else {}
            for name, where in re.findall(r"`(\w+)` (?:now |still )?points to (\d+)", e["did"]):
                assert value[now["pointers"][name]] == int(where), (op, label, e["did"])
        c.right()


def test_the_run_of_a_program_with_a_bug_never_says_which_line_it_is():
    for op, seed in itertools.product(OPS, (1, 5)):
        c = Talk(f"op:{op}:find_bug", seed=seed)
        text = tutoring._trace_text(c.priv)
        g = lesson_teacher.guard_material(c.priv, c.prog, final_ok=False, said=[], runs=[], example=None)
        assert text and delivery.leaks(text, g) is None, (op, text)
        assert "bug" not in text.lower()
        rows = tutoring.trace(c.priv)
        assert len(rows) == len(c.priv["question"]["pseudocode"]) or rows[-1].startswith("the program stops"), op


# ── what may be said (the answer itself never, the idea always) ────────────────

BLANK = ("op:insertAtHead:fill_blank", 1)           # `newNode.next = ___;` with head | NULL | ...


def _material(key, upto=None, seed=5, **kw):
    c = Talk(key, seed=seed)
    if upto is not None:
        c.upto(upto)
    return c, lesson_teacher.guard_material(c.priv, c.prog, **{"final_ok": False, "said": [], "runs": [], "example": None, **kw})


@pytest.mark.parametrize("text", [
    "Pick `head` for this blank.", "The answer is head.", "Fill in `head`.", "It should be `head` here.", "newNode.next = head;",
    "Set the arrow of the new node to `head`.", "The right option is head.", "Choose head and go on.",
    "Point newNode's arrow at head.", "Then link the new node to `head`.", "Make the new node’s arrow lead to `head`.", "newNode's next gets head.",
    "The arrow of the new node leads to `head`.", "The new node has to point to what head points to.",
])
def test_the_blank_s_answer_is_never_said_outright(text):
    _, g = _material(BLANK[0], upto=BLANK[1])
    assert delivery.leaks(text, g), text


@pytest.mark.parametrize("text", [
    "`head` points to 14 right now, and the new node’s arrow leads to NULL.",
    "This line has to join the new node to the rest of the list while that list can still be reached.",
    "If `head` moved first, nothing would lead to the old nodes any more.",
    "A pointer such as `head` is a name outside the boxes. The arrow called `next` is inside a box.",
    "Ask yourself which name still leads to the old first node at this moment.",
    "With `NULL` here the new node leads nowhere, so a walk from it meets only the new node.",
    "The order matters: first something holds on to the old list, then `head` may move.",
])
def test_an_explanation_is_no_leak_because_the_answer_can_be_worked_out_from_it(text):
    _, g = _material(BLANK[0], upto=BLANK[1])
    assert delivery.leaks(text, g) is None, text


def test_the_finished_line_is_not_said_as_something_to_do_and_a_later_blank_counts_too():
    """The pilot's "Line 3 will move head to the new node", said on line 2: the later blank, filled in."""
    c, g = _material("op:insertAtHead:fill_blank", upto=1)
    line3 = next(a["filled"] for a in g["open_answers"] if a["line"] == 2)
    assert line3 == "head = newNode;"
    for text in ("Line 3 will move head to the new node.", "Then set `head` to `newNode`.", "After that, line 3 makes head point to the new node."):
        assert delivery.leaks(text, g) == "blank_token", text
    for text in ("Line 3 has to make the list begin at the new node.", "If `head` moved to the new node now, the old nodes would be out of reach.",
                 "Moving head changes no arrow.", "Something has to hold on to the old list before head moves."):
        assert delivery.leaks(text, g) is None, text


def test_the_place_of_a_bug_and_its_fix_are_never_said_while_it_is_looked_for():
    c, g = _material("op:insertAtTail:find_bug")
    n = c.priv["bug_line"] + 1
    for text in (f"The bug is in line {n}.", f"Look closely at line {n}.", f"Line {n} is wrong.", f"Change it to `{c.priv['fix_text']}`.", c.priv["buggy_text"]):
        assert delivery.leaks(text, g), text
    for text in ("Run the code by hand on your list, one line at a time.", "The new node has to hold the new value, and the walk has to stop on the last node.",
                 "The bug is the first line that does not do what the operation needs at that moment."):
        assert delivery.leaks(text, g) is None, text


def test_the_whole_order_is_never_said_and_an_idea_about_it_is():
    c, g = _material("op:removeAtHead:ordering")
    code = [c.priv["question"]["pseudocode"][i] for i in c.priv["valid_orders"][0]]
    assert delivery.leaks("The order is " + ", then ".join(f"`{x}`" for x in code) + ".", g)
    assert delivery.leaks(f"Put `{code[0]}` first, and then `{code[1]}`.", g)
    for text in ("Each line works on what the lines before it left.", "Before the first node can be deleted, something has to hold on to it.",
                 f"What does `{code[-1]}` need to be there already?"):
        assert delivery.leaks(text, g) is None, text


# ── the conversation, without a model ──────────────────────────────────────────

SCRIPT = (("help", None), ("ask", "Where do I start?"), ("wrong", None), ("ask", "I don't know"), ("ask", "I still don't understand"),
          ("ask", "can you show me a simpler example?"), ("ask", "just tell me the answer"), ("wrong", None), ("ask", "is there a video?"),
          ("ask", "the video does not open"), ("wrong", None), ("ask", "why is my answer wrong?"), ("ask", "what is a pointer?"),
          ("ask", "show me the full solution"), ("ask", "ok I get it now, thanks"))


@pytest.mark.parametrize("op", OPS)
def test_every_exercise_gets_a_teaching_answer_that_gives_nothing_away(op):
    """All three formats: never empty, never the same words twice, never the answer, never a menu."""
    for qtype in FORMATS:
        c = Talk(f"op:{op}:{qtype}", seed=11)
        for do, text in SCRIPT:
            c.ask(text) if do == "ask" else c.help() if do == "help" else c.wrong()
        said = [x["line"].text for x in c.lines]
        assert all(len(t) >= 40 for t in said), (qtype, [t for t in said if len(t) < 40])
        assert all(len(t) <= tutoring.MAX_TEXT + 140 for t in said), qtype
        assert not [x for x in c.lines if x["leak"]], (qtype, [(x["leak"], x["line"].text) for x in c.lines if x["leak"]])
        assert all(a != b for a, b in zip(said, said[1:])), qtype
        assert len(set(said)) >= len(said) - 1, qtype
        assert not any("I can tell you how this exercise works" in t for t in said)
        for x in c.lines:                                  # nobody who is lost is asked to work something out
            if x["read"] is not None and x["read"].has("unsure", "confused", "still_confused", "definition", "example"):
                assert not x["line"].question or c.lines.index(x) == 3, (qtype, x["line"])


def test_a_first_wrong_answer_says_what_it_does_why_and_what_the_step_is_for():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    line = c.wrong()
    pick = c.prog["picks"][-1]["choice"]
    assert f"`{pick}`" in line.text and line.text.count(".") >= 2
    assert tutoring.scene(c.priv, c.prog).job in line.text
    assert not c.last()["video"] and not c.last()["solution"]


def test_a_definition_is_given_and_not_asked_back():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    line = c.ask("I don't understand what a pointer is. What does the arrow on one box mean?")
    assert line.text.startswith("A pointer is a name") and "one arrow called `next`" in line.text and line.question is None


def test_each_time_it_is_still_unclear_the_way_of_explaining_changes():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    c.wrong()
    for _ in range(5):
        c.ask("I still don't understand")
    ways = [tuple(x["line"].what[0]) for x in c.lines[1:] if x["line"].what]
    assert len(set(ways)) == len(ways) and {w for _, w in ways} >= {"example", "picture"}


def test_a_correct_idea_is_confirmed_and_nothing_more_is_asked():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    line = c.ask("ok so the new node has to be linked before head moves, right?")
    assert line.text.startswith("Yes, that is right.") and line.question is None and "?" not in line.text
    line = c.ask("thanks, I get it now")
    assert line.question is None and "?" not in line.text
    assert c.talk["open"] is None


def test_a_wrong_idea_is_put_right_with_what_is_so():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    line = c.ask("I thought moving head also changed the arrow inside the new node. What am I mixing up?")
    assert line.text.startswith("Not quite") and "changes no arrow" in line.text and line.what[0] == ("pointer", "fact")


def test_the_same_wrong_answer_again_is_named_and_brings_something_new():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    first = c.wrong(0)
    second = c.wrong(0)
    assert "same choice as before" in second.text and "same choice" not in first.text
    assert any(w not in ("board",) for _, w in second.what)


def test_what_they_did_not_ask_for_is_not_counted_as_confusion():
    """Wrong answers alone say nothing about what the student understands: only their words do."""
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    c.wrong()
    c.wrong()
    assert c.talk["lost"] == 0
    c.ask("What does NULL mean?")
    assert c.talk["lost"] == 0 and c.talk["open"]["about"] == ["null"]
    c.ask("I don't get it")
    assert c.talk["lost"] == 1 and c.talk["open"]["about"] == ["null"]          # still about the same thing
    c.right()
    assert c.talk["lost"] == 0 and c.talk["open"] is None


@pytest.mark.parametrize("text", [
    "let me try", "Let me try it myself first", "I'd like to work this out on my own", "can I try it again?", "I'll try", "ok let me think", "give me a sec",
    "no hints please", "please don't help me", "don't tell me the answer!", "I want to figure it out myself", "I'm confused, but let me try again",
    "I think I can do it by myself now", "I understand, but let me try"])
def test_who_wants_to_go_on_alone_is_left_to_it(text):
    r = tutoring.read(text)
    assert r.has("alone"), r
    line = tutoring.quiet(r, Talk(BLANK[0], seed=5).upto(BLANK[1]).scene())
    assert line.what == () and line.question is None and not line.job


@pytest.mark.parametrize("text", [
    "I don't think I can do it on my own", "how can I do this on my own?", "let me see an example", "don't tell me the answer but I'm stuck",
    "don't tell me the answer, what does head do", "let me try. what is a pointer?", "I'll try, but what does next do", "can you help me figure it out myself",
    "let me try... no, I'm lost", "show me first and then let me try", "I tried on my own and got stuck", "hm no clue", "that was no help", "no help at all",
    "I don't want hints, I want the answer", "can I see that again?", "I can't do this without help", "explain it, then I want to do it myself"])
def test_who_asks_for_something_with_it_is_helped(text):
    assert not tutoring.read(text).has("alone")


@pytest.mark.parametrize("text, about", [
    ("I'm lost", ()), ("im totally lost here", ()), ("you lost me at the arrow", ("link",)), ("is node 70 lost?", ("reach",)), ("the rest got lost", ("reach",)),
    ("I lost the first node", ("reach",)), ("I understand nothing", ()), ("nothing leads there?", ("null",)), ("what do I do next", ()),
    ("what is next?", ("link",)), ("I've never seen this before", ()), ("explain it again from the beginning", ()), ("please stop asking", ())])
def test_an_everyday_phrase_is_not_taken_for_an_idea_about_lists(text, about):
    topics = tutoring.read(text).topics
    assert set(about) <= set(topics) and (about or not topics), topics


@pytest.mark.parametrize("text, got, asks", [
    ("I understand pointers now, but I still don't know what NULL means.", "pointer", "null"), ("pointers make sense, just not NULL", "pointer", "null"),
    ("I get what a node is but not what next is", "node", "link"), ("the pointer part is clear. what about the loop?", "pointer", "walk"),
    ("ok I understand that but what does NULL mean", "*", "null"), ("I don't get pointers but NULL is fine", "null", "pointer")])
def test_one_thing_is_clear_and_another_is_not(text, got, asks):
    r = tutoring.read(text)
    assert r.settled == (got,) and r.topics[0] == asks and not r.has("understood"), r


def test_confusion_counts_for_the_idea_it_is_about():
    """Who had trouble with pointers, and got them, starts at the beginning with NULL."""
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    c.ask("What's a pointer?")
    again = c.ask("I'm lost.")
    assert {i for i, _ in again.what} == {"pointer"} and again.what[0][1] != "words"             # the same idea, shown another way
    c.ask("Oh, I get it now.")
    assert [e["helped"] for e in c.talk["told"] if e["idea"] == "pointer"] == [False, True]
    c.ask("What does NULL mean?")
    c.ask("I still don't understand NULL.")
    assert c.talk["lost"] == 1 and c.lines[-1]["video"] is None and {i for i, _ in c.last()["line"].what} == {"null"}
    c.ask("I still don't understand NULL.")
    assert c.last()["video"]                                                                  # twice about the same idea: now it is


@pytest.mark.parametrize("text, kind, not_kind", [
    # everyday messages: what a person would hear in them
    ("why?", "why_wrong", "concept"), ("am i right", "why_wrong", "understood"), ("I guessed", "unsure", "claim"), ("idk maybe", "unsure", "claim"),
    ("what do you mean by that", "confused", "definition"), ("beats me", "unsure", "claim"), ("give me an analogy", "plain", "example"),
    ("real life example?", "plain", "example"), ("too fast", "plain", "concept"), ("k", "understood", "confused"), ("okay then", "understood", "claim"),
    ("hello", "chat", "hint"), ("hi mira!", "chat", "hint"), ("brb", "chat", "alone"), ("I'll come back later", "chat", "alone"), ("nvm", "alone", "confused"),
    ("play the animation", "animation", "hint"), ("whats a linked list", "definition", "concept")])
def test_everyday_messages(text, kind, not_kind):
    r = tutoring.read(text)
    assert r.has(kind) and not r.has(not_kind), r


def test_am_i_right_is_answered_first():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    c.wrong(0)
    assert c.ask("am i right").text.startswith("Not yet.")


def test_a_greeting_or_a_break_is_no_help():
    s = Talk(BLANK[0], seed=5).upto(BLANK[1]).scene()
    for text in ("hello", "brb", "I'll come back later"):
        line = tutoring.quiet(tutoring.read(text), s)
        assert line.what == () and not line.job and line.question is None


def test_who_is_lost_about_an_idea_while_looking_for_a_bug_stays_with_the_idea():
    c = Talk("op:insertAtHead:find_bug", seed=6)
    c.ask("whats an arrow in these drawings")
    assert {i for i, _ in c.ask("ugh, lost").what} == {"link"}
    c.ask("arrows are fine now, it's NULL that bugs me")
    assert c.talk["open"]["about"] == ["null"] and c.last()["read"].settled == ("link",)


def test_what_their_wrong_answer_did_is_told_when_they_ask_for_it():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    c.wrong(0)
    assert c.ask("ok fine, what did that do to my list?").kind == "why_wrong"


def test_what_is_clear_is_not_explained_again_and_not_marked_as_failed():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    c.ask("What is a pointer?")
    line = c.ask("I understand pointers now, but I still don't know what NULL means.")
    assert "NULL means “no node”" in line.text and concepts.TOPICS["pointer"].words[:40] not in line.text
    assert [e["helped"] for e in c.talk["told"] if e["idea"] == "pointer"] == [True]


def test_several_ideas_that_stay_unclear_bring_a_video_too():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    for text in ("I don't understand pointers", "I don't understand NULL either", "I don't understand what the arrow is"):
        c.ask(text)
    assert [bool(x["video"]) for x in c.lines] == [False, False, True]


def test_whether_a_node_is_still_there_is_looked_up_on_the_board():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    value = c.priv["question"]["initial_list"]["values"][-1] if isinstance(c.priv["question"].get("initial_list"), dict) else baseline.board(c.priv["question"]).values[-1]
    line = c.ask(f"Did I lose node {value}?")
    assert line.text.startswith(f"No. At this moment {value} is still in your list")
    assert c.ask("is anything gone from my list?").text.startswith("Right now nothing is lost")
    hunt = Talk("op:insertAtHead:find_bug", seed=6).ask("did my list lose anything so far?").text
    assert hunt.startswith("In the end the program") and "The goal is" in hunt


def test_who_wants_no_more_questions_is_asked_none():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    c.ask("stop asking me questions and just explain")
    c.wrong()
    c.help(hint="What has to keep hold of the rest?")
    assert not any(x["line"].question for x in c.lines) and c.talk["no_questions"]


# ── coming back ────────────────────────────────────────────────────────────────

def test_coming_back_tells_where_they_were_and_brings_no_new_hint():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    assert tutoring.returning(c.scene(), tutoring.fresh()) is None                             # nothing was said before
    c.wrong()
    c.ask("what is a pointer")
    line = tutoring.returning(c.scene(), c.talk, lesson_teacher.last_wrong(c.prog, c.target), c.priv, c.prog)
    assert line.text.startswith("Welcome back.") and "Your last try" in line.text and concepts.TOPICS["pointer"].name in line.text and line.question is None


def test_the_solution_is_offered_once_in_full_and_then_only_named():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    for _ in range(4):
        c.wrong(0)
    s, pick = c.scene(), lesson_teacher.last_wrong(c.prog, c.target)
    say = lambda offered: tutoring.teach("wrong_answer", None, s, c.talk, pick=pick, priv=c.priv, prog=c.prog, solution=True, offered=offered).text      # noqa: E731
    assert "The whole solution is still there, under the code." in say(True) and "still there" not in say(False) and "whole solution" in say(False)


# ── videos ─────────────────────────────────────────────────────────────────────

def test_only_whole_addresses_of_the_curated_library_are_ever_used():
    from app.services.tutor_agent import CONCEPT_RESOURCE_LIBRARY
    curated = {r["url"] for rows in CONCEPT_RESOURCE_LIBRARY.values() for r in rows}
    used = {v["url"] for rows in tutoring.library().values() for v in rows}
    assert used and used <= curated and all(re.fullmatch(r"https://www\.youtube\.com/watch\?v=[\w-]{11}", u) for u in used)
    for idea in concepts.TOPICS:
        assert tutoring.pick_video([idea])["url"] in curated


def test_an_unsafe_address_in_the_library_is_left_out(monkeypatch):
    from app.services import tutor_agent
    bad = [{"title": "x", "url": u, "focus": "y"} for u in ("http://www.youtube.com/watch?v=abcdefghijk", "https://evil.example/watch?v=abcdefghijk",
                                                            "https://www.youtube.com/watch?v=abcdefghijk&list=1", "javascript:alert(1)")]
    monkeypatch.setattr(tutor_agent, "CONCEPT_RESOURCE_LIBRARY", {"pointer_assignment": bad})
    assert tutoring.library() == {"pointer_assignment": []} and tutoring.pick_video(["pointer"]) is None


def test_a_video_comes_when_asked_and_unasked_only_after_explanations_failed():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    c.wrong()
    assert not c.last()["video"]                              # never on a first mistake
    c.ask("I don't understand")
    assert not c.last()["video"]                              # one explanation that did not help is no reason yet
    c.ask("I still don't understand")
    first = c.last()["video"]
    assert first and first["focus"].split("—")[0].strip()[1:] in c.last()["line"].text       # with what to look for
    for _ in range(3):
        c.ask("I still don't understand")
        assert not c.last()["video"]                          # unasked, once
    c.ask("another video please")
    second = c.last()["video"]
    assert second and second["id"] != first["id"]
    c.ask("one more video?")
    third = c.last()["video"]
    assert third and len({first["id"], second["id"], third["id"]}) == 3
    line = c.ask("any other videos?")                         # none left: said so, and taught here
    assert c.last()["video"] is None and "no other video" in line.text and len(line.text) > 80


def test_a_student_who_gets_on_well_is_never_sent_to_a_video():
    c = Talk(BLANK[0], seed=5)
    while c.target:
        c.wrong()
        assert not c.last()["video"]
        c.ask("oh I see, that makes sense")
        assert not c.last()["video"]
        c.right()


def test_a_video_that_does_not_open_is_replaced_by_an_explanation_here():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    c.ask("do you have a video?")
    assert c.last()["video"]
    line = c.ask("the video doesn't open")
    assert c.last()["video"] is None and "without the video" in line.text and len(line.text) > 100


# ── the whole solution ─────────────────────────────────────────────────────────

@pytest.mark.parametrize("op", OPS)
def test_the_whole_solution_is_the_exercise_s_own_program_and_it_runs_right(op):
    for qtype, seed in itertools.product(FORMATS, (2, 9)):
        c = Talk(f"op:{op}:{qtype}", seed=seed)
        s = solution.build(c.priv, c.prog)
        assert s, (qtype, seed)
        lines = [x["code"] for x in s["steps"]]
        assert px.judge(op, lines, baseline.board(c.priv["question"])).correct
        if "createNode(" not in "".join(lines) or op == "mergeSortedLists":     # a new value is written into the program: only on its own list
            assert all(px.judge(op, lines, b).correct for b in iq.boards(op)), (qtype, seed)
        assert "___" not in "".join(lines) and all(x["does"] and x["why"] for x in s["steps"])
        if qtype == "find_bug":
            assert s["bug"]["line"] == c.priv["bug_line"] + 1 and lines[c.priv["bug_line"]] == c.priv["fix_text"]


def test_the_whole_solution_says_why_their_last_answer_did_not_work():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    c.wrong()
    s = solution.build(c.priv, c.prog)
    assert s["yours"]["choice"] == c.prog["picks"][-1]["choice"] and s["yours"]["choice"] in s["yours"]["text"]


def test_the_whole_solution_waits_for_several_tries_on_one_step():
    c = Talk(BLANK[0], seed=5)
    while c.target:                                          # one slip on every step is no reason
        c.wrong()
        assert not c.last()["solution"]
        c.right()
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    due = []
    for _ in range(3):
        c.wrong()
        due.append(c.last()["solution"])
    assert due == [False, False, True]
    assert solution.due(c.priv, c.prog, c.talk, "practice")
    for purpose in ("review", "transfer", "diagnose", "check", None):       # in practice only
        assert not solution.due(c.priv, c.prog, c.talk, purpose), purpose


def test_it_comes_sooner_for_who_says_it_is_still_unclear_and_never_with_a_video_at_once():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    c.wrong()
    c.ask("I don't understand")
    c.wrong()
    c.ask("I still don't understand")
    assert not any(x["video"] and x["solution"] for x in c.lines)
    c.ask("I still don't understand")
    assert c.last()["solution"]


def test_a_solution_that_would_not_run_is_not_offered(monkeypatch):
    c = Talk(BLANK[0], seed=5)
    monkeypatch.setattr(solution, "program", lambda priv, prog: (["head = NULL;"], [0], None))
    assert solution.build(c.priv, c.prog) is None


# ── the student's words stay in memory ─────────────────────────────────────────

def test_their_words_are_kept_for_the_exercise_only_and_not_for_long(monkeypatch):
    tutoring.forget()
    tutoring.remember("ti_1", 3, "  my   own words ")
    tutoring.remember("ti_2", 4, "somebody else")
    assert tutoring.recall("ti_1") == {3: "my own words"} and tutoring.recall("ti_9") == {}
    for i in range(20):
        tutoring.remember("ti_1", 10 + i, f"sentence {i}")
    assert len(tutoring.recall("ti_1")) == tutoring.WORDS_KEEP
    tutoring.remember("ti_1", 99, "x" * 2000)
    assert len(tutoring.recall("ti_1")[99]) == tutoring.WORDS_CHARS
    tutoring.forget("ti_1")
    assert tutoring.recall("ti_1") == {} and tutoring.recall("ti_2")
    now = time.monotonic()
    monkeypatch.setattr(tutoring.time, "monotonic", lambda: now + tutoring.WORDS_S + 5)
    assert tutoring.recall("ti_2") == {}
    tutoring.forget()


def test_what_is_kept_of_the_conversation_are_labels_and_never_their_words():
    c = Talk(BLANK[0], seed=5).upto(BLANK[1])
    c.ask("my dog Biscuit says a pointer is a kind of bird, what is a pointer?")
    c.wrong()
    kept = repr(c.talk)
    assert "Biscuit" not in kept and "bird" not in kept
    assert {"definition"} <= set(c.talk["log"][-4]["kinds"]) and len(c.talk["log"]) <= tutoring.LOG_KEEP
