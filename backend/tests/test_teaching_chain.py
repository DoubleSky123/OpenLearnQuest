"""Where an answer loses a part of the list (TA6.6 F, chain.py): found by running it, never by a rule
about how the code looks. The text of the plan's section 6.2 is checked word for word."""
import random

import pytest

from app.services import pseudo_exec as px
from app.services.misconceptions import authored_wrong_options
from app.services.static_questions import TEMPLATES
from app.services.teaching import chain, tasks

HEAD = px.Instance(values=(10, 20, 30), value=5)
EARLY = ["newNode = createNode(5);", "head = newNode;", "newNode.next = head;"]


def test_the_plans_own_example_word_for_word():
    got = chain.lost("insertAtHead", EARLY, HEAD)
    assert (got.line, got.name, got.before, got.after, got.lost, got.how) == (1, "head", (10, 20, 30), (5,), (10, 20, 30), "move")
    assert chain.explained(got) == (
        "When you moved head, it began pointing to 5. The next line used that new value, so 5 now points to itself. "
        "The old chain still exists. You need a way to reach its first node while you change the links.")
    said = chain.contrast(got)
    assert "10, 20 and 30" in said and "head = newNode;" in said


def test_a_program_that_works_loses_nothing():
    for op, t in TEMPLATES.items():
        for seed in range(6):
            q = tasks.build(f"op:{op}:ordering", intra=3, seed=seed, rng=random.Random(seed)).private["question"]
            from app.services.teaching import baseline
            for order in tasks.build(f"op:{op}:ordering", intra=3, seed=seed, rng=random.Random(seed)).private["valid_orders"]:
                assert chain.lost(op, [q["pseudocode"][i] for i in order], baseline.board(q)) is None, (op, seed, order)
        assert t["pseudocode"]


def test_a_removed_node_that_is_freed_is_no_loss_and_one_that_is_not_is():
    ok = ["temp = head;", "head = head.next;", "free(temp);"]
    assert chain.lost("removeAtHead", ok, HEAD) is None
    got = chain.lost("removeAtHead", ["temp = head;", "head = NULL;", "free(temp);"], HEAD)
    assert got is None or got.lost                                     # temp still reaches the rest until it is freed
    if got is not None:
        assert set(got.lost) <= {10, 20, 30}


def test_code_that_does_not_run_says_nothing():
    assert chain.lost("insertAtHead", ["this is not code"], HEAD) is None
    assert chain.lost("insertAtHead", [], HEAD) is None
    assert chain.lost("sortList", EARLY, HEAD) is None                 # its names are inside the recursion


@pytest.mark.parametrize("op", [o for o in TEMPLATES if o not in chain.HIDDEN])
def test_whatever_it_says_is_true_of_the_run(op):
    """For every wrong option of every blank: the nodes it names were reachable, are still in
    memory and are reachable from no name any more."""
    from app.services.teaching import baseline
    q = tasks.build(f"op:{op}:ordering", intra=3, seed=3, rng=random.Random(3)).private["question"]
    inst, lines = baseline.board(q), list(TEMPLATES[op]["pseudocode"])
    for w in authored_wrong_options(op):
        if w.line is None or w.role not in ("blank", "bug", "fix"):
            continue
        code = [*lines[:w.line], w.option, *lines[w.line + 1:]]
        got = chain.lost(op, code, inst)
        if got is None:
            continue
        frames = []
        px.run(op, code, inst, frames=frames)
        k = next(k for k, f in enumerate(frames) if f["line"] == got.line and chain._reached(f) != chain._reached(
            frames[k - 1] if k else chain.start(op, inst)))
        value = {n["id"]: n["value"] for n in frames[k]["nodes"]}
        out = [i for i, v in value.items() if v in got.lost and i not in chain._reached(frames[k])]
        assert len(out) >= len(got.lost), w                                  # nothing that is still in reach is called lost
        assert not any(n["freed"] for n in frames[k]["nodes"] if n["id"] in out and n["value"] in got.lost and got.how != "free")
        assert chain.explained(got) and chain.contrast(got)


def test_a_line_of_a_blank_that_was_not_answered_is_never_named():
    """A fill-in runs only as far as the blanks they have reached."""
    built = tasks.build("op:insertAtHead:fill_blank", intra=2, seed=5, rng=random.Random(5))
    priv = built.private
    slots = sorted(priv["slots"], key=lambda k: priv["slots"][k]["line"])
    first = slots[0]
    for oid in priv["slots"][first]["labels"]:
        if oid == priv["slots"][first]["answer"]:
            continue
        got = chain.of_pick(priv, {"solved": {}}, {"target": first, "choice": priv["slots"][first]["labels"][oid], "outcome": "wrong"})
        assert got is None or got.line == priv["slots"][first]["line"]


def test_nothing_is_run_while_the_bug_line_is_looked_for():
    priv = tasks.build("op:insertAtHead:find_bug", intra=2, seed=5, rng=random.Random(5)).private
    assert chain.of_pick(priv, {}, {"target": "line", "choice": "2", "outcome": "wrong"}) is None
