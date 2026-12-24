"""The Tutor Agent's own items (`ta:<key>`), beside the lab's tasks and the game's
questions. Hand-written and reviewed like the lab's; they are never plan items (not
in tasks.item_keys, so no candidate card and no skill sample): they are put on screen
inside a teaching step.

  ta:tailWhy   explain-back after the tail scenario is solved (UI doc 3.4): the student
               picks the reason line 4 works. Recorded as a prediction (never a sample);
               a reason that is not it gets a comparison of the two programs run on the
               same list (their line vs the finished one), then back to the result.

Every option's misconception tag is the catalog's belief that option states (no tag =
outside the catalog). The board is the tail's own list after the right line ran.
"""
from __future__ import annotations

import copy

from .. import adaptive_controller as lab

TAIL_CODE = ["curr = head;", "while (curr.next != NULL) curr = curr.next;",
             "newNode = createNode(69);", "curr.next = newNode;"]
TAIL_DONE = {"nodes": [{"id": "a", "value": 16, "next": "b"}, {"id": "b", "value": 41, "next": "c"},
                       {"id": "c", "value": 65, "next": "d"}, {"id": "d", "value": 69, "next": None}],
             "pointers": {"head": "a", "curr": "c", "newNode": "d"}}

ITEMS = {
    "tailWhy": {
        "title": "Why line 4 works",
        "prompt": "Line 4 adds 69 at the end of the list. Which reason says why?",
        "caption": "Pick the reason that matches what the program does to the arrows.",
        "code": TAIL_CODE, "active_line": 3, "board": TAIL_DONE,
        "options": [("link", "It changes the arrow out of 65, the last node, so a walk from head now reaches 69."),
                    ("move", "It moves curr onto 69, and moving curr is what changes the list."),
                    ("create", "createNode(69) already put 69 after 65; line 4 only keeps it there.")],
        "answer": "link",
        "tags": {"move": ["move-pointer-not-link"], "create": []},
        "compare": {"yours": "moveDemo", "right": "linked",
                    "say": "Both programs ran on the same list. Look at the arrow out of 65 in each."},
    },
}


def keys() -> list[str]:
    return [f"ta:{k}" for k in ITEMS]


def public(key: str) -> dict:
    """What the page may show: no answer, no tags; options keep the item's own ids
    until tasks.build makes them opaque."""
    it = ITEMS[key]
    return {"key": key, "phase": "explain", "title": it["title"], "prompt": it["prompt"], "caption": it["caption"],
            "code": list(it["code"]), "active_line": it["active_line"], "board": copy.deepcopy(it["board"]),
            "interaction": "choice", "pick": "option",     # drawn like a lab task with options
            "choices": [{"id": oid, "label": label} for oid, label in it["options"]]}


def score(key: str, choice: str) -> bool:
    it = ITEMS[key]
    if choice not in dict(it["options"]):
        raise ValueError("Choose one of the answers.")
    return choice == it["answer"]


def compare(key: str) -> dict:
    """The comparison shown after a reason that is not it: their line and the finished
    program, each run on the same list (the lab's reviewed demos)."""
    c = ITEMS[key]["compare"]
    return {"say": c["say"], "yours": lab._public_task(c["yours"]), "right": lab._public_task(c["right"])}
