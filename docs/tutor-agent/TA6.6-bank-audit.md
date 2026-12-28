# TA6.6 Phase A: what the question bank can and cannot show

2026-12-24. Written by the developer with an AI assistant, for the teacher's review and for Phase B. **No teacher has reviewed any of it yet.** It describes bank tb1, skills v1, rubric v1, warm-up place2, lab b60108243bb4, notes v1.

**Updated on 2026-12-26.** Phase F fixed two faults of the server that this audit had found. [What changed](#update-of-2026-12-26-two-faults-of-the-server-are-fixed) lists the new numbers. The rest is as it was written.

Phase A of the [TA6.6 plan](TA6.6.md) asks one thing. Mira will recommend a next question and say what a learner can do. Is the question bank good enough to base that on?

## The answer

**The questions work, as far as running them can show.** All five units and all twelve operations have fill-in, find-the-bug and ordering questions. Every choice was run: the right ones work and the wrong ones fail. The server's marking agrees (it marked 1,657 answers). Whether they are good questions is for the teacher to say.

**The bank is not ready for recommendations.** Six things are in the way:

1. **Some answers count for a skill they may not show.** Every question was read twice. Neither reader is a teacher. Both agree on this for 49 of 166 lesson steps. For 21 more, only one of them does.
2. **After help there is often no next question.** On a first visit to a unit, at least 39 of 62 blanks have no second question that would show the learner can do it alone.
3. **Some mistakes can never be cleared, others only with luck.** For 7 of the 24 listed mistakes, one wrong choice keeps the skill from being verified, however well the learner does afterwards. For 12 more there are enough questions, but a learner does not always get the right ones after the mistake.
4. **Unit 1 builds on skills that have no evidence yet.** For two of them, reading an arrow and moving a pointer, no lesson answer counts at all.
5. **None of the twelve planned diagram questions exists yet.**
6. **Most of it cannot be verified.** The bank has enough questions to verify 7 of 12 skills and 2 of 12 operations. A learner who is always right gets to 6 skills at most.

Nothing changed for learners in this phase.

## Update of 2026-12-26: two faults of the server are fixed

Phase A found two faults in the server and left them as they were. Phase F fixed both. The questions and the skill map did not change.

1. **A line that was shown now counts as seen.** The easy setting asks at most two lines of a fill-in question and shows the others filled in. The server used to remember only the lines it asked. So a right answer on a line the learner had just read counted as their own work. Now it is recorded as seen before and gives no credit (section 2).
2. **The server now says when questions are missing.** After a mistake it used to count every place in the bank where the mistake could be cleared, also those the learner had already seen. So it went on asking for an answer that no question could give. Now it counts only places that are new to this learner and of another kind than the question that showed the mistake (section 6).

One more thing is new. Reading the learning profile now counts like seeing an example: for one day, an answer on a skill that the profile explained is not taken as the learner's own work.

These numbers were counted again. All the others are the same as in Phase A.

| What | 2026-12-24 | 2026-12-26 |
|---|---|---|
| Mistakes with enough questions to clear them | 14 | 12 |
| Mistakes where it depends on where they were shown | 2 | 4 |
| Mistakes that can stay open for good (the 7 that never clear, and the row above) | 9 | 11 |
| For how many of these the server says that questions are missing | 2 | 11 |
| Made-up learners, easy setting: cleared when made the first time, and later | 135 of 429, 188 of 787 | 133 of 383, 188 of 777 |
| The same, middle setting | 338 of 490, 643 of 1,827 | 300 of 418, 637 of 1,647 |
| The same, hard setting | 423 of 504, 774 of 2,063 | 351 of 432, 747 of 1,856 |

The two mistakes that moved are `walk-off-end` and `no-cut`. Both can be made on a later line of a fill-in question. The lines before it offer the same mistake, but by then the learner has answered or read them. The last three rows changed only because these two mistakes are no longer among the ones with enough questions. For each single mistake the made-up learners did the same as before.

## What we need from the teacher

Eleven decisions, about 25 minutes. They are in the sheet [ta6.6-bank-review.xlsx](evaluation/ta6.6-bank-review.xlsx), tab "Decisions", with what happens today and the choices. The other tabs show every question, skill and mistake one by one. (The sheet is kept outside Git. The section "How this was checked" says how to make it again.)

| # | Question | Developer's suggestion |
|---|---|---|
| 1 | Should an answer count for the skill of the blank, or for the skill of the whole line? | By blank. The skill list has to be clear first: seven of its descriptions can be read in two ways |
| 2 | Does choosing where a pointer starts (`curr = head`) show a skill? | No. Record it, give no credit |
| 3 | What shows Linking an insertion: each link of it, or only a whole insertion? | Each link of the new node, but not the last line alone |
| 4 | Changing the arrow of the node before (`curr.next = ...`): which skill is that? | A variable versus a link, in every operation |
| 5 | What does an ordering question show when its loop is one block? | Nothing yet. Later, split the loop into its lines |
| 6 | When the lines are in a wrong order, which skill did the learner miss? | Only the skill whose mistake the order shows. Otherwise "cause unknown" |
| 7 | Which links between a wrong choice and a mistake may Mira use? | The mistake list's own examples now. The others once a teacher confirms them |
| 8 | After help, when does the next right answer show that the learner can do it alone? | While practising, another way of asking is enough, but never a line that was just shown |
| 9 | Unit 1 needs skills that lessons do not ask about there. How should that be fixed? | If decision 1 is "by blank": count the blanks that already ask for them, and add what is still missing |
| 10 | What should count for Boundary cases? | The empty-list questions of `insertIntoEmpty`, and new questions for the missing cases |
| 11 | A wrong choice pointed to a mistake. What should clear it again? | Keep the rule, write the missing questions, and let Mira pick a question that offers the wrong choice again. Where there is none, she says that questions are missing |

These are suggestions, not decisions. Phase B can prepare new questions before the answers come. The skill map itself should not change before them.

## 1. Which skill an answer counts for

Today every line of a program counts for one skill, whichever part of the line is blank. But the blanks of one line often ask for different things. This is so on 18 of 46 lines.

The clearest case is the loop of `deleteEntireList`: `while (curr != NULL) { temp = curr.next; free(curr); curr = temp; }`. It counts for "Keeping a reference before overwriting". Only one of its four blanks asks that. The others ask which node to free, how to go on after the free, and when to stop.

The steps in doubt, by what is wrong and by how many of the two readers say so:

| What is wrong | Both | Only one | Decision |
|---|---|---|---|
| It asks for another skill than the one it counts for | 29 | 5 | 1, 4, 10 |
| It only sets where a pointer starts | 8 | 3 | 2 |
| It is only the last blank of an insertion | 4 | 2 | 3 |
| Its loop is one block, so the steps that matter are never put in order | 2 | 1 | 5 |
| It asks what a test compares or what a result means | 6 | - | none, see the tab "Questions" |
| Only the second reader doubts it | - | 10 | 1 |

Three things to know about these numbers:

- **Part of the doubt comes from the skill list.** Seven of its twelve descriptions can be read in two ways. For example, does `curr = curr.next` already show Traversal, or must the learner follow the whole walk? The tab "Skills" lists them.
- **One question gives a skill at most one credit.** So a doubtful step adds a false credit only when nothing else in the question earns it. That is so for 53 of the 70 steps, and for 8 more with some sets of blanks. A wrong first answer counts against the skill every time.
- **One accepted order goes against its skill.** In `removeAtTail`, freeing the last node before cutting it off also works, so that order is marked right. It then counts for "Deleting and a node's lifetime", which asks for the cut first.

## 2. After help: the next question

Mira's plan is: help, then a different question on the same skill, which the learner answers alone. The server accepts such an answer only if the help did not already show how to do it. A question on the very step that was helped does not count for one day. A question that was asked before never counts as new.

| Unit | Blanks on a first visit | No next question | At most, after the unit's other operation |
|---|---|---|---|
| 1 | 9 | 9 | 9 |
| 2 | 13 | 5 | 9 |
| 3 | 14 | 14 | 14 |
| 4 | 16 | 1 | 9 |
| 5 | 10 | 10 | 10 |
| **All** | **62** | **39** | **51** |

On a first visit only fill-in questions on the unit's main operations are open. (From Unit 2 on there are also reviews, but a review repeats an ordering question the learner has already done.) In Units 2 and 4 the next question is always one on the unit's other main operation. Once the learner has done that one, it is not new any more. That is the last column.

Later, with every kind of question open, 20 of 166 steps still have none in their unit. For 58 more, the next question on the same skill asks for something else than this step did.

**The easy setting makes it worse.** After repeated mistakes a lesson moves to its easy setting. It asks at most two blanks and shows the other lines filled in. 25 of the 82 blanks are never asked there. In Phase A the server remembered which blanks it asked, not which lines it showed. So the next question could ask a line the learner had just read, and a right answer counted as their own work. This happened when we tried it on the server with `removeAtHead` and `reverseList`.

**Fixed on 2026-12-26 (Phase F).** A line that was shown filled in now counts as seen. We tried the same two operations again: the right answer is recorded as seen before and gives no credit.

All this also concerns the example in [section 6.2 of the plan](TA6.6.md#62-worked-example-for-the-instructor-demo), where a learner moves `head` before linking the new node:

- **The mistake itself is recognised.** It is the one wrong order of `insertAtHead`, out of five, that is linked to "move before link".
- **The lessons that follow cannot clear it.** Two operations offer this mistake, and the rule asks for a right answer in both. But the ordering question comes last in `insertAtHead`, and what the learner did before the mistake does not count. So only `insertAtPosition` is left. We tried it on the server, and the mistake stayed open (section 6 explains why).
- **The fresh question after the correction is missing.** One task fits (the diagram task "find"), but only the teacher's demo opens it. **Since Phase F**, a lesson can ask it too, while Mira's next steps are switched on (`TUTOR_AGENT_PATH=on`).
- **The later check in `deleteEntireList` works for one of the line's four blanks.** It cannot clear "move before link", because only `insertAtHead` and `insertAtPosition` offer that mistake.

## 3. What each skill needs first

| Skill | Needs first | First counts in a lesson | Warm-up |
|---|---|---|---|
| KC01 Nodes and fields | nothing | never | D1a |
| KC02 Moving a pointer variable | KC01 | never | D1 |
| KC03 A variable versus a link | KC02 | Unit 2 | D2, D2a |
| KC04 Creating a node | KC01, KC02 | Unit 1 | none |
| KC05 Traversal | KC02 | Unit 2 | D3 |
| KC06 Stopping and the predecessor | KC05 | Unit 2 | D3a |
| KC07 Keeping a reference before overwriting | KC03 | Unit 1 | D4 |
| KC08 Linking an insertion | KC03, KC04, KC07 | Unit 1 | none |
| KC09 Deleting and a node's lifetime | KC03, KC07 | Unit 1 | none |
| KC10 Boundary cases | KC01, KC02 | Unit 5 | none |
| KC11 Several pointers together | KC05, KC06, KC07 | Unit 3 | none |
| KC12 Structure invariants | KC03, KC05, KC07 | Unit 4 | none |

So when a learner has trouble in Unit 1, lessons have no evidence about the skills underneath. Some blanks there do ask for them. For example, `___ = newNode` in `insertAtHead` asks for a pointer and not an arrow (KC03), but the answer counts for KC08. The warm-up asks about some of these skills too. It can be skipped, and its answers are recorded without ever counting.

## 4. The warm-up and the planned questions

The seven warm-up questions keep their skills. Two things matter for routing in Phase B:

- **Only D2a asks for the same skill again.** D1a asks for the skill below D1. D3a asks for a later skill than D3: whether the loop's test is true, when the open question is where a walk ends. D4 has no re-check.
- **A wrong answer names no mistake.** None of the wrong choices in the warm-up is linked to one.

Each of the seven also offers "Not sure". The server records that as an answer of its own, never as a wrong one. The next warm-up question is the same as after a wrong answer.

The plan describes twelve new questions. None exists:

| # | Unit and operation | Task | Closest today |
|---|---|---|---|
| P01 | 1 `insertAtHead` | Predict which node can still be reached after moving `head` first | D4 asks for one arrow, not for what a walk can reach |
| P02 | 1 `removeAtHead` | On a separate board, what must be saved before the first node is deleted | a blank in the code |
| P03 | 2 `insertAtTail` | On `8 → 3 → 7`, where to stop to add a node | the diagram task "guard" asks whether a given test is true, and only the demo opens it (since Phase F also a lesson, with `TUTOR_AGENT_PATH=on`) |
| P04 | 2 `removeAtTail` | On another list, where to stop to remove the last node | a blank in the code |
| P05 | 3 `deleteEntireList` | Predict what must be saved before freeing the current node | one of the line's four blanks |
| P06 | 3 `reverseList` | Trace one step of the reversal | nothing |
| P07 | 4 `detectCycle` | Move the slow and the fast pointer one step | nothing |
| P08 | 4 `mergeSortedLists` | Choose which list moves on | one of the line's four blanks |
| P09 | 4 `mergeSortedLists` | Check the rest of the chain | a blank in the code |
| P10 | 5 `sortList` | Choose the link to cut after the middle is found | a blank in the code |
| P11 | 5 `sortList` | Predict what happens for one node | a blank in the code |
| P12 | 1 `insertAtHead` | Predict: does moving `head` change a link? | D2 and D2a, which the warm-up may already have asked |

P01 to P11 come from the plan's section 3. P12 comes from its section 4, the case of the faculty demo.

## 5. What can be verified

"Verified" is the server's own rule: a skill shown often enough, in different ways, without help, within 30 days. We asked the server about a made-up learner who gets every lesson question right at the first try.

- **Skills.** Lessons have enough questions for KC03, KC06, KC07, KC08, KC09, KC11 and KC12. They have too few for KC01, KC02, KC04, KC05 and KC10. For KC05 the server believes there are enough, because it also counts tasks that only the teacher's demo opens. With `TUTOR_AGENT_PATH=on` lessons can ask those tasks as well, so the count is right there.
- **A learner who is always right gets less.** They never see the easy setting, and the find-the-bug questions for KC03 are only asked there. So KC03 drops out. In a real course a learner meets only part of the bank, so it can be less again.
- **Operations.** Only `insertAtHead` and `insertIntoEmpty`. Six others lack a question on a boundary case that the rule asks for. The last four have no rule at all.
- **All together.** The only overall rule covers the basics, KC01 to KC10 and eight operations. Lessons cannot meet it. For the whole course there is no rule.

This uses today's credit. If the credit changes (decisions 1 to 5 and 10), it has to be counted again.

| Operation | Unit | Its answers count for | Only touched, no credit | Orders that work | Boundary case missing |
|---|---|---|---|---|---|
| `insertAtHead` | 1 | KC04, KC07, KC08 | | 1 of 6 | |
| `removeAtHead` | 1 | KC07, KC09 | | 1 of 6 | a list with one node |
| `insertIntoEmpty` | 1 | KC04, KC08 | KC10 | 1 of 2 | |
| `insertAtTail` | 2 | KC03, KC04, KC05, KC06, KC08 | | 3 of 24 | a list with one node (only in the demo) |
| `removeAtTail` | 2 | KC03, KC05, KC06, KC07, KC09 | | 2 of 120 | a list with two nodes |
| `insertAtPosition` | 2 | KC03, KC04, KC05, KC06, KC08 | KC07 | 3 of 120 | inserting right after the first node |
| `removeAtPosition` | 2 | KC05, KC06, KC07, KC09 | | 1 of 120 | removing the node right after the first |
| `deleteEntireList` | 3 | KC05, KC07, KC09 | | 2 of 6 | a list with one node |
| `reverseList` | 3 | KC05, KC11 | KC07 | 2 of 24 | no rule yet |
| `detectCycle` | 4 | KC11 | KC05 | 1 of 6 | no rule yet |
| `mergeSortedLists` | 4 | KC11, KC12 | KC04 | 1 of 24 | no rule yet |
| `sortList` | 5 | KC10, KC11, KC12 | | 1 of 120 | no rule yet |

"Orders that work" counts the possible arrangements of the operation's own lines. It says nothing about how often learners choose each one.

## 6. Mistakes: what shows one, and what clears it

The list has 24 mistakes. There are 173 links between a mistake and a wrong choice that a learner can pick (157 choices, some with more than one link):

- **75:** the choice is the list's own example of the mistake.
- **54:** the same line is wrong in another way, and the program ends the same.
- **44:** another line is wrong, and the program happens to end the same. These are the weakest.

A right first answer also counts against every mistake linked to the choices it was shown with. So a wrong link does harm twice.

- **No teacher has confirmed any link.** A separate sheet exists for that (`python misconception_labels_sheet.py`).
- **112 of the 269 wrong choices a learner can meet have no link.** Mira can say what such a choice does, but not why the learner may have picked it.
- **Ten more choices come only in a question picked for a mistake the learner showed before.** Such questions need `MISCONCEPTION_MODE` set to `on` or `ab`. It is off by default.

**Clearing a mistake.** After a wrong choice that points to a mistake, the skill stays open until the learner is right, without help, at two other places where the same mistake could be made. For seven mistakes lessons do not have two such places. For four more it depends on where the mistake was shown:

| Mistake | The wrong idea | Skill | Shown in | Can lessons clear it? |
|---|---|---|---|---|
| `null-head-is-node` | An empty list still has a first node | KC10 | `insertIntoEmpty` | never |
| `free-before-unlink` | Free the node first, fix the links afterwards | KC09 | `removeAtHead`, `removeAtPosition` | never |
| `overwrite-before-save` | Turn the arrow first, then save where to go next | KC07 | `reverseList` | never |
| `tail-not-null` | After reversing, the old first node may still point into the list | KC12 | `reverseList` | never |
| `meet-check-outside` | Compare slow and fast only after the loop | KC11 | `detectCycle` | never |
| `drop-remainder` | When one list is empty, the merge is done | KC12 | `mergeSortedLists` | never |
| `missing-base-case` | A list with one node still needs splitting | KC10 | `sortList` | never |
| `link-one-too-far` | The new node points past the next node | KC08 | `insertAtHead`, `insertAtPosition` | not if shown on the line `newNode.next = ...` of `insertAtPosition` |
| `stop-too-early` | To be safe, stop a node or two earlier | KC06 | `insertAtTail`, `insertAtPosition`, `removeAtPosition` | not if shown on the loop of the last two |
| `walk-off-end` | Walk until the pointer is NULL | KC06 | `insertAtTail`, `removeAtTail` | not if shown on the loop line in the fill-in question of `removeAtTail` |
| `no-cut` | Finding the middle is enough, the list need not be cut | KC12 | `sortList` | not if shown on the line `mid = slow.next; slow.next = NULL;` in the fill-in question |

So one wrong choice can keep KC06, KC07, KC08, KC09, KC11 or KC12 from ever being verified. For 11 of these 11 mistakes the server now says that questions are missing. (Fixed on 2026-12-26, Phase F. Before, the list had nine mistakes. For seven of them the server did not notice, and kept asking for an answer that no question can give.)

**Enough questions do not mean that a learner clears the mistake.** The table is about the whole bank. For the other 12 mistakes it has enough questions. But a right answer counts against a mistake only if all of this is true:

1. **The question offered the wrong choice.** A question shows only some of its wrong choices, drawn anew each time. For example, the ordering question of `deleteEntireList` has three wrong lines and shows two of them at the middle setting. So one draw in three leaves out `curr = head.next;`, the line for `advance-after-free`.
2. **It came after the mistake.** What the learner did before does not count.
3. **It was asked for the first time.** A question that comes back does not count, even if it now shows the wrong choice. Since Phase F a line that was shown filled in does not count either.

We did not change these rules in Phase A. The first one has a clear reason: nobody can avoid a choice that was not there. Whether the rule as a whole is right is decision 11. To see what one learner gets, we used 36 made-up learners. Each is asked one question of each kind for every operation. Whenever one of the 12 mistakes was offered, we tried it out: if it is made here, and everything after it is right, is it cleared in the end?

| Setting | Made the first time it was offered | Made later |
|---|---|---|
| easy | cleared in 133 of 383 cases | cleared in 188 of 777 |
| middle | cleared in 300 of 418 cases | cleared in 637 of 1,647 |
| hard | cleared in 351 of 432 cases | cleared in 747 of 1,856 |

So even a learner who gets everything right afterwards often keeps the mistake open, and the skill with it. One of the 12, `double-step`, was never cleared at any setting. The tab "Mistakes" has the numbers for each one. This is a computer's try-out. It says what the questions allow, not how often real learners make a mistake.

Here too the server did not notice when a learner had no new question left. It went on asking for one more right answer. We saw this on the server with `advance-after-free`, after every question that offers it had been asked.

**Fixed on 2026-12-26 (Phase F).** In the same case the server now says that questions are missing. We found one case where it can still ask for an answer that no lesson question gives: `move-pointer-not-link`, once the learner has seen every other question. The server also counts two tasks that only the teacher's demo opens when `TUTOR_AGENT_PATH` is off. With it on, a lesson can ask both.

For Phase F it means: after a mistake, pick a question that offers the same wrong choice again and that the learner has not seen yet.

One mistake can never be shown: checking only the slow pointer (`guard-slow`). A blank of `detectCycle` does offer a test of the slow pointer, but that choice is not linked to it.

## 7. The AI question pool

**A refill is not needed for TA6.6.** Lessons with Mira never show a question from the pool. It serves Competitive mode, and Stress-Free mode when the Tutor Agent is off. Counted on 2026-12-24 in the developer's local database:

- The pool holds 363 questions. 248 are current and 115 are outdated. Outdated ones are kept but never shown. They belong to `insertAtTail`, `detectCycle`, `insertIntoEmpty` and `mergeSortedLists`, whose programs changed.
- It has no diagram questions, so it cannot supply any of the twelve planned ones.
- Some rows it already has are worth a teacher's look. Its find-the-bug questions on `createNode` would close the gap of KC04, and those on the first line of `sortList` would leave KC10 one short. They would have to be reviewed and copied into the lesson bank.
- **The app refills the pool by itself.** When one of those other modes serves a find-the-bug or ordering question and three or fewer current ones are left for that operation, kind and difficulty, it asks the paid model for more in the background. This is now so for 24 of 72 combinations. With none left for a learner, it asks the model on the spot. `QUESTION_SOURCE=authored` in `backend/.env` turns this off, and with it all AI questions.

## How this was checked, and its limits

- **From the code the server runs:** marking, skills, links, the rule for "verified", what clears a mistake, and whether an answer after help still counts. Each form of each question was built 40 times at each setting, because a lesson does not offer every written choice on every board. A choice that appears on fewer than about one board in forty could have been missed.
- **Every order was run.** All 29,900 arrangements of the ordering questions, wrong lines included. No program that works is marked wrong.
- **Read twice.** What each step really asks is a reading, not a fact. It is in [bank_notes.v1.json](../../backend/app/data/teaching/bank_notes.v1.json), marked as a draft. The first reading is the developer's, made with an AI assistant. A second AI read the questions without seeing the first reading or the skill an answer counts for. The two came to the same verdict on 100 of 130 questions and named the same behaviour on 65. The comparison showed that we had not always kept to our own rules. We wrote the rules down and corrected 18 of our own readings. Now it is the same verdict on 114.
- **Some reasons rest on another draft.** For 13 of the steps in doubt, our reason is the skill that the mistake list puts the wrong choice under. No teacher has confirmed that list either.
- **This report was checked too.** Another AI compared its first version with the code and found twelve points to correct. We checked each one by running the code. All are corrected here.
- **Corrected after a second review.** Another AI (Codex) reviewed this phase and found two errors. The report said what lessons can clear, but we had looked only at the bank as a whole. One test of this passed or failed by chance. And the teacher's sheet left out the wrong choices of six of the seven warm-up questions, and their "Not sure". Both are corrected, and no test of this audit depends on chance any more. While correcting this we found a third error of our own: the report said that lessons can clear the mistake in the plan's example (section 2). They cannot.
- **D1 to D4 unchanged for a new learner.** The TA6.5 code wrote down its warm-up: seven questions with every mark, all 33 ways through, and eleven lessons on the server. Today's code gives the same. One rule was fixed just before this phase: an answer from ordinary practice, or from an older version of the warm-up, is no longer taken for a warm-up answer.
- **Not done:** no teacher review. The plan asks Phase A for a *reviewed* matrix, so that part is still open. No learner data and no call to a paid model were used. The audit says what the bank can show, not how well learners do or whether Mira teaches well.

To make the sheet again, or to look at one operation (both free, and nothing in the app is changed). The script never writes over a sheet that someone has changed since it was made:

~~~bash
cd backend
../venv/Scripts/python.exe teaching_bank_audit.py --out ../docs/tutor-agent/evaluation/ta6.6-bank-review
../venv/Scripts/python.exe teaching_bank_audit.py --op deleteEntireList
~~~

## Words used here

- **Step:** one thing a question asks for. A fill-in question has one per blank. A find-the-bug question has two: which line, and which fix.
- **Counts for:** the one skill an answer is evidence for or against. That evidence is a **credit**.
- **KC01 to KC12:** the twelve skills in the list, "knowledge components" in the plan.
- **Setting:** how hard a question is asked: easy, middle or hard. A lesson starts in the middle.
- **Warm-up:** the optional diagram questions before the first lesson, D1 to D4, with the re-checks D1a, D2a and D3a.
- **First visit:** a learner is new to the unit. Only fill-in questions on its main operations are open. It lasts until the learner finishes one without a wrong choice and moves on to finding bugs.
- **The teacher's demo:** tasks that exist but that no learner's page opens today.
- **Boundary case:** a list with no node, one node, or a change right at its edge.
