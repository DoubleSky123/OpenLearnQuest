"""Small, hand-reviewed activities for the Stress-Free adaptive pilot.

Private answer keys are deliberately separate from what is sent to the UI.
Each task measures one primary skill. No scoring keys from this module are
accepted on the wire.
"""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass

from .adaptive_boards import board
from .static_questions import TEMPLATES, valid_orders_for


@dataclass(frozen=True)
class Task:
    phase: str
    skill: str
    title: str
    prompt: str
    board: dict
    answer: str = ""
    code: tuple[str, ...] = ()
    options: tuple[tuple[str, str], ...] = ()
    interaction: str = "choice"
    caption: str = ""
    active_line: int | None = None
    before: dict | None = None
    operation: str = ""
    hint: str = ""

    def choices(self):
        if self.phase == "demo":
            return []
        opts = list(self.options)
        if not opts:
            opts = [(n["id"], node_label(self.board, n["id"])) for n in self.board["nodes"]] + [("null", "NULL")]
        if self.phase in ("diagnostic", "probe"):
            opts.append(("unsure", "Not sure"))
        return [{"id": key, "label": label} for key, label in opts]

    def score(self, choice: str) -> bool | None:
        if not isinstance(choice, str) or not choice or len(choice) > 64 or self.phase == "demo":
            raise ValueError("Choose an available answer.")
        allowed = {o["id"] for o in self.choices()}
        if self.interaction == "order":
            ids = choice.split(",")
            if len(ids) != len(TAIL) or len(set(ids)) != len(ids) or not allowed.issuperset(ids):
                raise ValueError("Select four different lines.")
            return tuple(ORDER_IDS.get(i, -1) for i in ids) in VALID_ORDERS
        if self.interaction == "link":
            source, _, target = choice.partition(">")
            if source not in allowed - {"null"} or target not in allowed:
                raise ValueError("Choose a node and a destination for its next arrow.")
        elif choice not in allowed:
            raise ValueError("Choose an available answer.")
        return None if choice == "unsure" else choice == self.answer


def node_label(b: dict, node: str) -> str:
    """A node's value; two nodes with one value also get their id (65 (B)),
    so a student can tell them apart and so can the text that names them."""
    value = next(n["value"] for n in b["nodes"] if n["id"] == node)
    twins = sum(n["value"] == value for n in b["nodes"]) > 1
    return f"{value} ({node.upper()})" if twins else str(value)


TAIL_VALUES = (16, 41, 65)
TAIL = tuple(line.format(value=69) for line in TEMPLATES["insertAtTail"]["pseudocode"])
CUT = tuple(TEMPLATES["removeAtTail"]["pseudocode"][:4])
CUT_VALUES = (12, 28, 43)
ORDER_IDS = {"start": 0, "walk": 1, "create": 2, "link": 3}
VALID_ORDERS = {tuple(order) for order in valid_orders_for("insertAtTail")}
TAIL_READY = board(TAIL_VALUES, *TAIL[:3])
YES_NO = (("yes", "Yes"), ("no", "No"))
# The exercise already showed the student the heap just after creating 69.
# Probe on a fresh list. A masked edge is rendered without reachability groups.
PROBE_VALUES = (9, 17, 26)
PROBE_LINES = (*TAIL[:2], "newNode = createNode(32);")
PREDICT = (("d", "32"), ("null", "NULL"))
MOVE = "curr = newNode;"
HEAD_MOVE = "head = newNode;"
HEAD_BUG = ("n = createNode(9);", "head = n;", "n.next = head;")
WALK = "while (p.next != NULL) p = p.next;"
EXAMPLE = ("p = head;", "q = createNode(24);")

TASKS = {
    "D1": Task("diagnostic", "K1", "Follow a pointer",
               "p starts at 8. Where will p point after this line?",
               board((8, 13), "p = head;"), "b", ("p = p.next;",), active_line=0),
    "D1a": Task("diagnostic", "K1", "Read one arrow",
                "Follow the arrow out of 4. Where does it lead?",
                board((4, 7)), "b"),
    "D2": Task("diagnostic", "K2", "Two pointers",
               "Run this line. Where does the next arrow on node 5 point now?",
               board((5, 9), "p = head;", "q = createNode(2);"), "b", ("p = q;",), active_line=0),
    "D2a": Task("diagnostic", "K2", "Check a different assignment",
                "After setting p to NULL, where does the next arrow on node 4 point?",
                board((4, 7), "p = head;"), "b", ("p = NULL;",), active_line=0),
    "D3": Task("diagnostic", "K3", "Find the stopping point",
               "p starts at 3. Where is p when the loop finishes?",
               board((3, 6, 8), "p = head;"), "c", (WALK,), active_line=0),
    "D3a": Task("diagnostic", "K3", "Check the loop condition",
                "p is at 7. Is this condition true?",
                board((4, 7), "p = head.next;"), "no", ("p.next != NULL",), YES_NO, active_line=0),
    "D4": Task("diagnostic", "K4", "Predict the new arrow",
               "After both lines run in this order, where does the next arrow on node 1 point?",
               board((4,), "n = createNode(1);"), "b", ("head = n;", "n.next = head;")),
    "intro": Task("demo", "K1", "One arrow at a time",
                  "p starts at 4. Reading p.next takes us to 7. Only the pointer label moves.",
                  board((4, 7), "p = head;", "p = p.next;"),
                  before=board((4, 7), "p = head;"), code=("p = p.next;",), active_line=0),
    "move": Task("practice", "K1", "Take one step",
                 "p is at 21. Where will p point after one move?",
                 board((6, 21, 38), "p = head.next;"), "c", ("p = p.next;",), active_line=0,
                 operation="insertAtTail", hint="Start where p points. Follow just one next arrow."),
    "pair": Task("practice", "K2", "Connect two nodes",
                 "Keep head at 11. Draw one arrow so you can walk from 11 to 32.",
                 board((11,), "p = head;", "q = createNode(32);"), "a>b",
                 interaction="link", operation="insertAtTail",
                 hint="Choose the node you start from, then the node you want to visit."),
    "linkDemo": Task("demo", "K2", "Change one arrow",
                     "p stays at 49. Writing p.next changes the arrow on 49, so we can reach 24.",
                     board((49,), *EXAMPLE, "p.next = q;"), code=("p.next = q;",), active_line=0,
                     before=board((49,), *EXAMPLE)),
    "guard": Task("practice", "K3", "Will the loop run?",
                  "p is at 10. Is this condition true right now?",
                  board((10, 20), "p = head;"), "yes", ("p.next != NULL",), YES_NO,
                  active_line=0, operation="insertAtTail", hint="Look for a node at the end of the arrow out of 10."),
    "walk": Task("practice", "K3", "Trace the loop",
                 "p starts at 15. Which node is p on the first time the condition is false?",
                 board((15, 17, 26), "p = head;"), "c", (WALK,), active_line=0, operation="insertAtTail",
                 hint="Check the next arrow before each move. Stop as soon as it leads to NULL."),
    "walkDemo": Task("demo", "K3", "Watch the last move",
                     "At 31, p.next points to 42, so p moves. At 42, p.next is NULL and the loop stops.",
                     board((31, 42), "p = head;", WALK), before=board((31, 42), "p = head;"),
                     code=(WALK,), active_line=0),
    "loopBug": Task("practice", "K3", "Fix the stopping condition",
                    "We need p on the last node. Which condition should replace p != NULL?",
                    board((5, 9, 12), "p = head;"), "next", ("while (p != NULL) p = p.next;",),
                    (("same", "p != NULL"), ("after", "p.next == NULL"), ("next", "p.next != NULL")),
                    active_line=0, operation="insertAtTail", hint="Which test looks one arrow ahead before moving?"),
    "find": Task("practice", "K4", "Find the bug in a head insertion",
                 "We want 9, 22, 40. Which line first loses the only pointer to 22?",
                 board((22, 40)), "line2", HEAD_BUG,
                 (("line1", "Line 1"), ("line2", "Line 2"), ("line3", "Line 3")),
                 operation="insertAtHead", hint="After each line, check which variable still points to 22."),
    "fix": Task("practice", "K4", "Repair the head insertion",
                "The new node is ready. Which pair of lines keeps 22 and 40 in the list?",
                board((22, 40), HEAD_BUG[0]), "preserve", (HEAD_BUG[0], "___", "___"),
                (("overwrite", "head = n;  n.next = head;"), ("preserve", "n.next = head;  head = n;"),
                 ("skip", "n.next = head.next;  head = n;")),
                operation="insertAtHead", hint="Which line still needs the original value of head?"),
    "headDemo": Task("demo", "K4", "Keep a path to the old head",
                     "Moving head to the new node first leaves no variable pointing at 14. "
                     "The old nodes still exist, but we cannot walk to them from head.",
                     board((14, 26), "n = createNode(3);", "head = n;"),
                     before=board((14, 26), "n = createNode(3);"), code=("head = n;",), active_line=0),
    "order": Task("practice", "K4", "Build a tail insertion",
                  "Append 69 without losing any nodes. Arrange four of the five lines.",
                  board(TAIL_VALUES), interaction="order", operation="insertAtTail",
                  options=(("link", TAIL[3]), ("walk", TAIL[1]), ("start", TAIL[0]),
                           ("decoy", "curr = newNode;"), ("create", TAIL[2])),
                  hint="Make sure each variable has a value before you read it. More than one order can work."),
    "tail": Task("practice", "K2", "Append 69",
                 "Complete line 4 so a walk from head visits 16, 41, 65 and then 69.",
                 TAIL_READY, "curr.next", (*TAIL[:3], "___ = newNode;"),
                 (("curr", "curr"), ("curr.next", "curr.next"), ("head", "head")),
                 caption="After line 3", active_line=3, operation="insertAtTail",
                 hint="Which part of node 65 determines where a walk goes next?"),
    "Q1": Task("probe", "K2", "Pause after creation",
               "Start with 9 → 17 → 26 → NULL. Just after creating 32, where does 26.next lead?",
               board(PROBE_VALUES, *PROBE_LINES, mask="c"), "null", PROBE_LINES, PREDICT,
               caption="New example • Stop after line 3"),
    "Q2": Task("probe", "K2", "Try your assignment",
               "On this same example, run your assignment. Where does 26.next lead now?",
               board(PROBE_VALUES, *PROBE_LINES, mask="c"), "null", (*PROBE_LINES, MOVE), PREDICT,
               caption="Before your assignment", active_line=3),
    "createDemo": Task("demo", "K2", "What creation changes",
                       "Line 3 makes a separate node. newNode points to 69. "
                       "The arrow on 65 still points to NULL.",
                       TAIL_READY, code=TAIL[:3], active_line=2, before=board(TAIL_VALUES, *TAIL[:2])),
    "moveDemo": Task("demo", "K2", "Watch curr move",
                     "curr now points to 69. The arrow out of 65 still points to NULL.",
                     board(TAIL_VALUES, *TAIL[:3], MOVE), code=(*TAIL[:3], MOVE),
                     active_line=3, before=TAIL_READY),
    "headMoveDemo": Task("demo", "K2", "Watch the starting point",
                         "head now points to 69. A walk from head no longer visits 16, 41 or 65.",
                         board(TAIL_VALUES, *TAIL[:3], HEAD_MOVE), code=(*TAIL[:3], HEAD_MOVE),
                         active_line=3, before=TAIL_READY),
    "repair": Task("practice", "K2", "Try the change on the diagram",
                   "Start again just before line 4. Change one arrow so a walk from head visits 16, 41, 65 and then 69.",
                   TAIL_READY, "c>d", interaction="link", caption="After line 3", operation="insertAtTail",
                   hint="Find the last node reachable from head, then choose its new neighbor."),
    "linked": Task("demo", "K2", "69 is connected",
                   "The next arrow on 65 leads to 69. Check the complete path from head.",
                   board(TAIL_VALUES, *TAIL), code=TAIL, active_line=3, before=TAIL_READY),
    "unlink": Task("transfer", "K2", "Remove the tail",
                   "temp holds 43. Change one arrow so a walk from head visits only 12 and 28. "
                   "Leave all three nodes in memory.",
                   board(CUT_VALUES, *CUT[:3]), "b>null", interaction="link",
                   caption="Before detaching the tail", operation="removeAtTail",
                   hint="Where should a walk stop? Change the outgoing arrow of that node."),
    "cutDemo": Task("demo", "K2", "A shorter list",
                    "The arrow on 8 now leads to NULL. temp still points to 17, so it can be freed later.",
                    board((8, 17), *CUT), code=(CUT[-1],), active_line=0,
                    before=board((8, 17), *CUT[:3])),
    "cut": Task("demo", "K2", "43 is detached",
                "A walk from head stops at 28. temp still points to 43. No node has been freed.",
                board(CUT_VALUES, *CUT), code=CUT, active_line=3, before=board(CUT_VALUES, *CUT[:3])),
    # P2 asides of the tail-insertion episode (adaptive_controller.teach)
    "oneNode": Task("practice", "K2", "A smaller list",
                    "curr is on 65, the only node, and newNode holds 69. "
                    "Change one arrow so a walk from head reaches 69.",
                    board((65,), "curr = head;", "newNode = createNode(69);"), "a>b",
                    interaction="link", caption="One node, then the new one", operation="insertAtTail",
                    hint="Which node does the walk end on now? Its next arrow decides where the walk goes."),
    "edgeName": Task("practice", "K2", "Name the arrow in code",
                     "The arrow that has to change leaves 65, and curr points to 65. "
                     "Which expression names that arrow?",
                     TAIL_READY, "curr.next", TAIL[:3],
                     (("curr", "curr"), ("curr.next", "curr.next"), ("newNode.next", "newNode.next")),
                     caption="After line 3", operation="insertAtTail",
                     hint="curr is the node. Which part of that node is an arrow?"),
    # the transfer's re-check after an example: a new board, two nodes with one value
    "unlink2": Task("transfer", "K2", "Remove the tail, again",
                    "temp holds 65 (C). Change one arrow so a walk from head visits only 30 and 65 (B). "
                    "Leave all three nodes in memory.",
                    board((30, 65, 65), *CUT[:3]), "b>null", interaction="link",
                    caption="Before detaching the tail", operation="removeAtTail",
                    hint="Where should a walk stop? Change the outgoing arrow of that node."),
    "front": Task("transfer", "K2", "Prepare a new head",
                  "n points to 6. Fill in the left side so 6 leads to 10 and head stays at 10.",
                  board((10, 20), "n = createNode(6);"), "n.next", ("___ = head;",),
                  (("n", "n"), ("head.next", "head.next"), ("n.next", "n.next")),
                  active_line=0, operation="insertAtHead",
                  hint="Read the arrow on node 6. Which expression names that arrow?"),
}


def bank_fingerprint() -> str:
    """Every task as the student and the judge see it (boards included, so a
    change in pseudo_exec that moves a node shows up too), hashed. Stamped on
    every lab event; a pilot freezes it (adaptive_research.FROZEN_FILE)."""
    doc = json.dumps({k: asdict(t) for k, t in sorted(TASKS.items())}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(doc.encode()).hexdigest()[:12]
