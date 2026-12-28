# Decisions for the next faculty meeting: Mira's lessons on linked lists

Prepared on 2026-12-27 by the developer with an AI assistant, and updated the same day after a simulated learner's walk ([what changed](#what-changed-after-the-simulated-learners-walk)). **Nothing in this list has been approved.** The software uses our own drafts until you decide. It is switched off by default, and no student has used it.

This is the one list. It joins the questions left open by the question bank review, the starting-point questions, the learning profile and the next-step rules.

## What we need from you

- **In the meeting:** the nine decisions in part A. Students should not use the lessons before these are settled.
- **In the meeting if there is time, otherwise by email:** the decisions in part B. The software works with our drafts, and they can be changed later.
- **After the meeting:** read six new short questions, 84 new check questions and the sentences Mira can say. See part C.

Please write your choice in the last column. Our suggestion is marked with a star. "Leave it" is always a valid answer.

## What the software does

A student can answer up to ten short diagram questions, or skip them and open any of the five units. Mira then suggests one exercise and says why. After a mistake or a hint, she offers a new question about the same idea, sometimes as a *check*: one question, no hints. She may suggest the next unit, and the student always decides. The software keeps four things apart, on every page and in both groups: finished questions, an operation that is *done* (put in order once without a mistake, help allowed), a skill or operation that is *checked* (enough right answers to new questions, without help), and Mira's suggestions. No page says "mastered". In this list, *verified* means the same as *checked*.

There are two versions. In Group A, fixed rules choose the next step from the student's record. In Group B, an AI model chooses from the same list of exercises and reads the student's earlier work. The model also writes explanations inside a lesson, and the software checks them before a student sees them. The model never grades, and it does not write the reason given for a next step.

## A. Before any student uses it

| # | Question | What happens now | Choices | Your decision |
|---|---|---|---|---|
| A1 | A line of code has several blanks. Which skill does an answer count for? | One skill per line, whichever part is blank. In 18 of 46 lines the blanks ask for different skills | ★ By blank · By line, as now · Remove blanks that do not fit | |
| A2 | Unit 1 builds on three basics: reading an arrow, moving a pointer, and the difference between a pointer and an arrow. Its lessons give no credit for any of them. How should that be fixed? | Six new short questions practise them and never count. For the first two, ten new check questions with a diagram count (A9) | ★ Keep it, once you have read the questions · Also count the blanks that already ask for them (needs A1) · Practice only | |
| A3 | Are the six new short questions right and well worded? | In use as drafts. See part C | Yes · Yes, with changes · No | |
| A4 | A student got help. What shows that they can now do it alone? | Another way of asking, minutes later, in the same operation is enough. A line they were just shown does not count | ★ Another way of asking, while practising · Another operation · Another day. (To count as *verified*, another operation is already required) | |
| A5 | A wrong choice can point to a known mistake. Which of these links may Mira use? | All 173. For 75, the choice is the list's own example of the mistake. The other 98 only end the same way when the code runs. No teacher has confirmed any | Only confirmed ones · ★ The 75 now, the rest once confirmed · All, as now | |
| A6 | Which skills belong to each unit? This decides when Mira may suggest the next one | Read from the questions, not from your syllabus. See the table under this one | Yes · Change (please mark) | |
| A7 | When may Mira suggest the next unit? | Every main skill of the unit was right without help in two kinds of question, and nothing is open that a new question could check. No number of finished questions is enough. She never says "mastered" | ★ Keep it · Ask for more · Ask for less | |
| A8 | May students be told what really happens in a starting-point question they missed? | Yes, in the learning profile, once the questions are over. A check on that idea then waits a day. After the first lesson each one is told once more at most, so that a daily reader still gets a check | ★ Keep it · Only say that it was missed | |
| A9 | Nine of the twelve operations could never be checked: a question or a rule was missing. We wrote 84 new questions that are only used for checks. Are they right and well worded? | In use as drafts. A program confirmed that one choice works and the others fail. Whether they are good questions is for you to say. See part C and [the coverage audit](TA6.6-coverage.md) | Yes · Yes, with changes · No | |

**For A6, the main skills of each unit:**

| Unit | Main skills now | Good to have before (never required) |
|---|---|---|
| 1 · Change the front | Making a new node, keeping the rest of the list, linking a node in, taking a node out | None |
| 2 · Walk to the node before | Pointer or arrow, walking along a list, where to stop | Moving a pointer, pointer or arrow |
| 3 · Save next, then go | Keeping the rest, taking a node out, following two pointers | Walking, keeping the rest |
| 4 · Two pointers at once | Following two pointers, keeping every node in the right list | Walking, where to stop, keeping the rest |
| 5 · Put it together: sort a list | The smallest lists, keeping every node in the right list | Where to stop, keeping the rest, two pointers |

"The smallest lists" (empty, one node) is a main skill of Unit 5 only. Insert into Empty List is in Unit 1. Should it be one there as well? ______

## B. What can wait

### B1. What an answer shows

| # | Question | What happens now | Choices | Your decision |
|---|---|---|---|---|
| B1 | Does choosing where a pointer starts (`curr = head`) show a skill? | It counts for walking along a list, or for following two pointers | ★ Record it, no credit · Keep it | |
| B2 | What shows "linking a new node in"? | Single blanks count, even the last line (`head = newNode`) | ★ Each link of the new node, but not the last line alone · Only whole insertions · Leave it | |
| B3 | Insert into Empty List counts for "linking a new node in", but its right line only moves `head`. Should it? | It counts. Mira does not choose it to practise or check linking | Yes · No | |
| B4 | Changing the arrow of the node before (`curr.next = …`): which skill? | Pointer or arrow in three operations, taking out in one, right list in one | ★ Pointer or arrow everywhere · By what the operation does · Leave it | |
| B5 | In three ordering questions the loop is a single block, so its steps are never put in order. Does the question count? | It counts for a skill whose steps are inside that block | ★ Record it, no credit, until the loop is split · Split it now · Leave it | |
| B6 | Lines in a wrong order: which skill was missed? | Always the same one, whatever went wrong | ★ Only when the order shows that skill's mistake, else "cause unknown" · Leave it | |
| B7 | Cutting a list in two, and keeping a node before deleting it: which skills? | Cutting: keeping every node in the right list. Keeping the node: keeping the rest of the list | Keep · Change | |
| B8 | What counts for the smallest lists? | In lessons only one line of the merge sort. At the start, a question about a one-node list. Now also five of the new check questions | ★ Keep it, and count the empty-list questions too · Drop it as a skill | |
| B9 | When does an operation get the "Checked" seal? | Each step was right at the first try without help in the last 30 days, and the whole program once, and its special case once (such as a list with one node). The whole program has to be right in one exercise, and only counts when none of its steps was explained or helped with in the day before. Every operation can get it now: the missing questions are written (A9), and Reverse, Cycle, Merge and Sort have a rule of the same kind. For Insert at Head and Insert into Empty List, one whole program right can be enough | ★ Keep the rule, once you have read the questions · Also ask for two different days or two kinds of question · Show no seal for now | |
| B9a | Which questions show that a student can do the *whole* program? One of the three for Insert at Head has only two lines and three choices: "The new node is ready. Which pair of lines keeps 22 and 40 in the list?" (`lab:fix`). Making the node is not asked. Is that enough? | It counts as the whole program, like putting all the lines in order. We did not change it | Yes, keep it · No: count it for keeping the rest of the list only. Insert at Head then has two whole questions left, its ordering question and one check question | |
| B32 | An operation is checked, and one of its parts goes wrong later in a question without help. Does it stay checked? | No. That part is asked again, and the page says that it went wrong since. This also holds for a wrong line in a find-the-bug question and for the special case, which were not looked at before | ★ Keep it · Only after a second miss | |
| B33 | When do the checks of an operation come? | After it is done. One question between two lesson questions, or later on the map. The student can always go on instead | ★ Keep it · Only on the map · At the end of the unit | |

### B2. Clearing a mistake

| # | Question | What happens now | Choices | Your decision |
|---|---|---|---|---|
| B10 | What clears a mistake again? | Two right answers without help, in new places that offer the same wrong idea. For 7 of 24 mistakes the bank does not have two such places, and for 4 more it depends on where the mistake was made | ★ Keep the rule, and write the missing questions · One place is enough · A mistake counts only when a teacher confirmed its link (A5) | |
| B11 | A mistake about making a new node could never be cleared: only two kinds of question asked about it. We wrote three more. Do they ask about the same idea? | Two of the new questions clear it (part C, N11 to N13) | Yes · Yes, with changes · No, leave it open | |
| B12 | After losing the rest of the list, which question comes next? | A diagram question with a new list. Later, a deletion, in a new operation | ★ Keep it, it is the plan's own example · Change | |
| B29 | After a mistake Mira keeps the idea open until the student answers new questions about it alone. How soon may such an answer count? | At once, also on the same day. For *verified*, a second question of the same kind counts only a day later | ★ Keep it · Wait a day for both | |
| B37 | An idea is still open after a mistake. How long may Mira offer more practice on it before a new question without hints? | Until practice came right twice without help. Then only the new question is offered, if we have one | ★ Keep it · After one right · Mira may always choose | |
| B30 | An idea is still open, and the student now meets the rules for *verified* again. Is it closed? | Yes. Help or a mistake after that opens it again | ★ Keep it · No, Mira still asks one question in another operation | |

### B3. Finding a starting point

| # | Question | What happens now | Choices | Your decision |
|---|---|---|---|---|
| B13 | How many questions, and when is something called "needs practice"? | Six, and up to four more. Two misses on one skill | Keep · Change to ______ | |
| B14 | Does "Not sure" count like a wrong answer? | For what is asked next, yes. The record still says "not sure" | Yes · No | |
| B15 | Three misses about walking and stopping: stop there? | Yes, and begin in Unit 2. In Unit 1 if that unit's question was not right either. Units 3 to 5 are called "not assessed" | Keep · Go on asking | |
| B16 | May a student answer these questions again later? | No, except when they answered nothing the first time | Keep · Allow after ______ | |
| B17 | Is one right answer enough for the heading "Demonstrated here"? | Yes, with the number of questions beside it | Yes · Two · Use another heading | |
| B18 | In what order should reasons for a starting unit count? | What stopped the questions, a clear need, something uncertain, something not looked at, and Unit 5 when all was right | Keep · Change | |
| B19 | One slip on a basic question and everything else right: where to begin? | In Unit 1 | Keep · Where the answers end | |
| B20 | A student stops early, and every answer so far was right. Where to begin? | In the first unit without an answer | Keep · In Unit 1 | |
| B21 | Two misses in a later unit and one slip in an earlier one: where to begin? | In the later unit. The slip is still named | Keep · In the earlier unit | |

### B4. What Mira suggests

| # | Question | What happens now | Choices | Your decision |
|---|---|---|---|---|
| B22 | When may a student start with a check instead of practice? | Four skills shown alone, and none that clearly needs practice | Keep · Change to ______ | |
| B23 | A student got every starting question right. Which exercise first? | One check without hints in Unit 5, the unit the profile names. Every unit is open | Keep · A check in Unit 1 · Unit 5 from its start | |
| B24 | When does the next exercise get shorter? | After the second question missed on one skill: two blanks instead of three, with hints | Keep · After the first · Never | |
| B25 | How many short arrow questions may come before code? | Up to four in one lesson. Fewer when one was right at the first try | Keep · Change to ______ | |
| B26 | Two of the short questions show a line that is later a blank in Insert at Head. Is that blank still the student's own work? | Yes | Yes · Not on the same day | |
| B27 | When should Mira say "you have done enough of these"? | After four right answers without help on one skill, once per lesson. The student decides | Keep · Change to ______ | |
| B28 | When may a unit's card show its key idea? | Once the student has begun the unit, because the idea answers some starting questions | Keep · Always | |
| B34 | A unit is done: every operation was put in order once without a mistake. What is the main button then? | The next unit. "Review Unit 1" stands beside it, and every unit stays open. A mistake or a hint that is still open comes before it. What is only "not checked yet" waits, and the map offers it | ★ Keep it · Check the unit first | |
| B35 | The learning profile compares "At the start" with "Now". When may it say **Improved**? | When the skill is checked. Before that it says "On the way" once something new was right without help. The first answers are never changed | ★ Keep it · After one new question right without help · No such word | |
| B36 | How does the profile show that something lasted? | A week after a check, one new question, on the map or between two lesson questions. When it is right: "Still right on your own on (day)" | ★ Keep a week · Change to ______ | |
| B31 | A student missed an idea in this unit and was right on it again since, and we have no new question left to check it. May Mira still suggest the next unit? | Yes. She says she will come back to the idea later, and the record keeps it open | ★ Keep it, and write more questions · Stay in the unit until a teacher has looked | |

## C. To read

1. **Six short questions for Unit 1.** They are at the end of this document.
2. **84 check questions.** `evaluation/ta6.6-lines-check.xlsx`, sheet "Check questions": the list, the code, every choice, and what a student reads after each. The software cannot judge three things: whether the wording is clear, whether a question asks for the idea it counts for, and whether it is too easy. Please begin with Z1 and Z2 (do they show "making a new node"?), N8 (is it about a pointer or an arrow?), and Linked List Cycle, where no question shows a list that has a loop.
3. **Mira's sentences.** `evaluation/ta6.6-lines-check.xlsx`, sheet "Lines", has the fixed sentences a student can read, with a column for your wording. Please begin with the parts about the learning profile and about what Mira suggests next. They include the names of the four groups in the profile and the short names of the skills. Some older explanations use words a beginner may not know, such as "dereferences NULL".
4. **The list of mistakes.** The same file, sheet "Misconceptions", and `evaluation/ta6.6-bank-review.xlsx`, sheet "Wrong choices", for A5.

## What changed after the simulated learner's walk

A program played a student and found three things. All three are fixed, with our own drafts.

1. **"Mastered" where it was not.** The exercise page said it while the record asked for more, and nothing could give that. Now every page uses the same two words, *done* and *checked*, and every operation can be checked (A9, B9, B32, B33).
2. **No sign of progress.** The learning profile only showed the first answers. Now it shows "At the start", "Now" and "Later review" beside each other for what was not clear at the start (B35, B36).
3. **"Continue Unit 1" after Unit 1 was finished.** The next unit is the main button now (B34).

## Not on this list

- **Whether it helps students learn.** Nobody knows yet. All tests so far used made-up students.
- **How well the AI model chooses.** No real model has chosen a next step yet. That test costs money and needs its own approval.
- **The classroom study.** Its design, consent and grouping are a separate discussion.

## The six short questions

The student sees a diagram and taps the answer. After a wrong answer they read the sentence beside it and try again. **Please mark what you would change.**

### 1. Follow one arrow

Practises: Reading where an arrow leads. List: `head → 6 → 14 → 27 → NULL`.

> Each node has one next arrow. Which node does the arrow out of 14 lead to?

| Choice | What the student reads |
|---|---|
| 27 | **Right** |
| 6 | The arrow between 6 and 14 comes out of 6. It leads into 14, not out of it. |
| 14 | 14 is the node the arrow starts from. Follow it to its other end. |
| NULL | NULL is where the last arrow leads. There is still a node after 14. |

Hint, if asked for: Put your finger on 14. Which way does the arrow that starts there point?

### 2. The last arrow

Practises: Reading where an arrow leads. List: `head → 8 → 21 → 33 → NULL`.

> Each node has one arrow, called next. Where does the arrow out of 33 lead?

| Choice | What the student reads |
|---|---|
| NULL | **Right** |
| 8 | This list does not go round in a circle. Nothing leads from 33 back to 8. |
| 21 | The arrow between 21 and 33 comes out of 21. |
| 33 | 33 has an arrow of its own, and it does not lead back to 33. |

Hint, if asked for: 33 is the last node. How does a list show that nothing comes after it?

### 3. head moves on

Practises: Moving a pointer along an arrow. List: `head → 13 → 7 → 26 → NULL`.

> Where does head point after this line runs? `head = head.next;`

| Choice | What the student reads |
|---|---|
| 7 | **Right** |
| 13 | The line gives head a new place. Read head.next first: that is where head goes. |
| 26 | head.next is the node one arrow after 13. head moves one node, not two. |
| NULL | The arrow out of 13 leads to a node, so head does not become NULL. |

Hint, if asked for: Read the right side first. Which node is head.next now?

### 4. Two names for one node

Practises: Moving a pointer along an arrow. List: `head → 17 → 5 → 40 → NULL`. Already done: `temp = head;`

> temp and head both point to 17. After this line runs, where does temp point? `head = head.next;`

| Choice | What the student reads |
|---|---|
| 17 | **Right** |
| 5 | Only head is on the left of the line, so only head moves. temp keeps its node. |
| 40 | No line moves temp to 40. |
| NULL | temp still has a node. Moving head does not empty temp. |

Hint, if asked for: Which name is on the left side of the line? Only that one gets a new place.

### 5. A new arrow

Practises: Moving a pointer or changing an arrow. List: `head → 18 → 3 → NULL`. Already done: `newNode = createNode(44);`

> newNode points to 44. After this line runs, where does head point? `newNode.next = head;`

| Choice | What the student reads |
|---|---|
| 18 | **Right** |
| 44 | The line draws an arrow out of 44. The name head is on the right side, so head stays where it is. |
| 3 | Nothing moves head along the list here. |
| NULL | head keeps its node. The line only changes the arrow out of 44. |

Hint, if asked for: Does the left side of the line name a pointer, or the arrow of a node?

### 6. Where the new arrow leads

Practises: Moving a pointer or changing an arrow. List: `head → 30 → 12 → NULL`. Already done: `newNode = createNode(9);`

> newNode points to 9. After this line runs, where does the arrow out of 9 lead? `newNode.next = head;`

| Choice | What the student reads |
|---|---|
| 30 | **Right** |
| NULL | newNode.next is the arrow out of 9. This line gives it a place to lead to. |
| 9 | The right side is head, and head is not on 9. |
| 12 | That is one node too far. The new arrow leads to the node head points to now. |

Hint, if asked for: newNode.next is the arrow out of 9. Which node does head point to now?

## Where each decision comes from

For the developer, to put your answers into the right file. "Bank" is the list in [TA6.6-bank-audit.md](TA6.6-bank-audit.md). The other names are parts of the sheet "Decisions" in `ta6.6-lines-check.xlsx`.

| Here | Source |
|---|---|
| A1, A4, A5 | Bank 1, 8, 7. `placement_rules`: no choice at the start is linked to a mistake yet, and the example at the start counts as help |
| A2 | Bank 9. `placement_rules`: two basic questions at the start. `placement_report`: Unit 1 practises three ideas it does not score |
| A3 | `unit1_bank.v1.json`. `next_rules`: may the new questions count |
| A6, A7 | `next_rules`: `units.core`, `units.needs`, `limits.right_alone_to_leave`, the empty list in Unit 1 |
| A8 | `placement_report`: what may be said about a missed question |
| B1, B2, B4, B5, B6, B8 | Bank 2, 3, 4, 5, 6, 10 |
| B3 | `next_rules`: `not_for` |
| B7 | `placement_rules`: cutting a link, keeping the node to be deleted |
| A9, B9, B32 | `check_bank.v1.json`, `rubric.v2.json`: `operations`, `later_misses` |
| B9a | `item_skills.v1.json`: the family of `lab:fix` is the one of Insert at Head's ordering question. `assessment.py`: `wholes`, `judge_operation` |
| B33, B34 | `next_step.py`: `finishing`, `unit_checks`. `next_rules`: `unit_done`, `not_checked` |
| B35, B36 | `standing.py`. `rubric.v2.json`: `retention_interval_days` |
| B10, B11, B12 | Bank 11. `next_rules`: making a new node, `follow_up` |
| B29, B30 | `follow_ups.py`, `rubric.v2.json`: `after_failure_successes` |
| B37 | `next_step.py`: `_follow`. `next_rules`: `right_alone_before_a_check` |
| B13 to B16 | `placement_rules` |
| B17 to B21, B28 | `placement_report` |
| B22 to B27, B31 | `next_rules`: `limits`, a perfect start, U05 and U06, when Mira may suggest leaving a unit |
| Part C, 3 | `placement_report`: names and notes, the reason for Unit 1. `next_rules`: `words` |

The place to begin for each single skill (nine rows of that sheet, and two about keeping the rest of a list and a perfect start) follows from A6 and B18, so it is not asked again here.
