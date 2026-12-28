# TA6.6: can a learner really be checked on every operation?

2026-12-27. Written by the developer with an AI assistant, for the teacher's review. **No teacher has approved any of it.** It describes check bank ck1, rubric v2 and policy ta6.6-2026-12-27.16. The tables come from `python teaching_coverage.py --markdown` (run in `backend/`). The question bank as a whole is described in [TA6.6-bank-audit.md](TA6.6-bank-audit.md).

## Why this was looked at

A simulated learner finished Remove at Head. The exercise page said "Mastered", the learning map said "Done but not checked", and the record behind both said that more evidence was needed. The learner could never get that evidence: the rules asked for a list with one node, and no question had one.

So we looked at all twelve operations in the five units, with one question: **for each thing the rules ask for, is there a question that can show it?**

## Four words that are not the same

| Word on the page | What it means | Help allowed? |
|---|---|---|
| Right | One exercise was solved | Yes |
| **Done** | The whole operation was put in order once without a mistake. This is the course's own progress | Yes |
| **Checked** | Every part was right at the first try, without help, in questions the learner had not seen | No |
| Still right on your own | Another new question was right, a week or more after the check | No |

No page says "mastered" any more. "Done" always says beside it whether the operation is checked too.

## What was missing

- **Five operations could never be checked**, because their special case had no question: Remove at Head, Remove Last Node, Insert at Position, Remove at Position, Delete Entire List.
- **Four operations had no rule at all**, so nothing could check them: Reverse Linked List, Linked List Cycle, Merge Two Sorted Lists, Sort Linked List.
- **Four skills could never be verified**, however well a learner did: reading an arrow, moving a pointer, making a new node, the smallest lists.
- **Practice used up the questions.** Many parts had only the lesson's own two questions. A learner who practised them with a hint had no new one left for a check. `free(temp)` in Remove at Head was one of these.

## What was added

- **84 new questions** (`check_bank.v1.json`): 49 about one line, 22 about the order of lines, 13 about a diagram. By unit: 25, 21, 12, 16 and 10. They are only used for checks. A learner never gets one as practice, and Mira never explains one before it is answered.
- **Rules for the four operations without one** (`rubric.v2.json`). They ask for the same things as the other eight: every step, the smallest list, the whole program once.
- **No requirement was removed or made easier.** Two became stricter: a wrong line in a find-the-bug question now takes that step back until it is right in a later question, and a special case goes by its latest answer.
- Every question was run by a program: the right choice works on the list that is shown and on the lists of the ordinary tests, and every wrong choice fails on some list. A question may not print the line that another one asks for. That a program accepts a question does not make it a good question. **This needs a teacher.**

## After the change

Every one of the 68 parts has at least three questions, and at least one of them is only for checks.

| Unit | Operation | Parts the rubric asks for | Parts with no question before | Fewest questions for a part now | of these, check only |
| --- | --- | --- | --- | --- | --- |
| 1 | insertAtHead | 4 | 0 | 3 | 1 |
| 1 | removeAtHead | 5 | 1 | 3 | 1 |
| 1 | insertIntoEmpty | 3 | 0 | 3 | 1 |
| 2 | insertAtTail | 6 | 0 | 3 | 1 |
| 2 | removeAtTail | 7 | 1 | 3 | 1 |
| 2 | insertAtPosition | 7 | 1 | 3 | 1 |
| 2 | removeAtPosition | 7 | 1 | 3 | 1 |
| 3 | deleteEntireList | 5 | 1 | 3 | 1 |
| 3 | reverseList | 6 | no rule for this operation, so never checked | 3 | 1 |
| 4 | detectCycle | 5 | no rule for this operation, so never checked | 3 | 1 |
| 4 | mergeSortedLists | 6 | no rule for this operation, so never checked | 3 | 1 |
| 5 | sortList | 7 | no rule for this operation, so never checked | 3 | 1 |

### The twelve skills

"Kinds" counts different kinds of question. The rule for a verified skill asks for three kinds, two ways of asking, and one of them in another operation. After a miss it asks for two more right answers, one of them in another operation.

| Skill | Questions and kinds before | Now | Could be verified before |
|---|---|---|---|
| Reading where an arrow leads | 0, 0 | 5, 5 | No |
| Moving a pointer along an arrow | 1, 1 | 6, 6 | No |
| Moving a pointer or changing an arrow | 11, 10 | 15, 10 | Yes |
| Making a new node | 5, 2 | 12, 5 | No |
| Walking along a list | 8, 3 | 10, 3 | Yes |
| Choosing where to stop | 10, 7 | 13, 8 | Yes |
| Keeping a way to reach the rest of the list | 12, 10 | 21, 10 | Yes |
| Linking a new node in | 10, 8 | 15, 8 | Yes |
| Taking a node out and deleting it | 9, 10 | 19, 10 | Yes |
| Handling the smallest lists | 1, 1 | 6, 4 | No |
| Following two pointers | 10, 20 | 33, 20 | Yes |
| Keeping every node in the right list | 5, 7 | 11, 7 | Yes |

## Can a learner get there without knowing any of this?

Four made-up learners went through all five units and only pressed the main button. All four had missed the two basics at the start (reading an arrow, moving a pointer).

| Learner | What they did in the lessons |
|---|---|
| Always right | Every question right at the first try |
| With hints | A hint in every exercise the first time it came |
| With mistakes | Every exercise missed the first time it came, then right |
| Checks go wrong | The first twelve checks missed, the rest right |

**All four ended with all twelve operations done and checked** (`test_teaching_path_checked.py`, Group A's rules). What they were checked on was never an answer after a hint, after a miss or on a question they had seen, and no check question came twice. A fifth test shows that the three basics can be verified in the same way.

In the browser a learner of each group also finished the check of Remove at Head, the operation this began with: on the finished unit's card, **Review** and then **Quick check**, one new question each time. It took one question in Group A and two in Group B.

This shows that the way exists. It does not show that real students will take it, or that they learn from it.

## What is still limited

1. **Questions can run out.** Each part has three to nine questions. A learner who misses all of them, or who has them explained, stays "done, not checked yet" for that part until new questions are written.
2. **One question can show two parts.** `ck:R1` shows both `free(temp)` and the list with one node. The rule about delayed reviews is about skills, not about operations.
3. **Some questions need a teacher's eye first.** `ck:Z1` and `ck:Z2` count for "Making a new node" because the whole program of Insert into Empty List does. `ck:N8` is close to "Moving a pointer or changing an arrow". No Linked List Cycle question shows a list that has a loop. `ck:V4` and `ck:V6`, and `ck:I4` and `ck:I6`, are close to each other.
4. **The comparison version without memory** (policy `agent`, not one of the two study groups) reads only the present lesson, so it never offers these checks.
5. **An answer from before** under the old rules still reads as it was judged then. The new questions do not count under the old rules.

## Every part, with its questions

"Before" is the number of questions under rubric v1. "Lesson questions" are also used for practice. "Check questions" are not.

| Unit | Operation | Part | Lesson questions | Check questions | In all | Before |
| --- | --- | --- | --- | --- | --- | --- |
| 1 | insertAtHead | `newNode = createNode({value});` | 4 | 2: ck:H2, ck:T4 | 6 | 4 |
| 1 | insertAtHead | `newNode.next = head;` | 2 | 1: lab:front | 3 | 3 |
| 1 | insertAtHead | `head = newNode;` | 3 | 1: ck:H3 | 4 | 3 |
| 1 | insertAtHead | the whole operation, in order | 1 | 2: ck:H1, lab:fix | 3 | 2 |
| 1 | removeAtHead | `temp = head;` | 2 | 1: ck:R4 | 3 | 2 |
| 1 | removeAtHead | `head = head.next;` | 2 | 1: ck:R5 | 3 | 2 |
| 1 | removeAtHead | `free(temp);` | 5 | 3: ck:P5, ck:R1, ck:R7 | 8 | 5 |
| 1 | removeAtHead | a list with one node | 0 | 3: ck:R1, ck:R2, ck:R7 | 3 | 0 |
| 1 | removeAtHead | the whole operation, in order | 1 | 2: ck:R3, ck:R6 | 3 | 1 |
| 1 | insertIntoEmpty | `newNode = createNode({value});` | 4 | 2: ck:H2, ck:T4 | 6 | 4 |
| 1 | insertIntoEmpty | `head = newNode;` | 3 | 1: ck:H3 | 4 | 3 |
| 1 | insertIntoEmpty | the whole operation, in order | 1 | 2: ck:Z1, ck:Z2 | 3 | 1 |
| 2 | insertAtTail | `curr = head;` | 7 | 2: ck:L5, ck:T3 | 9 | 7 |
| 2 | insertAtTail | `while (curr.next != NULL) curr = curr.next;` | 2 | 1: lab:loopBug | 3 | 3 |
| 2 | insertAtTail | `newNode = createNode({value});` | 4 | 2: ck:H2, ck:T4 | 6 | 4 |
| 2 | insertAtTail | `curr.next = newNode;` | 2 | 2: ck:T5, lab:tail | 4 | 3 |
| 2 | insertAtTail | a list with one node | 0 | 3: ck:T1, ck:T5, lab:oneNode | 3 | 1 |
| 2 | insertAtTail | the whole operation, in order | 1 | 2: ck:T2, lab:order | 3 | 2 |
| 2 | removeAtTail | `curr = head;` | 7 | 2: ck:L5, ck:T3 | 9 | 7 |
| 2 | removeAtTail | `while (curr.next.next != NULL) curr = curr.next;` | 2 | 1: ck:E1 | 3 | 2 |
| 2 | removeAtTail | `temp = curr.next;` | 3 | 2: ck:E5, ck:P2 | 5 | 3 |
| 2 | removeAtTail | `curr.next = NULL;` | 2 | 1: ck:E2 | 3 | 2 |
| 2 | removeAtTail | `free(temp);` | 5 | 3: ck:P5, ck:R1, ck:R7 | 8 | 5 |
| 2 | removeAtTail | a list with two nodes | 0 | 3: ck:E1, ck:E2, ck:E5 | 3 | 0 |
| 2 | removeAtTail | the whole operation, in order | 1 | 2: ck:E3, ck:E4 | 3 | 1 |
| 2 | insertAtPosition | `curr = head;` | 7 | 2: ck:L5, ck:T3 | 9 | 7 |
| 2 | insertAtPosition | `for (int i = 0; i < index-1; i++) curr = curr.next;` | 4 | 1: ck:I1 | 5 | 4 |
| 2 | insertAtPosition | `newNode = createNode({value});` | 4 | 2: ck:H2, ck:T4 | 6 | 4 |
| 2 | insertAtPosition | `newNode.next = curr.next;` | 2 | 1: ck:I2 | 3 | 2 |
| 2 | insertAtPosition | `curr.next = newNode;` | 2 | 2: ck:I4, ck:I6 | 4 | 2 |
| 2 | insertAtPosition | inserting right after the head (index 1) | 0 | 3: ck:I1, ck:I2, ck:I6 | 3 | 0 |
| 2 | insertAtPosition | the whole operation, in order | 1 | 2: ck:I3, ck:I5 | 3 | 1 |
| 2 | removeAtPosition | `curr = head;` | 7 | 2: ck:L5, ck:T3 | 9 | 7 |
| 2 | removeAtPosition | `for (int i = 0; i < index-1; i++) curr = curr.next;` | 4 | 1: ck:I1 | 5 | 4 |
| 2 | removeAtPosition | `temp = curr.next;` | 3 | 2: ck:E5, ck:P2 | 5 | 3 |
| 2 | removeAtPosition | `curr.next = temp.next;` | 2 | 1: ck:P1 | 3 | 2 |
| 2 | removeAtPosition | `free(temp);` | 5 | 3: ck:P5, ck:R1, ck:R7 | 8 | 5 |
| 2 | removeAtPosition | removing the node right after the head (index 1) | 0 | 3: ck:P1, ck:P2, ck:P5 | 3 | 0 |
| 2 | removeAtPosition | the whole operation, in order | 1 | 2: ck:P3, ck:P4 | 3 | 1 |
| 3 | deleteEntireList | `curr = head;` | 7 | 2: ck:L5, ck:T3 | 9 | 7 |
| 3 | deleteEntireList | `while (curr != NULL) { temp = curr.next; free(curr); curr = temp; }` | 2 | 1: ck:L1 | 3 | 2 |
| 3 | deleteEntireList | `head = NULL;` | 2 | 1: ck:L2 | 3 | 2 |
| 3 | deleteEntireList | a list with one node | 0 | 3: ck:L1, ck:L2, ck:L6 | 3 | 0 |
| 3 | deleteEntireList | the whole operation, in order | 1 | 2: ck:L3, ck:L4 | 3 | 1 |
| 3 | reverseList | `prev = NULL;` | 2 | 1: ck:V1 | 3 | no rule |
| 3 | reverseList | `curr = head;` | 7 | 2: ck:L5, ck:T3 | 9 | no rule |
| 3 | reverseList | `while (curr != NULL) { temp = curr.next; curr.next = prev; prev = curr; curr = temp; }` | 2 | 1: ck:V2 | 3 | no rule |
| 3 | reverseList | `head = prev;` | 2 | 2: ck:V4, ck:V6 | 4 | no rule |
| 3 | reverseList | a list with one node | 0 | 3: ck:V1, ck:V2, ck:V6 | 3 | no rule |
| 3 | reverseList | the whole operation, in order | 1 | 2: ck:V3, ck:V5 | 3 | no rule |
| 4 | detectCycle | `slow = head; fast = head;` | 1 | 2: ck:D1, ck:D5 | 3 | no rule |
| 4 | detectCycle | `while (fast != NULL && fast.next != NULL) { slow = slow.next; fast = fast.next.next; if (slow == fast) return true; }` | 2 | 1: ck:D4 | 3 | no rule |
| 4 | detectCycle | `return false;` | 1 | 2: ck:D2, ck:D6 | 3 | no rule |
| 4 | detectCycle | a list with one node | 0 | 3: ck:D1, ck:D2, ck:D6 | 3 | no rule |
| 4 | detectCycle | the whole operation, in order | 1 | 2: ck:D3, ck:D7 | 3 | no rule |
| 4 | mergeSortedLists | `dummy = createNode(0); curr = dummy;` | 1 | 2: ck:M1, ck:M7 | 3 | no rule |
| 4 | mergeSortedLists | `while (l1 != NULL && l2 != NULL) { if (l1.value <= l2.value) { curr.next = l1; l1 = l1.next; } else { curr.next = l2; l2 = l2.next; } curr = curr.next; }` | 2 | 1: ck:M4 | 3 | no rule |
| 4 | mergeSortedLists | `curr.next = (l1 != NULL) ? l1 : l2;` | 2 | 2: ck:M5, ck:M9 | 4 | no rule |
| 4 | mergeSortedLists | `return dummy.next;` | 2 | 1: ck:M6 | 3 | no rule |
| 4 | mergeSortedLists | two lists, one of them empty | 0 | 3: ck:M1, ck:M2, ck:M9 | 3 | no rule |
| 4 | mergeSortedLists | the whole operation, in order | 1 | 2: ck:M3, ck:M8 | 3 | no rule |
| 5 | sortList | `if (head == NULL \|\| head.next == NULL) return head;` | 1 | 2: ck:S1, ck:S7 | 3 | no rule |
| 5 | sortList | `slow = head; fast = head.next;` | 1 | 2: ck:S2, ck:S8 | 3 | no rule |
| 5 | sortList | `while (fast && fast.next) { slow = slow.next; fast = fast.next.next; }` | 1 | 2: ck:S3, ck:S9 | 3 | no rule |
| 5 | sortList | `mid = slow.next; slow.next = NULL;` | 2 | 1: ck:S5 | 3 | no rule |
| 5 | sortList | `return merge(sortList(head), sortList(mid));` | 2 | 1: ck:S6 | 3 | no rule |
| 5 | sortList | a list with one or two nodes | 0 | 5: ck:S1, ck:S2, ck:S3, ck:S7, ck:S8 | 5 | no rule |
| 5 | sortList | the whole operation, in order | 1 | 2: ck:S10, ck:S4 | 3 | no rule |
