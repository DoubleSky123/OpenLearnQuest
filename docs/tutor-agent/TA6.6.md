# TA6.6 — Adaptive placement and personalized learning paths

Phases A–H have implementations. Consult one section for the requested behavior. Teacher review and student rollout remain separate. TA7 is paused.

## 1. What the learner should experience

Find a starting point or skip, see a profile, choose a unit, work with Mira, then try the same skill on a new question. A learner may decline a suggestion or choose another unit.

## 2. Keep one teacher and one controller

Retain the [TA6.5 policy boundaries](TA6.5.md). Both groups use the same grading, disclosure and assessment rules. A recommended exercise must be eligible and the actual exercise must match it. The browser cannot invent claims about a learner.

## 3. Connect placement to the curriculum

A scored step supports its mapped primary skill. Prerequisites and incidental skills receive no independent credit. Keep assignment, versions, private grading and exposure separate. See the [bank audit](TA6.6-bank-audit.md) for mappings and limitations.

| Unit and operations | Example diagnostic task | Primary evidence and limits |
|---|---|---|
| 1 · Change the front — `insertAtHead`, `removeAtHead`, `insertIntoEmpty` | Predict which node is still reachable after moving `head` before linking the new node. On a separate board, identify what must be saved before deletion. | KC07, preserving a reference. Use separate steps for node creation (KC04), insertion links (KC08) and removal (KC09). |
| 2 · Walk to the node before — `insertAtTail`, `removeAtTail`, `insertAtPosition`, `removeAtPosition` | On `8 → 3 → 7`, select where to stop to append a node. On another list, select where to stop to remove the tail. | KC06, stopping and predecessor. Inspect KC05 traversal separately when the cursor path is wrong. |
| 3 · Save next, then go — `deleteEntireList`, `reverseList` | Predict which reference must be saved before freeing the current node. Then trace one reversal step. | Saving the successor in deletion measures KC07. The current reversal loop maps to KC11. A new KC07 reversal probe needs its own reviewed mapping. |
| 4 · Two pointers at once — `detectCycle`, `mergeSortedLists` | Move slow and fast pointers one iteration. On a separate merge task, choose which input advances. | KC11, coordinated pointers. A separate check of the remaining chain can target KC12. |
| 5 · Put it together — `sortList` | Select the link to cut after locating the midpoint. Predict what happens for one node. | KC12, structure after the split, and KC10, boundary cases, scored separately. Neither alone demonstrates full sorting ability. |

Preserve D1 through D4 and applicable rechecks. Unknown, skipped, unsure, conflicting and assisted answers have distinct meanings. Stop when the current routing rules say enough has been observed. Placement gives no grade, XP or automatic mastery.

## 4. Feedback page and learning map

### 4.1 End placement before issuing any exercise

Report what was demonstrated, what needs practice, what is worth checking and what was not assessed. D2 wrong then D2a right stays “Worth checking.” Opening the profile starts no lesson. Keep the initial result separate from subsequent progress.

### 4.2 Give Mira a specific recommendation

Show one reason and an actionable next step. Keep access, recommendation, Done and Checked independent. Use the learner’s chosen unit. Ask before closing unfinished work. Keep the prior answers and help.

## 5. Make the recommendation executable

The server supplies eligible choices. Group A takes the rule choice. Group B may select a valid card and reason using scoped evidence. Revalidate stale or withdrawn evidence before serving. Preserve the choice, what the learner followed, actual delivery and fallback reason. Repeated actions cannot duplicate credit.

## 6. Different problem, same concept

### 6.1 Follow the evidence after a mistake

Explain the observed mistake. After substantial help, offer fresh practice on that skill. A correct retry stays assisted. A fresh independent success can justify harder work or transfer. If the bank runs out, leave the skill unresolved. Keep protected checks hint-free.

### 6.2 Worked example for the instructor demo

**Original task.** Insert 5 at the front of `10 → 20 → 30 → NULL`. The learner submits the following order.

~~~c
newNode = createNode(5);
head = newNode;
newNode.next = head;
~~~

The engine verifies that node 5 links to itself. The old chain is unreachable from `head`. No node has been freed. Record `order.insertAtHead` under KC07 and consider `move-before-link` if supported by the error mapping. Avoid a permanent diagnosis from this one response.

**Mira, if a direct explanation is appropriate**

> When you moved head, it began pointing to 5. The next line used that new value, so 5 now points to itself. The old chain still exists. You need a way to reach its first node while you change the links.

**On correction.** Record assisted success. Offer a fresh prediction about saving a reference. For a new format, use a reviewed KC07 item such as finding the overwrite in a different head-insertion example. Verify its primary mapping before scheduling it. Ordinary head-insertion blanks often measure KC08.

**On a later transfer check.** Ask the learner to preserve the next reference before releasing the current node in `deleteEntireList`. Its `free.save_next_then_free` step targets KC07. Record independent success, failure or missing evidence. This tests the broader preservation principle. It clears a specific misconception only if the rubric recognizes the response as counterevidence. If prerequisite knowledge of deletion is missing, reassess in a familiar context first.

**Branch on the outcome.** If the learner succeeds, fade help and look for remaining evidence. If they repeat the error, contrast the last reachable node before and after the overwrite. If they fail for another reason, store that observation separately. Never disclose the hidden correct assignment or bug through a second task while the protected attempt remains open.

### 6.3 Teaching dialogue

Use the [conversation guidance](../../.claude/rules/teaching.md). A hint, explanation or full solution must be reflected in the learner record. A chat claim cannot change mastery.

## 7. Decide when to leave a unit

Done tracks course completion with help allowed. Checked needs eligible, first-try, unaided evidence on unseen material. A completed unit normally leads onward with review available. Prioritize unresolved mistakes or help and due reviews. Track later retention separately. Preserve contrary evidence and withdrawals.

## 8. Implementation sequence and acceptance

Use the row for the affected behavior.

| Phase | One observable result |
|---|---|
| A · Bank | Five units and twelve operations are mapped. Missing or provisional coverage is explicit. Replay D1–D4 and rechecks unchanged when editing those mappings. |
| B · Placement | Complete, short, conflicting, unsure, skipped, assisted, resumed and interrupted paths retain their distinct evidence. |
| C · Profile | A mixed answer stays uncertain across refresh. Viewing creates no exercise. |
| D · Map | A new learner can skip placement and answer in Unit 5. Other modes retain their restrictions. |
| E · Recommendation | A suitable exercise reaches the board with a reason supported by the record. |
| F · Follow-up | A wrong or assisted response leads to fresh same-skill work when eligible. |
| G · Progress | The learner sees the next step and a separate route to review completed work. |
| H · Teacher | A teacher can trace the suggestion, learner action, actual help and subsequent evidence. |

## 9. Claude handoff

Follow [the project workflow](../../CLAUDE.md) for the requested change. For an explicit release review, select affected end-to-end journeys and verify recovery. Research comparisons need matched inputs and independent outcome evidence. Keep historical results intact.
