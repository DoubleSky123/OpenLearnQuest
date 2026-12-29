"""What Mira can explain without a model: the ideas behind the twelve operations, each in
more than one way (words, an everyday picture, what it is mixed up with, a tiny list), and
the job of every line of every operation. DRAFT words: no teacher has read them yet.

Two readers:
  tutoring.py      Group B's own fallback: when the model gives nothing usable, a student who
                   asked what a pointer is still gets told what a pointer is
  the lesson input the model is handed the same words for the ideas in play (`note`), so
                   that a second explanation can take another way than the first, and the one
                   small list of the turn (`example`), the same that the fallback shows

Nothing here is an answer. A tiny list is never copied out of a book: it is run by
pseudo_exec each time, and what each line changed is read off the run (`steps`), so a
number or an arrow in it cannot be wrong. Its numbers are never the ones on the student's
board, and a line that has the very shape of an open blank's line is left out (`mirrors`).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field

from .. import pseudo_exec as px

VERSION = "co6"          # co6: more of the words a beginner asks about an idea with ("alias", "unreachable", "a fake node"). co5: every idea can be shown on the student's own list (`BOARDS`), and has the two sides that get mixed up (`APART`)
POOL = (4, 9, 2, 7, 5, 8, 3, 6, 1, 12, 14, 16, 18)       # the tiny lists' numbers: the first ones not on the board
WAYS = ("words", "example", "picture", "contrast")        # in the order they are tried


@dataclass(frozen=True)
class Tiny:
    """A few lines run on a list of `nodes` boxes. `{v}` in a line is a new value. `see` =
    what to take from it, `{a}` `{b}` `{c}` = the list's values."""
    nodes: int
    lines: tuple[str, ...]
    see: str
    operation: str = "insertAtHead"          # whose library the run gets; the lines are our own
    cycle_to: int | None = None
    chains: tuple[str, ...] = ()             # no program: the lists it speaks of, "bd" is second number → fourth


@dataclass(frozen=True)
class Topic:
    id: str
    name: str                                # "what a pointer is"
    asks: str                                # a pattern: the words a question about it uses
    words: str
    picture: str
    contrast: str
    tiny: tuple[Tiny, ...] = ()
    near: tuple[str, ...] = field(default=())     # where to go on when this one is used up


_T = [
    Topic("pointer", "what a pointer is", r"\bpointers?\b|\breferences?\b|\bvariables?\b",
          "A pointer is a name that holds one thing: which node to look at. `head` is a pointer. It is not a node and "
          "it holds no number of its own. Follow it and you arrive at a node.",
          "Think of a sticky note that says “look at this box”. You can peel it off and put it on another box. The "
          "boxes, and the strings between them, stay exactly where they were.",
          "Two different things look alike here. A pointer such as `head` is a name outside the boxes. The arrow called "
          "`next` is inside a box and joins it to the following one. Moving a name changes no arrow, and changing an "
          "arrow moves no name.",
          (Tiny(2, ("p = head;", "p = p.next;"), "Only `p` moved. The boxes and the arrow between them did not."),
           Tiny(2, ("p = head.next;", "q = p;"), "Two names now point to the same box, and the list is as it was.")),
          ("link", "alias")),
    Topic("link", "what a node’s arrow is", r"\barrows?\b|\blinks?\b|\bnext\b|\bconnect\w*\b",
          "Every node has two parts: its value, and one arrow called `next`. The arrow leads to the node that comes "
          "after it, or to NULL if there is none. These arrows are what holds the list together.",
          "Picture a treasure hunt. Each box holds a number and a slip that says where the next box is. Change one slip, "
          "and everyone who follows the trail from there ends up somewhere else.",
          "A line that writes to `next` changes the arrow inside one box. A line that writes to a name only puts that name on another box. The "
          "first can take nodes out of the list or bring them in. The second leaves every arrow as it was.",
          (Tiny(3, ("p = head;", "p.next = NULL;"), "One arrow changed, the one out of {a}. {b} and {c} still exist, "
                                                    "but a walk from `head` no longer meets them."),
           Tiny(3, ("p = head.next;", "head.next = p.next;"), "One arrow changed, the one out of {a}. It now passes {b} by."),
           Tiny(2, ("a = createNode({v});", "a.next = head.next;"), "One arrow changed, the one out of {v}. `head` still points to {a}.")),
          ("pointer", "reach")),
    Topic("list", "what a linked list is", r"\blinked[- ]lists?\b|\bwhat(?:[’']?s| is) (?:a|this|the) list\b",
          "A linked list is a row of boxes, called nodes. Each box holds a value and an arrow to the box after it, and `head` "
          "says where the row begins. To get to a box you follow the arrows from the front.",
          "It is like a paper chase. You are told only where the first note is, and every note tells you where to find the one after it.",
          "An array keeps its values side by side, so you can jump to any of them at once. A linked list keeps them anywhere and joins "
          "them with arrows. You have to walk to find one, but to put one in or take one out only arrows change.",
          (Tiny(3, ("p = head;", "p = p.next;", "p = p.next;"), "To get to {c} the walk had to go through {a} and {b}: there is no other way in."),),
          ("node", "link")),
    Topic("null", "what NULL means", r"\bnull\b|\bnothing\b|\bempty\b",
          "NULL means “no node”. An arrow that leads to NULL ends the list: nothing comes after it. A name that holds "
          "NULL points to no node at all, so it has no value and no arrow to ask for.",
          "NULL is like the end of a trail: a slip that says “nothing further”. It is not a box, and it holds no number.",
          "NULL is not the number 0 and not an empty node. And pointing an arrow at NULL deletes nothing: it only stops "
          "leading to what came after.",
          (Tiny(2, ("p = head.next;", "p = p.next;"), "{b} was the last node, so one more step leads to no node."),
           Tiny(2, ("p = head;", "p.next = NULL;"), "The list now ends at {a}. {b} was not deleted, nothing leads there any more."),
           Tiny(2, ("head.next = NULL;",), "The list now ends at {a}. {b} was not deleted: it is still in memory, only nothing leads there any more.")),
          ("link", "walk")),
    Topic("head", "what `head` is for", r"\bhead\b|\bfront\b|\bfirst node\b|\bstart of the list\b|\bbeginning\b",
          "`head` is the name that remembers where the list begins. Every walk through the list starts there. If `head` "
          "moves, the list begins somewhere else.",
          "`head` is the front door. The rooms are joined to each other, but from outside the only way in is that door.",
          "`head` is not the first node, it is a name that points to it. Moving `head` moves no node and changes no arrow.",
          (Tiny(2, ("head = head.next;",), "The arrow out of {a} still leads to {b}. But a walk starts at `head`, so it no longer meets {a}."),
           Tiny(2, ("a = createNode({v});", "head = a;"), "A walk from `head` now meets {v} and stops. {a} and {b} are out of reach.")),
          ("pointer", "reach")),
    Topic("node", "what a node is", r"\bnodes?\b|\bbox(?:es)?\b|\bcreatenode\b|\bnewnode\b",
          "A node is one box of the list. It holds a value and one arrow, `next`, to the box after it. `createNode` makes "
          "a new box, and that box is not in the list until an arrow, or `head`, leads to it.",
          "A node is like a railway carriage: something inside, and one hook at the back. A new carriage on another "
          "track is not part of the train yet.",
          "A node and the name that points to it are two things. The name is a label on the box, not the box. Two "
          "names can point to the same node, and it is still one node.",
          (Tiny(2, ("a = createNode({v});",), "The new box exists, but a walk from `head` still meets only {a} and {b}."),
           Tiny(1, ("a = createNode({v});", "b = a;"), "Two names, still only one new box.")),
          ("link", "alias")),
    Topic("walk", "how a walk along the list works", r"\bloops?\b|\bwhile\b|\bwalk\w*\b|\b(?:go|goes|going) (?:through|along) (?:the|a|all|every|each)\b|\btravers\w*\b|\bcurr\b|\bstops?\b|\bcondition\b",
          "To walk a list, put a name on the first node and keep moving it along the arrow, one node at a time. The "
          "condition of the loop is checked before every step: while it is true, the walk takes one more step. When it "
          "is false, the walk stops where it stands.",
          "It is like crossing a river on stepping stones. Before each step you check one thing. What exactly you check "
          "decides on which stone you end up.",
          "Two conditions that look alike stop in different places. “While I am on a node” goes on until you have "
          "stepped off the end. “While there is a node after me” stops on the last node, and you are still standing on it.",
          (Tiny(3, ("p = head;", "while (p != NULL) p = p.next;"), "This walk went past the last node: `p` holds no node any more."),
           Tiny(3, ("p = head;", "while (p.next != NULL) p = p.next;"), "This walk stopped on {c}, because no node comes after it.")),
          ("before", "null")),
    Topic("before", "why you stand on the node before", r"\b(?:nodes?|one|box|stand\w*|stop\w*|just|right)\s+before\b|\bstand(?:ing)?\s+on\s+the\s+node\b|\bbefore\s+(?:it\b|the\s+(?:node|one|position|last|target|spot|place)\b)|\bprevious\b|\bpredecessor\b|\bsecond[- ]to[- ]last\b|\bbehind\b",
          "The arrows only go forward. The arrow that has to change belongs to the node before the place you are working "
          "on, so that is where the walk has to stop. From a node you cannot go back to the one before it.",
          "To take a carriage out of a train you work on the hook of the carriage in front of it, not on the carriage itself.",
          "Standing on the node you want to take out feels natural. But then the arrow that leads to it is behind you, "
          "and there is no way back to it.",
          (Tiny(3, ("p = head;", "p.next = p.next.next;"), "`p` stood on {a}, the node before {b}. That was enough to take {b} out."),),
          ("walk", "link")),
    Topic("reach", "how to check what can still be reached",
          r"\breach\w*\b|\bunreach\w*\b|\bstill (?:get|find|see|(?:in|part of) (?:the|my|a) (?:linked )?list)\b|\blos[et]\w*\b|\bget lost\b|\bdisappear\w*\b|\bgone\b|\b(?:nothing|no (?:arrow|name|pointer)) (?:points|leads) (?:to|there)\b|\bhow (?:can|do) i check\b|\bout of reach\b",
          "Walk the list by hand. Put a finger on the node `head` points to, say its value, follow its arrow, and go on "
          "until you meet NULL. Every value you said is still in the list. A node you never came to is out of reach, "
          "unless some other name still points to it.",
          "Think of a row of balloons held by one string. Let go of that string before you hold the next one, and all of "
          "them are gone, although nobody popped them.",
          "Out of reach and deleted are different. `free` gives a node’s memory back. A node nobody points to is still "
          "in memory, but the program has no way to find it.",
          (Tiny(2, ("a = createNode({v});", "head = a;"), "Walk from `head`: {v}, then NULL. You never came to {a} or {b}: no arrow leads there from {v}."),
           Tiny(3, ("p = head;", "p.next = NULL;"), "Walk from `head`: {a}, then NULL. {b} and {c} are out of reach, although nothing deleted them.")),
          ("order", "link")),
    Topic("order", "why the order of the lines matters", r"\border\b|\bfirst\b|\bbefore\b|\bafter\b|\bearlier\b|\blater\b|\bsequence\b",
          "Each line starts from what the lines before it left. A node stays in reach only while a name or an arrow leads "
          "to it. So a line that changes the last way to a node has to wait until something else holds on to that node.",
          "When you move along a climbing wall you take the new hold first and let go of the old one afterwards. The "
          "other way round you fall, even if both moves are right.",
          "The same lines in another order can give another list. So no line can be judged by itself, only at its "
          "place: ask what the names point to at the moment it runs.",
          (Tiny(2, ("head = NULL;", "p = head;"), "By the time `p` was set, `head` had already let go. {a} and {b} are out of reach."),
           Tiny(2, ("p = head;", "head = NULL;"), "Here `p` took hold first, so {a} and {b} can still be reached.")),
          ("reach", "save")),
    Topic("alias", "what it means when one node has two names",
          r"\balias(?:es|ed|ing)?\b|\b(?:two|2|several|second|many) (?:different )?(?:names?|pointers?|variables?|labels?)\b|\bsame node\b|\bboth (?:names|pointers|point)\b|\bcop(?:y|ies|ied)\b|\breassign\w*\b|\bother name\b",
          "Two names can point to the same node. Giving one of them a new place moves only that name, the other one still "
          "points where it did. What they share is the node: change its arrow through one name, and you see the change "
          "through the other name too.",
          "Two sticky notes on the same box. Move one note, and the other stays. Change what is inside the box, and both "
          "notes lead to the changed box.",
          "Giving a name the place of another one copies where that one points. It makes no second node, and it does not "
          "tie the two names together: later moves of the one do nothing to the other.",
          (Tiny(2, ("p = head;", "q = p;", "p = p.next;"), "Moving `p` did nothing to `q`: it still points to {a}."),
           Tiny(2, ("p = head;", "q = p;", "q.next = NULL;"), "The arrow was changed through `q`. Look at {a} through `p`, and you find the same changed arrow.")),
          ("pointer", "link")),
    Topic("save", "why a node is saved in a spare name", r"\btemp\b|\bsav(?:e|es|ed|ing)\b|\bkeep(?:s|ing)?\b(?! (?:its|their|going|trying|moving|walking|seeing|getting|asking|track))|\b(?:extra|spare) (?:pointer|name|variable|label)s?\b|\bhold(?:s|ing)?\b|\bspare\b",
          "A spare name takes hold of a node just before the only arrow or name that leads there is "
          "changed. It copies nothing and changes nothing: it is a second way to reach the same node.",
          "It is like keeping a thumb in a book while you turn to another page. The thumb changes nothing, but it is how "
          "you get back.",
          "Saving a node and moving it are different. After a node was saved, the list is exactly as it was before.",
          (Tiny(2, ("t = head.next;", "head.next = NULL;"), "No arrow leads to {b} any more, but `t` still does: it can be used later."),
           Tiny(2, ("head.next = NULL;", "t = head.next;"), "Too late: the arrow was changed first, so `t` got nothing and {b} is out of reach.")),
          ("order", "reach")),
    Topic("free", "what `free` does", r"\bfree(?:d|s|ing)?\b|\bdelet\w*\b|\bmemory\b|\bremov\w*\b|\bleak\w*\b",
          "`free` gives a node’s memory back. After that neither its value nor its arrow may be read, so whatever is "
          "still needed from it has to be saved first. `free` repairs no arrow and moves no name.",
          "It is like pulling down a house. The street signs that point to it are still standing, so the signs have to "
          "be changed as well.",
          "Taking a node out of the list and giving its memory back are two jobs. The arrows stop leading to it first. "
          "Then its memory can go.",
          (Tiny(2, ("p = head.next;", "head.next = NULL;", "free(p);"), "First nothing in the list leads to {b} any more, then its memory goes."),
           Tiny(2, ("free(head.next);",), "{b}’s memory is gone, but the arrow out of {a} still leads there. Following it is an error.")),
          ("save", "link")),
    Topic("cycle", "how a loop in a list is found", r"\bcycles?\b|\bloops? back\b|\b(?:find|finds|finding|detect|detects|detecting|has|have) (?:a |the )?loops?\b|\bloops? in (?:a|the|my|this) (?:linked )?list\b|\bslow\b|\bfast\b|\bcircle\b|\bmeet\b|\bround\b",
          "A list has a cycle when an arrow leads back to an earlier node. A walk along it never meets NULL. One name "
          "moves one node at a time, the other two. Without a cycle the faster one reaches the end. With a cycle both go "
          "round, and the faster one comes to the same node as the slower one.",
          "Two runners set off together. On a straight road the faster one reaches the end first. On a circular track "
          "the faster one comes up behind the slower one sooner or later.",
          "Meeting means standing on the same node, not seeing the same number: two different nodes can hold equal values.",
          (Tiny(3, ("s = head; f = head;", "s = s.next; f = f.next.next;"),
                "One round: `s` took one step and `f` two. Keep going, and because {c} leads back to {a} neither ever meets NULL.",
                operation="detectCycle", cycle_to=0),),
          ("walk", "null")),
    Topic("halves", "how the middle of a list is found", r"\bmiddle\b|\bhal(?:f|ves)\b|\bmid\b|\bsplit\w*\b|\bcut\w*\b",
          "One name takes one step while the other takes two. When the faster one runs out of list, the slower one stands "
          "at the middle. Then the arrow at the middle is changed, so that the first half really ends there.",
          "Two people walk along a street, one twice as fast. When the fast one is at the end, the slow one is half-way.",
          "Knowing where the middle is does not split the list. Until the arrow there is changed, the first half still "
          "runs on into the second.",
          (Tiny(4, ("s = head; f = head.next;", "s = s.next; f = f.next.next;"),
                "One round: `s` stands on {b}, the last node of the first half, and `f` is at the end."),),
          ("cycle", "link")),
    Topic("base", "why a function that calls itself needs a stop", r"\brecurs\w*\b|\bonly (?:has )?one node\b|\bbase case\b|\bcall(?:s|ing)? itself\b|\balready sorted\b",
          "A function that calls itself needs a case where it stops. A list with no node or one node is already sorted, "
          "so it can be given back as it is. Without that case the calls would never end.",
          "It is like opening nested dolls: you stop at the smallest one, because there is nothing left to open.",
          "The stop does not sort anything. It only says which lists are so short that nothing has to be done.",
          (Tiny(2, (), "It is cut into {b} and {a}. Each half is one node, so each is sorted already and comes back as it is, still holding "
                       "that node. Then the two are joined: {a} → {b}. A half that came back with nothing would be missing here.", chains=("ba", "ab")),),
          ("halves", "merge")),
    Topic("merge", "how two sorted lists are joined", r"\bmerg\w*\b|\bsorted halves\b|\bjoin(?:s|ed|ing)? (?:two|the two|both)\b|\bsmaller\b|\bsort(?:ed|ing)?\b|\bl1\b|\bl2\b|\bcompar\w*\b",
          "Both lists are sorted, so the smallest number that is left is always at the front of one of them. Compare only "
          "those two, hang the smaller one behind the result, and move on in the list it came from. When one list is used "
          "up, what is left of the other is already in order.",
          "Two sorted piles of cards: look only at the two cards on top and take the lower one.",
          "No node is copied. Its arrow is changed, so the same node now hangs behind the result.",
          (Tiny(4, (), "In front stand {b} and {a}: {a} is smaller, so it comes first. Now {b} against {c}: {b} comes next. Then {d} against {c}: "
                       "{c}. Only {d} is left, and it goes to the end: {a} → {b} → {c} → {d}.", chains=("bd", "ac", "abcd")),),
          ("dummy", "link")),
    Topic("dummy", "what the dummy node is for", r"\bdummy\b|\b(?:fake|extra|0) (?:node|box)\b|\bnode in front of the (?:result|list|answer)\b|\bplaceholder\b|\banchor\b",
          "The dummy node is a placeholder in front of the result. With it the first real node is attached in the same "
          "way as every other one. It is not part of the answer: the real list begins right behind it.",
          "It is like the empty first page of a notebook: it is there so that every real page can be glued to one before it.",
          "The 0 in the dummy is not a value of the list. It is never read.",
          (Tiny(1, ("d = createNode(0); c = d;", "c.next = head;"), "`d` still holds on to the placeholder, and the real list begins behind it, at {a}."),),
          ("merge", "link")),
    Topic("place", "how a position is counted", r"\bindex\b|\bpositions?\b|\bcount(?:s|ed|ing)?\b",
          "Positions count from 0: `head` stands at position 0. To change something at a position you need the node before "
          "it, so the walk takes one step fewer than the position says.",
          "It is like counting the steps between stones, not the stones: from the first stone to the third it is two steps.",
          "The position says where a node is or will be. It does not say where the walk stops: that is one node earlier.",
          (Tiny(3, ("p = head;", "for (int i = 0; i < 1; i++) p = p.next;"), "One step from position 0: `p` stands at position 1, on {b}."),),
          ("before", "walk")),
    Topic("keep", "what has to stay true after every line",
          r"\bstay(?:s)? true\b|\binvariant\w*\b|\bproperty\b|\balways\b|\bafter (?:each|every) (?:change|line|step)\b|\blooks? broken\b",
          "This should hold after every line: each node you still need can be reached from some name by following "
          "arrows. Check it after each change, not only at the end. If a node has no way in any more, that line came too "
          "early or its arrow leads to the wrong place.",
          "Like changing trains with children: before you move, make sure every hand is still being held.",
          "The list may look broken half-way through, that is normal. What must never happen is that a node you still "
          "need has nobody leading to it.",
          (Tiny(2, ("p = head;", "head = head.next;"), "`head` left {a}, but `p` still points there: every node can be reached."),),
          ("reach", "order")),
]
TOPICS: dict[str, Topic] = {t.id: t for t in _T}
# a mistake they keep making on the open step (`Open.mistake`, the idea behind it) -> the lists that show what it does,
# before the idea's own. link: NULL where a line has to set an arrow
MISTAKEN = {"link": (
    Tiny(2, ("p = head;", "p.next = NULL;"), "At the start a walk from `head` met {a} and {b}. Now it stops at {a}: {b} still exists, but no arrow leads to it."),
    Tiny(2, ("t = head.next;", "head.next = NULL;"), "A walk from `head` now stops at {a}. No arrow leads to {b} any more, only the name `t` still holds on to it."))}
# the names on the boards, for "what is curr?": what each one stands for, never where it has to point
NAMES = {
    "curr": "`curr` is short for “current”. It is the name that walks along the list and says which node you are looking at now.",
    "temp": "`temp` is short for “temporary”. It is a spare name that keeps hold of a node while something else changes.",
    "prev": "`prev` is short for “previous”. It stays behind the walk, on the node you have just left.",
    "newNode": "`newNode` is the name of the node that is new here. It points to that node, also while no arrow of the list leads there yet.",
    "slow": "`slow` is the name that walks slowly, one node at a time, while `fast` goes twice as fast.",
    "fast": "`fast` is the name that walks fast, two nodes at a time, while `slow` takes one.",
    "mid": "`mid` is short for “middle”. It remembers where the second half of the list begins.",
    "l1": "`l1` is the name of the first list: it points to the node at its front, as `head` does when there is only one list.",
    "l2": "`l2` is the name of the second list: it points to the node at its front, as `head` does when there is only one list.",
}


@dataclass(frozen=True)
class Board:
    """An idea shown on the student's own list as it stands now. `{…}` = what was looked up there
    (tutoring.on_board): a line that needs something their list has not got is not used. `says`: the
    pairs that make it this explanation, "who → where"; `look`: what they can look for themselves."""
    text: str
    says: str
    look: str | None = None


# idea -> its lines, the first one that fits the list is taken. None for an idea: it has no such line
BOARDS: dict[str, tuple[Board, ...]] = {
    "pointer": (Board("On your board, `{front}` is a pointer: a name that tells you which node to look at. It tells you to start at {a}. Trace the arrow out "
                      "of {a}: it leads to {a_to}. That arrow belongs to the node at {a}, not to `{front}`.", "{front} → {a}; {a} → {a_to}",
                      "Follow `{front}` on your own board: which node does it tell you to look at?"),),
    "link": (Board("On your list, the node at {a} has one arrow, its `next`, and it leads to {b}. Go on from node to node and you come to {end}. Its arrow "
                   "leads to NULL, because no node comes after it.", "{a} → {b}; {end} → NULL", "On your own board, where does the arrow out of {a} lead?"),
             Board("On your list, the node at {one} has one arrow, its `next`. It leads to NULL, because no node comes after {one}.", "{one} → NULL",
                   "On your own board, where does the arrow out of {one} lead?")),
    "list": (Board("Your own board shows one. `{front}` says where it begins: at {a}. From there the arrows lead on: {walked}. These nodes, joined by their "
                   "arrows, are the linked list.", "{front} → {a}; {a} → {a_to}"),),
    "null": (Board("On your list, follow the arrows from `{front}`: {walked}. The arrow out of {end} leads to NULL, because no node comes after {end}. "
                   "NULL only says that the list ends there. It is not one more node.", "{end} → NULL"),
             Board("On your board, `{empty}` holds NULL now. So the list has no node: there is no value to read there and no arrow to follow.", "{empty} → NULL")),
    "head": (Board("On your list, `{head}` points to {a}, so the list begins there, and a walk goes {walked}. `{head}` itself is only the name. The node is the "
                   "box with {a} in it.", "{head} → {a}", "On your own board, which node does `{head}` point to?"),
             Board("On your board, `{empty}` holds NULL now. There is no first node, so the list is empty.", "{empty} → NULL")),
    "node": (Board("On your list, {a} is in one node. That node holds two things: the value {a}, and one arrow, which leads to {b}. {b} is in a node of its "
                   "own, with its own arrow.", "{a} → {b}", "On your own board, what does the first node hold, and where does its arrow lead?"),
             Board("On your list, {one} is in one node. That node holds two things: the value {one}, and one arrow, which leads to NULL.", "{one} → NULL",
                   "On your own board, what does the first node hold, and where does its arrow lead?")),
    "walk": (Board("On your list, a walk starts at {a}, because `{front}` points there. One step follows the arrow out of {a} to {b}. Step by step it goes "
                   "{walked}, and at NULL there is no node left to step to.", "{front} → {a}; {a} → {b}; {end} → NULL",
                   "Walk your own list from `{front}`: which nodes do you meet before NULL?"),
             Board("On your list, a walk starts at {one}, because `{front}` points there. The arrow out of {one} leads to NULL, so there is no second step.",
                   "{front} → {one}; {one} → NULL", "Walk your own list from `{front}`: which nodes do you meet before NULL?"),
             Board("On your list, a walk starts at {a}, because `{front}` points there. Step by step it meets {met}, and the arrow out of {last} leads back to "
                   "{back}. So this walk never comes to NULL.", "{front} → {a}; {last} → {back}", "Walk your own list from `{front}`: which nodes do you meet?")),
    "before": (Board("On your list, the arrow that leads to {only} is inside the node at {a}. And from {only} no arrow leads back to {a}. So to change what leads "
                     "to {only}, you have to stand on {a}, the node before it.", "{a} → {only}", "On your own board, inside which node is the arrow that leads to {only}?"),),
    "reach": (Board("Walk your own list from `{front}`: {walked}. Every node you meet can still be reached. You do not meet {out} on that walk: only the name "
                    "`{out_name}` leads to it.", "{front} → {a}; {out} → {out_name}"),
              Board("Walk your own list from `{front}`: {walked}. Every node you meet can still be reached. After a line has run, walk again in the same way: a "
                    "node you no longer meet is out of reach, unless another name leads to it.", "{front} → {a}; {a} → {a_to}")),
    "order": (Board("Every line finds your list as the lines before it left it. Right now `{front}` leads to {a}, and the arrow there leads to {a_to}. A line that "
                    "runs after `{front}` moved finds another node there, and no longer {a}.", "{front} → {a}; {a} → {a_to}",
                    "On your own board, which node does `{front}` lead to at this moment?"),),
    "alias": (Board("On your board, `{twin1}` and `{twin2}` both point to {twin}. That is two names for one node. Move one of them, and the other still points to "
                    "{twin}.", "{twin1} → {twin}; {twin2} → {twin}", "On your own board, which node has two names?"),
              Board("On your board, `{front}` points to {a}, and no other name does. If a second name were put on {a} as well, there would be two names and still "
                    "one node {a}. Moving one of them would leave the other on {a}.", "{front} → {solo}", "On your own board, does any node have two names?")),
    "save": (Board("On your list, {only} is reached through the arrow out of {a}. If that arrow changes while no name holds {only}, {only} is out of reach. A spare "
                   "name that took hold of {only} before that still leads to it.", "{a} → {only}", "On your own board, which arrow leads to {only}?"),),
    "free": (Board("On your list, the arrow out of {a} leads to {b}. If `free` gave back the memory of {b} right now, that arrow would not change: it would lead to "
                   "a node that must not be read any more.", "{a} → {b}", "On your own board, what still leads to {b}?"),),
    "cycle": (Board("On your list, the arrow out of {last} leads back to {back}. A walk from `{front}` meets {met}, then {back} again, and so on. It never comes to "
                    "NULL. That is a cycle.", "{last} → {back}", "Walk your own list from `{front}`: do you come to NULL, or back to a node you have met?"),
              Board("On your list, a walk from `{front}` goes {walked}. It comes to NULL, so no arrow leads back to an earlier node, and there is no cycle.",
                    "{end} → NULL", "Walk your own list from `{front}`: do you come to NULL, or back to a node you have met?")),
    "halves": (Board("Your own list has {n} nodes: {walked}. Its first half is {half1}, its second half is {half2}. So when the faster name runs out of list, the "
                     "slower one has to stand on {mid}, the last node of the first half.", "{mid} → {second}", "On your own list, which node is the last one of the first half?"),),
    "base": (Board("Take your own list as one that has to be sorted: {walked}. It has {n} nodes, so it is cut. A piece with only one node, such as {a} alone, is "
                   "already sorted. There the function stops and gives it back as it is.", "{a} → {b}", "How many nodes does your own list have, and would it have to be cut?"),),
    "merge": (Board("In front of your two lists stand {l1} and {l2}. {small} is the smaller one, so it comes next in the result. Only the list it came from moves "
                    "on, and then the two front nodes are compared again.", "{l1} → {l2}", "On your own board, which of the two front nodes is smaller?"),),
    "dummy": (Board("On your board, `{dummy}` points to the placeholder, the box with {zero} in it. It stands in front of the result: the first real node is attached "
                    "behind it, and the real list begins there.", "{dummy} → {zero}", "On your own board, what does `{dummy}` point to?"),),
    "place": (Board("On your list, `{front}` points to {a}, so {a} is at position 0. One step along the arrow out of {a} is {b}, so {b} is at position 1.",
                    "{front} → {a}; {a} → {b}"),),
    "keep": (Board("Right now every node of your list can be reached: start at `{front}` and you walk {all}. Do the same walk after each line. If you no longer "
                   "meet a node that you still need, that line came too early or its arrow leads to the wrong place.", "{front} → {a}; {a} → {a_to}"),),
}
# the two sides that get mixed up, as words: who sets them apart speaks of both in one sentence (delivery.explains)
# what it is in one sentence, where the first sentence of `words` alone does not say it
IN_SHORT = {
    "null": "NULL means “no node”: an arrow that leads to NULL ends the list.",
    "before": "The arrow that has to change belongs to the node before the place you are working on, and from a node you cannot go back.",
    "reach": "Walk the list from its front, one arrow at a time: every node you meet can still be reached.",
    "halves": "One name takes one step while the other takes two, so when the faster one runs out of list, the slower one stands at the middle.",
    "keep": "Each node you still need can be reached from some name by following arrows: that has to stay true after every line.",
}
_NAME, _ARROW, _BOX = r"names?|labels?|pointers?|variables?", r"arrows?|links?|next", r"nodes?|box(?:es)?"
APART: dict[str, tuple[str, str]] = {
    "pointer": (_NAME, _ARROW), "link": (_NAME, _ARROW), "list": (r"arrays?", r"linked|arrows?|walk"), "null": (r"null|it", r"0|zero|empty node|delet\w*"),
    "head": (r"head|names?", r"first node|nodes?"), "node": (_NAME, _BOX), "walk": (r"on a node|off the end|stepped off|last node", r"after (?:me|it|you)|last node|different places"),
    "before": (r"behind|back|take out|remove", r"arrows?|way|before"), "reach": (r"out of reach|reach\w*|points? to|find", r"delet\w*|free|memory"),
    "order": (r"lines?", r"another order|other order|by itself|its place"), "alias": (r"cop\w+|names?", r"second node|new node|together"),
    "save": (r"sav\w+", r"mov\w+"), "free": (r"out of the list|arrows?|leading", r"memory|two jobs"), "cycle": (r"same node|meet\w*", r"numbers?|values?"),
    "halves": (r"middle", r"split\w*|cut\w*|runs on"), "base": (r"stops?", r"sorts?"), "merge": (r"cop\w+", r"arrows?|nodes?"), "dummy": (r"dummy|0|placeholder", r"values?|read|answer"),
    "place": (r"positions?", r"stops?|earlier|fewer"), "keep": (r"half-way|broken|normal", r"never|need\w*|normal"),
}
_ASKS = {t.id: re.compile(t.asks, re.I) for t in _T}
# looked for in this order; what is more particular first ("two names" is not just "pointer")
_FIND = ("alias", "keep", "reach", "cycle", "halves", "base", "dummy", "merge", "null", "save", "free", "before", "place",
         "walk", "link", "pointer", "head", "node", "order", "list")


def about(text: str | None, most: int = 3) -> list[str]:
    """The ideas a sentence speaks of, the most particular first."""
    return [t for t in _FIND if text and _ASKS[t].search(text)][:most]


def spans(topic: str, text: str) -> list[tuple[int, int]]:
    """Where a sentence speaks of one idea."""
    return [m.span() for m in _ASKS[topic].finditer(text)]


def in_order(topics, text: str) -> list[str]:
    """The same ideas in the order the sentence names them."""
    return sorted(topics, key=lambda t: m.start() if (m := _ASKS[t].search(text or "")) else 10 ** 6)


def in_short(topic: str) -> str:
    """What it is, in one sentence: before a picture or an example, so that the question is answered first."""
    return IN_SHORT.get(topic) or re.split(r"(?<=[.!?])\s+(?=[A-Z`])", TOPICS[topic].words, maxsplit=1)[0]


def patterns(ideas) -> list[str]:
    """What a line about one of these ideas speaks of (delivery.answers)."""
    return [TOPICS[i].asks for i in ideas if i in TOPICS]


# ── the job of every line ──────────────────────────────────────────────────────
# What each line of a working program is there for, in words: what it has to bring about, never
# the code that does it. operation -> [(job, ideas it rests on)], in the bank's own line order.

_NEW = ("make a node that holds the new value, so that there is something to put into the list", ("node",))
_FROM_FRONT = ("put the walking name on the first node, because every walk starts there", ("walk", "head"))
_DELETE = ("give back the memory of the node that was taken out, now that nothing needs it", ("free",))
JOBS: dict[str, tuple[tuple[str, tuple[str, ...]], ...]] = {
    "insertAtHead": (_NEW,
                     ("join the new node to the rest of the list while that list can still be reached", ("link", "order")),
                     ("make the list begin at the new node", ("head", "reach"))),
    "insertAtTail": (_FROM_FRONT,
                     ("walk on until you stand on the last node, the one whose arrow has to change", ("walk", "null")),
                     _NEW,
                     ("hang the new node behind the last one, so that a walk from the front meets it", ("link", "reach"))),
    "removeAtHead": (("keep hold of the first node, because it still has to be deleted at the end", ("save", "free")),
                     ("make the list begin at the second node", ("head", "link")),
                     _DELETE),
    "removeAtTail": (_FROM_FRONT,
                     ("stop one node before the last one, because that is the node whose arrow has to change", ("before", "walk")),
                     ("keep hold of the last node before it is cut off", ("save", "before")),
                     ("end the list at the node you are standing on", ("null", "link")),
                     _DELETE),
    "insertIntoEmpty": (_NEW, ("make the list begin at the new node", ("head", "null"))),
    "deleteEntireList": (_FROM_FRONT,
                         ("take hold of the next node, delete this one and move on, once for every node", ("save", "free")),
                         ("say that the list is empty now, because every node is gone", ("null", "head"))),
    "insertAtPosition": (_FROM_FRONT,
                         ("stop on the node just before the position, because its arrow has to change", ("before", "place")),
                         _NEW,
                         ("join the new node to the nodes behind it while they can still be reached", ("link", "order")),
                         ("make the node before the position lead to the new node", ("link", "reach"))),
    "removeAtPosition": (_FROM_FRONT,
                         ("stop on the node just before the one to take out, because its arrow has to change", ("before", "place")),
                         ("keep hold of the node that will be taken out", ("save", "before")),
                         ("make the node before it lead past it, to whatever comes after", ("link", "reach")),
                         _DELETE),
    "reverseList": (("begin with nothing behind the first node, because it will be the end of the new list", ("null", "order")),
                    _FROM_FRONT,
                    ("take hold of the rest, turn this node’s arrow round and move both names one node on, once for every node",
                     ("save", "link")),
                    ("make the list begin where the walk left off, at the old last node", ("head", "walk"))),
    "mergeSortedLists": (("set up a placeholder, so that every real node can be attached in the same way", ("dummy",)),
                         ("attach the smaller of the two front nodes and move on in the list it came from, until one list is used up", ("merge", "link")),
                         ("attach whatever is left of the list that still has nodes", ("merge", "null")),
                         ("give back the real list, without the placeholder", ("dummy", "head"))),
    "detectCycle": (("start both names on the same node, so that only their speed differs", ("cycle", "pointer")),
                    ("move one name one node and the other two, and look whether they met, again and again", ("cycle", "walk")),
                    ("say what it means that the faster name ran out of list", ("cycle", "null"))),
    "sortList": (("stop for a list so short that there is nothing to sort", ("base", "halves", "null")),
                 ("start the two names so that the slower one will stop at the end of the first half", ("halves", "pointer")),
                 ("move one name one step for every two steps of the other, until the faster one is at the end", ("halves", "walk")),
                 ("remember where the second half begins, and really end the first half there", ("halves", "link")),
                 ("sort each half in the same way, then join the two sorted lists into one", ("merge", "base"))),
}


def job(operation: str, line: int | None) -> tuple[str, tuple[str, ...]] | None:
    rows = JOBS.get(operation) or ()
    return rows[line] if line is not None and 0 <= line < len(rows) else None


def of_operation(operation: str) -> tuple[str, ...]:
    """The ideas an operation rests on, the most frequent first."""
    seen: dict[str, int] = {}
    for _, ideas in JOBS.get(operation) or ():
        for i, t in enumerate(ideas):
            seen[t] = seen.get(t, 0) + (2 if i == 0 else 1)
    return tuple(sorted(seen, key=lambda t: -seen[t]))


# ── a list's change, read off a run ────────────────────────────────────────────

def start(operation: str, inst: px.Instance) -> dict:
    from . import chain
    return chain.start(operation, inst)


def frames(operation: str, lines: list[str], inst: px.Instance) -> tuple[list[dict], px.RunResult]:
    """The list after each line (one frame a line: a loop's last one, `passes` = how often it went
    round), up to where the program stopped."""
    raw: list[dict] = []
    r = px.run(operation, list(lines), inst, frames=raw)
    out: list[dict] = []
    passes = 0
    for f in raw:
        if f["kind"] == "iteration":
            passes += 1
        if f["kind"] == "step":
            out.append(dict(f, passes=passes))
            passes = 0
    if r.outcome == "runtime_error" and raw and (not out or raw[-1] is not None and raw[-1]["kind"] != "step"):
        out.append(dict(raw[-1], passes=passes, broke=True))        # a line that failed half-way
    return out, r


def place(value) -> str:
    return "NULL" if value is None else str(value)


def _names(values: list[str]) -> str:
    return values[0] if len(values) == 1 else f"{', '.join(values[:-1])} and {values[-1]}"


def changes(was: dict, now: dict) -> list[str]:
    """What is different between two moments, one short sentence each, no guess in any."""
    old = {n["id"]: n for n in was["nodes"]}
    val = {n["id"]: n["value"] for n in now["nodes"]}
    out = []
    fresh = [n for n in now["nodes"] if n["id"] not in old]
    for n in fresh:
        held = [k for k, v in now["pointers"].items() if v == n["id"]]
        out.append(f"a new node {n['value']} is made" + (f", and {_names([f'`{k}`' for k in held])} "
                                                         f"{'points' if len(held) == 1 else 'point'} to it" if held else ""))
    new_ids = {n["id"] for n in fresh}
    moved = {k: v for k, v in now["pointers"].items() if v not in new_ids and (k not in was["pointers"] or was["pointers"][k] != v)}
    empty = [f"`{k}`" for k, v in moved.items() if v is None]
    for k, v in moved.items():
        if v is not None:
            out.append(f"`{k}` now points to {val[v]}")
        elif len(empty) == 1:
            out.append(f"`{k}` now holds NULL, so it points to no node")
        elif f"`{k}`" == empty[0]:
            out.append(f"{_names(empty)} now hold NULL, so they point to no node")
    for n in now["nodes"]:
        before = old.get(n["id"])
        if n["freed"] and not (before or {}).get("freed"):
            out.append(f"node {n['value']} is deleted")
        elif not n["freed"] and n["next"] != (before["next"] if before else None):
            to = "itself" if n["next"] == n["id"] else place(val.get(n["next"]))
            out.append(f"the arrow out of {n['value']} now leads to {to}")
    return out


def walk(frame: dict, name: str = "head") -> tuple[list[int], str]:
    """(the values a walk from this name meets, how it ends: end | loop | nowhere)."""
    nodes = {n["id"]: n for n in frame["nodes"]}
    at, seen, out = frame["pointers"].get(name), set(), []
    while at is not None and at in nodes:
        if at in seen:
            return out, "loop"
        seen.add(at)
        out.append(nodes[at]["value"])
        if nodes[at]["freed"]:
            return out, "nowhere"
        at = nodes[at]["next"]
    return out, "end"


def said(sentences: list[str]) -> str:
    """`a, and b.`"""
    if not sentences:
        return "nothing changes"
    if len(sentences) == 1:
        return sentences[0]
    return f"{', '.join(sentences[:-1])}, and {sentences[-1]}"


# ── the tiny lists ─────────────────────────────────────────────────────────────

_CODE_WORD = re.compile(r"[A-Za-z_]\w*")
_FIXED = {"head", "null", "next", "value", "createnode", "free", "while", "for", "if", "return", "int"}


def shape(line: str) -> str:
    """A line with its own names and numbers taken out: `curr = head;` and `p = head;` are one shape."""
    s = re.sub(r"\s+", "", str(line or "")).rstrip(";")
    s = re.sub(r"\{value\}|\d+", "0", s)
    return _CODE_WORD.sub(lambda m: m.group().lower() if m.group().lower() in _FIXED else "x", s)


_CHAIN = re.compile(r"(?<![\w.])[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+(?!\w)")


def mirrors(tiny: Tiny, open_lines, secret=()) -> bool:
    """Does it show the very line the student has to work out, under other names, or the very code
    that is the answer (`secret`)?"""
    if secret and set(secret) & {c for ln in tiny.lines for c in _CHAIN.findall(ln)}:
        return True
    mine = {shape(part) for ln in tiny.lines for part in ln.split(";") if part.strip()} | {shape(ln) for ln in tiny.lines}
    return any(shape(ln) in mine for ln in open_lines or () if ln)


def numbers_for(avoid, many: int) -> list[int]:
    return [v for v in POOL if v not in set(avoid or ())][:many]


def steps(tiny: Tiny, avoid=()) -> dict | None:
    """The tiny list run: {"list", "values", "steps": [{"code", "then"}], "see", "after"}."""
    picked = numbers_for(avoid, tiny.nodes + 1)
    if len(picked) <= tiny.nodes:
        return None
    if tiny.chains:
        return _told_list(tiny, sorted(picked[:tiny.nodes]))
    values, new = tuple(picked[:tiny.nodes]), picked[tiny.nodes]
    inst = px.Instance(values, value=new if tiny.operation == "insertAtHead" else None, cycle_to=tiny.cycle_to)
    lines = [ln.replace("{v}", str(new)) for ln in tiny.lines]
    got, r = frames(tiny.operation, lines, inst)
    if r.outcome != "ok" and not got:
        return None
    was, rows = start(tiny.operation, inst), []
    for ln, now in zip(lines, got):
        rows.append({"code": ln, "then": said(changes(was, now))})
        was = now
    end = f"back to {values[tiny.cycle_to]}" if tiny.cycle_to is not None else "NULL"
    see = tiny.see.format(**dict(zip("abcd", values)), v=new)
    return {"list": f"head → {' → '.join(map(str, values))} → {end}", "values": [*values, *([new] if "{v}" in "".join(tiny.lines) else [])],
            "steps": rows, "see": see, "frames": [start(tiny.operation, inst), *got]}


def _told_list(tiny: Tiny, values: list[int]) -> dict:
    """A tiny list that is told, not run: for ideas that no two lines of a program show."""
    at = dict(zip("abcd", values))
    frames_ = [{"nodes": [{"id": i, "value": at[k], "next": i + 1 if i + 1 < len(c) else None, "freed": False} for i, k in enumerate(c)], "pointers": {}}
               for c in tiny.chains]
    text = {c: f"{' → '.join(str(at[k]) for k in c)} → NULL" for c in tiny.chains}
    begins = [c for c in tiny.chains[:-1]]
    return {"list": " and ".join(text[c] for c in begins), "values": list(values), "steps": [], "see": tiny.see.format(**at), "frames": frames_}


def _fit(topic: str, open_lines, seen) -> list[Tiny]:
    secret = getattr(open_lines, "secret", ())
    shows = MISTAKEN[topic] if getattr(open_lines, "mistake", None) == topic else ()
    return [x for x in (*shows, *TOPICS[topic].tiny) if not mirrors(x, open_lines, secret) and key(x) not in (seen or ())]


class Open(tuple):
    """The lines still to be worked out (server-only), with the code only they have (`secret`) and the
    idea behind the mistake they keep making there (`mistake`, tutoring.scene)."""
    secret: tuple[str, ...] = ()
    mistake: str | None = None

    @classmethod
    def of(cls, lines, seen=(), also=()) -> "Open":
        """`also`: lines on the board that may not be pointed at (the bug): their own code is kept
        out of the tiny lists, a line of the same shape is not."""
        out = cls(lines)
        known = {c for ln in seen for c in _CHAIN.findall(ln or "")}
        out.secret = tuple(sorted({c for ln in (*lines, *also) for c in _CHAIN.findall(ln or "")} - known))
        return out


def key(tiny: Tiny) -> str:
    """Which tiny list it is: two ideas may use the same lines, and once is enough."""
    return " ".join(tiny.lines or tiny.chains)


def example(topic: str, avoid=(), open_lines=(), seen=()) -> dict | None:
    """The first tiny list of an idea that does not show the line the student is working on, and
    that they have not had on this exercise (`seen`), run: {"idea", "key", "list", "values", "steps", "see", "frames"}."""
    fit = _fit(topic, open_lines, seen) if topic in TOPICS else []
    ran = steps(fit[0], avoid) if fit else None
    return dict(ran, idea=topic, key=key(fit[0])) if ran else None


def example_text(ex: dict, intro: bool = True, see: bool = True) -> str:
    """The list, what the run did after every step, and what to take from it: the only place these steps are written."""
    first = f"Take {'two tiny lists' if ' and ' in ex['list'] else 'a tiny list'} with other numbers: {ex['list']}."
    rows = [f"{i}. `{s['code']}` → {s['then']}." for i, s in enumerate(ex["steps"], 1)]
    return "\n".join([*([first] if intro else []), *rows, *([ex["see"]] if see or not rows else [])])


def run_of(ex: dict) -> list[dict]:
    """The run, step by step: [{"code" (None before the first), "points": {name: value}, "links": {value: value}}]."""
    return [{"code": st["code"] if st else None, "points": {k: value.get(v) for k, v in f["pointers"].items()},
             "links": {str(n["value"]): value.get(n["next"]) for n in f["nodes"]}}
            for st, f in zip((None, *ex["steps"]), ex["frames"]) for value in [{n["id"]: n["value"] for n in f["nodes"]}]]


def on_board(topic: str, found: dict) -> dict | None:
    """The idea on their own list, from what was looked up there: {"text", "says": [(who, where)], "look"}."""
    for b in BOARDS.get(topic, ()):
        try:
            return {"text": b.text.format_map(found), "says": [tuple(x.strip() for x in p.split("→")) for p in b.says.format_map(found).split(";")],
                    "look": b.look.format_map(found) if b.look else None}
        except KeyError:
            continue
    return None


def pictured(topic: str) -> frozenset[str]:
    """The everyday words of an idea's picture: those that no explanation in words uses."""
    return _words(TOPICS[topic].picture) - _PLAIN_WORDS


def _words(s: str) -> frozenset[str]:
    return frozenset(w for w in re.findall(r"[a-z]+", s.lower()) if len(w) > 3)


_PLAIN_WORDS = _words(" ".join(f"{t.words} {t.contrast} {' '.join(x.see for x in t.tiny)}" for t in _T)) | {"think", "picture", "like", "look", "says", "were", "they"}


def ways(topic: str, open_lines=(), seen=()) -> tuple[str, ...]:
    """The ways this idea can be explained now, in the order they are tried."""
    return tuple(w for w in WAYS if w != "example" or _fit(topic, open_lines, seen))


def explain(topic: str, way: str, avoid=(), open_lines=(), seen=()) -> str | None:
    """One idea in one way."""
    t = TOPICS.get(topic)
    if t is None:
        return None
    if way == "example":
        ex = example(topic, avoid, open_lines, seen)
        return example_text(ex) if ex else None
    return {"words": t.words, "picture": t.picture, "contrast": t.contrast}.get(way)


def note(topic: str) -> dict:
    """The same words for the model, never an answer. The list to show is not here: there is one a turn."""
    t = TOPICS[topic]
    return {"idea": topic, "name": t.name, "in_words": t.words, "often_mixed_up": t.contrast, "picture": t.picture}


def true_places(ex: dict | None, known: dict) -> dict:
    """`known` (lesson_teacher.true_places: where names and arrows ever led) with this turn's small
    list: what its run shows is true as well."""
    points, links = ({k: list(v) for k, v in known[x].items()} for x in ("points", "links"))

    def add(into: dict, name: str, value) -> None:
        have = into.setdefault(name, [])
        if value not in have:
            have.append(value)
    for f in (ex or {}).get("frames") or ():
        value = {x["id"]: x["value"] for x in f["nodes"]}
        for name, nid in f["pointers"].items():
            add(points, name, value.get(nid))
        for x in f["nodes"]:
            add(links, str(x["value"]), value.get(x["next"]))
    return {"points": points, "links": links}
