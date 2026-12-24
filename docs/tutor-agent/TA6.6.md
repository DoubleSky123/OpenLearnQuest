# TA6.6 — Adaptive placement and personalized learning paths

**Planned work after TA6.5 Phase E**  
**Scope** — Singly Linked List in Stress-Free mode. Keep TA7 paused.

This document records the faculty discussion and proposes an implementation. It does not change the active [TA6.5 specification](TA6.5.md). Check the final TA6.5 implementation and its [handoff log](engineering/ta6.5-implementation-log.md) before starting.

**Historical references.** Read the [English controller proposal](background/ai-tutor-controller-en.md) for the original prediction examples and the [English Adaptive Lab demo guide](background/adaptive-lab-demo-en.md) for the scripted walkthrough. Their K1–K4 identifiers, course locks, one-item trial and two-to-four-task entry flow describe the earlier pilot. For the new learning path, follow the scope and evidence rules below. Use the TA6.5 teaching routes throughout.

## 1. What the learner should experience

A learner finishes a short placement assessment, sees what they demonstrated and where the evidence is mixed, then returns to a map with **all five units available**. Mira explains one recommended next step. The learner may choose any other unit. During practice, Mira checks whether the learner can apply the same idea to a different problem without help. She recommends moving on when the evidence supports it.

**Faculty priorities**

1. Connect every placement question to a specific linked-list operation and a learning objective in the course.
2. End placement with a clear feedback page. Return to the learning map before starting the first lesson.
3. Remove forced unit order. Explain the recommendation and let the learner decide.
4. After an error, teach the missing idea and find a different question that tests that same idea.
5. Have the tutor decide when to suggest more practice, an independent check, a review or a new unit. Keep grading, eligibility and verified mastery under server control.

**Proposed defaults for the pilot.** Start with six short probes and allow up to four additional probes to resolve uncertainty. Stop sooner for missing prerequisites or at the learner's request. Treat a set of five practice questions as a planning example. The number of questions alone never establishes mastery. These choices need pilot data and instructor review.

## 2. Keep one teacher and one controller

Extend the existing Mira, teaching run, event stream, validated bank, execution engine and assessment pipeline. Each accepted input has one owner, one executed teaching action and at most one applicable course-credit update. A recommendation on the map cannot issue or grade an exercise.

| Responsibility | Shared server | Teaching policy |
|---|---|---|
| Placement | Same versioned bank, branching logic, skip options and grading for both groups | Reads authorized results after placement |
| Learning map | All five units available, valid targets, current evidence, one recommendation slot | Chooses a target, gives a reason and suggests the first activity |
| Practice | Generates eligible candidates, validates answers and controls help disclosure | Chooses a candidate, permitted difficulty, timing and teaching strategy |
| Follow-up | Checks skill, family, exposure, assistance and evidence purpose | Chooses a suitable new example and when to revisit it |
| Progress | Applies the existing rubric, records uncertainty, handles expiry and corrections | Recommends continuing, checking, reviewing or moving on |

- **Group A** uses a versioned deterministic policy with reviewed language. No provider calls, including chat, emotion inference and background summaries. Freeze the TA6.5 baseline for replay. Version the new placement and open-map behavior separately.
- **Group B** uses `agent_memory` with authorized structured evidence. The Agent selects from validated candidates and writes grounded feedback. Retain the current-session-only `agent` comparison. Keep placement and the first lesson in the same run so both Agent variants see the current placement. Later runs must respect their memory scope.
- **Shadow and fallback** retain TA6.5 behavior. Shadow executes the rule only. A timeout, invalid recommendation, missing evidence, budget limit or disabled model uses one allowed deterministic action. Record assignment, proposal, executor and reason separately. Never show a rule hint while an Agent decision is pending.
- Keep Competitive mode, other modules, the classroom study, historical records and the frozen Adaptive Lab pilot unchanged. Preserve the teacher sandbox. The main A/B comparison evaluates the whole policy. Isolating a single component requires a separate comparison.

## 3. Connect placement to the curriculum

Use the existing [five units](../../backend/app/services/curriculum.py), [knowledge components](../../backend/app/data/teaching/kc_catalog.v1.json) and [step mappings](../../backend/app/data/teaching/item_skills.v1.json). A knowledge component (KC) is the specific skill a scored step measures. A prerequisite or a skill used incidentally receives no independent credit.

| Unit and operations | Example diagnostic task | Primary evidence and limits |
|---|---|---|
| 1 · Change the front — `insertAtHead`, `removeAtHead`, `insertIntoEmpty` | Predict which node is still reachable after moving `head` before linking the new node. On a separate board, identify what must be saved before deletion. | KC07, preserving a reference. Use separate steps for node creation (KC04), insertion links (KC08) and removal (KC09). |
| 2 · Walk to the node before — `insertAtTail`, `removeAtTail`, `insertAtPosition`, `removeAtPosition` | On `8 → 3 → 7`, select where to stop to append a node. On another list, select where to stop to remove the tail. | KC06, stopping and predecessor. Inspect KC05 traversal separately when the cursor path is wrong. |
| 3 · Save next, then go — `deleteEntireList`, `reverseList` | Predict which reference must be saved before freeing the current node. Then trace one reversal step. | Saving the successor in deletion measures KC07. The current reversal loop maps to KC11. A new KC07 reversal probe needs its own reviewed mapping. |
| 4 · Two pointers at once — `detectCycle`, `mergeSortedLists` | Move slow and fast pointers one iteration. On a separate merge task, choose which input advances. | KC11, coordinated pointers. A separate check of the remaining chain can target KC12. |
| 5 · Put it together — `sortList` | Select the link to cut after locating the midpoint. Predict what happens for one node. | KC12, structure after the split, and KC10, boundary cases, scored separately. Neither alone demonstrates full sorting ability. |

### 3.1 Build the diagnostic bank

Reuse D1/D1a for pointer movement and arrow reading, D2/D2a for variable assignment versus editing a link, D3/D3a for traversal and stopping, and D4 for overwritten references. Preserve their existing KC mappings. They cover foundations. Add operation-specific probes for the five units above. Keep new items in a versioned TA bank and leave the Lab definitions intact.

Each scored step needs a stable item ID and version, family, primary KC, contextual KCs, related unit and operation, prerequisite set, task format, answer oracle, observable error tags, assistance policy, eligible follow-ups and review status. Keep private grading fields off the client. The existing catalog and rubric are marked draft. Label proposed additions for review and validate every option, trace and legal alternative order before enabling it.

### 3.2 Route by evidence

1. Offer **Find my starting point**, **See an example** and **Choose a unit**. Explain the purpose, expected effort, no points and no timer. Record the example as assistance on affected steps. Never require placement to enter a unit.
2. Begin with a pointer prediction and a front-of-list operation. When a prerequisite is uncertain, use a different short probe to distinguish a slip from a gap. For repeated difficulty with reading links, end early and recommend a concrete starting activity.
3. If foundations are clear, sample the remaining units with short board actions. Use extra probes for contradictory evidence, a useful boundary case or the next plausible starting unit. Avoid testing every operation. A learner can select **Not sure**, pause, resume or stop.
4. Preserve each first response, scope, visible task, help and outcome. Distinguish incorrect, unsure, skipped, assisted and unseen. Do not disclose a probe solution while a related independent probe is still open. Emit a single placement outcome with the coverage and stop reason.
5. Group observations into **Demonstrated here**, **Needs practice**, **Worth checking** and **Not assessed**. Reserve strong claims for verified evidence. One mistake supports a hypothesis. A conflicting success should prompt a discriminating check. Show a small sample as a small sample. Avoid global grades and invented mastery percentages.

## 4. Feedback page and learning map

### 4.1 End placement before issuing any exercise

Current [placement.summary](../../backend/app/services/teaching/placement.py) stores a Lab route. [The placement end handler](../../backend/app/services/teaching/orchestrator.py) returns to the lesson welcome and can request the first exercise immediately. Replace that transition for new TA6.6 runs.

~~~text
Learning map → optional placement → Your learning profile
             → View my learning plan → open map with Mira's recommendation
             → learner selects a unit → lesson → targeted practice → progress review
~~~

Open placement without committing to a unit. Extend the existing run with a placement entry and a feedback state. Keep the preferred unit if the learner arrived from a unit card. Defer creating the course session and preparing the first exercise until the learner chooses a unit. Bind that choice to the same teaching run exactly once. Preserve assignment and placement evidence across refresh, back navigation and two tabs. A skipped placement returns to the open map with neutral guidance. A partial placement offers a summary of observations and identifies gaps in coverage.

**Your learning profile** shows a short Mira summary, a few specific strengths and uncertainties, coverage of all five units and one recommended activity with a reason. Use the primary button **View my learning plan**. Keep the report available from the map. Label it with the attempt date. The live map should update as practice adds evidence.

**Regression case from the faculty demo.** A learner moves `p` correctly, predicts that `p = q` changes the arrow from node 5 to node 2, stops correctly at node 8 and correctly leaves the arrow from 4 to 7 unchanged after `p = NULL`.

> You followed the arrows and stopped at the last node. Your two predictions about assigning a pointer differed. In the first list, assigning p to q moved the label p. The arrow from 5 still led to 9. Let's check that distinction on a fresh list.

Show KC03 as worth checking. A suitable first activity is a short head-insertion prediction in Unit 1 that contrasts moving `head` with changing a link. This is a proposed diagnostic exercise. If unavailable, use a validated equivalent and update the button and explanation together. Do not label the learner as having failed all of Unit 1.

### 4.2 Give Mira a specific recommendation

Use the existing [Mira entry](../../frontend/src/components/teaching/LessonEntry.jsx). On return, briefly show one observed strength, one next target and a reason. Keep the recommended card and its action visible after the bubble fades. Tapping Mira restores the last message without calling a model. Preserve the compact input, keyboard focus, reduced motion and mobile layout.

> You found the last node correctly. When removing it, you stopped on the node being removed. I recommend Unit 2 so we can practise finding the node whose arrow needs to change.

**Practise finding the predecessor** opens the recommended activity. **Choose another unit** leaves all cards available. When a learner picks Unit 5 despite uncertainty about merging, offer **Quick check**, **Start Unit 5** and **Follow Mira's suggestion**. Respect the choice without another warning. A decline is a preference, never evidence of low skill.

Keep three fields independent on each card. **Available** expresses access. **Recommended** expresses the current policy's advice. **Verified** requires current server evidence. Show course progress separately. A first-time learner with no evidence sees an invitation to assess or explore. A returning learner can resume unfinished work, revisit the report or change units. Explain any effect on unfinished work before switching and preserve accepted answers and help history.

## 5. Make the recommendation executable

Provide a versioned server projection of the learner's current path. Use the existing request IDs, authoritative revisions, event sequences, assignment and decision guards. The shape below illustrates a synthetic internal decision. Resolve all IDs against server records. Send only permitted facts, text and controls to the learner.

~~~json
{
  "schema_version": "ta66-path-1",
  "as_of_seq": 18,
  "decision": "recommend_unit",
  "unit": "walk",
  "operation": "removeAtTail",
  "target_kc": "KC06",
  "purpose": "practice",
  "candidate_id": "example-card-2",
  "evidence_ids": ["E3", "E5"],
  "reason_code": "stopped_on_target",
  "expected_observation": "stops_on_predecessor_without_help",
  "alternative": "independent_check"
}
~~~

1. Build the common candidate pool using the chosen unit, approved bank, assessment permissions, already seen examples, current assistance and legal difficulty settings. Supply only valid action and resource combinations. Preserve the requested unit unless the learner explicitly follows a different suggestion.
2. For A, select the earliest supported prerequisite gap, then an uncertain target, then the next unassessed objective. Resolve ties by stable curriculum order. Use a neutral starting offer for zero evidence. Keep the baseline reproducible.
3. For B, let the Agent weigh demonstrated strengths, unresolved hypotheses, contrary evidence, prior help and the value of another check. Offer eligible variations in operation, format, list complexity and scaffolding. A strong beginner can request a harder independent probe before completing the usual format ladder. Keep the formats available as teaching tools.
4. Validate the selected card, scope, evidence references, claims, disclosure and expected observation. Store the rendered decision on the accepted event. Reading a report, opening Mira or refreshing the map makes no new teaching call. Recheck eligibility on selection and discard decisions based on superseded evidence.
5. Use one action to start the recommended activity. Assert that the operation, purpose, difficulty and primary skill actually served match the recommendation. A unit-level preference alone cannot guarantee this. If the item is no longer eligible, show an updated reason and alternative.

**Difficulty and access are separate.** Today `course.cards` filters by active type and `course.intra` delegates to the existing difficulty controller. Add a server-authorized independent check for a harder level and validated difficulty choices for the Agent. Keep existing progression as the deterministic default. An exploratory attempt, placement result or self-report cannot raise the earned ceiling. Award progress only through the applicable grading and assessment rule. Preserve existing XP behavior.

## 6. Different problem, same concept

### 6.1 Follow the evidence after a mistake

- Grade the actual response and record the exact step, submitted choice or order and verified effect. Separate locating a bug from repairing it. Distinguish an isolated slip, a missing prerequisite, a procedural error and an unresolved hypothesis.
- Choose the smallest useful response. A prediction should distinguish two plausible explanations. Explain directly when a prerequisite is missing, a question failed or a learner explicitly requests an explanation. After a failed explanation, change the representation or show one permitted step. Respect declined help and let the learner continue.
- Keep the original attempt intact. After a correction with assistance, schedule an eligible independent follow-up. If a learner leaves first, preserve the outstanding check for the next authorized opportunity. A new answer after a hint on the same item cannot establish independence.
- Require a match on the **primary KC and observable action** at the scored step. Prefer a distinct context or family when testing generalization. Track the specific misconception when supported. A common word such as “pointer” or a shared operation alone is insufficient.
- After repeated failures, reduce one difficulty dimension, teach a prerequisite or offer a break. Avoid endless retries. When no valid fresh check exists, record a bank gap and offer clearly labeled practice. Preserve the unmet requirement.

| Type of follow-up | What changes | What can be concluded |
|---|---|---|
| Parallel practice | New values, board or length, same underlying solution | Can the student repeat the step? A value change alone adds no new family. |
| Change of representation | Same primary KC in a diagram, blank, bug diagnosis, fix or order | Does the idea survive a different response format? Check the actual step mapping. |
| Transfer | Same primary skill in a genuinely different eligible context | Can the student apply it independently? Use rubric eligibility and an unseen task. |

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

### 6.3 Close the teaching gaps found during TA6.5

Test the actual content of replies to “Why can't I use head here?”, “What happens if curr is NULL?” and “I still don't understand this.” Require a relevant supported fact or permitted demonstration for an explicit explanation request. Reject a question-only answer even when labeled `explain`. Reject rewording of a failed question. Distinguish a wrong claim about known node values from the mere presence of allowed numbers.

Allow a learner's typed question to supersede a pending proactive intervention on permitted screens. Cancel the obsolete decision, preserve the draft until submission and prevent late text from taking over the bubble. Keep protected assessments free of content help. Use a reviewed, task-specific fallback when validation fails.

## 7. Decide when to leave a unit

On each accepted exercise close, ask what still needs evidence. Let the policy recommend **continue**, **targeted practice**, **independent check**, **review later** or **move on**. Give a short student-facing reason and a specific destination. The learner can leave or continue at any time.

Keep four outcomes separate in storage and in the UI.

| Outcome | Authority |
|---|---|
| Learner finished a session | Lesson lifecycle, including an early exit or item limit |
| Tutor recommends moving on | Accepted policy decision citing evidence and remaining uncertainties |
| Course progress updated | Existing course rules applied once to eligible attempts |
| Skill or unit verified | Current server assessment under a versioned rubric |

Define an explicit unit-to-required-skills and operations map for instructor review. Until a unit rubric is approved, display operation progress and verified skills separately. Never manufacture a verified unit from a recommendation. Use [assessment.py](../../backend/app/services/teaching/assessment.py) for eligible evidence, distinct families, assistance, transfer, counterevidence, expiry and invalidation. Keep current rules for `insufficient_bank`. A learner may move on with a review planned when a bank gap prevents verification.

For Unit 1, a practice set might include head insertion, head removal, an empty list, a targeted correction and a later check in another context. Five correct attempts on one repeated template cannot satisfy missing coverage. If strong independent evidence already exists, a short check can replace redundant practice.

## 8. Implementation sequence and acceptance

All paths below are relative to the repository root. Reconcile them with the final TA6.5 tree. Record changes in a separate TA6.6 implementation log. Do not overwrite earlier evaluation data.

| Phase | Implementation work | Exit check |
|---|---|---|
| A · Map the bank | Inspect `backend/app/data/teaching/`, `catalog.py`, `tasks.py`, `grading.py` and `curriculum.py`. Produce a reviewed matrix of probes, prerequisites, misconceptions, families and follow-ups. | Cover five units and twelve operations. Flag missing items, context-only skills and unreviewed mappings. Replay D1–D4 and rechecks unchanged. |
| B · Placement | Extend `teaching/placement.py`, `contracts.py`, `orchestrator.py`, `projection.py` and `memory.py`. Support a placement-first run, versioned routing and explicit exit reasons. | Test complete, short, conflicting, unsure, skipped, assisted, resumed and interrupted paths. No grade, XP, mastery promotion or duplicate attempt. |
| C · Feedback | Add the report projection and a feedback screen in `LessonSession.jsx`. Extend `teachingApi.js` and typed views. | The demo's mixed D2/D2a answers produce uncertain KC03 evidence. Report survives refresh. Returning to the map creates no exercise. |
| D · Open map | Update `UnitPath.jsx`, `LessonEntry.jsx`, `App.jsx`, `teaching/course.py` and the scoped curriculum and Game Master checks. Audit `unit_for`, `unit_unlocked`, `plan_next`, path serialization and candidate building. Never use a global “unlock all” test setting. | Open Units 1–5 directly on a fresh account in both groups, including after a skip. Grade a Unit 5 question. Reject unknown targets and retain other modes' restrictions. |
| E · Recommendations | Extend `decisions.py`, `planner.py`, `guards.py`, `policies.py` and course candidates. Implement the shared pool, versioned rule ordering, difficulty choices and a harder check. | Compare matched novice and advanced records. Show a plausible difference in the actual first exercise. Verify overrides, stale selections, model off and shadow. |
| F · Follow-ups | Connect `lesson_teacher.py`, `delivery.py`, `candidates.py`, `course.cards` and `guards.py`. Make protected transfer or challenge purposes executable where authorized. | Replay the KC07 example plus a wrong blank, a false bug suspicion, a wrong fix and an alternative valid order. Confirm same-skill selection and independent scoring. |
| G · Unit decisions | Add a unit evidence summary, completion recommendations and review scheduling. Reuse `assessment.py`, `SkillReview.jsx` and existing decision records. | Test five repeated successes, an assisted correction, a new context, unresolved counterevidence, insufficient bank, expiry and a returning learner. |
| H · Review | Extend `teacher.py`, `TeacherDetail.jsx` and the teaching sandbox. Link recommendation, learner choice, delivered help and later evidence. | Reconstruct the complete path offline. Separate live, simulated, shadow and fallback outcomes. Run both builds, scoped lint, regression suites and accessible browser walkthroughs. |

### Required end-to-end scenarios

1. **New learner.** Difficulty reading arrows leads to an early stop, an actionable Unit 1 suggestion and explicit unknowns. All units remain accessible.
2. **Learner with mixed evidence.** Correct traversal and a predecessor error lead to a Unit 2 exercise about where to stop. A learner selecting Unit 5 receives a genuine choice and can proceed.
3. **Experienced learner.** Strong foundational performance and weak merging lead to a Unit 4 merge check. The learner avoids compulsory easy repetitions. No automatic mastery award.
4. **Learner returning after help.** An assisted correction is followed by an unseen, unassisted check when eligible. Resume, repeated requests and two tabs preserve the evidence exactly once.
5. **Research isolation.** Test both policies, memory ablation, shadow, model off, timeout, late response, account switch and rollback. Count provider calls at the client boundary. Group A and model off must have zero tutoring calls. No hidden hints on protected checks.

### Evaluation and release

Record the eligible pool, assigned policy, executed policy, difficulty, evidence aliases, recommendation, learner choice, viewed assistance, next response, recurrence and later independent outcome. Report unknown follow-up separately from failure. Retain existing consent boundaries and avoid storing raw typed questions. Use synthetic data and isolated test databases.

Report time to independent success, recurrence of the same error, independent follow-up performance, transfer across formats and contexts, help dependence and later retention when observed. Distinguish learner time from model latency. For paired reviews, blind response order and have reviewers judge relevance, correctness, actionable guidance and whether the next task measures the intended skill. Scripted outputs validate execution. Evaluate real policy choices separately before claiming educational benefit.

Roll out behind a scoped, versioned switch. Preserve in-flight TA6.5 sessions and historical facts. Reopening an old placement must not silently reinterpret its answers under a new bank. Test rollback with an unfinished assessment and lesson. Document the handling of an active run when the feature is switched off. Keep offline work independent of live calls. Obtain approval for the data scope, model, maximum calls and cost before paid evaluation.

## 9. Claude handoff

> After the TA6.5 Phase E handoff, implement TA6.6 from `docs/tutor-agent/TA6.6.md`. Reconcile the current working tree and preserve concurrent changes. Start with the bank and evidence audit, then implement phases A–H with exit checks. Demonstrate placement → feedback → open map → recommended or self-selected unit → targeted follow-up → independent check. Keep one controller, isolate the rule baseline and preserve server-owned mastery. Use synthetic learners, report gaps and separate offline checks from live-model evidence. Keep TA7 paused.
