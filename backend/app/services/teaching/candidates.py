"""What a decision may choose from (doc 7.2), built from the catalog and the
student's own record, never by a model.

Between items: one card per servable item (the lab's reviewed tasks, the authored
game questions, never a generated one), with what it measures (skills, families,
facet), whether the student has seen it (exposure: a seen item is never an
independent check again), and the purposes it may be served for. Filtered out:
a reserved item (rubric `reserved`) unless a retention check of its skill is due;
a diagnostic already answered; an item with no purpose left.

Inside an item: the teaching resources this step can use now (section 7's
branches for the tail scenario, the step hint and the video library for the
game's questions), each with the action that delivers it. A resource that shows
the answer (the finished program) is only listed once the student was wrong again
after help, and the guards check that again.

Hypotheses: the misconception ids the student's picks were tagged with by
execution, plus slip / other / insufficient_evidence (doc 7.2 point 2).
"""
from __future__ import annotations

from dataclasses import dataclass, field

from .. import curriculum
from ..adaptive_lessons import TASKS as LAB_TASKS
from ..concept_graph import OP_CONCEPTS
from ..static_questions import TEMPLATES
from . import assessment, catalog, check_bank, placement_bank, tasks, unit_bank
from .actions import HYPOTHESIS_EXTRA

VERSION = "cand1"
SESSION_LEN = 5            # items the rule plans for one sitting (teaching side steps not counted)
SESSION_MAX = 8            # the agent may go on up to this many
SHORTLIST = 8              # cards the planner sees (memory.LIMITS["candidates"])
TYPES = ("fill_blank", "find_bug", "ordering")
TYPE_NAME = {"fill_blank": "fill in the blank", "find_bug": "find and fix the bug", "ordering": "put the lines in order"}

LAB_PRACTICE = ("tail", "move", "pair", "guard", "walk", "loopBug", "find", "fix", "order")
LAB_TRANSFER = ("unlink", "front", "unlink2")
LAB_DIAGNOSE = ("D1", "D2", "D3", "D4")
EPISODE_ITEM = "lab:tail"          # the item section 7's branches are written for


@dataclass
class Snapshot:
    """What the candidate filters read: the projection's exposures, the plan items
    this student closed in this scope (oldest first), what this run finished,
    skills whose retention check is due, misconceptions still unresolved."""
    exposures: dict = field(default_factory=dict)
    closed: list = field(default_factory=list)          # {item_key, op, qtype, purpose, perfect, how, at, withdrawn}
    run_items: list = field(default_factory=list)
    retention_due: tuple = ()
    unresolved: tuple = ()


def _seen(exposures: dict, prefix: str) -> bool:
    return any((k == prefix or k.startswith(prefix + ":")) and (v.get("issued") or v.get("attempts"))
               for k, v in exposures.items())


def _bank_by_item() -> dict[str, dict]:
    out: dict[str, dict] = {}
    for e in assessment.bank():
        c = out.setdefault(e["item_key"], {"skills": set(), "families": set(), "facet": e["facet"], "offers": set()})
        c["skills"].add(e["kc"])
        c["families"].add(e["family"])
        c["offers"].update(e["mids"])
    return out


def _lab_card(key: str) -> dict:
    sm = catalog.target_map(f"lab:{key}", "pick")
    t = LAB_TASKS[key]
    return {"item_key": f"lab:{key}", "title": t.title, "type": "lab", "operation": t.operation or None,
            "skills": [sm.kc] if sm else [], "families": [sm.family] if sm else [],
            "facet": assessment.facet_of(f"lab:{key}"), "offers": sorted({m for ms in tasks._lab_tags(key).values()
                                                                         for m in ms})}


def card_id(item_key: str) -> str:
    return "cand-" + item_key.replace(":", "-")


def title_of(item_key: str | None) -> str | None:
    """An item's title as the student saw it (for the teacher's words, never a key)."""
    if not item_key:
        return None
    parts = item_key.split(":")
    if parts[0] == "lab" and len(parts) == 2 and parts[1] in LAB_TASKS:
        return LAB_TASKS[parts[1]].title
    if parts[0] == "ta" and len(parts) == 2:
        from .items import ITEMS
        return (ITEMS.get(parts[1]) or {}).get("title") or item_key
    if placement_bank.is_own(item_key):
        return next((placement_bank.items(v)[item_key]["task"]["title"] for v in placement_bank.FILES
                     if item_key in placement_bank.items(v)), item_key)
    if unit_bank.known(item_key):
        return unit_bank.title(item_key)
    if check_bank.known(item_key):
        return check_bank.title(item_key)
    if parts[0] == "op" and len(parts) == 3 and parts[1] in TEMPLATES:
        return f"{TEMPLATES[parts[1]]['title']}: {TYPE_NAME.get(parts[2], parts[2])}"
    return item_key


def between(snap: Snapshot) -> list[dict]:
    """Every eligible item card, in curriculum order (unit, operation, type; then
    the lab's tasks)."""
    bank = _bank_by_item()
    reserved = set((assessment.rubric().get("reserved") or {}))
    practised_ops = {c["op"] for c in snap.closed if c.get("op")}
    cards: list[dict] = []

    for op in curriculum.ALL_UNIT_OPS:
        if op not in TEMPLATES:
            continue
        for qtype in TYPES:
            key = f"op:{op}:{qtype}"
            b = bank.get(key) or {"skills": set(), "families": set(), "facet": None, "offers": set()}
            seen = _seen(snap.exposures, f"{op}:{qtype}")
            purposes = ["practice"]
            if op in practised_ops:
                purposes.append("review")
            if not seen:
                purposes += ["transfer", "challenge"]
            cards.append({"item_key": key, "title": f"{TEMPLATES[op]['title']}: {TYPE_NAME[qtype]}", "type": qtype,
                          "operation": op, "skills": sorted(b["skills"]), "families": sorted(b["families"]),
                          "facet": b["facet"], "offers": sorted(b["offers"]), "seen": seen,
                          "independent_ok": not seen, "reserved": False, "purposes": purposes})

    for key in LAB_PRACTICE + LAB_TRANSFER + LAB_DIAGNOSE:
        item_key = f"lab:{key}"
        seen = _seen(snap.exposures, item_key)
        c = _lab_card(key)
        if item_key in reserved:
            due = set(c["skills"]) & set(snap.retention_due)
            purposes = ["assess"] if due and not seen else []
        elif key in LAB_DIAGNOSE:
            purposes = [] if seen else ["diagnose"]
        elif key in LAB_TRANSFER:
            purposes = ["practice"] + ([] if seen else ["transfer"])
        else:
            purposes = ["practice"]
        if not purposes:
            continue
        cards.append(dict(c, seen=seen, independent_ok=not seen, reserved=item_key in reserved, purposes=purposes))

    for c in cards:
        c["id"] = card_id(c["item_key"])
    return cards


def shortlist(cards: list[dict], snap: Snapshot, keep: tuple[str, ...] = (), k: int = SHORTLIST) -> list[dict]:
    """At most k cards for the planner: the rule's own choice first (the model can
    always pick it), then the same operation's next forms, counters for unresolved
    misconceptions, transfer checks on another operation of the same skills, a
    review, a diagnostic for a student with no record, then curriculum order."""
    by_id = {c["id"]: c for c in cards}
    picked: list[str] = [i for i in keep if i in by_id]
    last = snap.closed[-1] if snap.closed else None
    last_skills = set()
    if last:
        last_skills = set((next((c for c in cards if c["item_key"] == last["item_key"]), {}) or {}).get("skills") or [])

    def add(pred):
        for c in cards:
            if len(picked) >= k:
                return
            if c["id"] not in picked and pred(c):
                picked.append(c["id"])
                return

    if last and last.get("op"):
        add(lambda c: c.get("operation") == last["op"] and not c["seen"] and c["type"] != "lab")
    for m in snap.unresolved:
        add(lambda c, m=m: m in c["offers"] and not c["seen"])
    add(lambda c: "transfer" in c["purposes"] and set(c["skills"]) & last_skills
        and c.get("operation") != (last or {}).get("op"))
    add(lambda c: "review" in c["purposes"])
    if not snap.closed:
        add(lambda c: "diagnose" in c["purposes"])
    add(lambda c: "assess" in c["purposes"])
    for c in cards:
        if len(picked) >= k:
            break
        if c["id"] not in picked and not c["seen"]:
            picked.append(c["id"])
    for c in cards:
        if len(picked) >= k:
            break
        if c["id"] not in picked:
            picked.append(c["id"])
    return [by_id[i] for i in picked]


def public(c: dict) -> dict:
    """A card as the planner sees it (no build parameters, no item internals)."""
    return {k: c[k] for k in ("id", "title", "type", "operation", "skills", "families", "facet", "seen",
                              "independent_ok", "purposes", "offers") if k in c}


# ── inside an item ─────────────────────────────────────────────────────────────

# id -> (action, ref, what it is, in words for the planner and the teacher view)
RESOURCES = {
    "res-q1": ("ask", "lab:Q1", "A prediction on a new list (9, 17, 26): just after creating 32, where does 26.next lead?"),
    "res-q2": ("ask", "lab:Q2", "The same new list: after the student's own assignment runs, where does 26.next lead?"),
    "res-onenode": ("ask", "lab:oneNode", "A smaller list (one node and the new one): change one arrow so a walk reaches 69."),
    "res-edgename": ("ask", "lab:edgeName", "Name, in code, the arrow that has to change."),
    "res-demo-create": ("demonstrate", "lab:createDemo", "On the original list: what creating the node changes, and what it does not."),
    "res-demo-move": ("demonstrate", "lab:moveDemo", "On the original list: run the student's line (curr moves; the arrow on 65 does not)."),
    "res-demo-head": ("demonstrate", "lab:headMoveDemo", "On the original list: what moving head does to the list."),
    "res-demo-linked": ("demonstrate", "lab:linked", "The finished program, run (this shows the answer)."),
    "res-repair": ("repair", "lab:repair", "Back on the original list: change one arrow on the diagram so the walk reaches 69."),
    "res-hint": ("explain", "hint", "A short question that points at this step (it never names the answer)."),
}
REVEALS = frozenset({"res-demo-linked"})
VIDEO_PREFIX = "res-video-"


def video_resources(operation: str | None) -> dict[str, tuple]:
    out = {}
    for concept in OP_CONCEPTS.get(operation or "", ()):
        out[VIDEO_PREFIX + concept] = ("video", f"video:{concept}", f"A short video about {concept.replace('_', ' ')}.")
    return out


def resource(rid: str, operation: str | None = None) -> tuple | None:
    if rid in RESOURCES:
        return RESOURCES[rid]
    if rid and rid.startswith(VIDEO_PREFIX):                 # any concept in the library, whatever the operation
        concept = rid[len(VIDEO_PREFIX):]
        return video_resources(operation).get(rid) or ("video", f"video:{concept}",
                                                        f"A short video about {concept.replace('_', ' ')}.")
    return None


@dataclass
class ItemSituation:
    """What the in-item resources depend on (read from the run state)."""
    parent_key: str                    # the student's own item (lab:tail, op:...)
    operation: str | None
    trigger: str
    member: str | None = None          # the side item just answered (lab:Q1 ...), if any
    member_choice: str | None = None   # what was picked on it (lab id: d / null / unsure)
    outcome: str | None = None         # its outcome (a guided side task)
    choice: str | None = None          # the parent's last wrong pick (lab id: curr / head)
    wrong_on_step: int = 0             # wrong answers on the parent's open step
    help_purpose: bool = True          # the parent allows help (practice / review)
    declined: bool = False             # "I'll fix it myself" (until they ask for a step)
    accepted: bool = False             # the student took teaching in this episode (an offer, a step)
    asked: int = 0                     # predictions asked in this episode
    q1: str | None = None
    helped: tuple = ()                 # resource refs delivered in this episode
    after_help: int = 0                # wrong answers on the parent after help in this episode
    member_wrong: int = 0              # wrong answers on the side task on screen
    last_demo: str | None = None       # the demo just watched (demo_done)


def in_item(s: ItemSituation) -> list[dict]:
    """The resources this step may use now, as cards {id, action, ref, title}. On the
    tail scenario they follow section 7's branches (the rule's own choice is always
    one of them); elsewhere the step hint, and the video library after two wrong
    answers on one step."""
    ids: list[str] = []
    tail = s.parent_key == EPISODE_ITEM
    if s.trigger == "wrong_answer" and s.help_purpose and not s.declined:
        if tail:
            if s.after_help >= 1:
                ids += ["res-edgename", "res-onenode"] + (["res-demo-linked"] if s.after_help >= 2 else [])
            else:
                if s.choice == "head":
                    ids.append("res-demo-head")
                if s.asked == 0:
                    ids.append("res-q1")
                if s.choice != "head":
                    ids.append("res-demo-move")
                ids.append("res-onenode")
            ids.append("res-hint")
        else:
            ids.append("res-hint")
            if s.wrong_on_step >= 2:
                ids += list(video_resources(s.operation))
    elif s.trigger == "probe_answered" and tail:
        if s.member == "lab:Q1":
            ids += ["res-demo-create", "res-onenode"] + (["res-q2"] if s.member_choice != "unsure" else [])
        else:
            ids += ["res-demo-move", "res-onenode"]
    elif s.trigger == "demo_done" and tail:
        ids += ["res-repair", "res-onenode"]
    elif s.trigger == "guided_answered" and tail:
        if s.outcome != "correct":
            if s.member_wrong >= 2 or s.after_help >= 2:
                ids.append("res-demo-linked")
            ids.append("res-demo-move")
        else:
            ids.append("res-edgename")
    out = []
    for rid in dict.fromkeys(ids):
        r = resource(rid, s.operation)
        if r is None or r[1] in s.helped and r[0] != "explain":
            continue                                   # a demo or question already used is not repeated
        out.append({"id": rid, "action": r[0], "ref": r[1], "title": r[2], "reveals_answer": rid in REVEALS})
    return out


def hypotheses(tags: list[str] | tuple = (), unresolved: tuple = ()) -> list[str]:
    """The hypotheses a decision may name: the catalog ids execution tagged on the
    student's picks (and those still unresolved), plus slip / other /
    insufficient_evidence."""
    known = set(catalog.load()["links"])
    ids = [m for m in list(tags) + list(unresolved) if m in known]
    return list(dict.fromkeys(ids)) + list(HYPOTHESIS_EXTRA)
