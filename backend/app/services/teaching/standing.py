"""Where a learner stands, in the same words on every page (TA6.6), for both groups.

Four things that are never one another:
  done      the course's own record: the whole operation in order without a mistake. Help is fine
  checked   the rubric's word (assessment.py, `verified`): right on one's own, in new questions of
            different kinds. For an operation: every step, its smallest lists and the whole
  later     a check a week or more after that, on one's own again (`retention`)
  now       what the answers in lessons say about a skill up to today (`NOW`)
No page says "mastered". Being done never reads as being checked, and nothing here is counted:
`now` puts a judgement and a tally that others made into words.

`since` is the comparison on the learning profile: what the first questions said, which never
changes (only an answer we have to take out does), beside what the lessons say today. A topic
that rests on more than one skill has the words of the weakest of them.

The words are drafts, in the teacher's sheet (teaching_tool.py lines).
"""
from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence

from . import assessment, next_rules, placement_report
from .tally import WAYS

VERSION = "sd2"             # sd2: says how an answer came right, and only when one did
WEAK = ("needs_practice", "worth_checking")
# A skill now, the weakest first: a topic of several skills is as far as its weakest one.
NOW = ("none", "open", "practising", "again", "some", "checked")

LABEL = {"none": "Not practised yet", "open": "To try again", "practising": "Practising", "some": "Some right on your own",
         "checked": "Checked", "again": "Worth another look"}
SAY = {
    "none": "Nothing in your lessons shows this yet.",
    "open": "It went wrong in a lesson. A new question will show how it goes now.",
    "open:wrong": "It has not come right yet. You can try again, and a hint is there if you want one.",
    "open:since": "It went wrong in a lesson, then you got it right {how}. A new question will show how it goes now.",
    "practising": "You got it right {how}. A new one on your own comes next.",
    "practising:short": "You have practised it in short questions. Those are practice only. A few new questions without hints will check it.",
    "some": "Right on your own in part of the exercises. New questions of other kinds will check the rest.",
    "some:few": "Right on your own. We have too few different questions to check it fully. That is about our questions, not your answers.",
    "checked": "Right on your own, in new questions of different kinds.",
    "checked:missed": "It was right on your own in new questions of different kinds. It went wrong in another exercise since, so the lessons come back to it.",
    "again:missed": "It was checked, and went wrong since. A few new questions will show how it goes now.",
    "again:old": "It was checked a while ago. One new question shows whether it is still there.",
    "again:corrected": "It was checked, but one of our questions had a mistake in it, so that answer does not count any more. "
                       "It was not your mistake, and the lessons come back to it.",
    "again:part": "It was checked before. A new question will show how it goes now.",
}
# {how}: the ways it came right since the last wrong answer (tally.WAYS)
HOW = {"own": "on your own", "help": "with help", "retry": "after another try", "again": "on a question you had seen before",
       "told": "soon after it was explained"}
LATER = {"not_due": "From {day}: one new question", "due": "Time for it now", "retained": "Still right on your own on {day}"}
OPERATION = {
    "done": "You put the whole operation in order without a mistake, so {title} is done.",
    "unit": "Every operation in “{unit}” is done now.",
    "checked": "{it} is checked too: every part was right on your own.",
    "unchecked": "{it} is not checked yet. For that, every part has to be right on your own in a new question.",
    "checked_now": "{names} is checked now: every part was right on your own.",
    "checked_now:many": "{names} are checked now: every part was right on your own.",
    "still_unchecked": "{names} is not checked yet: another part has to be right on your own too.",
}
SINCE = {
    "title": "Then and now", "rows": "What was not clear yet at the start", "no_rows": "What has changed since",
    "start": "At the start", "now": "Now", "later": "Later review", "better": {"checked": "Improved", "some": "On the way"},
    "text": {"one": "At the start, one topic was not clear yet.", "many": "At the start, {n} topics were not clear yet.",
             "zero": "At the start, no topic clearly needed work."},
    "checked": {"one": "One of them is checked now.", "many": "{n} of them are checked now.", "all": "All {n} are checked now.",
                "only": "It is checked now."},
    "some": {"one": "One more was right on your own.", "many": "{n} more were right on your own."},
    "some_first": {"one": "One of them was right on your own since.", "many": "{n} of them were right on your own since.",
                   "all": "All {n} were right on your own since.", "only": "It was right on your own since."},
    "retained": {"one": "One was still right in a later review.", "many": "{n} were still right in a later review.",
                 "only": "It was still right in a later review."},
    "nothing_yet": "You are working on it. It is checked when new questions of different kinds go well without a hint.",
    "also": "Also worth another look", "also_checked": "Also checked since then: {names}.",
    "baseline": "What your first answers showed", "baseline_note": "This part stays as it was. It is where you started.",
}


def texts() -> list[tuple[str, str, str]]:
    """Every line above for the teacher's sheet: (where, key, text)."""
    out = [("How far a skill is", f"standing:label:{k}", t) for k, t in LABEL.items()]
    out += [("How far a skill is", f"standing:say:{k}", t) for k, t in SAY.items()]
    out += [("How far a skill is", f"standing:how:{k}", t) for k, t in HOW.items()]
    out += [("The later review", f"standing:later:{k}", t) for k, t in LATER.items()]
    out += [("After an operation is done", f"standing:operation:{k}", t) for k, t in OPERATION.items()]
    for k, t in SINCE.items():
        out += [("The learning profile: then and now", f"standing:since:{k}" + (f":{n}" if n else ""), x)
                for n, x in (t.items() if isinstance(t, dict) else ((None, t),))]
    return out


# ── one skill ──────────────────────────────────────────────────────────────────

_MISSED = {"need_after_failure", "need_cross_context", "need_targeted_counterevidence"}


def now(judgement: Mapping, tally: Mapping | None, *, short: bool = False, missed: bool = False, corrected: bool = False) -> tuple[str, str]:
    """(one of NOW, its sentence's key) for a skill, from its judgement (assessment.judge_skill) and
    what its answers in lessons add up to (tally.py). `short`: practised in Unit 1's short
    questions, which say nothing about a skill. No sentence says an answer was right when none was,
    and `say` names the way it came right. When a check does not hold any more: `missed`, it went
    wrong after it, `corrected`, an answer to a question about it was taken out. Our own mistake is
    only named when there was one."""
    result, codes = judgement.get("result"), set(judgement.get("codes") or ())
    if result == "verified":                              # a miss the rubric does not count (with help, or seen before) is told, and is in the plan
        slip = ((tally or {}).get("open") or {}).get("missed") or {}
        return "checked", "checked:missed" if slip.get("n") else "checked"
    if result == "needs_check":
        old = "recheck_due" in codes
        return "again", ("again:missed" if missed and (codes & _MISSED or not old) else "again:old" if old else
                         "again:corrected" if corrected else "again:part")
    t = tally or {}
    if not t.get("answers"):
        return ("practising", "practising:short") if short else ("none", "none")
    if not t["ever"]:                                     # wrong answers only, in whatever way
        return "open", "open:wrong"
    since = next((m for m in judgement.get("missing") or () if m["code"] == "need_after_failure"), None)
    if since is not None and not since.get("have"):       # missed, and nothing since that counts against it
        return "open", "open:since" if t["came"] else "open"
    if result == "provisional" or "own" in t["came"]:
        return "some", "some:few" if "insufficient_bank" in codes else "some"
    return ("practising", "practising") if t["came"] else ("open", "open")


def say(key: str, tally: Mapping | None) -> str:
    """The sentence of `now`, with the ways it came right since the last wrong answer."""
    ways = [HOW[w] for w in WAYS if w in ((tally or {}).get("came") or ())]
    return SAY[key].format(how=" and ".join(([", ".join(ways[:-1])] if ways[1:] else []) + ways[-1:]))


def later(judgement: Mapping, day) -> dict | None:
    """The later review of a checked skill: {code, label}. `day`: a time as the reader's own day."""
    r = judgement.get("retention") or {}
    if judgement.get("result") != "verified" or r.get("status") not in LATER:
        return None
    at = r.get("retained_at") if r["status"] == "retained" else r.get("due_at")
    return {"code": r["status"], "label": LATER[r["status"]].format(day=day(at))}


# ── then and now ───────────────────────────────────────────────────────────────

def _count(entry: Mapping, n: int, of: int = 2) -> str:
    key = "only" if of == 1 and "only" in entry else "one" if n == 1 else "all" if n == of and "all" in entry else "many"
    return entry[key].format(n=placement_report.number_word(n))


def _cap(text: str) -> str:
    return text[:1].upper() + text[1:]


def _said(rows: list[dict]) -> str:
    """The comparison in a few sentences, counted from its rows."""
    n = len(rows)
    checked = sum(r["now"]["code"] == "checked" for r in rows)
    some = sum(r["now"]["code"] == "some" for r in rows)
    kept = sum((r["later"] or {}).get("code") == "retained" for r in rows)
    out = [SINCE["text"]["zero"] if not n else _count(SINCE["text"], n, 0)]
    if checked:
        out.append(_count(SINCE["checked"], checked, n))
    if some:
        out.append(_count(SINCE["some"] if checked else SINCE["some_first"], some, n))
    if kept:
        out.append(_count(SINCE["retained"], kept, n))
    if n and not checked and not some:
        out.append(SINCE["nothing_yet"])
    return " ".join(_cap(x) for x in out)


def rests_on(words: Mapping, skill: str) -> tuple[str, ...]:
    """The skills a topic of the first questions stands for: itself, unless the words name several."""
    return tuple(words["skills"][skill].get("skills") or (skill,))


def since(found, current: Mapping, *, day, short: Iterable[str] = (), checked_at: Mapping[str, int] | None = None,
          corrected: Iterable[str] = ()) -> dict | None:
    """The comparison for the profile, or None while nothing was answered in a lesson yet. `found`:
    the first questions' answers that count (placement_report.Found). `current`: assessment.current.
    `day`: a time as the reader's own day. `checked_at`: assessment.last_verified. `corrected`: the
    skills a withdrawn question asked about."""
    tallies, judged, short, corrected = current["pstate"]["whole"]["skills"], current["judgements"], set(short), set(corrected)
    if not short and not any((t or {}).get("answers") for t in tallies.values()):
        return None
    w = found.words
    title = {g["key"]: g["title"] for g in w["groups"]}
    at = {x["id"]: x["seq"] for x in (current.get("ledger") or {}).get("rows") or ()}

    def missed(kc: str) -> bool:
        """Did it go wrong after its last check?"""
        j = judged.get(kc) or {}
        times = [at.get((j.get("coverage") or {}).get("failure")), *(m.get("after") for m in j.get("missing") or ())]
        return max((x for x in times if x is not None), default=0) > (checked_at or {}).get(kc, 0)
    codes = {kc: now(judged.get(kc) or {}, tallies.get(kc), short=kc in short, missed=missed(kc), corrected=kc in corrected) for kc in w["skills"]}

    def row(skill: str) -> dict:
        kcs = rests_on(w, skill)
        code, key, kc = min(((*codes[kc], kc) for kc in kcs), key=lambda c: NOW.index(c[0]))
        reviews = [later(judged.get(kc) or {}, day) for kc in kcs]
        group = (found.table.get(skill) or {}).get("group") or "not_assessed"
        first = {"due": 0, "not_due": 1, "retained": 2}
        return {"name": w["skills"][skill]["name"], "start": {"code": group, "label": title[group]},
                "now": {"code": code, "label": LABEL[code], "text": say(key, tallies.get(kc))},
                "later": min(reviews, key=lambda r: first[r["code"]]) if all(reviews) else None,
                "improved": code == "checked", "better": SINCE["better"].get(code)}
    order = placement_report.ordered(found)
    weak = [s for s in order if (c := found.table.get(s)) and c["group"] in WEAK
            and (c["group"] == "needs_practice" or c.get("wrong", 0) + c.get("unsure", 0))]
    rows = [row(s) for s in sorted(weak, key=lambda s: WEAK.index(found.table[s]["group"]))]
    others = [row(s) for s in order if s not in weak]
    checked = [r["name"] for r in others if r["now"]["code"] == "checked"]
    return {"version": VERSION, "title": SINCE["title"], "text": _said(rows), "heading": SINCE["rows" if rows else "no_rows"],
            "columns": {k: SINCE[k] for k in ("start", "now", "later")}, "rows": rows,
            "also": {"title": SINCE["also"], "rows": also} if (also := [r for r in others if r["now"]["code"] in ("again", "open")]) else None,
            "checked": SINCE["also_checked"].format(names=", ".join(checked)) if checked else None,
            "baseline": {"title": SINCE["baseline"], "note": SINCE["baseline_note"]},
            "codes": {s: row(s)["now"]["code"] for s in order}}


def short_practice(done: Mapping[str, str]) -> set[str]:
    """The skills whose short questions of Unit 1 were done (next_record: item key -> how it went)."""
    return {kc for kc, keys in next_rules.load()["foundations"].items() if any(done.get(k) not in (None, "skipped") for k in keys)}


def operation_done(op_title: str, judgement: Mapping | None, *, unit: str | None = None) -> str:
    """What is said when an operation is done: that, and whether it is checked. `unit`: the unit that
    is done with it."""
    checked = (judgement or {}).get("result") == "verified"
    said = [OPERATION["done"].format(title=op_title), *([OPERATION["unit"].format(unit=unit)] if unit else []),
            OPERATION["checked" if checked else "unchecked"].format(it=op_title if unit else "It")]
    return " ".join(said)


def after_a_check(new: Sequence[str], left: str | None) -> str | None:
    """What a right answer in a check did for an operation that is done. `new`: the titles that are
    checked since this answer, `left`: the one the check was about, when it is still not."""
    if new:
        names = new[0] if len(new) == 1 else f"{', '.join(new[:-1])} and {new[-1]}"
        return OPERATION["checked_now" if len(new) == 1 else "checked_now:many"].format(names=names)
    return OPERATION["still_unchecked"].format(names=left) if left else None


assert set(LABEL) == set(NOW) and set(HOW) == set(WAYS) and set(assessment.SAY_RETENTION) == set(LATER)
__all__ = ["VERSION", "now", "say", "later", "since", "short_practice", "operation_done", "after_a_check", "texts"]
