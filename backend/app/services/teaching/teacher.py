"""What a teacher reads about one student and one decision (design doc 8.3), in plain
words. Admin only and never part of a student's view; read-only (judging here
records nothing).

decision_detail(db, decision_id): the goal at the time, what the student had just
done, the evidence for and against on that skill up to the decision (each with
whether it counts, and why not), what was still missing for the skill and why, the
guesses still open, the options there were, what ran and why (the rule's choice,
the model's proposal, allowed or refused), the fallback, and what happened next
(`then` None = no result yet). `record` answers TA6.5 section 9's five questions from
the versioned records alone: what happened, why this move, what Mira did (proposed,
rendered, seen), whether it helped (unknown until a later answer says), and the
audit (versions, timing, provider calls, tokens, the estimated cost and its rate
source; live, fake, stand-in, fallback and shadow kept apart). Reading it calls no
model and writes nothing.

student_summary(db, user_id): the latest judgement of every subject that has one,
what each still needs, the gaps no exercise can fill yet, the misconceptions with
their belief, and the practice counts.

Everything is read from the facts and the stored decision; nothing is inferred by a
model.
"""
from __future__ import annotations

from types import SimpleNamespace

from sqlalchemy import select
from sqlalchemy.orm import Session

from ...models.teaching import (LearnerProfile, LearningEpisode, LearningEvidence, TeachingDecision, TeachingEvent,
                                TeachingInstance, TeachingRun)
from .. import curriculum
from .. import misconceptions as mc
from . import assessment, catalog, concepts, cost, decisions, placement_first, projection, tasks, turns
from .contracts import DEFAULT_SCOPE

ANSWERS = ("answer_graded", "probe_answered", "repair_performed")
# What the student DID (a closure follows from an answer; it is not a move of theirs).
STUDENT_FACTS = ANSWERS + ("help_requested", "help_declined", "skipped", "paused", "resumed", "run_started",
                           "navigated", "level_chosen", "question_asked", "unit_chosen")
# What they said of an explanation, and how it had been explained (memory.how_to_explain reads the same facts).
REACTION_WORDS = {"still_confused": "was still confused after", "reports_understanding": "said they understood after",
                  "unknown": "went on alone, without saying whether it had helped, after"}
METHOD_WORDS = {"definition": "in words", "example": "a small example with other numbers", "board": "on their own list",
                "contrast": "two things that look alike", "picture": "an everyday picture"}
# A typed question's class (questions.CLASSES): the text itself is never kept.
QUESTION_WORDS = {"how_to": "how this kind of exercise is answered", "why_task": "why this exercise comes now",
                  "content_help": "help with the content", "self_explanation": "what they think",
                  "other": "something else"}

# What each rule does, for the teacher (policies.ScriptPolicy / RulePolicy / gm_next).
RULE_WORDS = {
    "script_next": "The next exercise of the opening path.",
    "script_done": "Every exercise of the plan was offered: the plan ends.",
    "opening.next": "The opening path comes first: one of its exercises is not done yet.",
    "session_done": "Enough exercises in this plan: it ends.",
    "retention.due": "A skill checked a week or more ago is due a later check (a reserved exercise, no hints).",
    "gm.practice": "The next operation of the unit, the one practised least recently, at the student's level.",
    "gm.detour": "Three exercises in a row on one operation had mistakes: one of another operation, then back.",
    "gm.review": "Four unit exercises since the last review: an ordering exercise of an earlier mastered operation.",
    "gm.all_mastered_review": "Every unit is mastered: a review of the operation seen least recently.",
    "let_them_retry": "A wrong answer: the student tries again on their own.",
    "offer_after_two_wrong": "Two wrong answers on one step: a hint is offered (the student may say no).",
    "teach.declined": "The student said they would fix it themselves: no help unless they ask.",
    "teach.ask_q1": "First wrong answer on the tail: a prediction on a new list, to see how they read the step.",
    "teach.head": "They picked head: offer to show what moving head does to the list.",
    "teach.questions_used": "The questions are used up: offer the demonstration of their own line.",
    "teach.after_help.name_arrow": "Wrong again after help: name, in code, the arrow that has to change.",
    "teach.after_help.program": "Still wrong after naming the arrow: show the finished program (it shows the answer).",
    "teach.after_help.done": "Wrong again after every step of help: they try again on their own.",
    "probe.unsure": "They were not sure: the same question on a smaller list.",
    "probe.q1_new": "They predicted that creating the node already links it: show what creating it changes.",
    "probe.q1_null": "Their prediction about creating the node was right: now predict what their own line does.",
    "probe.q2_new": "They predicted that their line links the new node: show what it really does.",
    "probe.q2_null": "Both predictions right: back to their exercise.",
    "demo.then_diagram": "After the demonstration: they change the arrow on the diagram themselves.",
    "demo.then_blank": "After the demonstration: back to their exercise.",
    "aside.done": "The diagram is right: back to their exercise.",
    "aside.again": "The diagram is not right yet: they try again.",
    "aside.stuck": "Wrong twice on the diagram: show the finished program.",
    "side": "A question inside a teaching step.",
    "agent": "The model's choice, checked by the guards.",
    # a lesson: the regular game's own rules (course.py, baseline.py)
    "game.practice": "The game's next question in this unit: the operation practised least recently, at the "
                     "student's level.",
    "game.detour": "Three questions in a row on one operation had mistakes: one of another operation in the unit, "
                   "then back.",
    "game.review": "Four unit questions since the last review: an ordering question of an earlier mastered operation.",
    "game.remediate": "A misconception the student showed: a question built so that it shows on the board.",
    "game.session_done": "Twenty questions in this lesson: it ends.",
    "game.unit_locked": "The unit is not open to the student: there is nothing to serve.",
    "baseline.wrong": "A wrong answer: Mira says the step's hint (the game's rule).",
    "baseline.first_mistake": "The first wrong answer on this question: the animation opens and Mira says the "
                              "step's hint.",
    "baseline.push": "A second wrong answer: Mira says what the answer does on this list (the code was run), then "
                     "the step's question.",
    "baseline.final_hint": "Scaffold level 4 after three wrong answers: the student may open the answer for this "
                           "step.",
    # Group B on a lesson question (TA6.5 phase C): Group A's move for the same moment, as its fallback
    "baseline.hint": "The student asked for help: Mira says the step's hint (the game's rule).",
    "baseline.reply": "A typed question: the reviewed reply; help asked for in words gets the step's hint.",
    "baseline.question_hint": "A typed question about this exercise, on the path: the step's hint, not a general reply.",
    "unit_bank.tell": "A short question of Unit 1, answered wrong: what that choice missed, then another try.",
    # what comes next (TA6.6 E to G: next_step.py), inside a lesson ...
    "path.continue": "Nothing is open that can be asked now: the unit's own next question.",
    "path.practice": "Something went wrong, or needs practice: another exercise on that idea, with hints.",
    "path.check": "An idea came right with help or was missed before: one new question on it, without hints.",
    "path.unannounced": "The student went on before Mira's line was there. A check is never opened without a word first, so the next "
                        "choice on the list came.",
    "path.review": "Something is still open, but it was just explained: it is kept for a later day, and the unit goes on.",
    "path.move_on": "The main ideas of this unit were right on their own: a word about the next unit. The student may stay.",
    # ... opened by the student ...
    "path.suggestion": "The student followed the suggestion on the map: the lesson opens with that exercise.",
    "path.quick_check": "The student asked for a quick check before this unit: one question without hints.",
    "path.instead": "The student took the other way on, offered beside the suggestion.",
    # ... and on the map
    "map.continue": "On the map: the unit to go on with, or to begin.",
    "map.practice": "On the map: an exercise with hints for an idea that needs practice.",
    "map.check": "On the map: one question without hints, for an idea that is not certain or came right with help.",
    "lesson.declined": "The student said they would fix this step themselves: a plain line, no help, the model "
                       "not asked.",
    "lesson.accepted": "The student took the help Mira offered.",
    "lesson.final_hint": "The student opened the answer for this step.",
    "lesson.solution": "The student opened the whole solution, after several tries in practice.",
    # Mira's own teaching in Group B without a usable model line (tutoring.teach): one per kind of reply
    "mira.effect": "A wrong answer, no usable model line: what that answer does on this list, why it is a problem and what the step is for.",
    "mira.step": "Help was asked for, no usable model line: where the list stands and what this step has to bring about, or the next way to see it.",
    "mira.lost": "The student did not know or did not understand, no usable model line: smaller pieces, or another explanation than before.",
    "mira.definition": "A question about a word, no usable model line: what it means, at once.",
    "mira.concept": "A question about an idea, no usable model line: the answer, and where it is on this list.",
    "mira.example": "An example was asked for, no usable model line: a tiny list that was run, one change at a time.",
    "mira.claim": "The student said what they think, no usable model line: whether it is so, and why.",
    "mira.idea": "The student named an option, no usable model line: it was run on this list.",
    "mira.line": "A question about one line while the bug is looked for, no usable model line: what that line does.",
    "mira.understood": "The student said they understand, no usable model line: a word of thanks and back to the step.",
    "mira.wait": "The student wanted to go on alone, or only said hello: Mira stepped back. No help, no model call.",
    "mira.why_wrong": "Why an answer is wrong was asked, no usable model line: what it did on this list.",
    "mira.demand": "The answer was asked for, no usable model line: not given yet; what decides it was explained.",
    "mira.solution": "The answer was asked for after several tries, no usable model line: the whole solution can be opened.",
    "mira.video": "A video was asked for, or did not open, no usable model line: one from the library, or the idea without it.",
    "mira.back": "The student came back and asked where they were, no usable model line: the step, their last try and what was explained.",
    "mira.over": "A question about a finished exercise, no usable model line: the idea explained.",
    "mira.held": "Mira's own line was held back by the checks: only where the list stands and what the step is for.",
    "placement.next": "The first lesson's warm-up: the starting-point lab's next diagram question for the answers "
                      "so far (the same in every group; no model).",
    "placement.route": "Finding a starting point: the next question of its route for the answers so far (the same "
                       "in every group; no model). The question's skill may still be a proposal.",
}

CLASS_WORDS = {
    "independent_correct": "right on the first try, on their own",
    "independent_wrong": "wrong on the first try, on their own",
    "corrected": "right without help, but not new to them (a later try, or a line answered in an earlier "
                 "exercise)",
    "retry_wrong": "wrong without help, and not new to them (a later try, or a line answered in an earlier "
                   "exercise)",
    "assisted": "right after help",
    "assisted_wrong": "wrong after help",
    "after_example": "right, soon after an example of the same kind",
    "after_example_wrong": "wrong, soon after an example of the same kind",
    "diagnostic": "a prediction or a warm-up answer (never marked, never a sample)",
    "guided": "a guided step on the diagram",
    "unknown": "not sure, or skipped",
}

# The same two classes when the answer WAS the first try on this exercise (projection.classify:
# why_not "seen_before"): the line had been answered in an earlier exercise.
SEEN_BEFORE_WORDS = {
    "corrected": "right on the first try here, without help, but they had answered this line in an earlier "
                 "exercise",
    "retry_wrong": "wrong on the first try here, without help; they had answered this line in an earlier "
                   "exercise",
}


def answers_now(db: Session, user_id: str, module_id: str, scope: str) -> list[SimpleNamespace]:
    """What every answer says about its main skill as it is read now, in the order of the answers.
    From the facts, not from the stored rows: those are never rewritten, so an answer whose question
    was withdrawn since, or that came after a profile confirmed late, still says there what was
    thought at the time."""
    profile = db.execute(select(LearnerProfile).where(LearnerProfile.user_id == user_id, LearnerProfile.module_id == module_id,
                                                      LearnerProfile.scope == scope)).scalar_one_or_none()
    rows = projection.rebuild(db, profile)[1] if profile is not None else []
    return [SimpleNamespace(**r) for r in rows if r["is_primary"]]


def class_words(cls: str | None, why_not: str | None = None) -> str | None:
    """An answer's class in a teacher's words, the first-try case said apart."""
    if cls is None:
        return None
    if why_not == "seen_before" and cls in SEEN_BEFORE_WORDS:
        return SEEN_BEFORE_WORDS[cls]
    return CLASS_WORDS.get(cls, cls)


REASON_WORDS = {
    "help_before": "help on this step came first",
    "prediction": "a prediction is never graded as learning",
    "diagram_repair": "a guided diagram step",
    "unsure": "not sure",
    "seen_before": "they had seen this exercise before",
    "not_first_attempt": "not the first try",
    "after_example": "less than a day after an example of the same kind",
    "after_profile": "less than a day after reading about this skill in the profile or in Mira's explanation",
    "one_sample_per_item": "this exercise already gave one sample of the skill",
    "family_already_sampled": "an exercise of the same kind already counted in the last 24 hours",
    "item_invalidated": "the exercise was later marked faulty",
    "skipped": "skipped",
}

OTHER_GUESS = {
    "slip": "A slip: they may know it and picked carelessly.",
    "outside_catalog": "A wrong idea that is not in the misconception catalog.",
    "not_diagnostic": "The options on offer could not tell different wrong ideas apart.",
    "other": "Something else.",
    "insufficient_evidence": "Not enough evidence to say.",
}

M_WORDS = {"suspected": "picked once", "active": "picked on two or more exercises",
           "countered": "picked before, then answered right on its own where it was on offer"}

RESULT_WORDS = {"unknown": "not started", "learning": "practising", "provisional": "done on their own, not yet checked",
                "verified": "checked", "needs_check": "checked before, worth checking again"}

OUTCOME = {"correct": "right", "wrong": "wrong", "unsure": "not sure"}

BANK_WHAT = {"families": "too few kinds of exercise", "facets": "too few ways of working",
             "transfer": "too few exercises outside the operations it is taught in",
             "counter_items": "too few exercises that test the wrong idea"}


def need_words(m: dict, *, cases: dict | None = None) -> str:
    """One missing requirement in a teacher's words (the student's own wording is
    assessment._say_missing). `have of need` wherever the rubric counts."""
    code = m.get("code")
    n = f" ({m['have']} of {m['need']})" if m.get("need") is not None and m.get("have") is not None else ""
    if code == "need_families":
        return f"Right on their own in more kinds of exercise{n}."
    if code == "need_facets":
        return f"Right in more ways of working: predict, change a diagram, write, debug{n}."
    if code == "need_transfer":
        return f"Right in an operation outside the ones it was taught in{n}."
    if code == "need_after_failure":
        return f"Since their last miss, right on their own in other kinds of exercise{n}."
    if code == "need_cross_context":
        return f"Since their last miss, right in another operation{n}."
    if code == "need_targeted_counterevidence":
        m_ = mc.CATALOG.get(m.get("misconception") or "")
        belief = f' "{m_.belief}"' if m_ is not None else ""
        return (f"New exercises that test the wrong idea{belief}, right on their own, in different "
                f"{m.get('by') or 'operations'}{n}.")
    if code == "recheck_due":
        return f"Their checks are older than {m.get('window_days')} days: one more on their own."
    if code == "insufficient_bank":
        what = m.get("what")
        if what == "steps":
            lines = ", ".join(str(x + 1) for x in m.get("lines") or [])
            gap = f"no exercise asks line {lines} on its own"
        elif what == "boundary":
            gap = f"no exercise on {(cases or {}).get(m.get('case'), m.get('case'))}"
        elif what == "subjects":
            gap = f"{', '.join(m.get('ids') or [])} cannot be checked yet"
        else:
            gap = BANK_WHAT.get(what, what or "nothing in the bank")
            m_ = mc.CATALOG.get(m.get("misconception") or "")
            if m_ is not None:
                gap += f' "{m_.belief}"'
            if m.get("need") is not None:
                gap += f" (the bank has {m.get('have', 0)}, the rule needs {m['need']})"
        return f"A content gap, not the student's: {gap}."
    if code == "steps":
        lines = ", ".join(str(x + 1) for x in m.get("lines") or [])
        return f"Every step right on their own, recently (not yet: line {lines})." if lines else \
            "Every step right on their own, recently."
    if code == "end_to_end":
        return "The whole operation once, on their own: its ordering, or a fill-in with every line blank."
    if code == "boundary":
        return f"The special case: {(cases or {}).get(m.get('case'), m.get('case'))}."
    if code in ("skills", "operations"):
        k = len(m.get("ids") or [])
        return f"{k} {'skill' if code == 'skills' else 'operation'}{'s' if k != 1 else ''} not yet checked."
    return code or "?"


NAV_WORDS = {"start": "pressed Start", "next": "{title}: pressed Next", "continue": "{title}: went on after the help",
             "explain": "{title}: chose to explain their answer", "decline": "{title}: left the explanation"}
# The same moves while a starting point is being found (placement_first.py)
PLACE_WORDS = {"start": "started the questions that find a starting point",
               "continue": "went back to them after the example", "skip": "chose to pick a unit instead",
               "finish": "stopped the questions that find a starting point", "wish": "came from another unit's card"}


def _idea_words(topic: str | None) -> str:
    return concepts.TOPICS[topic].name if topic in concepts.TOPICS else str(topic)


def _unit_words(unit_id: str | None) -> str:
    n = next((i for i, u in enumerate(curriculum.UNITS, 1) if u.id == unit_id), None)
    return f"Unit {n} ({curriculum.UNITS[n - 1].title})" if n else "a unit"


def _title(item_key: str | None, payload: dict | None) -> str:
    title = (payload or {}).get("title") or item_key or "an exercise"
    if item_key and item_key.startswith("op:"):
        kind = {"fill_blank": "fill in the blank", "find_bug": "find the bug", "ordering": "arrange the lines"}
        title = f"{title} ({kind.get(item_key.split(':')[2], item_key.split(':')[2])})"
    return title


def _titles(db: Session, instance_ids) -> dict[str, str]:
    ids = [i for i in set(instance_ids) if i]
    if not ids:
        return {}
    rows = db.execute(select(TeachingInstance.id, TeachingInstance.item_key, TeachingInstance.public_payload)
                      .where(TeachingInstance.id.in_(ids))).all()
    return {i: _title(k, p) for i, k, p in rows}


def _step(target: str | None) -> str:
    if not target or target == "pick":
        return ""
    if target.startswith("line") and target[4:].isdigit():
        return f", line {int(target[4:]) + 1}"
    return {"line": ", finding the bug line", "fix": ", the fix", "order": ", the order"}.get(target, f", {target}")


def fact_words(e: TeachingEvent, titles: dict[str, str]) -> str:
    """One student fact in a teacher's words."""
    p = e.payload or {}
    title = titles.get(e.instance_id) or "the exercise"
    if e.kind in ANSWERS:
        if p.get("outcome") == "unsure":                       # "Not sure" is an answer, not a guess
            return f"{title}{_step(p.get('target'))}: said they were not sure"
        verb = {"answer_graded": "answered", "probe_answered": "predicted",
                "repair_performed": "changed the diagram"}[e.kind]
        tries = p.get("attempt_index")
        tried = f", try {tries}" if tries and tries > 1 else ""
        choice = p.get("choice_text") or p.get("choice") or "?"
        if e.kind == "probe_answered" and p.get("placement"):    # the first lesson's warm-up, or a starting point
            when = "while finding a starting point" if p["placement"] == placement_first.VERSION else "in the warm-up"
            return f"{title}: chose {choice} {when} ({OUTCOME.get(p.get('outcome'), p.get('outcome'))})"
        return f"{title}{_step(p.get('target'))}: {verb} {choice} ({OUTCOME.get(p.get('outcome'), p.get('outcome'))}{tried})"
    if p.get("placement") == placement_first.VERSION and e.kind == "help_requested":
        return "asked for the example before the first question"
    if p.get("placement") == placement_first.VERSION and e.kind == "navigated":
        return PLACE_WORDS.get(p.get("action"), "moved on")
    return {
        "help_requested": f"{title}: asked for help",
        "help_declined": f"{title}: said no to the help on offer",
        "skipped": f"{title}: skipped it",
        "paused": "paused the plan",
        "resumed": "came back to the plan",
        "item_closed": f"{title}: finished ({p.get('how') or 'closed'})",
        "run_started": ("opened the questions that find a starting point" if p.get("placement") else "started the plan"),
        "suggestion_dropped": "what had been chosen for next was dropped before it was on screen",
        "explanation_feedback": (f"{title}: {REACTION_WORDS.get(p.get('reaction'), 'spoke of')} Mira’s explanation of {_idea_words(p.get('topic'))} "
                                 f"({METHOD_WORDS.get(p.get('method'), p.get('method'))})"),
        "unit_chosen": f"chose {_unit_words(p.get('unit'))} on the map",
        "profile_shown": "had their learning profile on screen",       # the page said so: nothing the student did
        "navigated": NAV_WORDS.get(p.get("action"), "moved on").format(title=title),
        "level_chosen": ("chose to play the newly open question type" if p.get("choice") == "advance"
                         else "chose to keep practising the same question type"),
        "question_asked": (f"{title}: typed a question to Mira "
                           f"({QUESTION_WORDS.get(p.get('class'), 'not classified')}; the text is not kept)"),
    }.get(e.kind, e.kind)


def _goal_of(answer: TeachingEvent | None, row: TeachingDecision, inst: TeachingInstance | None) -> str | None:
    """The skill the decision was about: the step the student had just answered, else
    the first step of the exercise it put on screen or was inside."""
    if answer is not None:
        p = answer.payload or {}
        sm = catalog.target_map(p.get("item_key"), p.get("target"), step=p.get("step"))
        if sm:
            return sm.kc
    key = ((row.executed or {}).get("item_key") if row.kind == "between" else None) or (inst.item_key if inst else None)
    if not key:
        return None
    try:
        source, a, qtype = tasks.parse(key)
    except ValueError:
        return None
    if source != "op":
        sm = catalog.target_map(key, "pick")
        return sm.kc if sm else None
    op = catalog.load()["items"]["operations"].get(a) or {}
    if qtype == "ordering":
        return (op.get("ordering") or {}).get("kc")
    steps = op.get("steps") or []
    return steps[0]["kc"] if steps else None


def _guess(hid: str) -> dict:
    m = mc.CATALOG.get(hid)
    if m is not None:
        return {"id": hid, "says": m.belief}
    return {"id": hid, "says": OTHER_GUESS.get(hid, hid)}


def _missing(db: Session, user_id: str, kc: str | None, cut: int, run: TeachingRun) -> dict | None:
    if not kc:
        return None
    try:
        a = assessment.assess(db, user_id, kc, as_of_seq=cut, module_id=run.module_id, scope=run.scope)
    except assessment.AssessmentError:
        return None
    if a.get("rejected"):
        return None
    words = list(dict.fromkeys(need_words(m) for m in a["missing_requirements"]))
    return {"result": a["result"], "result_says": RESULT_WORDS.get(a["result"], a["result"]),
            "still_needed": words, "codes": [m["code"] for m in a["missing_requirements"]]}


def _next_card(row: TeachingDecision) -> dict | None:
    """The next step a decision is about (TA6.6 E to G), when it is about one."""
    return ((row.executed or row.rule_proposal or {}).get("basis") or {}).get("path")


def decision_detail(db: Session, decision_id: str) -> dict:
    row = db.get(TeachingDecision, decision_id) if decision_id and len(decision_id) <= 40 else None
    if row is None:
        raise LookupError(decision_id)
    run = db.get(TeachingRun, row.run_id)
    cut = row.as_of_seq or 0
    facts = list(db.execute(select(TeachingEvent).where(TeachingEvent.run_id == row.run_id)
                            .order_by(TeachingEvent.seq)).scalars())
    before = [e for e in facts if e.seq <= cut and e.kind in STUDENT_FACTS]
    after = [e for e in facts if e.seq > cut and e.kind in ANSWERS]
    did = before[-1] if before else None
    then = after[0] if after else None
    last_answer = next((e for e in reversed(before) if e.kind in ANSWERS), None)
    inst = db.get(TeachingInstance, row.instance_id) if row.instance_id else None
    titles = _titles(db, [e.instance_id for e in (did, then, last_answer) if e is not None])

    card = _next_card(row)
    goal = (card.get("skill") if card is not None else None) or _goal_of(last_answer if row.kind == "in_item" else None, row, inst)
    names = {k: v.get("name") for k, v in catalog.kcs().items()}
    evidence = {"for": [], "against": []}
    if goal:
        rows = [r for r in answers_now(db, row.user_id, row.module_id, row.scope) if r.kc_id == goal and r.seq <= cut][::-1][:8]
        more = _titles(db, [r.instance_id for r in rows])
        for r in rows:
            if r.direction == 0:
                continue
            entry = {"exercise": more.get(r.instance_id) or "an exercise", "seq": r.seq,
                     "what": class_words(r.classification, r.exclusion_reason), "counts": bool(r.counted),
                     "why_not": None if r.counted else REASON_WORDS.get(r.exclusion_reason or "",
                                                                       r.exclusion_reason or "not a sample")}
            evidence["for" if r.direction > 0 else "against"].append(entry)

    guesses: list[dict] = []
    if row.instance_id:
        seq_of = {e.id: e.seq for e in facts}
        for ep in db.execute(select(LearningEpisode).where(LearningEpisode.instance_id == row.instance_id)).scalars():
            if (ep.opened_seq or 0) > cut:
                continue
            for h in ep.hypotheses or []:
                if seq_of.get(h.get("ref"), 0) <= cut and h.get("id") not in {g["id"] for g in guesses}:
                    guesses.append(_guess(h["id"]))
    for hid in (decisions.plain(row).get("hypotheses") or []):
        if isinstance(hid, str) and hid not in {g["id"] for g in guesses} and hid not in ("other",):
            guesses.append(_guess(hid))

    options = []
    for c in row.candidates or []:
        r = decisions.C.resource(c.get("id")) if c.get("id", "").startswith("res-") else None
        options.append({"id": c.get("id"), "says": (r[2] if r else None) or c.get("title") or c.get("id")})

    base = decisions.plain(row)
    rule = (row.executed or {}).get("rule") or (row.rule_proposal or {}).get("rule")
    return {
        **base,
        "run_id": row.run_id,
        "rule_says": RULE_WORDS.get(rule or "", None),
        "goal": {"id": goal, "name": names.get(goal)} if goal else None,
        "student_did": fact_words(did, titles) if did else None,
        "evidence": evidence,
        "missing": _missing(db, row.user_id, goal, cut, run),
        "guesses": guesses,
        "options": options,
        "then": fact_words(then, titles) if then else None,
        "record": record(db, row, run, facts, inst, guesses, options),
    }


# ── TA6.5 section 9: one decision as five questions ───────────────────────────

SOURCE_WORDS = {
    "live": "the model's move ran (a live call)",
    "fake": "a fake model's move ran (not a real call: a test, a demo walk or the load test)",
    "stand_in": "the demo's stand-in ran (no model)",
    "unrecorded": "a model's move ran (recorded before the client was kept)",
    "fallback": "the rule's move ran in the model's place",
    "shadow": "shadow: the rule's move ran; the model's proposal was only logged",
    "rule": "the rule decided (no model was asked)",
    "learner": "the learner chose this exercise themselves",
    "waiting": "not decided yet",
    "stale": "nothing ran: the student moved first, or a question it rested on was withdrawn",
}

HELP_WORDS = {"hint": "the step's hint", "explanation": "Mira's explanation", "question": "Mira's question",
              "example": "a smaller example", "animation": "the animation", "final_hint": "the final hint",
              "demo": "a worked example", "compare": "their line next to the finished program", "video": "a video",
              "consequence": "what their answer does", "solution": "the whole solution"}

SEEN_WORDS = {"yes": "the page confirmed it was shown", "not_confirmed": "the page has not confirmed it was shown",
              "no_confirmation": "a line without help: the page does not confirm these"}


def _when(a, b) -> float | None:
    if a is None or b is None:
        return None
    return round((b - a).total_seconds(), 1)


def _ref_words(db: Session, ref: str | None, titles: dict[str, str]) -> str | None:
    """What a cited context alias points to, in words."""
    if not ref:
        return None
    ev_row = db.get(LearningEvidence, ref) if len(ref) <= 40 else None
    if ev_row is not None:
        more = _titles(db, [ev_row.instance_id])
        return (f"{more.get(ev_row.instance_id) or 'an exercise'}: "
                f"{class_words(ev_row.classification, ev_row.exclusion_reason)}")
    ep = db.get(LearningEpisode, ref) if len(ref) <= 40 else None
    if ep is not None:
        return f"an earlier difficulty ({ep.status}): {ep.summary or ep.item_key}"
    fact = db.get(TeachingEvent, ref) if len(ref) <= 40 else None
    if fact is not None:
        return fact_words(fact, {**titles, **_titles(db, [fact.instance_id])})
    return None


def _help_history(facts: list, instance_id: str | None, upto: int) -> list[dict]:
    """The help on one exercise up to a point, in order: delivered (seen by then or
    not), asked for, declined."""
    if not instance_id:
        return []
    shown = {f.payload.get("help_id") for f in facts if f.seq <= upto and f.kind == "help_shown"}
    out = []
    for f in facts:
        if f.seq > upto or f.instance_id != instance_id:
            continue
        p = f.payload or {}
        if f.kind == "help_delivered":
            out.append({"seq": f.seq, "what": "given", "kind": p.get("help_kind"),
                        "says": HELP_WORDS.get(p.get("help_kind"), p.get("help_kind")), "by": p.get("by"),
                        "seen": "yes" if p.get("help_id") in shown else "not_confirmed"})
        elif f.kind == "help_requested":
            out.append({"seq": f.seq, "what": "asked", "kind": p.get("kind") or p.get("accepted"),
                        "says": "accepted the help on offer" if p.get("offered") else "asked for help"})
        elif f.kind == "help_declined":
            out.append({"seq": f.seq, "what": "declined", "kind": p.get("offered"), "says": "said no to the help"})
    return out


def _turn_words(rendered: dict) -> dict | None:
    """Mira's line as the page was given it: her words, or a reviewed line by its key
    (the replay reference) and that line's words."""
    t = rendered.get("turn") or {}
    if rendered.get("reply"):
        return {"key": "reply", "text": rendered["reply"].get("text"), "reviewed": True}
    if not t:
        return None
    text = t.get("text")
    reviewed = not text
    if reviewed:                                    # LINES: key -> (intent, text, buttons)
        line = turns.LINES.get(t.get("key") or "")
        text = (line[1] or None) if line else None
    return {"key": t.get("key"), "title": t.get("title"), "text": text, "question": t.get("question"),
            "reviewed": reviewed, "help_id": t.get("help_id")}


def record(db: Session, row: TeachingDecision, run: TeachingRun, facts: list, inst: TeachingInstance | None,
           guesses: list[dict], options: list[dict]) -> dict:
    cut = row.as_of_seq or 0
    rendered = row.rendered or {}
    mine = [f for f in facts if f.decision_id == row.id]
    # its move's own facts: written when it ran (an offer taken later carries its id too)
    ran_rev = rendered.get("revision")
    done_at = max([f.seq for f in mine if ran_rev is None or f.revision == ran_rev] + [cut])
    on_id = row.instance_id if row.kind == "in_item" else rendered.get("instance")
    titles = _titles(db, [row.instance_id, rendered.get("instance")])
    prop, ran, rule_p = row.proposal or {}, row.executed or {}, row.rule_proposal or {}

    # 1. what happened: the exercise, the step, the try, the server's verdict, the help so far
    answers = [f for f in facts if f.seq <= cut and f.kind in ANSWERS
               and (row.kind != "in_item" or f.instance_id == row.instance_id)]
    last = answers[-1] if answers else None
    lp = (last.payload or {}) if last is not None else {}
    sm = (catalog.target_map(lp.get("item_key"), lp.get("target"), step=lp.get("step"))
          if lp.get("item_key") and lp.get("target") else None)
    happened = {
        "run": run.id, "objective": run.objective, "revision": row.base_revision, "cut": cut,
        "exercise": titles.get(row.instance_id) if row.instance_id else None,
        "item_key": inst.item_key if inst is not None else lp.get("item_key"),
        "purpose": inst.purpose if inst is not None else None,
        "bank": inst.bank_version if inst is not None else None,
        "step": _step(lp.get("target")).lstrip(", ") or None, "family": sm.family if sm else None,
        "skill": sm.kc if sm else None, "attempt": lp.get("attempt_index"),
        "answer": lp.get("choice_text") or lp.get("choice"),
        "outcome": lp.get("outcome"), "outcome_says": OUTCOME.get(lp.get("outcome")) if lp else None,
        "help_before": _help_history(facts, row.instance_id or (last.instance_id if last is not None else None), cut),
    }

    # 2. why this move
    trace = row.trace or {}
    aliases = trace.get("aliases") or {}
    cited = []
    skill_rows = {s["id"]: s["name"] for s in (row.input or {}).get("skills") or [] if isinstance(s, dict) and s.get("id")}
    for a in (prop.get("evidence_ids") or []):
        if a in skill_rows:                                       # what comes next: a row about one skill
            cited.append({"alias": a, "ref": a, "in_context": True, "says": f"what was known about {skill_rows[a]}"})
            continue
        ref = aliases.get(a, a if a in (trace.get("included_ids") or []) else None)
        cited.append({"alias": a, "ref": ref, "in_context": ref is not None, "says": _ref_words(db, ref, titles)})
    inp = row.input or {}
    why = {
        "assigned_policy": run.assigned_policy, "policy_version": run.policy_version, "mode": row.mode,
        "trigger": row.trigger, "decided_by": row.executor,
        "eligible_actions": list(inp.get("allowed_actions") or inp.get("allowed_decisions") or []),
        "options": [o["id"] for o in options],
        "hypotheses": guesses,
        "cited": cited,
        "strategy": prop.get("strategy") or ran.get("strategy"),
        "diagnosis": prop.get("diagnosis"),
        "rationale": prop.get("reason") or ran.get("reason") or rule_p.get("reason"),
        "expected": ((ran.get("basis") or {}).get("path") or {}).get("expect") or prop.get("expected_observation") or None,
    }

    # 3. what Mira did: proposed, rendered, seen; an offer taken or not; checked, fallback
    delivered = [f for f in mine if f.kind == "help_delivered"]
    help_ids = [f.payload.get("help_id") for f in delivered]
    for k in ("turn", "effect", "help"):
        hid = (rendered.get(k) or {}).get("help_id")
        if hid and hid not in help_ids:
            help_ids.append(hid)
    shown_ids = {f.payload.get("help_id") for f in facts if f.kind == "help_shown"}
    if help_ids:
        seen = "yes" if all(h in shown_ids for h in help_ids) else "not_confirmed"
    elif row.kind == "between" and rendered.get("instance"):
        seen = ("yes" if any(f.kind == "item_shown" and f.instance_id == rendered["instance"] for f in facts)
                else "not_confirmed")
    elif rendered:
        seen = "no_confirmation"
    else:
        seen = None
    offer = rendered.get("offer")
    taken = None
    if offer:
        taken = "no answer yet"
        for f in facts:
            if f.seq <= done_at or f.instance_id != on_id:
                continue
            if f.kind == "help_requested" and (f.payload or {}).get("offered"):
                taken = "accepted"
                break
            if f.kind == "help_declined":
                taken = "declined"
                break
            if f.kind in ANSWERS:
                taken = "not taken: they answered"
                break
    v = row.verdict or {}
    said = prop.get("delivery") if isinstance(prop.get("delivery"), dict) else None
    mira = {
        "proposed": ({"action": prop.get("action") or prop.get("decision"), "option": prop.get("candidate_id"),
                      "title": (said or {}).get("title") or None, "text": (said or {}).get("text") or None,
                      "question": (said or {}).get("question") or None} if prop else None),
        "rule_would": {"action": rule_p.get("action"), "rule": rule_p.get("rule")} if rule_p else None,
        "executed": {"action": (_next_card(row) or ran).get("for") or ran.get("action"), "option": ran.get("candidate") or ran.get("ref"),
                     "by": row.executor} if ran else None,
        "rendered": _turn_words(rendered) if rendered else None,
        "rendered_screen": rendered.get("screen"),
        "exercise_shown": titles.get(rendered.get("instance")) if row.kind == "between" else None,
        "help": [HELP_WORDS.get(f.payload.get("help_kind"), f.payload.get("help_kind")) for f in delivered],
        "seen": seen, "seen_says": SEEN_WORDS.get(seen) if seen else None,
        "offer": offer, "offer_taken": taken,
        "checked": None if not v else ("allowed" if v.get("ok") else "refused"),
        "refused_because": v.get("reason") if v and not v.get("ok") else None,
        "fallback": row.fallback_reason,
    }

    # 4. did it help: the next move, the next answer on the same exercise, its class,
    #    the time it took, the help after, the episode's later exercises (unknown until known)
    later = [f for f in facts if f.seq > done_at]
    nxt = next((f for f in later if f.kind in STUDENT_FACTS), None)
    nxt_answer = next((f for f in later if f.kind in ANSWERS and on_id and f.instance_id == on_id), None)
    cls = why_not = None
    if nxt_answer is not None:
        read = next((r for r in answers_now(db, row.user_id, row.module_id, row.scope) if r.event_id == nxt_answer.id), None)
        if read is not None:
            cls, why_not = read.classification, read.exclusion_reason
    closed = next((f for f in later if f.kind == "item_closed" and on_id and f.instance_id == on_id), None)
    until = closed.seq if closed is not None else (later[-1].seq if later else done_at)
    help_after = [f for f in later if f.kind == "help_delivered" and f.instance_id == on_id and f.seq <= until]
    asked_after = [f for f in later if f.kind == "help_requested" and f.instance_id == on_id and f.seq <= until]
    typed_after = [f for f in later if f.kind == "question_asked" and f.instance_id == on_id and f.seq <= until]
    ep = None
    if on_id:
        ep = db.execute(select(LearningEpisode).where(LearningEpisode.instance_id == on_id)
                        .order_by(LearningEpisode.opened_seq.desc())).scalars().first()
    follow = [{"kind": x.get("kind"), "says": CLASS_WORDS.get(x.get("class"), x.get("class")),
               "exercise": x.get("item_key"), "independent": x.get("class") == "independent_correct"}
              for x in ((ep.followups or []) if ep is not None else [])]
    start = row.resolved_at or row.created_at
    effect = {
        "next_move": fact_words(nxt, {**titles, **_titles(db, [nxt.instance_id])}) if nxt is not None else None,
        "next_answer": OUTCOME.get((nxt_answer.payload or {}).get("outcome")) if nxt_answer is not None else None,
        "next_answer_class": class_words(cls, why_not),
        "seconds_to_next_answer": _when(start, nxt_answer.occurred_at) if nxt_answer is not None else None,
        "exercise_closed": (closed.payload or {}).get("how") if closed is not None else None,
        "help_after": len(help_after), "asked_after": len(asked_after), "questions_after": len(typed_after),
        "episode": ({"status": ep.status, "recurred": bool(ep.recurred)} if ep is not None else None),
        "later": follow,
        "later_independent": (any(x["independent"] and x["kind"] == "transfer" for x in follow) if follow else None),
        "unknown": [k for k, val in (("next answer", nxt_answer), ("the exercise's end", closed),
                                     ("a later exercise of the same kind", follow or None)) if val is None],
    }

    # 5. the audit (the bank: that of the exercise it put on screen, else of the one it was inside)
    calls = 1 if row.model else 0
    shown_now = db.get(TeachingInstance, on_id) if on_id and row.kind == "between" else None
    asked_from = shown_now or inst
    audit = {
        "source": decisions.source_of(row), "source_says": SOURCE_WORDS.get(decisions.source_of(row)),
        "status": row.status, "versions": dict(row.versions or {}), "policy_version": run.policy_version,
        "rubric": assessment.RUBRIC_VERSION,
        "bank": asked_from.bank_version if asked_from is not None else tasks.BANK_VERSION,
        "created_at": row.created_at.isoformat() if row.created_at else None,
        "resolved_at": row.resolved_at.isoformat() if row.resolved_at else None,
        "latency_ms": row.latency_ms, "provider_calls": calls, "model": row.model, "client": row.client,
        "tokens": cost.tokens(row.usage) if row.usage else None,
        "cost": cost.estimate(row.model, row.usage, client=row.client),
        "error": row.error, "fallback": row.fallback_reason,
    }
    return {"happened": happened, "why": why, "mira": mira, "effect": effect, "audit": audit}


def _cases(subject: str) -> dict:
    """An operation's special cases, by id -> the rubric's words."""
    if not subject.startswith("op:"):
        return {}
    spec = (assessment.rubric().get("operations") or {}).get(subject[3:]) or {}
    return {c["id"]: c.get("say", c["id"]) for c in spec.get("boundary_cases") or []}


def student_summary(db: Session, user_id: str, *, module_id: str = "singly", scope: str = DEFAULT_SCOPE) -> dict:
    prog = assessment.progress(db, user_id, module_id=module_id, scope=scope)
    cur = assessment.current(db, user_id, module_id=module_id, scope=scope)
    js = cur["judgements"]
    latest, gaps = [], []
    for group in ("scopes", "operations", "skills"):
        for s in prog[group]:
            j = js.get(s["id"]) or {}
            missing = j.get("missing") or []
            cases = _cases(s["id"])
            bank = [need_words(m, cases=cases) for m in missing if m.get("code") == "insufficient_bank"]
            if bank:
                gaps.append({"id": s["id"], "name": s["name"], "says": list(dict.fromkeys(bank))})
            if s["status"] == "unknown":
                continue
            latest.append({"id": s["id"], "name": s["name"], "kind": group[:-1], "result": s["status"],
                           "result_says": RESULT_WORDS.get(s["status"], s["status"]),
                           "still_needed": list(dict.fromkeys(need_words(m, cases=cases) for m in missing
                                                              if m.get("code") != "insufficient_bank")),
                           "codes": [m["code"] for m in missing], "checked_on": s.get("checked_on"),
                           "later_check": (s.get("later_check") or {}).get("says")})
    profile = db.execute(select(LearnerProfile).where(LearnerProfile.user_id == user_id,
                                                      LearnerProfile.module_id == module_id,
                                                      LearnerProfile.scope == scope)).scalar_one_or_none()
    ms = []
    for mid, v in sorted(((profile.misconception_states or {}) if profile else {}).items()):
        status = (v or {}).get("status")
        if status in (None, "unknown", "not_seen"):          # never shown (offered and avoided is no news)
            continue
        m = mc.CATALOG.get(mid)
        ms.append({"id": mid, "belief": m.belief if m is not None else mid, "status": status,
                   "status_says": M_WORDS.get(status, status),
                   "picks": len((v or {}).get("support") or []),
                   "counters": projection.counters(v)})
    episodes = {"open": 0, "resolved": 0, "unresolved": 0, "interrupted": 0}
    for status, in db.execute(select(LearningEpisode.status).where(LearningEpisode.user_id == user_id,
                                                                   LearningEpisode.module_id == module_id,
                                                                   LearningEpisode.scope == scope)).all():
        episodes[status] = episodes.get(status, 0) + 1
    return {"as_of": prog["as_of"], "latest": latest, "gaps": gaps, "misconceptions": ms, "episodes": episodes,
            "practice": prog["practice"]}
