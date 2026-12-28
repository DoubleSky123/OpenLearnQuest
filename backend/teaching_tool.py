"""
The Tutor Agent's records tool (services/teaching/, docs/tutor-agent/engineering/tutor-agent-development-zh.md TA2-TA5).

    cd backend
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py status
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py check [--email student@example.edu]
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py show student@example.edu
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py fixture student@example.edu out.json
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py rebuild fixture.json
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py refold [--email student@example.edu] [--apply]
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py legacy student@example.edu
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py episodes student@example.edu
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py context student@example.edu [--as-of N]
        [--goal KC03] [--mode none|chat|structured] [--since N] [--budget TOKENS]
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py why student@example.edu --from N [--to M]
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py assess student@example.edu KC03 [--as-of N]
        [--ids le_... te_...]
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py progress student@example.edu
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py bank [--kc KC03]
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py calibrate cases.json --grid min_distinct_families=2,3
        [--grid window_days=14,30] [--holdout 0.3]
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py invalidate ti_... [ti_...] --reason "two right
        answers on this board" --by teacher [--apply]
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py decisions student@example.edu [--run tr_...]
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py compare [--since 2026-12-01] [--sheet blind.xlsx]
        [--seed 7]
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py cost [--since 2026-12-01] [--json cost.json]
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py outcomes [--email student@example.edu]
        [--since 2026-12-01] [--json outcomes.json]
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py lines [--sheet lines.xlsx]
    d:/openLearnquest/venv/Scripts/python.exe teaching_tool.py assign student@example.edu [rule|agent|agent_memory
        --by sky --reason "synthetic account for the B group" --apply]

status   runs, facts, profiles, evidence rows and episodes per version; the skill
         catalog's check and whether a teacher has reviewed it.
check    every stored profile (or one student's) against a full replay of its facts:
         the same state, evidence rows, episodes and memory checkpoint. Exit 1 on any
         difference.
show     one student's profile in plain words: each skill's samples and each
         misconception's support and counter-evidence.
episodes one student's learning episodes: how each began and ended, the guesses,
         the help seen, the later answers linked to it.
context  what a planner would read about the student now (or as of fact N): the
         context (aliases only) and its trace (what was left out, and why).
why      why the context reads differently at fact M (default: now) than at fact N:
         new facts, episodes that changed, misconceptions, gaps opened or closed.
fixture  one student's facts as a de-identified JSON list: no account id, email,
         request id or digest; run, instance, help and fact ids renumbered. Feed it to
         `rebuild`, or keep it as a regression case.
rebuild  fold a fixture through this projection and memory and print the result
         (hand-made cases, regression fixtures, a what-if after changing the catalog).
refold   fold profiles (and their episodes) again from their first fact under this
         code (after a projection, catalog or memory change; a student's next move
         does it anyway). A dry run unless --apply.
legacy   what the course's own records say about a student, read as the agent would
         read them: context only, never independent evidence (the course never
         recorded which help a student saw).
outcomes what came after each mistake or answer with help, counted by assigned group: the
         next answer on their own, the same mistake again, another kind of question,
         another operation, a week later, and the working time until it was right.
         What was not seen is counted apart from what was wrong. No comparison of groups.
assess   one subject (a skill KC.., op:<operation>, scope:<id>) judged now or as of
         fact N, from the whole history: result, what is missing, the evidence it
         accepted and the counter-evidence. With --ids, each id is checked as the
         planner's citation would be (an id that is not this student's evidence
         rejects the call).
progress what the student sees on their progress page (the same JSON).
bank     what the servable items can show per skill: families, facets, contexts,
         items kept for retention checks, and the requirements no item can meet.
calibrate where thresholds pass or stop labelled cases wrongly. cases.json is a list
         of {"email" or "fixture": path, "kc", "truth": true|false, "at"?}; each grid
         value combination re-judges every case; students and families are kept apart
         between calibration and evaluation. Changes nothing.
invalidate an item served with a fault: its answers stop counting (one correction fact
         per student, judgements brought up to date). A dry run unless --apply.
decisions one student's teaching decisions in plain words (TA5): what triggered each,
         what ran and who chose it (rule / agent), what the rule would have done, what
         the model proposed and why the server refused it, latency and tokens.
compare  the agent against the rule over every recorded decision (agent runs and
         shadow runs): how often they agree, the failures (refusal reasons, fallbacks),
         the cost (calls, tokens, latency), and every stored proposal re-checked by
         today's guards without calling the model. With --sheet, a BLIND sheet for
         teachers: each decision where the two differ, in words, with options A and B in
         a random order and nothing that says which is which; the key goes to a separate
         file (<sheet>.key.json) that stays with the researcher. No names, emails or ids.

cost     what the planner's calls cost (TA6.5 section 9), by policy, mode and where
         each move came from: live (the Anthropic client; the only billed calls), fake
         (the tests, the load test: what the same tokens would cost), stand-in, fallback,
         shadow, rule. Tokens, the estimated dollars at the dated rates in
         services/teaching/cost.py (look them up again before budgeting), latency.
lines    every line the Tutor Agent can show a student (Mira's lines, hints, the
         progress page, exercise texts, videos) and the misconception wording, read from
         the code's own tables. With --sheet, a sheet for the teacher's check before
         students use it (doc TA6 item 4): the high-risk lines first (shown while a step
         is open, about the student's own progress, an outside video), and columns to
         mark OK / Change / Remove. The decisions about the starting point, the learning
         profile and the map that still wait for a teacher are on a sheet of their own.
         No database needed.

assign   which teaching policy a student is taught by (TA6.5): stored the first time
         they open a plan, from TUTOR_AGENT_POLICY; nothing a browser sends changes it.
         With a policy, --by, --reason and --apply: the only way to change it; the
         active plan ends (reason reassigned) and the history is kept.

Read-only except `fixture` (a file), `compare --sheet` (two files), `lines --sheet` (a
file), `refold --apply`, `invalidate --apply` and `assign --apply`. Free: no model calls.
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

from sqlalchemy import func, select

from app.config import settings
from app.database import SessionLocal
from app.models import User
from app.models.teaching import (LearnerProfile, LearningEpisode, LearningEvidence, MasteryAssessment, TeachingEvent,
                                 TeachingInstance, TeachingRun)
from app.models.teaching import TeachingDecision
from app.services.teaching import assessment, catalog, decisions, legacy, memory
from app.services.teaching import candidates as C
from app.services.teaching import events as ev
from app.services.teaching import projection as proj

ID = re.compile(r"^(te|tr|ti|th|td|ep|pa|ma|rc)_[0-9a-f]{24}$")
SESSION = re.compile(r"^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$")      # a course session's id, in a lesson's facts


def _user(db, email: str) -> User:
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is None:
        raise SystemExit(f"No account {email!r}.")
    return user


def _profiles(db, email: str | None):
    q = select(LearnerProfile).order_by(LearnerProfile.user_id, LearnerProfile.scope)
    if email:
        q = q.where(LearnerProfile.user_id == _user(db, email).id)
    return list(db.execute(q).scalars())


def status(db) -> None:
    runs = Counter(db.execute(select(TeachingRun.status)).scalars())
    print(f"runs: {dict(runs) or 0}")
    print(f"facts: {db.execute(select(func.count()).select_from(TeachingEvent)).scalar()}")
    profiles = list(db.execute(select(LearnerProfile)).scalars())
    by_version = Counter(p.state_version or "(not projected)" for p in profiles)
    behind = sum(1 for p in profiles if p.projected_seq != p.last_seq or not proj.kept(p))
    print(f"profiles: {len(profiles)} {dict(by_version)}; behind this projection ({proj.source_version()}): {behind}")
    rows = Counter(db.execute(select(LearningEvidence.source_version)).scalars())
    print(f"evidence rows: {dict(rows) or 0}")
    eps = Counter(db.execute(select(LearningEpisode.status)).scalars())
    stale = sum(1 for p in profiles if (p.memory_state or {}).get("version") != memory.version()
                or (p.memory_state or {}).get("last_seq") != p.last_seq)
    print(f"episodes: {dict(eps) or 0}; memory behind this code ({memory.version()}): {stale}")
    judged = Counter((a.rubric_version, a.kind, a.result) for a in db.execute(select(MasteryAssessment)).scalars())
    tag = assessment.state_version()
    behind_a = sum(1 for p in profiles if (p.assessment_state or {}).get("version") != tag
                   or (p.assessment_state or {}).get("point_seq", 0) < p.last_seq)
    print(f"recorded judgements: {dict(judged) or 0}; judgements behind this code ({tag}): {behind_a}")
    problems = catalog.check()
    print(f"catalog {catalog.VERSION}: {'holds together' if not problems else '; '.join(problems[:5])}")
    for name, who in catalog.load()["reviewed"].items():
        print(f"  {name}: {'reviewed by ' + who if who else 'DRAFT, not reviewed by a teacher'}")
    rb = assessment.rubric()
    rp = assessment.rubric_check()
    print(f"rubric {assessment.RUBRIC_VERSION}: {'holds together' if not rp else '; '.join(rp[:5])}; "
          + (f"reviewed by {rb['reviewed_by']}" if rb.get("reviewed_by") else "DRAFT, not reviewed by a teacher"))
    print("finding a starting point, the learning profile and what comes next:")
    for name, data in _placement_files():
        who = f"reviewed by {data['reviewed_by']}" if data.get("reviewed_by") else "DRAFT, not reviewed by a teacher"
        waits = len(data.get("waits_for_the_teacher") or ())
        print(f"  {name} {data['version']}: {who}" + (f"; {waits} decisions open" if waits else ""))


def _placement_files() -> list[tuple[str, dict]]:
    from app.services.teaching import assessment, check_bank, next_rules, placement_bank, placement_engine, placement_report, unit_bank
    return [("questions", placement_bank.load()), ("rules", placement_engine.load()), ("words", placement_report.words()),
            ("next steps", next_rules.load()), ("Unit 1 short questions", unit_bank.load()),
            ("checks on one's own", check_bank.load()), ("when something is checked", assessment.rubric())]


def check(db, email: str | None) -> int:
    bad = 0
    profiles = _profiles(db, email)
    behind = kept = 0
    for p in profiles:
        r = proj.check(db, p)
        kept += len(r["kept_after_correction"])
        m = memory.check(db, p)
        a = assessment.check(db, p)
        ok = r["state_equal"] and not r["evidence_missing"] and not r["evidence_extra"]
        mok = m["state_equal"] and not (m["missing"] or m["extra"] or m["different"])
        aok = not a["version_current"] or (a["state_equal"] and a["records_equal"])
        behind += not a["version_current"]
        if not aok:
            print(f"DIFFERS  user {p.user_id} scope {p.scope} judgements: checkpoint equal {a['state_equal']}, "
                  f"records missing {len(a['missing_records'])}, extra {len(a['extra_records'])} "
                  f"(recording under this version since fact {a['since']})")
        if not ok:
            print(f"DIFFERS  user {p.user_id} scope {p.scope}: stored up to fact {r['projected_seq']} of "
                  f"{r['events']}, state equal: {r['state_equal']}, evidence missing {len(r['evidence_missing'])}, "
                  f"extra {len(r['evidence_extra'])}")
        if not mok:
            print(f"DIFFERS  user {p.user_id} scope {p.scope} episodes: checkpoint equal {m['state_equal']}, "
                  f"missing {len(m['missing'])}, extra {len(m['extra'])}, different {len(m['different'])}")
        bad += not (ok and mok and aok)
    print(f"{len(profiles)} profiles checked, {bad} differ from a full replay of their facts"
          + (f"; {behind} not yet judged under this code (their next move does it)." if behind else ".")
          + (f" {kept} evidence rows were written before a correction and are kept as they were (by design:"
             f" readers apply the correction)." if kept else ""))
    return 1 if bad else 0


def _say(state: dict) -> None:
    s = proj.summary(state)
    names = catalog.kcs()
    print(f"{s['events']} facts folded ({s['version']}); answers on unmapped items: {s['unmapped']}")
    for k, v in s["kcs"].items():
        est = "no evidence yet" if v["mean"] is None else (f"{v['s']} right / {v['f']} wrong first tries "
                                                          f"over {v['families']} families (mean {v['mean']})")
        seen = ", ".join(f"{c} {n}" for c, n in sorted(v["by_class"].items()))
        print(f"  {k} {names.get(k, {}).get('name', '?')}: {est}; touched as context {v['touched']}"
              + (f"; answers: {seen}" if seen else ""))
    for m, v in s["misconceptions"].items():
        print(f"  {m}: {v['status']}, picked on {v['supports']} items, avoided {v['counters']} "
              f"({v['strong_counters']} strong); old model p={v['old_model']['p']} {v['old_model']['status']}")


def show(db, email: str) -> None:
    for p in _profiles(db, email):
        print(f"scope {p.scope}:")
        _say(proj.state_of(p) if proj.kept(p) else proj.rebuild(db, p)[0])


def _rename(value, aliases: dict):
    if isinstance(value, dict):
        return {k: _rename(v, aliases) for k, v in value.items()}
    if isinstance(value, list):
        return [_rename(v, aliases) for v in value]
    if isinstance(value, str) and ":" in value and ID.match(value.partition(":")[0]):      # a suggestion names its attempt
        return ":".join(_rename(part, aliases) for part in value.split(":"))
    if isinstance(value, str) and (ID.match(value) or SESSION.match(value)):
        prefix = "gs" if SESSION.match(value) else value[:2]
        if value not in aliases:
            aliases[value] = f"{prefix}_{sum(1 for a in aliases.values() if a.startswith(prefix)) + 1:04d}"
        return aliases[value]
    return value


def fixture(db, email: str, out: Path) -> int:
    user = _user(db, email)
    rows = db.execute(select(TeachingEvent).where(TeachingEvent.user_id == user.id)
                      .order_by(TeachingEvent.module_id, TeachingEvent.scope, TeachingEvent.seq)).scalars()
    aliases: dict[str, str] = {}
    facts = []
    for r in rows:
        e = proj.as_event(r)
        e["user_id"] = "student"
        facts.append(_rename(e, aliases))
    out.write_text(json.dumps(facts, indent=1, ensure_ascii=False), encoding="utf-8")
    print(f"{len(facts)} facts -> {out}")
    return 0


def rebuild(path: Path) -> int:
    facts = json.loads(path.read_text(encoding="utf-8"))
    scopes: dict[tuple, list] = {}
    for e in facts:
        scopes.setdefault((e.get("module_id"), e.get("scope")), []).append(e)
    for (module, scope), evs in scopes.items():
        print(f"{module} / {scope}:")
        state, rows = proj.fold(sorted(evs, key=lambda e: e["seq"]))
        _say(state)
        print(f"  evidence rows: {len(rows)} ({dict(Counter(r['classification'] for r in rows))})")
        evs = sorted(evs, key=lambda e: e["seq"])
        for ep in memory.episodes_of(evs, rows).values():
            print(f"  episode {ep['id']} [{ep['status']}] {ep['summary']}")
    return 0


def refold(db, email: str | None, apply: bool) -> int:
    n = 0
    for p in _profiles(db, email):
        r = proj.check(db, p)
        m = memory.check(db, p)
        if r["state_equal"] and not r["evidence_missing"] and m["state_equal"] \
                and not (m["missing"] or m["extra"] or m["different"]):
            continue
        n += 1
        print(f"{'refolding' if apply else 'would refold'} user {p.user_id} scope {p.scope}")
        if apply:
            locked = ev.lock_profile(db, p.user_id, p.module_id, p.scope)
            locked.state_version = None                    # from the first fact again
            locked.memory_state = None
            proj.apply(db, locked)
            memory.apply(db, locked)
            db.commit()
    print(f"{n} profiles {'refolded' if apply else 'to refold (dry run; add --apply)'}.")
    return 0


def legacy_preview(db, email: str) -> int:
    user = _user(db, email)
    facts = legacy.course_facts(db, user.id)
    by = Counter((f["operation"] or "?", f["question_type"] or "?") for f in facts)
    passes = Counter((f["operation"] or "?", f["question_type"] or "?") for f in facts
                     if (f["board_reported"] or {}).get("passed"))
    picks = Counter((f["operation"] or "?", f["question_type"] or "?") for f in facts for _ in f["picks"])
    print(f"{len(facts)} course questions ({legacy.IMPORT_VERSION}); all context, never independent evidence:")
    for (op, qtype), n in sorted(by.items()):
        print(f"  {op:18} {qtype:11} questions {n:3}  board passes {passes[(op, qtype)]:3}  "
              f"wrong picks {picks[(op, qtype)]:3}")
    tags = Counter((t["misconception"], t["kind"]) for f in facts for t in f["misconceptions"])
    for (m, kind), n in sorted(tags.items()):
        print(f"  misconception {m}: {kind} x{n}")
    return 0


def episodes(db, email: str) -> int:
    user = _user(db, email)
    rows = db.execute(select(LearningEpisode).where(LearningEpisode.user_id == user.id)
                      .order_by(LearningEpisode.scope, LearningEpisode.opened_seq)).scalars().all()
    for r in rows:
        guesses = ", ".join(h["id"] for h in r.hypotheses) or "none"
        print(f"[{r.status}{' recurred' if r.recurred else ''}] {r.scope} facts {r.opened_seq}-"
              f"{r.closed_seq or 'open'} {r.kc_id} {r.family_id}")
        print(f"   {r.summary}")
        print(f"   guesses (not confirmed): {guesses}; observations: {len(r.observations)}; "
              f"later answers linked: {len(r.followups)}"
              + (f"; model retelling: {r.model_summary.get('status')}" if r.model_summary else ""))
    print(f"{len(rows)} episodes.")
    return 0


def _read(db, email: str, args, as_of=None) -> dict:
    return memory.build_context(db, _user(db, email).id, goal=args.goal, as_of_seq=as_of, mode=args.mode,
                                since_seq=args.since, budget=args.budget)


def context(db, email: str, args) -> int:
    out = _read(db, email, args, args.as_of)
    trace = dict(out["trace"], key={k: v for k, v in out["trace"]["key"].items() if k != "user_id"})
    print(json.dumps({"context": out["context"], "trace": trace}, indent=1, ensure_ascii=False))
    return 0


def why(db, email: str, args) -> int:
    before, after = _read(db, email, args, args.from_seq), _read(db, email, args, args.to)
    lines = memory.changes(before, after)
    print(f"as of fact {before['context']['as_of_seq']} -> {after['context']['as_of_seq']}:")
    for line in lines or ["nothing a planner reads has changed"]:
        print(f"  {line}")
    return 0


def _say_judgement(j: dict) -> None:
    ret = j.get("retention") or {}
    print(f"{j['subject']} ({j.get('kind')}) as of fact {j['as_of_seq']} at {j.get('assessed_at') or j.get('at')}: "
          f"{j['result']}" + (f"; later check {ret['status']}" + (f" (due {ret['due_at'][:10]})" if ret.get("due_at")
                                                                   else "") if ret.get("status") else ""))
    for m in j.get("missing_requirements") or j.get("missing") or []:
        print("  missing: " + ", ".join(f"{k}={v}" for k, v in m.items()))
    print(f"  accepted evidence: {', '.join(j['accepted_ids']) or 'none'}")
    print(f"  counter-evidence:  {', '.join(j['counter_ids']) or 'none'}")
    for x in j.get("excluded") or []:
        print(f"  not support: {x['id']} ({x['reason']})")
    print(f"  next could be: {', '.join(j.get('next_allowed') or [])}")


def assess_cmd(db, email: str, subject: str, as_of: int | None, ids: list[str] | None) -> int:
    out = assessment.assess(db, _user(db, email).id, subject, as_of_seq=as_of, proposed_ids=ids)
    if out.get("rejected"):
        print(f"rejected: {out['reason']} (an id that is not this student's evidence up to that fact)")
        return 1
    _say_judgement(out)
    return 0


def progress_cmd(db, email: str) -> int:
    print(json.dumps(assessment.progress(db, _user(db, email).id), indent=1, ensure_ascii=False))
    return 0


def bank_cmd(kc: str | None) -> int:
    entries = assessment.bank()
    r = assessment.rubric()
    for k in sorted(r["skills"]):
        if kc and k != kc:
            continue
        es = [e for e in entries if e["kc"] == k]
        practice = [e for e in es if not e["reserved"]]
        home = set(r["skills"][k].get("home_contexts") or [])
        fams = sorted({e["family"] for e in practice})
        print(f"{k} {catalog.kcs().get(k, {}).get('name', '')}: {len(practice)} item forms, {len(fams)} families, "
              f"facets {sorted({e['facet'] for e in practice if e['facet']})}, "
              f"outside its home {sorted({e['context'] for e in practice if e['context'] not in home})}")
        for e in es:
            if e["reserved"]:
                print(f"  kept for retention checks: {e['item_key']}")
        for g in assessment.bank_gaps(k):
            print(f"  NO ITEMS CAN MEET: {g['what']} (have {g['have']}, need {g['need']})")
        for m in r["skills"][k].get("relevant_mids") or []:
            ops, families = assessment._counter_reach(m, {}, set(), assessment.RUBRIC_VERSION, catalog.VERSION)
            print(f"  {m}: offered on {len(ops)} operations, {len(families)} families")
    return 0


def _case_events(db, case: dict) -> tuple[str, list[dict]]:
    if case.get("fixture"):
        facts = json.loads(Path(case["fixture"]).read_text(encoding="utf-8"))
        scope = case.get("scope", "agent_practice")
        return str(case.get("student") or case["fixture"]), sorted((e for e in facts if e.get("scope") == scope),
                                                                    key=lambda e: e["seq"])
    user = _user(db, case["email"])
    return case["email"], assessment._events(db, user.id, case.get("module", "singly"),
                                             case.get("scope", "agent_practice"))


def calibrate_cmd(db, path: Path, grid: list[str], holdout: float) -> int:
    spec = {}
    for g in grid:
        name, _, values = g.partition("=")
        spec[name] = [int(v) if v.strip().lstrip("-").isdigit() else float(v) for v in values.split(",") if v.strip()]
    cases = []
    for c in json.loads(path.read_text(encoding="utf-8")):
        student, events = _case_events(db, c)
        cases.append({"student": student, "kc": c["kc"], "truth": c["truth"], "events": events, "at": c.get("at")})
    out = assessment.calibrate(cases, spec, holdout=holdout)
    split = Counter(c["split"] + ("" if c["clean"] else " (shares a family)") for c in out["cases"])
    print(f"{len(cases)} cases: {dict(split)}")
    for row in out["grid"]:
        bs = row["by_split"]
        print(f"{row['knobs']}: false pass {row['false_pass']}, false block {row['false_block']} of {row['n']} | "
              + " | ".join(f"{s} {v['false_pass']}/{v['false_block']} of {v['n']}" for s, v in bs.items())
              + (f" | stopped by {row['blocked_by']}" if row["blocked_by"] else ""))
        for e in row["errors"]:
            print(f"    {e['kind']}: {e['student']} {e['subject']} [{e['split']}] {', '.join(e['codes']) or ''}")
    return 0


def invalidate_cmd(db, ids: list[str], reason: str, by: str, apply: bool) -> int:
    insts = list(db.execute(select(TeachingInstance).where(TeachingInstance.id.in_(ids))).scalars())
    for i in insts:
        print(f"{i.id}: {i.item_key} ({i.purpose}), user {i.user_id}, status {i.status}")
    for missing in sorted(set(ids) - {i.id for i in insts}):
        print(f"{missing}: no such item")
    if not apply:
        print("Dry run: nothing written. Add --apply to record the correction.")
        return 0
    out = assessment.invalidate(db, ids, reason=reason, by=by)
    print(f"corrected for {out['students']} students; {out['recorded']} judgements changed.")
    return 0


# ── TA6.5: which policy a student is taught by ─────────────────────────────────

def assign_cmd(db, email: str, policy: str | None, by: str | None, reason: str | None, apply: bool) -> int:
    """Show a student's teaching policy, or (with a policy, --by, --reason and
    --apply) move them to another one: the active plan ends (reason `reassigned`)
    and the next plan starts under the new policy. The only way to change a stored
    assignment (TA6.5 section 3); development accounts only until TA7."""
    from app.services.teaching import assign
    from app.services.teaching import orchestrator as orch
    user = _user(db, email)
    row = assign.current(db, user.id, "singly", "agent_practice")
    active = orch.active_run(db, user.id)
    if row is None:
        print(f"no assignment yet: the first plan will store {settings.tutor_agent_policy!r} (TUTOR_AGENT_POLICY)")
    else:
        print(f"policy {row.policy} ({row.policy_version}), from {row.source}, since {row.assigned_at:%Y-%m-%d %H:%M}")
        for h in (row.detail or {}).get("history") or []:
            extra = f" by {h['by']}: {h['reason']}" if h.get("by") else ""
            print(f"  {h['at'][:16]} {h.get('from', '-')} -> {h['policy']} ({h['source']}){extra}")
    if active is not None:
        print(f"active plan {active.id}: {active.assigned_policy}, revision {active.revision}")
    if policy is None:
        return 0
    if not by or not reason:
        raise SystemExit("Say who changes it and why: --by and --reason.")
    if row is not None and row.policy == policy:
        print(f"already {policy}: nothing to change.")
        return 0
    if not apply:
        print(f"Dry run: would assign {policy!r}" + (f" and end plan {active.id}" if active else "")
              + ". Add --apply to change it.")
        return 0
    out = orch.reassign(db, user.id, policy, by=by, reason=reason)
    print(f"assigned {out['policy']} (was {out['previous'] or 'none'})"
          + (f"; plan {out['ended_run']} ended (reassigned)" if out["ended_run"] else ""))
    return 0


# ── TA5: decisions ─────────────────────────────────────────────────────────────

TRIGGER_WORDS = {"start": "the plan started", "item_done": "an item was finished",
                 "wrong_answer": "a wrong answer", "probe_answered": "a prediction was answered",
                 "guided_answered": "a side task was answered", "demo_done": "a demo was watched"}


def decisions_cmd(db, email: str, run_id: str | None) -> int:
    user = _user(db, email)
    q = select(TeachingDecision).where(TeachingDecision.user_id == user.id)
    if run_id:
        q = q.where(TeachingDecision.run_id == run_id)
    rows = list(db.execute(q.order_by(TeachingDecision.created_at)).scalars())
    if not rows:
        print("No decisions recorded.")
        return 0
    current = None
    for r in rows:
        if r.run_id != current:
            current = r.run_id
            run = db.get(TeachingRun, r.run_id)
            print(f"\nplan {r.run_id} ({run.assigned_policy}, {(run.state or {}).get('plan')}, {run.status})")
        d = decisions.plain(r)
        who = d["executor"] or "-"
        line = f"  r{d['revision']:<3} {TRIGGER_WORDS.get(d['trigger'], d['trigger'])}: {d['did'] or '(nothing ran)'}"
        line += f"  [{d['status']}, {who}{', ' + d['mode'] if d['mode'] != 'on' else ''}]"
        print(line)
        if d["why"]:
            print(f"        why: {d['why']}")
        if d["model_proposed"]:
            verdict = "allowed" if d["allowed"] else f"refused: {d['refused_because']}"
            print(f"        model proposed: {d['model_proposed']} ({verdict}); rule would: {d['rule_would']}")
            if d["model_reason"]:
                print(f"        model's reason (teacher only): {d['model_reason']}")
        elif d["fallback"]:
            print(f"        the rule ran: {d['fallback']}")
        if d["latency_ms"] is not None and d["model"]:
            u = d["usage"] or {}
            print(f"        {d['latency_ms']} ms, {u.get('input_tokens')} in / {u.get('output_tokens')} out tokens")
    return 0


def _title_of(row, cid: str | None) -> str:
    """A candidate in words, from what the decision was shown."""
    if not cid:
        return ""
    for c in (row.input or {}).get("candidates") or []:
        if c.get("id") == cid:
            return c.get("title") or cid
    key = (((row.input or {}).get("_server") or {}).get("card_keys") or {}).get(cid)
    if key:
        return C.title_of(key)
    r = C.resource(cid) if cid.startswith("res-") else None
    return f"{r[2]} (it was not offered this)" if r else "something it was not offered"


def _name(item_key: str | None) -> str | None:
    return C.title_of(item_key)


ACTION_WORDS = {"practice": "Practise", "review": "Review", "transfer": "Check without hints",
                "challenge": "Check without hints", "diagnose": "A diagram question", "assess": "A retention check",
                "pause": "Pause the plan", "finish": "End the plan", "offer": "Offer", "ask": "Ask",
                "demonstrate": "Show", "explain": "Give a hint:", "video": "Show a video:",
                "repair": "Ask for the change on the diagram:", "back": "Send them back to their exercise",
                "retry": "Let them try again on their own"}


def _option(row, action: str | None, cid: str | None) -> str:
    if not action:
        return "(nothing)"
    title = _title_of(row, cid)
    return f"{ACTION_WORDS.get(action, action)} {title}".strip()


def _situation(row) -> str:
    inp = row.input or {}
    sit = inp.get("situation") or {}
    trig = TRIGGER_WORDS.get(row.trigger, row.trigger)
    if row.kind == "between":
        last = sit.get("last_item") or {}
        done = sit.get("items_done_this_plan", 0)
        prev = (f" The last one: {_name(last.get('item'))}, done {last.get('how')}." if last else "")
        return f"Between exercises ({trig}). {done} done in this plan.{prev}"
    parts = [f"On {_name(sit.get('item'))}: {trig}."]
    if sit.get("side_item"):
        parts.append(f"Side task {_name(sit['side_item'])}: "
                     f"{sit.get('side_answer') or sit.get('side_outcome') or 'answered'}.")
    if sit.get("wrong_on_this_step"):
        parts.append(f"Wrong {sit['wrong_on_this_step']}x on this step.")
    if sit.get("wrong_after_help"):
        parts.append(f"Wrong {sit['wrong_after_help']}x after help.")
    if sit.get("predictions_asked"):
        parts.append(f"{sit['predictions_asked']} prediction(s) asked.")
    if sit.get("declined_help"):
        parts.append("They said they would fix it themselves.")
    elif sit.get("accepted_teaching"):
        parts.append("They took the teacher's help in this episode.")
    used = [_name(u) if u.startswith(("lab:", "ta:", "op:")) else u for u in sit.get("used") or []]
    if used:
        parts.append("Already used: " + ", ".join(used) + ".")
    return " ".join(parts)


def cost_report(rows) -> dict:
    """The planner's calls by (policy, mode, source): decisions, provider calls, tokens,
    the estimated dollars (live, fake and unrecorded calls kept apart: only a live call is
    billed), latency. Pure: the rows are read by the caller."""
    from app.services.teaching import cost
    groups: dict = {}
    for r in rows:
        key = (r.policy, r.mode, decisions.source_of(r))
        g = groups.setdefault(key, {"decisions": 0, "estimates": [], "latency": []})
        g["decisions"] += 1
        if r.model:
            g["estimates"].append(cost.estimate(r.model, r.usage, client=r.client))
            if r.latency_ms is not None:
                g["latency"].append(r.latency_ms)
    out = []
    for (policy, mode, source), g in sorted(groups.items()):
        t = cost.add_up(g["estimates"])
        lat = sorted(g["latency"])
        out.append({"policy": policy, "mode": mode, "source": source, "decisions": g["decisions"],
                    "calls": t["calls"], "input_tokens": t["input_tokens"], "output_tokens": t["output_tokens"],
                    "usd": t["usd"], "unpriced": t["unpriced"],
                    "latency_p50_ms": lat[len(lat) // 2] if lat else None,
                    "latency_p95_ms": lat[min(len(lat) - 1, int(round(0.95 * (len(lat) - 1))))] if lat else None})
    billed = {"billed": [], "fake": [], "unrecorded": []}
    for r in rows:
        if r.model:
            e = cost.estimate(r.model, r.usage, client=r.client)
            billed["billed" if e["billed"] else "fake" if e["billed"] is False else "unrecorded"].append(e)
    return {"rates": {"source": cost.SOURCE, "checked": cost.CHECKED, "table": cost.RATES},
            "groups": out, "totals": {k: cost.add_up(v) for k, v in billed.items()}}


def cost_cmd(db, since: str | None, out: Path | None) -> int:
    """What the planner's calls cost (TA6.5 section 9): by policy, mode and where each
    move came from. Read-only; no model call."""
    q = select(TeachingDecision)
    if since:
        from datetime import datetime
        q = q.where(TeachingDecision.created_at >= datetime.fromisoformat(since))
    rows = list(db.execute(q.order_by(TeachingDecision.created_at)).scalars())
    rep = cost_report(rows)
    print(f"decisions: {len(rows)}; rates from {rep['rates']['source']} (checked {rep['rates']['checked']})")
    print(f"  {'policy':<13}{'mode':<8}{'source':<12}{'decisions':>10}{'calls':>7}{'tokens in':>11}"
          f"{'tokens out':>11}{'est. $':>11}{'p50 ms':>8}{'p95 ms':>8}")
    for g in rep["groups"]:
        print(f"  {g['policy']:<13}{g['mode']:<8}{g['source']:<12}{g['decisions']:>10}{g['calls']:>7}"
              f"{g['input_tokens']:>11}{g['output_tokens']:>11}{g['usd']:>11.6f}"
              f"{g['latency_p50_ms'] if g['latency_p50_ms'] is not None else '-':>8}"
              f"{g['latency_p95_ms'] if g['latency_p95_ms'] is not None else '-':>8}"
              + (f"  ({g['unpriced']} calls with no token counts)" if g["unpriced"] else ""))
    t = rep["totals"]
    print(f"  billed (live calls): {t['billed']['calls']} calls, ${t['billed']['usd']:.6f}")
    print(f"  fake model (not billed; what the same tokens would cost): {t['fake']['calls']} calls, "
          f"${t['fake']['usd']:.6f}")
    if t["unrecorded"]["calls"]:
        print(f"  client not recorded (older rows): {t['unrecorded']['calls']} calls, ${t['unrecorded']['usd']:.6f}")
    if out:
        out.write_text(json.dumps(rep, indent=2, default=str), encoding="utf-8")
        print(f"wrote {out}")
    return 0


def outcomes_cmd(db, email: str | None, since: str | None, out: Path | None) -> int:
    """What came after each difficulty, by assigned group (TA6.6 section 8). Read-only; no model
    call. Learners are counted, never named."""
    from datetime import datetime
    from app.services.teaching import outcomes
    rep = outcomes.report(db, _profiles(db, email), datetime.fromisoformat(since) if since else None)
    print("\n".join(outcomes.lines(rep)))
    if out:
        out.write_text(json.dumps(rep, indent=2, default=str), encoding="utf-8")
        print(f"wrote {out}")
    return 0


def compare_cmd(db, since: str | None, sheet: Path | None, seed: int) -> int:
    import random
    import statistics
    q = select(TeachingDecision).where(TeachingDecision.input.isnot(None))
    if since:
        from datetime import datetime
        q = q.where(TeachingDecision.created_at >= datetime.fromisoformat(since))
    rows = list(db.execute(q.order_by(TeachingDecision.created_at)).scalars())
    asked = [r for r in rows if r.status not in decisions.ACTIVE + decisions.SHADOW_ACTIVE]
    print(f"decisions the agent was asked for: {len(rows)} ({len(asked)} finished)")
    if not asked:
        return 0
    by_status = Counter(r.status for r in asked)
    by_exec = Counter(r.executor or "-" for r in asked if r.mode == "on")
    print(f"  status: {dict(by_status)}")
    print(f"  ran (agent runs): {dict(by_exec)}")
    proposed = [r for r in asked if r.proposal]
    refused = Counter((r.verdict or {}).get("reason") for r in asked if r.verdict and not r.verdict.get("ok"))
    details = Counter(f"{(r.verdict or {}).get('reason')}:{(r.verdict or {}).get('detail')}"
                      for r in asked if r.verdict and not r.verdict.get("ok"))
    print(f"  the model answered {len(proposed)}; the server refused {sum(refused.values())}: {dict(refused)}")
    for k, n in details.most_common(10):
        print(f"      {n:>4}  {k}")
    fallbacks = Counter(r.fallback_reason for r in asked if r.fallback_reason)
    print(f"  the rule ran instead: {dict(fallbacks) or 0}")
    gone = set(db.execute(select(TeachingEvent.decision_id).where(TeachingEvent.kind == "suggestion_dropped")).scalars())
    print(f"  chosen by the model, then dropped before it was on screen: {sum(r.executor == 'agent' and r.id in gone for r in asked)}")
    same_action = sum(1 for r in proposed if r.proposal.get("action") == (r.rule_proposal or {}).get("action"))
    same_both = sum(1 for r in proposed if r.proposal.get("action") == (r.rule_proposal or {}).get("action")
                    and (r.proposal.get("candidate_id") or None) == ((r.rule_proposal or {}).get("candidate") or None))
    if proposed:
        print(f"  agreement with the rule: same action {same_action}/{len(proposed)}, "
              f"same action and item/resource {same_both}/{len(proposed)}")
        by_trigger = Counter((r.trigger, r.proposal.get("action") == (r.rule_proposal or {}).get("action"))
                             for r in proposed)
        for trig in sorted({t for t, _ in by_trigger}):
            print(f"      {trig:<16} agree {by_trigger[(trig, True)]:>3}  differ {by_trigger[(trig, False)]:>3}")
    called = [r for r in asked if r.model]
    tin = sum(((r.usage or {}).get("input_tokens") or 0) for r in called)
    tout = sum(((r.usage or {}).get("output_tokens") or 0) for r in called)
    lat = sorted(r.latency_ms for r in called if r.latency_ms is not None)
    if lat:
        p95 = lat[min(len(lat) - 1, int(round(0.95 * (len(lat) - 1))))]
        print(f"  cost: {len(called)} calls, {tin} input + {tout} output tokens; latency median "
              f"{statistics.median(lat):.0f} ms, p95 {p95} ms, max {lat[-1]} ms")
    changed = [r.id for r in proposed if not decisions.replay(db, r.id)["same"]]
    print(f"  stored proposals re-checked by today's guards (no model call): "
          f"{len(proposed) - len(changed)} same, {len(changed)} would now be judged differently"
          + (f": {changed[:5]}" if changed else ""))

    if sheet is None:
        return 0
    differ = [r for r in proposed if (r.proposal.get("action"), r.proposal.get("candidate_id") or None)
              != ((r.rule_proposal or {}).get("action"), (r.rule_proposal or {}).get("candidate") or None)]
    rng = random.Random(seed)
    rng.shuffle(differ)
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font
    from openpyxl.worksheet.datavalidation import DataValidation
    wb = Workbook()
    ws = wb.active
    ws.title = "compare"
    ws.append(["#", "What happened", "Option A", "Option B", "Better (A / B / same / neither)", "Why (optional)"])
    for c in ws[1]:
        c.font = Font(name="Arial", bold=True)
    key = []
    for i, r in enumerate(differ, 1):
        agent = _option(r, r.proposal.get("action"), r.proposal.get("candidate_id"))
        rule = _option(r, (r.rule_proposal or {}).get("action"), (r.rule_proposal or {}).get("candidate"))
        first_is_agent = rng.random() < 0.5
        a, b = (agent, rule) if first_is_agent else (rule, agent)
        ws.append([i, _situation(r), a, b, "", ""])
        key.append({"row": i, "decision_id": r.id, "A": "agent" if first_is_agent else "rule",
                    "B": "rule" if first_is_agent else "agent", "allowed": (r.verdict or {}).get("ok")})
    dv = DataValidation(type="list", formula1='"A,B,same,neither"', allow_blank=True)
    ws.add_data_validation(dv)
    if differ:
        dv.add(f"E2:E{len(differ) + 1}")
    for col, width in zip("ABCDEF", (5, 70, 45, 45, 18, 40)):
        ws.column_dimensions[col].width = width
    for row in ws.iter_rows(min_row=2):
        for c in row:
            c.font = Font(name="Arial")
            c.alignment = Alignment(wrap_text=True, vertical="top")
    notes = wb.create_sheet("how to fill")
    for line in ("Each row is one moment in a practice session where two teaching programs chose differently.",
                 "'What happened' says what the student had just done. Options A and B are the two choices, in a "
                 "random order: nothing says which program chose which.",
                 "In column E pick A, B, same (equally good) or neither (both wrong for this student). "
                 "Column F is optional.",
                 "The exercises' answers are never shown to the student by either option; 'Show the finished "
                 "program' is the one option that shows the answer."):
        notes.append([line])
        notes.cell(row=notes.max_row, column=1).font = Font(name="Arial")
    notes.column_dimensions["A"].width = 120
    sheet.parent.mkdir(parents=True, exist_ok=True)
    wb.save(sheet)
    key_path = sheet.with_name(sheet.stem + ".key.json")
    key_path.write_text(json.dumps({"seed": seed, "rows": key}, indent=1), encoding="utf-8")
    print(f"\nblind sheet: {sheet} ({len(differ)} decisions where the two differ)")
    print(f"key (keep it from the teachers): {key_path}")
    return 0


# ── the lines a teacher reads before students do (TA6) ─────────────────────────

RISK = {
    "answer": "Shown while the student is still working on the step: it must not give the answer away.",
    "claim": "Tells the student something about their own progress: it must not claim more than the record shows.",
    "outside": "An outside video: check it does not just show the whole solution.",
    "idea": "States a wrong idea as a choice: it should read like a real student's reason, and be wrong.",
}
_WORKING_INTENTS = frozenset({"feedback", "offer", "ask", "demonstrate", "explain"})
_WORKING_ALSO = frozenset({"declined", "back", "slip", "repaired"})
_AFTER = frozenset({"check_wrong", "explain_offer", "explain_ask", "explain_right", "explain_wrong"})
_MAP_CLAIMS = ("map:", "map_progress", "map_checked", "map_so_far:")     # the map's lines about what the student did or needs
_MISSING = [("need_families", {"need": 3, "have": 1}), ("need_facets", {}), ("need_transfer", {}),
            ("need_after_failure", {"need": 2, "have": 1}), ("need_cross_context", {}),
            ("need_targeted_counterevidence", {}), ("recheck_due", {"window_days": 30}),
            ("insufficient_bank", {}), ("steps", {}), ("end_to_end", {}), ("boundary", {"case": "one_node"}),
            ("skills", {"ids": ["KC01", "KC02"]}), ("operations", {"ids": ["insertAtTail"]})]


# what Mira suggests next: the lines that say how a question went or what is still open, and the ones that give an answer
_NEXT_CLAIMS = ("next:reason", "next:cause", "next:mistake", "next:missed", "next:remaining", "next:later", "next:map", "next:outcome",
                "next:checked", "next:repeat")
_NEXT_ANSWERS = ("next:tell", "next:lost")


def student_lines() -> list[dict]:
    """Every line the Tutor Agent can show a student, read from the code's own tables,
    with where it shows and, for the high-risk ones, why a teacher should read it first
    (doc TA6 item 4). Pure: no database, no model."""
    from app.services import adaptive_lessons
    from app.services.static_questions import TEMPLATES
    from app.services.teaching import items as ta_items
    from app.services.teaching import orchestrator as orch
    from app.services.teaching import questions, turns
    from app.services.teaching import tasks as T
    from app.services.tutor_agent import CONCEPT_RESOURCE_LIBRARY
    out: list[dict] = []

    def add(where, key, text, risk=None, context=""):
        if text:
            out.append({"risk": "high" if risk else "normal", "why": RISK[risk] if risk else "", "where": where,
                        "text": text, "context": context, "key": key})

    for key, (intent, text, buttons) in turns.LINES.items():
        working = (intent in _WORKING_INTENTS or key in _WORKING_ALSO) and key not in _AFTER
        add("Mira says" + (" (also the note on the board)" if key in orch.SAY else ""), f"line:{key}", text,
            "answer" if working else None)
        for action, label in buttons:
            add("A button under Mira", f"button:{key}:{action}", label)
    for key, text in turns.WHY.items():
        add("Why this exercise (under its title)", f"why:{key}", text, "claim")
    for key, text in questions.REPLIES.items():
        add("Mira's answer to a typed question", f"reply:{key}", text, "answer")
    for key, text in questions.HOW_TO.items():
        add("Mira's answer to 'how does this work?'", f"how_to:{key}", text)
    for key, text in assessment.SAY_RESULT.items():
        add("Progress page: where a skill stands", f"result:{key}", text, "claim")
    for key, text in assessment.SAY_RESULT_OPERATION.items():
        add("Progress page: where an operation stands", f"result_operation:{key}", text, "claim")
    for key, text in assessment.SAY_RESULT_SCOPE.items():
        add("Progress page: where the basics stand", f"result_scope:{key}", text, "claim")
    for key, text in assessment.SAY_RETENTION.items():
        add("Progress page: the later check", f"retention:{key}", text, "claim")
    for code, sample in _MISSING:
        cases = {"one_node": "a list with one node"}
        add("Progress page: what is still needed", f"missing:{code}",
            assessment._say_missing({"code": code, **sample}, cases), "claim")
    for key, text in assessment.SAY_PLAN.items():
        add("A challenge that cannot start", f"plan:{key}", text, "claim")
    for key, text in orch.MILESTONE_SAY.items():
        add("A milestone card", f"milestone:{key}", text, "claim")
    for key, text in orch.HOW.items():
        add("The plan's summary: how an exercise went", f"how:{key}", text, "claim")
    for name in T.LAB_TASKS:
        t = adaptive_lessons.TASKS[name]
        kind = {"demo": "a demo", "probe": "a prediction", "practice": "an exercise", "transfer": "a check",
                "diagnose": "a diagram question", "entry": "a diagram question"}.get(t.phase, t.phase)
        where = f"Exercise '{t.title}' ({kind})"
        add(where, f"lab:{name}:title", t.title)
        add(where, f"lab:{name}:prompt", t.prompt, "answer" if t.phase == "demo" else None)
        add(where, f"lab:{name}:caption", t.caption)
        add(f"Hint for '{t.title}'", f"lab:{name}:hint", t.hint, "answer", context=t.prompt)
    for name, it in ta_items.ITEMS.items():
        where = f"Explain-back '{it['title']}'"
        for field in ("title", "prompt", "caption"):
            add(where, f"ta:{name}:{field}", it.get(field))
        for oid, text in it["options"]:
            add(where + ": a reason to pick", f"ta:{name}:option:{oid}", text,
                None if oid == it["answer"] else "idea")
        add(where + ": after a wrong reason", f"ta:{name}:compare", (it.get("compare") or {}).get("say"))
    for op, t in TEMPLATES.items():
        code = t.get("pseudocode") or []
        for i, h in enumerate(t.get("step_hints") or []):
            add(f"Hint for step {i + 1} of {op}", f"step_hint:{op}:{i}", h, "answer",
                context=code[i] if i < len(code) else "")
        add(f"Hint for {op} (an order mostly wrong, or no step hint)", f"op_hint:{op}", t.get("hint"), "answer",
            context=" / ".join(code))
    add("Hint when no other hint fits (diagram exercises)", "fallback:lab", orch.FALLBACK_HINT["lab"], "answer")
    add("Hint when no other hint fits (code exercises, and while a bug line is looked for)", "fallback:item",
        orch.FALLBACK_HINT["item"], "answer")
    add("Hint for an order with another operation's line in it", "foreign",
        orch.FOREIGN_HINT.format(line="curr = head.next;"), "answer")
    from app.services.teaching import baseline
    for where, key, text, risk in baseline.all_lines():
        add(f"A lesson question (the game's rule): {where}", key, text, risk)
    for n, own in ((5, 3), (5, 0), (1, 1), (1, 0)):
        add(f"A new lesson, the memory group only: the last lesson ({n} questions, {own} on their own)",
            f"welcome_back:{n}:{own}", turns.welcome_back(n, own), "claim")
    # the first lesson's warm-up (placement.py): the same in every group, no model
    from app.services.teaching import placement
    add("The first lesson's warm-up: Mira on its first screen, after the unit's idea", "placement:welcome",
        placement.WARM_UP)
    add("The first lesson's warm-up: Mira on each of its questions (n = 1, 2, ...)", "placement:intro",
        placement.INTRO.format(n=1))
    add("The first lesson's warm-up: Mira beside its example", "placement:example", placement.EXAMPLE_LINE)
    for how, text in placement.DONE_TITLE.items():
        add(f"The first lesson's warm-up: the title when it ends ({how})", f"placement:done_title:{how}", text)
    for how, text in placement.DONE.items():
        add(f"The first lesson's warm-up: Mira when it ends ({how})", f"placement:done:{how}",
            f"{text} {baseline.LESSON_HOW}")
    for table, when in ((placement.LABELS, "during"), (placement.AFTER, "after")):
        for action, label in table.items():
            add(f"The first lesson's warm-up: a button ({when} it)", f"placement:button:{when}:{action}", label)
    # finding a starting point before any unit (placement_first.py, TA6.6 phase B), and the
    # new questions it may ask (placement_bank.py): the same in every group, no model
    from app.services.teaching import placement_bank, placement_first
    for where, key, text in placement_first.texts():
        add(where, f"starting_point:{key}", text)
    for item, part, text in placement_bank.texts():
        add(f"Find your starting point: question {item}, its {part.split(':')[0]}", f"{item}:{part}", text)
    # the profile after it and the learning map (TA6.6 phases C and D): the same in every group, no model
    from app.services.teaching import learning_path, placement_report
    for where, key, text in placement_report.texts():
        add(where, key, text, "claim")
    for where, key, text in learning_path.texts():
        add(where, key, text, "claim" if key.startswith(_MAP_CLAIMS) and not key.endswith(":title") else None)
    # what Mira suggests next (TA6.6 phases E to G) and Unit 1's short questions: the same words in every group
    from app.services.teaching import next_rules
    for where, key, text in next_rules.texts():
        add(where, key, text, "answer" if key.startswith(_NEXT_ANSWERS) or ":tell:" in key or (key.startswith("ub:") and key.endswith(":hint"))
            else "claim" if key.startswith(_NEXT_CLAIMS) else None)
    # the checks for what an operation still needs, and "done" and "checked" in the same words on every page
    from app.services.teaching import check_bank, standing
    for where, key, text in check_bank.texts():
        add(where, key, text, "answer" if ":tell:" in key else None)
    for where, key, text in standing.texts():
        add(where, key, text, "claim")
    # Group B on a lesson question: the model writes Mira's words (checked by delivery.py,
    # never listed here); these are the fixed words around them
    from app.services.teaching import lesson_teacher
    for key, (title, text) in lesson_teacher.DEFAULT.items():
        add("A lesson question, Group B: Mira's title when the model gives none", f"b_default:{key}:title", title)
        add("A lesson question, Group B: Mira's words when the model gives none", f"b_default:{key}:words", text)
    for key, title in lesson_teacher.TITLE.items():
        add("A lesson question, Group B: the title over Mira's own line", f"b_title:{key}:title", title)
    for rid, buttons in orch.OFFER_BUTTONS.items():
        for action, label in buttons:
            add("A lesson question, Group B: a button under Mira's offer", f"b_button:{rid}:{action}", label)
    for concept, vids in CONCEPT_RESOURCE_LIBRARY.items():
        for v in vids:
            add(f"Video ({concept.replace('_', ' ')})", f"video:{concept}", v.get("title"), "outside",
                context=v.get("url", ""))
    out.sort(key=lambda r: r["risk"] != "high")                    # stable: high-risk first, each group in order
    return out


def open_decisions() -> list[dict]:
    """What a teacher still has to decide about finding a starting point, the learning profile, the
    map and what Mira suggests next (TA6.6): the question, and what the code does until then. A
    learner sees none of this."""
    from app.services.teaching import next_rules, placement_engine, placement_report
    out = [{"part": "Finding a starting point: the questions and the rules", "about": d["about"], "now": d["now"],
            "key": f"placement_rules: decision {d['decision']} of the Phase A list" if d.get("decision") else "placement_rules"}
           for d in placement_engine.load()["waits_for_the_teacher"]]
    return out + [{"part": "The learning profile and the suggested unit", "about": about, "now": now, "key": "placement_report"}
                  for about, now in placement_report.decisions()] + [
        {"part": "What Mira suggests next", "about": d["about"], "now": d["now"], "key": "next_rules"}
        for d in next_rules.load()["waits_for_the_teacher"]]


def misconception_texts() -> list[dict]:
    """The catalog's wording of each wrong idea and its correction: the teacher view
    names a guess by its belief, Quinn's cards use both, and the study's tutor reads the
    belief (never the correction while a student is solving)."""
    from app.services import misconceptions as mc
    return [{"id": m.id, "unit": m.unit, "operations": ", ".join(sorted(m.mutants)), "belief": m.belief,
             "correction": m.correction} for m in mc.CATALOG.values()]


def check_questions() -> list[dict]:
    """The check bank as a teacher reads it: one row per question, with what it counts for."""
    from app.services import curriculum
    from app.services.static_questions import TEMPLATES
    from app.services.teaching import assessment, check_bank, next_rules
    unit = {op: n for n, u in enumerate(curriculum.UNITS, 1) for op in u.ops}
    said: dict[str, list[tuple[str, str]]] = {}
    for _, key, text in check_bank.texts():
        item, part = key.split(":")[0] + ":" + key.split(":")[1], key.split(":", 2)[2]
        said.setdefault(item, []).append((part, text))
    out = []
    for key, it in check_bank.items().items():
        op, shows, parts = it["operation"], it["shows"], dict(said[key])
        cases = {c["id"]: c["say"]
                 for c in assessment.rubric()["operations"][op].get("boundary_cases") or ()}
        counts = [f"The step: {TEMPLATES[op]['pseudocode'][shows['line']]}"] if shows.get("line") is not None else []
        counts += [f"The special case: {cases[shows['case']]}"] if shows.get("case") else []
        counts += ["The whole operation, in order"] if shows.get("whole") else []
        lists = [f"{name}: {' -> '.join(map(str, values)) or 'empty'}" for name, values in it["board"]["lists"]]
        lists += [f"{k}: {it['board'][k]}" for k in ("value", "index") if it["board"].get(k) is not None]
        lists += [f"already done: {line}" for line in it["board"].get("run") or ()]
        if it["kind"] == "order":
            code, right = ["(lines to put in order)", *it["lines"], *(f"{x}   (does not belong)" for x in it["extra"])], \
                [" / ".join(it["lines"][i] for i in order) for order in it["orders"]]
            wrong = []
        else:
            good = {o.get("id") for o in it["options"] if o.get("right")}
            choices = {k.split(":", 1)[1]: v for k, v in parts.items() if k.startswith("choice:")}
            tells = {k.split(":", 1)[1]: v for k, v in parts.items() if k.startswith("tell:") and k != "tell:works"}
            code = it["code"]
            right = [v for k, v in choices.items() if k in good or k not in tells]
            wrong = [f"{choices[k]}  →  {v}" for k, v in tells.items()]
        out.append({"id": key, "unit": unit[op], "operation": TEMPLATES[op]["title"], "skill": next_rules.skill_words(it["skill"])["name"],
                    "shows": "\n".join(counts) or "The skill alone", "question": f"{parts['title']}\n{parts['prompt']}",
                    "list": "\n".join(lists), "code": "\n".join(code), "right": "\n".join(right), "wrong": "\n".join(wrong), "works": it["works"]})
    return sorted(out, key=lambda r: r["unit"])


def lines_cmd(sheet: Path | None) -> int:
    rows, ms = student_lines(), misconception_texts()
    high = [r for r in rows if r["risk"] == "high"]
    by = Counter(r["why"] for r in high)
    print(f"{len(rows)} lines a student can see, {len(high)} worth a teacher's look first:")
    for why, n in by.most_common():
        print(f"  {n:4}  {why}")
    print(f"{len(ms)} misconception texts (belief + correction).")
    todo = open_decisions()
    print(f"{len(todo)} decisions about the starting point, the profile and the map wait for a teacher.")
    if sheet is None:
        print("Write the sheet for the teacher with --sheet lines.xlsx")
        return 0
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    from openpyxl.worksheet.datavalidation import DataValidation
    yellow = PatternFill("solid", fgColor="FFF2CC")
    red = PatternFill("solid", fgColor="F8CBAD")
    wb = Workbook()
    me = wb.active
    me.title = "Read me"
    for line in (
            "Before students use the Tutor Agent: the lines it can show them, for a teacher's check.",
            "",
            "Sheet 'Lines': one row per sentence the program has ready for a student (Mira's lines, hints, the "
            "progress page, exercise texts, videos). Rows marked 'high' come first: read those; the rest are "
            "there to look up.",
            "Not on that sheet: the fixed words of the pages themselves (for example the line above the units "
            "on the map that says what Started, Done and Checked mean) and what the model writes live in Group B.",
            "Sheet 'Check questions': the 84 questions that are only used to check an operation or a skill, one "
            "row each: the list, the code, what a student reads after each choice, and what an answer counts for.",
            "Sheet 'Misconceptions': how each wrong idea and its correction are worded.",
            "Sheet 'Decisions': what is still open about finding a starting point, the learning profile, the "
            "learning map and what Mira suggests next, and what the program does until you decide.",
            "",
            "Fill in only the yellow columns:",
            "  Your check: OK (keep it), Change (write the new wording next to it), or Remove.",
            "  Your wording: the sentence as you want students to see it.",
            "  Note: anything else (why, or where it goes wrong).",
            "",
            "What 'high' means:",
            *(f"  {v}" for v in RISK.values()),
            "",
            "'Context' shows what a hint is about (the code line of that step, or the exercise), so you can "
            "judge whether it gives the step away. 'Key' is for the developer: it says where the line lives "
            "in the code.",
            "",
            "Example of a filled row (Lines sheet):",
            "  Text: 'Stop at the second-to-last node.'   Your check: Change   Your wording: 'Which node has "
            "to stay in the list, and how do you know you are standing on it?'   Note: names the stop rule.",
    ):
        me.append([line])
        me.cell(row=me.max_row, column=1).font = Font(name="Arial", bold=line.startswith("Before"))
    me.column_dimensions["A"].width = 130

    def table(ws, head, data, widths, teacher_cols, choices):
        ws.append(head)
        for c in ws[1]:
            c.font = Font(name="Arial", bold=True)
            c.alignment = Alignment(wrap_text=True, vertical="top")
        for row in data:
            ws.append(row)
        for col, w in zip("ABCDEFGHIJKLMNO", widths):
            ws.column_dimensions[col].width = w
        for r in ws.iter_rows(min_row=2):
            for c in r:
                c.font = Font(name="Arial")
                c.alignment = Alignment(wrap_text=True, vertical="top")
        for col in teacher_cols:
            ws[f"{col}1"].fill = yellow
            for i in range(2, len(data) + 2):
                ws[f"{col}{i}"].fill = yellow
        dv = DataValidation(type="list", formula1=f'"{choices}"', allow_blank=True)
        ws.add_data_validation(dv)
        if data:
            dv.add(f"{teacher_cols[0]}2:{teacher_cols[0]}{len(data) + 1}")
        ws.freeze_panes = "A2"
        ws.auto_filter.ref = ws.dimensions

    ws = wb.create_sheet("Lines")
    table(ws, ["#", "Risk", "Why check it", "Where the student sees it", "Text", "Context", "Key (developer)",
               "Your check", "Your wording", "Note"],
          [[i, r["risk"], r["why"], r["where"], r["text"], r["context"], r["key"], "", "", ""]
           for i, r in enumerate(rows, 1)],
          (5, 8, 34, 30, 60, 40, 24, 12, 45, 30), ["H", "I", "J"], "OK,Change,Remove")
    for i, r in enumerate(rows, 2):
        if r["risk"] == "high":
            ws[f"B{i}"].fill = red
    wc, asked = wb.create_sheet("Check questions"), check_questions()
    table(wc, ["#", "Unit", "Operation", "Skill", "What a right answer counts for", "Question", "The list", "The code", "Right answer",
               "Wrong choices, and what the student reads", "What the student reads when it is right", "Id (developer)", "Your check", "Your wording", "Note"],
          [[i, r["unit"], r["operation"], r["skill"], r["shows"], r["question"], r["list"], r["code"], r["right"], r["wrong"], r["works"], r["id"],
            "", "", ""] for i, r in enumerate(asked, 1)],
          (5, 6, 18, 24, 34, 40, 26, 38, 30, 60, 44, 10, 12, 40, 30), ["M", "N", "O"], "OK,Change,Remove")
    wm = wb.create_sheet("Misconceptions")
    table(wm, ["#", "Id (developer)", "Unit", "Operations", "The wrong idea (belief)", "The right idea (correction)",
               "Your check", "Your wording", "Note"],
          [[i, m["id"], m["unit"], m["operations"], m["belief"], m["correction"], "", "", ""]
           for i, m in enumerate(ms, 1)],
          (5, 24, 10, 30, 55, 55, 12, 45, 30), ["G", "H", "I"], "OK,Change belief,Change correction,Both")
    wd = wb.create_sheet("Decisions")
    table(wd, ["#", "Part", "What is open", "What happens now", "Key (developer)", "Your check", "Your decision", "Note"],
          [[i, d["part"], d["about"], d["now"], d["key"], "", "", ""] for i, d in enumerate(todo, 1)],
          (5, 30, 55, 60, 26, 12, 45, 30), ["F", "G", "H"], "OK,Change")
    sheet.parent.mkdir(parents=True, exist_ok=True)
    wb.save(sheet)
    print(f"sheet: {sheet}")
    return 0


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):       # piped or saved on Windows: an arrow in a title must not stop the list
        sys.stdout.reconfigure(errors="replace")
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    sub.add_parser("status", help="runs, facts, profiles, evidence, the catalog")
    c = sub.add_parser("check", help="stored profiles against a full replay of their facts")
    c.add_argument("--email")
    s = sub.add_parser("show", help="one student's profile in plain words")
    s.add_argument("email")
    f = sub.add_parser("fixture", help="one student's facts, de-identified, as JSON")
    f.add_argument("email")
    f.add_argument("out", type=Path)
    r = sub.add_parser("rebuild", help="fold a fixture through this projection")
    r.add_argument("path", type=Path)
    rf = sub.add_parser("refold", help="fold profiles again from their first fact")
    rf.add_argument("--email")
    rf.add_argument("--apply", action="store_true")
    lg = sub.add_parser("legacy", help="the course's own records, as the agent reads them")
    lg.add_argument("email")
    ep = sub.add_parser("episodes", help="one student's learning episodes")
    ep.add_argument("email")
    for name, text in (("context", "what a planner would read about the student"),
                       ("why", "why the context reads differently now than at fact N")):
        cx = sub.add_parser(name, help=text)
        cx.add_argument("email")
        cx.add_argument("--goal")
        cx.add_argument("--mode", default="structured", choices=memory.MODES)
        cx.add_argument("--since", type=int, default=0, help="a consent epoch began after this fact")
        cx.add_argument("--budget", type=int)
        if name == "context":
            cx.add_argument("--as-of", type=int)
        else:
            cx.add_argument("--from", dest="from_seq", type=int, required=True)
            cx.add_argument("--to", type=int)
    a = sub.add_parser("assess", help="one subject judged now or as of fact N, from the whole history")
    a.add_argument("email")
    a.add_argument("subject")
    a.add_argument("--as-of", type=int)
    a.add_argument("--ids", nargs="*")
    pg = sub.add_parser("progress", help="the student's own progress page")
    pg.add_argument("email")
    bk = sub.add_parser("bank", help="what the servable items can show per skill")
    bk.add_argument("--kc")
    cb = sub.add_parser("calibrate", help="thresholds against labelled cases (offline)")
    cb.add_argument("cases", type=Path)
    cb.add_argument("--grid", action="append", default=[], help="knob=v1,v2 (a rubric default)")
    cb.add_argument("--holdout", type=float, default=0.3)
    iv = sub.add_parser("invalidate", help="an item served with a fault stops counting")
    iv.add_argument("ids", nargs="+")
    iv.add_argument("--reason", required=True)
    iv.add_argument("--by", required=True)
    iv.add_argument("--apply", action="store_true")
    dc = sub.add_parser("decisions", help="one student's teaching decisions in plain words (TA5)")
    dc.add_argument("email")
    dc.add_argument("--run")
    cp = sub.add_parser("compare", help="the agent against the rule: agreement, failures, cost, a blind sheet")
    cp.add_argument("--since", help="only decisions from this date (YYYY-MM-DD)")
    cp.add_argument("--sheet", type=Path, help="write a blind sheet for teachers (.xlsx) and its key")
    cp.add_argument("--seed", type=int, default=7)
    cs = sub.add_parser("cost", help="what the planner's calls cost: by policy, mode, live / fake / fallback / shadow")
    cs.add_argument("--since", help="only decisions from this date (YYYY-MM-DD)")
    cs.add_argument("--json", type=Path, help="also write the report as JSON")
    oc = sub.add_parser("outcomes", help="what came after a mistake or help: on their own, again, elsewhere, later (TA6.6)")
    oc.add_argument("--email")
    oc.add_argument("--since", help="only from this date (YYYY-MM-DD)")
    oc.add_argument("--json", type=Path, help="also write the counts as JSON")
    asg = sub.add_parser("assign", help="a student's teaching policy; with a policy and --apply, change it (TA6.5)")
    asg.add_argument("email")
    asg.add_argument("policy", nargs="?", choices=("rule", "agent", "agent_memory"))
    asg.add_argument("--by")
    asg.add_argument("--reason")
    asg.add_argument("--apply", action="store_true")
    ln = sub.add_parser("lines", help="every line a student can see, for a teacher's check (TA6)")
    ln.add_argument("--sheet", type=Path, help="write it as a sheet for the teacher (.xlsx)")
    args = ap.parse_args()
    if args.cmd == "bank":
        return bank_cmd(args.kc)
    if args.cmd == "lines":
        return lines_cmd(args.sheet)
    if args.cmd == "rebuild":
        return rebuild(args.path)
    db = SessionLocal()
    try:
        if args.cmd == "status":
            status(db)
            return 0
        if args.cmd == "check":
            return check(db, args.email)
        if args.cmd == "show":
            show(db, args.email)
            return 0
        if args.cmd == "fixture":
            return fixture(db, args.email, args.out)
        if args.cmd == "refold":
            return refold(db, args.email, args.apply)
        if args.cmd == "episodes":
            return episodes(db, args.email)
        if args.cmd == "context":
            return context(db, args.email, args)
        if args.cmd == "why":
            return why(db, args.email, args)
        if args.cmd == "assess":
            return assess_cmd(db, args.email, args.subject, args.as_of, args.ids)
        if args.cmd == "progress":
            return progress_cmd(db, args.email)
        if args.cmd == "calibrate":
            return calibrate_cmd(db, args.cases, args.grid, args.holdout)
        if args.cmd == "invalidate":
            return invalidate_cmd(db, args.ids, args.reason, args.by, args.apply)
        if args.cmd == "decisions":
            return decisions_cmd(db, args.email, args.run)
        if args.cmd == "compare":
            return compare_cmd(db, args.since, args.sheet, args.seed)
        if args.cmd == "cost":
            return cost_cmd(db, args.since, args.json)
        if args.cmd == "outcomes":
            return outcomes_cmd(db, args.email, args.since, args.json)
        if args.cmd == "assign":
            return assign_cmd(db, args.email, args.policy, args.by, args.reason, args.apply)
        return legacy_preview(db, args.email)
    finally:
        db.close()


if __name__ == "__main__":
    sys.exit(main())
