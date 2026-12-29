"""Who decides what comes next (doc 7.1): one Proposal shape for every policy.

ScriptPolicy   a fixed list (TA1; a challenge's plan): the items in order, then finish.
RulePolicy     the baseline (doc TA5 step 2), from the same eligible set the agent gets:
  between items  a student's first plan is the reviewed opening path (SCRIPT: the tail
                 scenario, its code, a find-the-bug, an ordering, a transfer); later plans
                 follow the old Game Master's selection, computed from this student's own
                 Tutor Agent record (never the course tables): units in order, the unit's
                 anchor alone until it passes fill-in cleanly, then the least recently
                 practised operation in play, each at its level (fill-in -> find-the-bug
                 -> ordering after clean passes), a detour after 3 items in a row with
                 mistakes, a review every 5th item; a due retention check first.
  inside an item the lab's section 7 branches on the tail scenario (offer a prediction on
                 a new list, then a demo of the step that differs, the change on the
                 diagram, back to their blank; wrong again after help: name the arrow,
                 then the finished program), and TA1's rule elsewhere (a hint offered
                 after two wrong answers on one step, unless declined).
The agent (decisions.py + planner.py) proposes from the same cards; when it fails or
its answer is refused, the rule's proposal runs (doc 8.4).
"""
from __future__ import annotations

from dataclasses import asdict, dataclass, field, fields

from .. import curriculum
from ..adaptive_lessons import TASKS as LAB_TASKS
from . import tasks
from .candidates import EPISODE_ITEM, SESSION_LEN, ItemSituation, Snapshot, card_id

POLICY_VERSION = "ta6.6-2026-12-28.27"  # bump when what a policy chooses, a teacher line or a help changes
                                        # .4: Group B teaches on lesson questions (contract v2, phase C)
                                        # .5: the first lesson's warm-up, the returning learner's line (phase D)
                                        # .6: the warm-up's last screen says how it ended (done / stopped / skipped)
                                        # .7: the warm-up picks up only its own answers (placement.VERSION place2)
                                        # .8: placement first (TA6.6 B, only with TUTOR_AGENT_PLACEMENT=first);
                                        #     a question typed on a first screen gets a reply (it failed before);
                                        #     a question found faulty chooses nothing for a route or a planner
                                        # .9: the learning map and the profile (TA6.6 C and D, only with their
                                        #     switches): a lesson in any unit, a question before work is closed
                                        # .10: a profile group says nothing about the learner when it is empty;
                                        #     what a page showed is on record from its receipt (receipts.py)
                                        # .11, .12: Mira's next steps (TA6.6 E to H, only with TUTOR_AGENT_PATH=on)
                                        # .15: what an operation still needs to be checked is asked for (check bank ck1,
                                        # rubric v2), a unit that is done leads to the next one, and "done" and
                                        # "checked" are said in the same words everywhere
                                        # .16: a whole exercise shows an operation only when no step of it was helped
                                        # with or explained in the last day (asm4, nx6), and the profile says how an
                                        # answer came right, never that one did when none did (sd2)
                                        # .17: Mira teaches first in Group B (tutoring t1): she answers what was asked, goes
                                        # on from what was said, puts a video of the library with it, and lets the whole
                                        # solution be opened after several tries. Group A is as it was
                                        # .13: what is open is counted over the whole record, not the last answers;
                                        #     a choice whose question was withdrawn since is dropped and made again

SCRIPT = ("lab:tail", "op:insertAtTail:fill_blank", "op:insertAtHead:find_bug",
          "op:insertAtTail:ordering", "lab:unlink")
TYPE_OF_RANK = {1: "fill_blank", 2: "find_bug", 3: "ordering"}
PURPOSE_ACTION = {"transfer": "transfer", "probe": "ask", "diagnose": "diagnose", "challenge": "challenge",
                  "assessment": "assess", "practice": "practice", "review": "review"}


LESSON_FIELDS = ("strategy", "diagnosis", "delivery")


@dataclass
class Proposal:
    action: str                      # actions.ACTIONS
    item_key: str | None = None      # between: the item to serve
    purpose: str | None = None
    rule: str = ""
    reason: str = ""
    basis: dict = field(default_factory=dict)
    target: str | None = None        # the misconception the item should offer (a counter)
    intra: int | None = None         # build exactly this form (a bug of this subtlety)
    seed: int | None = None          # ... or this blank set
    candidate: str | None = None     # the card or resource id it names
    ref: str | None = None           # in-item: the resource's ref (lab:Q1, hint, video:...)
    reason_code: str | None = None
    hypotheses: list = field(default_factory=list)
    evidence: list = field(default_factory=list)
    # a lesson question's move in Group B (contract v2): how it is meant and Mira's words
    strategy: str | None = None
    diagnosis: str | None = None
    delivery: dict | None = None

    def as_dict(self) -> dict:
        out = asdict(self)
        for k in LESSON_FIELDS:              # a record of any other decision keeps its shape
            if out.get(k) is None:
                out.pop(k, None)
        return out

    @classmethod
    def from_dict(cls, d: dict | None) -> Proposal | None:
        if not d:
            return None
        names = {f.name for f in fields(cls)}
        return cls(**{k: v for k, v in d.items() if k in names})


def entry_of(e) -> tuple[str, dict]:
    """A plan entry: an item key, or {item, purpose, target, intra, seed} (a challenge)."""
    return (e["item"], e) if isinstance(e, dict) else (e, {})


def purpose_of(item_key: str) -> str:
    source, a, _ = tasks.parse(item_key)
    if source == "lab":
        phase = LAB_TASKS[a].phase
        return {"diagnostic": "diagnose"}.get(phase, phase)
    return "practice"


def code_for(purpose: str, first: bool) -> str:
    """The reason code of a planned item (what "Why this task?" says)."""
    return ({"challenge": "transfer_check", "transfer": "transfer_check", "assessment": "retention_due",
             "diagnose": "diagnose_start", "review": "review_due"}.get(purpose)
            or ("start_scenario" if first else "practice_next"))


def script_next(state: dict) -> Proposal:
    """TA1: the plan's next entry by position, then finish."""
    step = state.get("step", 0)
    script = state.get("script") or list(SCRIPT)
    if step >= len(script):
        return Proposal("finish", rule="script_done", reason="Every planned item was offered.",
                        basis={"step": step}, reason_code="finish_plan")
    key, extra = entry_of(script[step])
    purpose = extra.get("purpose") or purpose_of(key)
    code = code_for(purpose, step == 0)
    return Proposal(PURPOSE_ACTION.get(purpose, "practice"), key, purpose, rule="script_next",
                    reason=f"Planned item {step + 1} of {len(script)}.", basis={"step": step},
                    target=extra.get("target"), intra=extra.get("intra"), seed=extra.get("seed"),
                    candidate=card_id(key), reason_code=code)


class ScriptPolicy:
    name = "script"

    def next(self, state: dict, snap: Snapshot | None = None, cards: list | None = None) -> Proposal:
        return script_next(state)

    def in_item(self, s: ItemSituation, resources: list[dict]) -> Proposal:
        return RulePolicy().in_item(s, resources)


# ── the old Game Master's selection, over the Tutor Agent's own record ────────

def mastery_map(closed: list[dict]) -> tuple[dict, dict, dict]:
    """{op: {attempts, best_perfect_type, consecutive_passes, type_unlocked}}, the last
    practice time per op, and the last review per op ({at, perfect}) from closed plan
    items (oldest first). A perfect pass = solved, every step right on its first try, no
    help (the game's zero-error pass). A review never changes an op's level."""
    mmap: dict[str, dict] = {}
    recency: dict[str, str] = {}
    reviews: dict[str, dict] = {}
    for c in closed:
        op, qtype = c.get("op"), c.get("qtype")
        if not op or qtype not in curriculum.TYPE_RANK:
            continue
        if c.get("purpose") == "review":
            reviews[op] = {"at": c.get("at"), "perfect": bool(c.get("perfect"))}
            continue
        if op not in mmap:
            start = curriculum.entry_level(op, mmap)
            mmap[op] = {"attempts": 0, "best_perfect_type": 0, "consecutive_passes": 0, "type_unlocked": start}
        m = mmap[op]
        m["attempts"] += 1
        recency[op] = c.get("at")
        rank = curriculum.TYPE_RANK[qtype]
        if c.get("perfect"):
            m["consecutive_passes"] += 1
            m["best_perfect_type"] = max(m["best_perfect_type"], rank)
            up = min(3, rank + 1)
            if m["consecutive_passes"] >= 2:
                up = 3
            elif m["consecutive_passes"] >= 1:
                up = max(up, 2)
            m["type_unlocked"] = max(m["type_unlocked"], up)
        else:
            m["consecutive_passes"] = 0
    return mmap, recency, reviews


def gm_next(closed: list[dict]) -> Proposal:
    """The game's next question for this record: stuck -> detour, review due ->
    review, else practice (curriculum.next_op_in_unit), at the op's level."""
    from datetime import datetime
    mmap, recency_s, reviews = mastery_map(closed)
    recency = {op: datetime.fromisoformat(t) if isinstance(t, str) else t for op, t in recency_s.items()}
    unit = next((u for i, u in enumerate(curriculum.UNITS)
                 if curriculum.unit_unlocked(i, mmap) and not curriculum.unit_mastered(u, mmap)), None)
    practice = [c for c in closed if c.get("op") and c.get("purpose") != "review"]

    def level(op: str) -> str:
        m = mmap.get(op)
        return TYPE_OF_RANK[min(3, m["type_unlocked"] if m else curriculum.entry_level(op, mmap))]

    def item(op: str, qtype: str, purpose: str, rule: str, code: str, **basis) -> Proposal:
        key = f"op:{op}:{qtype}"
        return Proposal("review" if purpose == "review" else "practice", key, purpose, rule=rule,
                        reason=curriculum.unit_of(op).title if curriculum.unit_of(op) else "", basis=basis,
                        candidate=card_id(key), reason_code=code)

    if unit is None:                                     # everything mastered: keep it fresh
        op = min(curriculum.ALL_UNIT_OPS, key=lambda o: (recency.get(o) or datetime.min,
                                                         curriculum.ALL_UNIT_OPS.index(o)))
        return item(op, "ordering", "review", "gm.all_mastered_review", "review_due")

    # 1. stuck on one op: STUCK_AFTER items in a row with mistakes
    if practice and practice[-1]["op"] in unit.ops:
        stuck_op, streak = practice[-1]["op"], 0
        for c in reversed(practice):
            if c["op"] != stuck_op or c.get("perfect"):
                break
            streak += 1
        if streak >= curriculum.STUCK_AFTER and not curriculum.op_mastered(mmap.get(stuck_op)):
            detour = curriculum.detour_op(unit, mmap, stuck_op, recency)
            if detour:
                return item(detour, level(detour), "practice", "gm.detour", "detour", stuck=stuck_op, streak=streak)

    # 2. review due: REVIEW_EVERY unit items since the last review
    since = 0
    for c in reversed(closed):
        if c.get("purpose") == "review" or c.get("op") not in unit.ops:
            break
        since += 1
    if since >= curriculum.REVIEW_EVERY:
        cands = curriculum.review_candidates(mmap, unit)
        if cands:
            def rank(o):
                r = reviews.get(o)
                return (0 if r and not r["perfect"] else 1, r["at"] if r else "", curriculum.ALL_UNIT_OPS.index(o))
            op = min(cands, key=rank)
            return item(op, "ordering", "review", "gm.review", "review_due", since=since)

    # 3. practice
    op = curriculum.next_op_in_unit(unit, mmap, recency)
    return item(op, level(op), "practice", "gm.practice", "practice_next", unit=unit.id,
                level=curriculum.TYPE_RANK[level(op)])


def opening_left(snap: Snapshot, script=SCRIPT) -> list[str]:
    """The opening path's items this student never closed (any run, this scope)."""
    closed = {c["item_key"] for c in snap.closed if c.get("how") != "skipped"}
    return [k for k in (entry_of(e)[0] for e in script) if k not in closed]


class RulePolicy:
    name = "rule"

    def next(self, state: dict, snap: Snapshot, cards: list[dict]) -> Proposal:
        plan = state.get("plan") or "opening"
        if plan in ("opening", "fixed"):
            return script_next(state)
        done = len(state.get("finished") or [])
        if done >= SESSION_LEN:
            return Proposal("finish", rule="session_done", reason=f"{done} items in this plan.",
                            basis={"done": done}, reason_code="finish_plan")
        assess = next((c for c in cards if "assess" in c.get("purposes", ())), None)
        if assess is not None:
            return Proposal("assess", assess["item_key"], "assessment", rule="retention.due",
                            reason="A retention check is due.", basis={"skills": assess.get("skills")},
                            candidate=assess["id"], reason_code="retention_due")
        in_run = set(snap.run_items or [])
        left = [k for k in opening_left(snap) if k not in in_run]
        if plan == "agent" and left:                   # the agent's fallback: the opening path first
            key = left[0]
            purpose = purpose_of(key)
            return Proposal(PURPOSE_ACTION.get(purpose, "practice"), key, purpose, rule="opening.next",
                            reason="The opening path comes first.", basis={"left": len(left)},
                            candidate=card_id(key), reason_code=code_for(purpose, key == SCRIPT[0]))
        return gm_next(snap.closed)

    def in_item(self, s: ItemSituation, resources: list[dict]) -> Proposal:
        """Section 7's branches on the tail scenario (adaptive_controller._teach_wrong /
        _teach_probe / _answer_aside / _after_demo, rule names kept), offered once per
        episode before anything is shown; TA1's hint offer elsewhere."""
        ids = {r["id"] for r in resources}

        def p(action, rid=None, rule="", code="", **basis):
            r = next((x for x in resources if x["id"] == rid), None)
            return Proposal(action, candidate=rid, ref=r["ref"] if r else None, rule=rule, reason_code=code,
                            basis=basis)

        def teach(rid, rule, code, **basis):
            """Offer it first (the student may decline); once they took teaching, do it."""
            if not s.accepted:
                return p("offer", rid, rule, "offer_help", **basis)
            action = next(r["action"] for r in resources if r["id"] == rid)
            return p(action, rid, rule, code, **basis)

        tail = s.parent_key == EPISODE_ITEM
        if s.trigger == "wrong_answer":
            if not tail:
                if s.help_purpose and not s.declined and s.wrong_on_step >= 2 and "res-hint" in ids:
                    return p("offer", "res-hint", "offer_after_two_wrong", "offer_help", wrong=s.wrong_on_step)
                return p("retry", rule="let_them_retry", code="retry_own", wrong=s.wrong_on_step)
            if s.declined:
                return p("retry", rule="teach.declined", code="respect_decline")
            if s.after_help >= 1:
                if s.after_help == 1 and "res-edgename" in ids:
                    return p("ask", "res-edgename", "teach.after_help.name_arrow", "simplify", after_help=1)
                if s.after_help == 2 and "res-demo-linked" in ids:
                    return p("demonstrate", "res-demo-linked", "teach.after_help.program", "demonstrate_step",
                             after_help=2)
                return p("retry", rule="teach.after_help.done", code="retry_own", after_help=s.after_help)
            if s.choice == "head" and "res-demo-head" in ids:
                return teach("res-demo-head", "teach.head", "demonstrate_step", pick="head")
            if s.asked == 0 and "res-q1" in ids:
                return teach("res-q1", "teach.ask_q1", "diagnose_hypothesis", pick=s.choice)
            if "res-demo-move" in ids:
                return teach("res-demo-move", "teach.questions_used", "demonstrate_step", pick=s.choice)
            return p("retry", rule="let_them_retry", code="retry_own")
        if s.trigger == "probe_answered":
            if s.member_choice == "unsure" and "res-onenode" in ids:
                return p("ask", "res-onenode", "probe.unsure", "simplify", question=s.member)
            if s.member == "lab:Q1" and s.member_choice == "d" and "res-demo-create" in ids:
                return p("demonstrate", "res-demo-create", "probe.q1_new", "demonstrate_step", q1="d")
            if s.member == "lab:Q1" and "res-q2" in ids:
                return p("ask", "res-q2", "probe.q1_null", "diagnose_hypothesis", q1=s.member_choice)
            if s.member_choice == "d" and "res-demo-move" in ids:
                return p("demonstrate", "res-demo-move", "probe.q2_new", "demonstrate_step", q2="d")
            return p("back", rule="probe.q2_null", code="return_to_task", q2=s.member_choice)
        if s.trigger == "demo_done":
            if s.last_demo == "lab:linked" or "res-repair" not in ids:
                return p("back", rule="demo.then_blank", code="return_to_task", demo=s.last_demo)
            return p("repair", "res-repair", "demo.then_diagram", "simplify", demo=s.last_demo)
        if s.trigger == "guided_answered":
            if s.outcome == "correct":
                return p("back", rule="aside.done", code="return_to_task", side=s.member)
            if s.member_wrong >= 2 and "res-demo-linked" in ids:
                return p("demonstrate", "res-demo-linked", "aside.stuck", "demonstrate_step", side=s.member)
            return p("retry", rule="aside.again", code="retry_own", side=s.member, wrong=s.member_wrong)
        raise ValueError(f"no rule for trigger {s.trigger!r}")


POLICIES = {"script": ScriptPolicy(), "rule": RulePolicy()}
