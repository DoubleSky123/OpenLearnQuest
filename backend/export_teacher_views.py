"""Export what a teacher's pages receive about Mira's next steps (TA6.6 Phase H): the demo's
catalog, two replays, and `way`, one learner's path rebuilt from the stored records
(teacher_path.read), as GET /admin/students/{id}/path sends it. Every payload comes from the
sandbox: a throwaway database, a fixed clock and ids, no model and no real learner.

Writes frontend/src/components/teaching/ta66Teacher.fixtures.json. Do not edit it by hand.
tests/test_teaching_teacher_path.py builds it again and fails when it is out of date.

Usage (from backend/):
  d:/openLearnquest/venv/Scripts/python.exe export_teacher_views.py
"""
import json
import pathlib

import export_path_views as pages
from app.services.teaching import runtime, sandbox, teacher_path

PATH = pathlib.Path(__file__).resolve().parent.parent / "frontend" / "src" / "components" / "teaching" / "ta66Teacher.fixtures.json"
WAYS = (("N01", "rule"), ("N02", "stand_in"), ("N03", "stand_in"), ("N03", "down"), ("N04", "rule"))
REPLAYS = (("N02", "stand_in"),)


def withdrawn() -> dict:
    """One learner whose check was suggested because of help in a question that is withdrawn then:
    while the page still stands there, and after they went on."""
    rp, out = pages.Replay({"views": {}, "path": {}, "refused": {}}), {}
    try:
        with runtime.use(rp.overrides()):
            pages.helped_then_withdrawn(rp)
            out["withdrawn:before"] = teacher_path.read(rp.db, sandbox.STUDENT)
            rp.do(pages.NEXT)
            out["withdrawn:after"] = teacher_path.read(rp.db, sandbox.STUDENT)
    finally:
        rp.close()
    return out


def build() -> dict:
    out = {"sandbox": {"scripts": sandbox.scripts(), "planners": list(sandbox.PLANNERS),
                       "path": {"scripts": sandbox.scripts(path=True), "planners": list(sandbox.PATH_PLANNERS)}},
           "ways": {}, "replays": {}}
    done = {(s, k): sandbox.preview(script=s, planner_kind=k) for s, k in dict.fromkeys((*WAYS, *REPLAYS))}
    for s, k in WAYS:
        out["ways"][f"{s}:{k}"] = done[s, k]["way"]
    out["ways"].update(withdrawn())
    for s, k in REPLAYS:
        out["replays"][f"{s}:{k}"] = done[s, k]
    return out


def render(data: dict) -> str:
    return json.dumps(data, ensure_ascii=False, indent=1, sort_keys=True, default=str) + "\n"


def main() -> None:
    PATH.write_text(render(build()), encoding="utf-8", newline="\n")
    print(PATH)


if __name__ == "__main__":
    main()
