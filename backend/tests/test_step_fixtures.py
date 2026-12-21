"""frontend/src/services/fillBlankSteps.fixtures.json is the fill-in board's
oracle: the executor's heap after every line of the correct program, on every
harness board (export_step_fixtures.py). fillBlankSteps.test.js holds the
board's step pictures to it. Rebuild in memory: a difference means TEMPLATES
changed without re-running the export."""
import export_step_fixtures as esf


def test_step_fixtures_match_the_current_templates():
    assert esf.FIXTURES_PATH.read_text(encoding="utf-8") == esf.render(esf.build_fixtures()), (
        "fillBlankSteps.fixtures.json is stale: from backend/ run "
        "d:/openLearnquest/venv/Scripts/python.exe export_step_fixtures.py, then cd frontend && npm test")


def test_a_created_node_is_outside_the_list_until_linked():
    """The P0 case, on the oracle itself: insertAtTail's createNode step leaves
    the tail's next at NULL; only the next line links the new node."""
    case = next(c for c in esf.build_fixtures() if c["operation"] == "insertAtTail" and len(c["values"]) >= 2)
    create, link = case["steps"][2], case["steps"][3]
    new = create["pointers"]["newNode"]
    tail = create["pointers"]["curr"]
    assert next(n for n in create["nodes"] if n["id"] == tail)["next"] is None
    assert next(n for n in link["nodes"] if n["id"] == tail)["next"] == new
