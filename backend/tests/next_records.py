"""Learners' records for the tests of what comes next (TA6.6 Phases E to G): facts written by
hand (teaching_streams.Stream) or a starting point's answers, read into next_step.Record the way
the server does. Synthetic learners only."""
from __future__ import annotations

from datetime import datetime, timedelta

from app.services import curriculum
from app.services.teaching import catalog, next_record, next_step, placement_first, projection, tasks
from app.services.teaching import placement_engine as engine
from app.services.teaching import placement_report as report

from teaching_streams import Stream
from test_teaching_placement_engine import BANK, RULES
from test_teaching_placement_engine import walk as answers

START = datetime(2026, 12, 26, 9, 0, 0)


def found(picks=None, stop_after=None, **more):
    """A starting point answered like this (question -> wrong / unsure / skipped; else right)."""
    log, move = answers(picks or {}, **more)
    if stop_after is not None:
        log = log[:stop_after]
        move = engine.by_learner(log)
    log = [dict(e, instance=f"ti_{i}") for i, e in enumerate(log)]
    f = report.found([{"id": "pa_1", "version": placement_first.VERSION, "bank": "pb1", "rules": "pr1",
                       "status": placement_first.ENDED, "log": log, "preferred": None,
                       "outcome": engine.outcome(RULES, BANK, log, move)}])
    assert not isinstance(f, str), f
    return f


class Learner(Stream):
    """Lesson answers one after the other, each on a question that is new unless `again`."""

    def __init__(self, unit="front", **kw):
        super().__init__(**kw)
        self.unit, self.found, self.mastery = unit, report.NONE, {}
        self.open_units = [u.id for u in curriculum.UNITS]

    def did(self, item, target, how="right", *, intra=2, purpose="practice", mids=(), again=False, step=None):
        """One question, closed. how: right | wrong (missed) | corrected (wrong, then right) | helped
        (right after a hint). A fill-in's other blanks are right at the first try; a check ends at
        the first wrong answer."""
        built = tasks.build(item, intra=intra, seed=0)
        if target not in built.targets and item.split(":")[-1] == "fill_blank":
            built = tasks.build(item, intra=2, seed=0)
        step = built.private.get("bug_line") if item.endswith("find_bug") else step
        self._n += 1
        inst = f"ti_{self.user}_{self._n}"
        self.add("item_issued", {"item_key": item, "purpose": purpose, "target_keys": built.target_keys}, inst)
        prior = 1 if again else 0

        def one(t, outcome, attempt, helps=()):
            self.add("answer_graded", {
                "item_key": item, "target": t, "outcome": outcome, "attempt_index": attempt, "prior_exposures": prior,
                "assistance_before": list(helps), "misconceptions_available": list(mids), "step": step, "purpose": purpose,
                "misconception_candidates": list(mids) if outcome == "wrong" else [], "exposure_key": built.target_keys[t],
                "operation": built.private.get("operation"), "bank_version": built.bank_version}, inst)
        for t in built.targets:
            if t != target:
                if how != "wrong":
                    one(t, "correct", 1)
                continue
            helps = [self.help(inst, target, item_key=item, step=step)] if how == "helped" else []
            if how in ("wrong", "corrected"):
                one(t, "wrong", 1)
            if how != "wrong":
                one(t, "correct", 2 if how == "corrected" else 1, helps)
        self.close(inst, {"right": "independent", "wrong": "missed", "corrected": "corrected", "helped": "assisted"}[how])
        if purpose == "practice" and item.startswith("op:"):
            m = self.mastery.setdefault(item.split(":")[1], {"attempts": 0, "last_seen": None})
            m["attempts"] += 1
        return inst

    def record(self, *, hours=0.0, only_run=None, unit="own", **more):
        state, _ = projection.fold(self.events)
        return next_record.of(state, at=self.t + timedelta(hours=hours), as_of_seq=len(self.events), found=self.found,
                              mastery=self.mastery, open_units=self.open_units,
                              unit=(self.unit if self.events else None) if unit == "own" else unit, only_run=only_run, **more)


def placed(picks=None, **more):
    """A learner straight after finding a starting point."""
    s = Learner()
    s.found = found(picks, **more)
    return s.record(unit=None)


def said(cards):
    return [f"{c['for']}:{c['item'] or c['unit']}{'@' + c['target'] if c['target'] else ''}/{c['skill']} {c['reasons'][0]}" for c in cards]


__all__ = ["Learner", "START", "catalog", "found", "placed", "said"]
