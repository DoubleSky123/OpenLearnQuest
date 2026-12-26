"""A question the student types to the teacher (UI doc 4.3, AskTeacher), v1 with
no model: a fixed classifier and reviewed replies.

  how_to            how the page works -> how this kind of exercise is answered
  why_task          why this exercise -> the reviewed sentence for the decision behind it
  content_help      stuck / a hint / what does this do -> the same help as "Show me one
                    step" (counted as help, in the same request), when the screen allows it;
                    on a check: why there is no help here
  self_explanation  the student says what they think -> try it on the board (the server
                    runs it); text is never judged
  other             what the teacher can do here

The text itself is never stored or sent anywhere: the fact keeps its class and length.
"""
from __future__ import annotations

import re

CLASSES = ("how_to", "why_task", "content_help", "self_explanation", "other")
MAX_LEN = 300

_RULES = (
    ("why_task", re.compile(r"\bwhy\b[^?]*\b(this|these)\s+(task|exercise|question|one|again)\b|"
                            r"\bwhy am i\b|\bwhy (do|are) (i|we) (doing|getting|seeing)\b|\bwhat'?s the point\b|"
                            r"\bwhy (this|that) (task|exercise|question)\b", re.I)),
    ("how_to", re.compile(r"\bhow (do|can|should) i (answer|click|drag|pick|choose|submit|use|move|start|"
                          r"play|do this|do it|change|select)\b|\bwhere do i (click|press|put|drag)\b|"
                          r"\bwhat do i (click|press|drag)\b|\bhow does this (page|work|game|screen)\b|"
                          r"\bhow do i (go on|continue|finish|get back)\b|"
                          r"\bhow (do|does) (this|these|the)\s+(kind|type|sort)s?\s+of\s+\w+\s+work\b|"
                          r"\bhow (do|does) (this|these)\s+(question|exercise|task|puzzle)s?\s+work\b", re.I)),
    ("self_explanation", re.compile(r"^\s*(i think|i guess|i believe|maybe|because|it should|my answer|"
                                    r"i picked|i chose|so it|the answer is)\b", re.I)),
    ("content_help", re.compile(r"\b(help|hint|stuck|confus\w*|lost|no idea|explain|"
                                r"(don'?t|do not|dont) (get|understand|know|see)|what (is|does|happens|did)|"
                                r"why (does|is|doesn'?t|isn'?t|did|didn'?t|won'?t)|how does|what'?s wrong|"
                                r"not working|wrong)\b", re.I)),
)

HOW_TO = {
    "fill_blank": "Pick the option that belongs in the highlighted blank. The server runs it on this list and "
                  "says right away whether it fits.",
    "find_bug": "First click the line you think is wrong. Once you found it, choose the fix for that line.",
    "ordering": "Put the lines into the slots in the order the program should run them, then check.",
    "choice": "Pick one answer: one of the options, or a node on the diagram.",
    "link": "Change one arrow: click the node whose next arrow should change, then where it should lead (or NULL).",
    "order": "Put the lines in the order the program should run them.",
    "none": "Use the buttons under the board: Start, Next, or Resume.",
}
REPLIES = {
    "why_fallback": "This exercise is part of your plan for today.",
    "help_given": "Here is one step.",
    "hint_given": "Here is a hint for this step.",
    "why_lesson": "It is the next question of this unit on your learning path.",
    "why_placement": "These questions show me where to start with you. They are not marked.",
    "example_first": "You can see an example first: use the button on this screen.",
    "placement_how": "Use the buttons on this screen. You can also choose a unit on your learning path.",
    "placement_no_help": "I cannot help with this one, because it shows me where to start. Choose what you think, or "
                         "“Not sure”.",
    "check": "This one is a check without hints: give it your best try. The next exercise can have help.",
    "probe": "This one asks what you expect: there is no wrong answer, and it is not marked.",
    "no_help_here": "Try the board: pick what you think, and the server runs it on this list.",
    "self_explanation": "Try it on the board: pick what you think, and the server runs it on this list. "
                        "If it is not it, I can show you what it does.",
    "other": "I can tell you how this exercise works, why it is in your plan, or show you one step.",
}


def classify(text: str) -> str:
    t = (text or "").strip()
    if not t:
        return "other"
    for cls, rx in _RULES:
        if rx.search(t):
            return cls
    return "other"


def how_to(task: dict | None) -> str:
    if not task:
        return HOW_TO["none"]
    kind = task.get("kind")
    if kind == "lab":
        return HOW_TO.get(task.get("pick") or "choice", HOW_TO["choice"])
    return HOW_TO.get(kind, HOW_TO["choice"])
