"""Tutor Agent TA2: the v1 skill catalog (app/data/teaching/*.v1.json, drafts until a
teacher reviews them) holds together, and every target of every item the agent can
build measures a known skill, so a real answer is never 'unmapped'; every
misconception an item can offer belongs to a skill. The server refuses to start the
agent on a catalog that does not hold together (and starts as before when it is off).
"""
import random

import pytest

from app.config import settings
from app.services.teaching import catalog, grading, tasks


def test_the_v1_catalog_holds_together():
    assert catalog.check() == []
    kcs = catalog.kcs()
    assert sorted(kcs) == [f"KC{i:02d}" for i in range(1, 13)]
    for k in kcs.values():
        assert k["name"] and k["definition"] and k["observable"] and k["non_example"]


@pytest.mark.parametrize("item_key", tasks.item_keys())
def test_every_target_of_every_item_measures_a_known_skill(item_key):
    kcs = catalog.kcs()
    rng = random.Random(7)
    for seed in range(3):                                     # find_bug: several bug versions
        built = tasks.build(item_key, seed=seed, rng=rng)
        assert built.targets, item_key
        for target in built.targets:
            sm = catalog.target_map(item_key, target, step=grading.step_of(built.private, target))
            assert sm is not None, (item_key, target)
            assert sm.kc in kcs and sm.family and sm.kc not in sm.context, (item_key, target, sm)
            assert all(c in kcs for c in sm.context)
            for mid in grading.available(built.private, target):
                assert catalog.link_of(mid) in kcs, (item_key, target, mid)
        if item_key.startswith("lab:"):
            break


def test_finding_the_line_and_fixing_it_are_the_same_skill_in_two_families():
    built = tasks.build("op:insertAtHead:find_bug", seed=0, rng=random.Random(1))
    step = grading.step_of(built.private, "line")
    find = catalog.target_map(built.item_key, "line", step=step)
    fix = catalog.target_map(built.item_key, "fix", step=step)
    assert find.kc == fix.kc and find.family == fix.family + ".find"
    assert (find.measure, fix.measure) == ("find", "step")


def test_the_agent_refuses_to_start_on_a_broken_catalog(monkeypatch):
    monkeypatch.setattr(catalog, "check", lambda version=catalog.VERSION: ["KC99: unknown"])
    monkeypatch.setattr(settings, "tutor_agent_mode", "off")
    catalog.startup_check()                                   # off: starts as before
    for mode in ("shadow", "on"):
        monkeypatch.setattr(settings, "tutor_agent_mode", mode)
        with pytest.raises(catalog.CatalogError):
            catalog.startup_check()
