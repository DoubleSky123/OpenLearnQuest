"""Hand-made fact streams for the Tutor Agent tests (projection, misconceptions,
memory): the payloads the orchestrator writes (orchestrator._submit / _issue /
_skip / _help / _close), with the fields the folds read. Keys follow tasks.build:
lab:<task> for a lab task, <op>:fill_blank:line<i>, <op>:find_bug:<variant>:line|fix,
<op>:ordering.

Episodes follow the orchestrator too: a wrong answer (not a prediction) or a help
request opens one on its item, every later fact about the item (or an item issued
`member=True` inside it) carries its id, and the item's close ends it."""
from __future__ import annotations

from datetime import datetime, timedelta


def exposure_key(item_key: str, target: str, variant: str = "bug1-s0") -> str:
    parts = item_key.split(":")
    if parts[0] in ("lab", "ck"):
        return item_key
    op, qtype = parts[1], parts[2]
    if qtype == "fill_blank":
        return f"{op}:fill_blank:{target}"
    if qtype == "find_bug":
        return f"{op}:find_bug:{variant}:{target}"
    return f"{op}:ordering"


LAB_OPS = {"tail": "insertAtTail", "repair": "insertAtTail", "unlink": "removeAtTail", "unlink2": "removeAtTail",
           "front": "insertAtHead"}


def op_of(item_key: str) -> str | None:
    parts = item_key.split(":")
    if parts[0] == "op":
        return parts[1]
    return LAB_OPS.get(parts[1]) if len(parts) == 2 else None


class Stream:
    """One student's facts in their own order (seq 1, 2, ...)."""

    def __init__(self, user: str = "u1", start: str = "2026-12-22T09:00:00", scope: str = "agent_practice"):
        self.user, self.scope = user, scope
        self.t = datetime.fromisoformat(start)
        self.events: list[dict] = []
        self.run = f"tr_{user}"
        self.episode: dict | None = None
        self._n = self._help = self._ep = 0

    def add(self, kind: str, payload: dict, inst: str | None = None, after_s: int = 30) -> dict:
        self.t += timedelta(seconds=after_s)
        seq = len(self.events) + 1
        ep = self.episode
        stamped = ep["id"] if ep and inst and (inst == ep["instance"] or inst in ep["members"]) else None
        e = {"id": f"te_{self.user}_{seq:04d}", "seq": seq, "kind": kind, "payload": payload, "instance_id": inst,
             "run_id": self.run, "user_id": self.user, "module_id": "singly", "scope": self.scope,
             "episode_id": stamped, "occurred_at": self.t.isoformat()}
        self.events.append(e)
        return e

    def wait(self, hours: float) -> None:
        self.t += timedelta(hours=hours)

    def session(self, run: str, hours: float = 0) -> None:
        """A new plan (run), optionally some hours later."""
        self.run = run
        self.wait(hours)

    def _in_episode(self, inst: str) -> bool:
        ep = self.episode
        return bool(ep and (inst == ep["instance"] or inst in ep["members"]))

    def open_episode(self, inst: str) -> str:
        if not self._in_episode(inst):
            self._ep += 1
            self.episode = {"id": f"ep_{self.user}_{self._ep}", "instance": inst, "members": []}
        return self.episode["id"]

    def issue(self, item_key: str, targets: list[str], *, variant: str = "bug1-s0", purpose: str = "practice",
              member: bool = False) -> str:
        self._n += 1
        inst = f"ti_{self.user}_{self._n}"
        if member:
            self.episode["members"].append(inst)
        self.add("item_issued", {"item_key": item_key, "purpose": purpose,
                                 "target_keys": {t: exposure_key(item_key, t, variant) for t in targets}}, inst)
        return inst

    def help(self, inst: str, target: str | None, *, shown=True, item_key: str | None = None,
             covers: list[str] | None = None, step: int | None = None, ref: str = "item_hint",
             kind: str = "hint", request: bool = False) -> dict:
        """Deliver a help on `inst` (a help_delivered fact) and return it as the answers
        after it list it in `assistance_before` (events.assistance). With `request`, the
        student asked first (an episode opens, a help_requested fact)."""
        if request:
            self.open_episode(inst)
            self.add("help_requested", {"target": target, "offered": False, "item_key": item_key, "step": step}, inst)
        self._help += 1
        hid = f"th_{self.user}_{self._help}"
        e = self.add("help_delivered", {"help_id": hid, "help_kind": kind, "ref": ref, "target": target,
                                        "item_key": item_key, "step": step, "covers": covers}, inst)
        return {"help_id": hid, "kind": kind, "ref": ref, "target": target, "covers": covers,
                "seq": e["seq"], "shown": shown}

    def shown(self, inst: str, help_id: str) -> dict:
        return self.add("help_shown", {"help_id": help_id, "help_kind": "hint"}, inst)

    def decline(self, inst: str, target: str | None = None) -> dict:
        return self.add("help_declined", {"offered": "hint", "target": target}, inst)

    def answer(self, inst: str, item_key: str, target: str, outcome: str = "correct", *, attempt: int = 1,
               prior: int = 0, helps=(), avail=(), cands=(), step: int | None = None, kind: str = "answer_graded",
               variant: str = "bug1-s0", choice: str | None = None, purpose: str = "practice") -> dict:
        if outcome == "wrong" and kind != "probe_answered":
            self.open_episode(inst)
        return self.add(kind, {
            "item_key": item_key, "target": target, "outcome": outcome, "attempt_index": attempt,
            "prior_exposures": prior, "assistance_before": list(helps), "misconceptions_available": list(avail),
            "misconception_candidates": list(cands), "exposure_key": exposure_key(item_key, target, variant),
            "operation": op_of(item_key), "step": step, "bank_version": "tb1", "purpose": purpose,
            "choice_text": choice}, inst)

    def skip(self, inst: str, item_key: str, target: str, step: int | None = None) -> dict:
        return self.add("skipped", {"target": target, "item_key": item_key, "purpose": "practice", "step": step,
                                    "exposure_key": exposure_key(item_key, target)}, inst)

    def close(self, inst: str, how: str = "independent", reason: str = "solved") -> dict:
        e = self.add("item_closed", {"reason": reason, "how": how}, inst)
        if self.episode and self.episode["instance"] == inst:
            self.episode = None
        return e

    def item(self, item_key: str, target: str, outcome: str = "correct", **kw) -> str:
        """One item with one target, answered once, closed."""
        inst = self.issue(item_key, [target], variant=kw.get("variant", "bug1-s0"))
        self.answer(inst, item_key, target, outcome, **kw)
        self.close(inst)
        return inst
