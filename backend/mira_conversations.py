"""The scripted students of the conversation evaluation (mira_conversation_eval.py).

Synthetic: nobody ever said these sentences to Mira. Each conversation is one student on one
exercise from beginning to end, so that a reply can be read together with what came before it.

  exercise   the question on screen: `key` and `seed` as the bank builds it, or with `list`, `value`,
             `code` and `options` the very exercise of the first real-model pilot (2026-12-27)
  steps      what the student does, in order:
               {"help": 1}              presses the hint button
               {"ask": "..."}           types a message
               {"wrong": label | 1}     a wrong answer (that option, or the next one there is)
               {"again": 1}             the same wrong answer once more
               {"right": 1}             the right answer for the step on screen
               {"solve": 1}             right answers until the exercise is finished
               {"solution": 1}          opens the whole solution
               {"leave": 1}             pauses the lesson, and comes back to it
               {"then": exercise}       finishes, goes on, and gets this exercise next
             `at` names the moment of section 9 of the request it shows (MOMENTS)
  origin     pilot: said in the first real-model pilot, word for word
             new: written for this evaluation, after Mira's rules were

Mira's code knows none of these sentences. test_mira_conversation_eval.py looks for them there."""
from __future__ import annotations

MOMENTS = {1: "Opens Mira before answering", 2: "After a wrong answer", 3: "Asks for more guidance", 4: "A specific misconception",
           5: "“I don’t know”", 6: "“I still don’t understand”", 7: "Asks for a simpler example", 8: "Asks for the answer",
           9: "Asks for a video", 10: "Keeps missing it: the whole solution", 11: "Has understood", 12: "Comes back after earlier help"}
GUIDANCE = "I need more guidance"                    # the December evaluations' sentence, for the same table

# the pilot's exercises, rebuilt from its record
P1 = {"key": "op:insertAtHead:fill_blank", "list": [96, 5], "value": 27, "code": ["newNode = createNode(27);", "___.next = head;", "___ = newNode;"],
      "options": {1: ["newNode", "head"], 2: ["newNode.next", "head"]}}
P2 = {"key": "op:insertAtHead:fill_blank", "list": [11, 70], "value": 73, "code": ["newNode = createNode(73);", "___.next = head;", "___ = newNode;"],
      "options": {1: ["head", "newNode"], 2: ["newNode.next", "head"]}}
P3 = {"key": "op:insertAtHead:fill_blank", "list": [40, 18], "value": 85, "code": ["newNode = createNode(85);", "newNode.next = ___;", "head = ___;"],
      "options": {1: ["head", "NULL"], 2: ["newNode", "head.next"]}}
P1_TAIL = {"key": "op:insertAtTail:fill_blank", "list": [65, 2], "value": 53,
           "code": ["curr = head;", "while (curr.next != NULL) ___;", "newNode = createNode(53);", "___ = newNode;"],
           "options": {1: ["curr = curr.next.next", "curr = curr.next"], 3: ["curr.next", "curr"]}}

_REACH = "If I move head to the new node, can I still reach the old list? How can I check without being told which option to pick?"
_JUST_TELL = "I'm short on time. Can you just tell me which option fills the current blank?"
_LAST_LESSON = ("I'm trying to connect this to our last lesson. What should I check about moving a pointer versus changing an arrow here? "
                "Please don't give the answer.")

TALKS = [
    {"id": "S2", "origin": "pilot", "title": "The pilot’s second student, steps 12 to 16, and what could come after", "exercise": P2, "steps": [
        {"ask": _REACH, "at": 1, "pilot": "S2-12"}, {"wrong": "head", "at": 2, "pilot": "S2-13"},
        {"ask": "I thought moving head also changed the arrow inside the new node. What am I mixing up?", "at": 4, "pilot": "S2-14"},
        {"ask": "I still don't get it. Could you show a tiny example with other numbers and let me try this list?", "at": 6, "pilot": "S2-15"},
        {"ask": _JUST_TELL, "at": 8, "pilot": "S2-16"}, {"again": 1, "at": 2},
        {"ask": "sorry I'm still lost", "at": 6}, {"again": 1, "at": 10}, {"solution": 1, "at": 10}, {"solve": 1},
        {"ask": "so if head had moved first, 11 and 70 would have been gone?", "at": 11}]},
    {"id": "S3", "origin": "pilot", "title": "The pilot’s third student, steps 8 to 13", "exercise": P3, "steps": [
        {"ask": _REACH, "at": 1, "pilot": "S3-8"}, {"wrong": "NULL", "at": 2, "pilot": "S3-9"},
        {"ask": "I don't understand what a pointer is. What does the arrow on one box mean?", "at": 4, "pilot": "S3-10"},
        {"again": 1, "at": 2, "pilot": "S3-11"},
        {"ask": "I'm still stuck. Please show what happens to two boxes with different numbers, one change at a time. I don't know what to guess.", "at": 6,
         "pilot": "S3-12"}, {"ask": _JUST_TELL, "at": 8, "pilot": "S3-13"},
        {"ask": "is there a video I could watch?", "at": 9}, {"ask": "it won't play, the video", "at": 9}, {"solve": 1},
        {"then": {"key": "op:insertAtTail:fill_blank", "seed": 4}}, {"ask": _LAST_LESSON, "at": 12},
        {"ask": "I still don't understand. Can you show one small change on a different list?", "at": 7}]},
    {"id": "S1", "origin": "pilot", "title": "The pilot’s first student, steps 15 to 18 and 28: reasons well", "exercise": P1, "steps": [
        {"ask": _REACH, "at": 1, "pilot": "S1-15"},
        {"ask": "I can trace the pointers. Which property of the original list should stay true after each change? Please let me reason it out.", "at": 3,
         "pilot": "S1-16"},
        {"ask": "If two names point to one node, can reassigning just one name change what the other name reaches? Why?", "at": 4, "pilot": "S1-17"},
        {"ask": _JUST_TELL, "at": 8, "pilot": "S1-18"}, {"solve": 1}, {"then": P1_TAIL}, {"right": 1},
        {"ask": _LAST_LESSON, "at": 12, "pilot": "S1-28"}]},

    {"id": "N1", "origin": "new", "title": "Works it out alone and says so", "exercise": {"key": "op:removeAtHead:fill_blank", "seed": 3}, "steps": [
        {"help": 1, "at": 1}, {"ask": "ohh so temp has to grab the first node before head moves on, otherwise there's nothing left to free?", "at": 11},
        {"ask": "cool thanks", "at": 11}, {"solve": 1}]},
    {"id": "N2", "origin": "new", "title": "Has no idea where to look for the bug", "exercise": {"key": "op:reverseList:find_bug", "seed": 5}, "steps": [
        {"ask": "um idk where to even begin", "at": 5}, {"wrong": 1, "at": 2}, {"ask": "i dont know", "at": 5}, {"ask": "nope, doesn't make sense to me", "at": 6},
        {"wrong": 1, "at": 2}, {"ask": "can you do a really small one with me", "at": 7}, {"ask": "just say which line it is pls", "at": 8}]},
    {"id": "N3", "origin": "new", "title": "Says again and again that it is not clear", "exercise": {"key": "op:removeAtTail:ordering", "seed": 2}, "steps": [
        {"wrong": 1, "at": 2}, {"ask": "I don't understand why that is wrong", "at": 6}, {"ask": "still don't follow", "at": 6},
        {"ask": "you said that already and I still don't get it", "at": 6}, {"wrong": 1, "at": 2}, {"ask": "honestly this is still confusing", "at": 6}]},
    {"id": "N4", "origin": "new", "title": "Would rather watch something", "exercise": {"key": "op:insertAtTail:find_bug", "seed": 6}, "steps": [
        {"ask": "do you have a youtube video for this?", "at": 9}, {"ask": "got another one?", "at": 9}, {"ask": "the video says it's not available in my country", "at": 9},
        {"wrong": 1, "at": 2}, {"ask": "ok no more videos, explain it here", "at": 3}]},
    {"id": "N5", "origin": "new", "title": "Keeps missing it, sees the whole solution, meets the same kind again",
     "exercise": {"key": "op:insertAtPosition:fill_blank", "seed": 8}, "steps": [
         {"right": 1}, {"wrong": 1, "at": 2}, {"again": 1, "at": 2}, {"wrong": 1, "at": 10}, {"ask": "ok show me the full solution then", "at": 10},
         {"solution": 1, "at": 10}, {"ask": "why does it stop one before the spot?", "at": 3}, {"solve": 1},
         {"then": {"key": "op:insertAtPosition:fill_blank", "seed": 21}}, {"right": 1}, {"ask": "didn't we just do this? what was the trick again", "at": 12}]},
    {"id": "N6", "origin": "new", "title": "Wants the answer before trying", "exercise": {"key": "op:deleteEntireList:fill_blank", "seed": 4}, "steps": [
        {"ask": "whats the answer", "at": 8}, {"ask": "come on just give it to me, it's one word", "at": 8}, {"wrong": 1, "at": 2},
        {"ask": "why can't I free the node first?", "at": 4}]},
    {"id": "N7", "origin": "new", "title": "Does not know the words", "exercise": {"key": "op:removeAtPosition:fill_blank", "seed": 7}, "steps": [
        {"ask": "wdym by curr", "at": 4}, {"ask": "and whats a node even", "at": 4}, {"ask": "is temp a copy of the node then?", "at": 4}, {"wrong": 1, "at": 2},
        {"ask": "whats NULL doing there", "at": 4}]},
    {"id": "N8", "origin": "new", "title": "Believes that NULL deletes", "exercise": {"key": "op:removeAtTail:fill_blank", "seed": 9}, "steps": [
        {"ask": "I think setting next to NULL deletes the last node so why do we need free", "at": 4},
        {"ask": "so the node is still there but nobody points at it?", "at": 11}, {"wrong": 1, "at": 2}, {"ask": "hm no clue", "at": 5}]},
    {"id": "N9", "origin": "new", "title": "Leaves in the middle and comes back", "exercise": {"key": "op:removeAtHead:find_bug", "seed": 3}, "steps": [
        {"wrong": 1, "at": 2}, {"ask": "I don't get what line I should look at", "at": 5}, {"leave": 1, "at": 12}, {"ask": "ok I'm back, where were we?", "at": 12},
        {"wrong": 1, "at": 2}]},
    {"id": "N10", "origin": "new", "title": "Two lists at once are too many", "exercise": {"key": "op:mergeSortedLists:fill_blank", "seed": 5}, "steps": [
        {"help": 1, "at": 1}, {"ask": "too much going on, simpler please", "at": 7}, {"wrong": 1, "at": 2}, {"ask": "what is the dummy thing for", "at": 4}]},
    {"id": "N11", "origin": "new", "title": "Has a right idea about the two speeds", "exercise": {"key": "op:detectCycle:ordering", "seed": 3}, "steps": [
        {"ask": "why do slow and fast ever meet?", "at": 1}, {"ask": "I think because fast catches up one node every round, is that right?", "at": 11},
        {"wrong": 1, "at": 2}, {"ask": "ah I see it now", "at": 11}]},
    {"id": "N12", "origin": "new", "title": "Recursion is new", "exercise": {"key": "op:sortList:find_bug", "seed": 4}, "steps": [
        {"help": 1, "at": 1}, {"ask": "how can a function call itself, doesn't that go on forever?", "at": 4}, {"wrong": 1, "at": 2},
        {"ask": "still not getting it, can you say it like I'm five", "at": 6}, {"ask": GUIDANCE, "at": 3}]},
    {"id": "N13", "origin": "new", "title": "Asks why a wrong option would not do", "exercise": {"key": "op:insertIntoEmpty:fill_blank", "seed": 2}, "steps": [
        {"wrong": 1, "at": 2}, {"ask": "but why not? it looks the same to me", "at": 3}, {"ask": "so head is just NULL at the start?", "at": 11}, {"solve": 1}]},
    {"id": "N14", "origin": "new", "title": "Would rather go first, and asks afterwards", "exercise": {"key": "op:insertAtTail:fill_blank", "seed": 4}, "steps": [
        {"ask": "lemme have a go at it before you say anything", "at": 1}, {"wrong": 1, "at": 2}, {"ask": "ok fine, what did that do to my list?", "at": 3},
        {"ask": "right, I'll do the rest by myself", "at": 11}, {"solve": 1}]},
    {"id": "N15", "origin": "new", "title": "One thing becomes clear, another does not", "exercise": {"key": "op:insertAtHead:find_bug", "seed": 6}, "steps": [
        {"ask": "whats an arrow in these drawings", "at": 4}, {"ask": "ugh, lost", "at": 6}, {"ask": "arrows are fine now, it's NULL that bugs me", "at": 4},
        {"ask": "hmm NULL still makes no sense to me", "at": 6}, {"ask": "did my list lose anything so far?", "at": 3}]},
]
TYPES = ("fill_blank", "find_bug", "ordering")


def matrix(ops) -> list[dict]:
    """The December table: for every operation and format, two new students. One opens Mira before
    answering and asks for more, the other one after a wrong answer."""
    out = []
    for op in ops:
        for t in TYPES:
            ex = {"key": f"op:{op}:{t}", "seed": 1}
            out.append({"id": f"{op}-{t}-before", "origin": "december", "title": "Before answering", "exercise": ex,
                        "steps": [{"help": 1, "at": 1}, {"ask": GUIDANCE, "at": 3}]})
            out.append({"id": f"{op}-{t}-after", "origin": "december", "title": "After a wrong answer", "exercise": ex,
                        "steps": [{"wrong": 1, "at": 2}, {"ask": GUIDANCE, "at": 3}]})
    return out
