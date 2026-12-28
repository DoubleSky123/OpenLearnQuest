from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    database_url: str = "postgresql://postgres:postgres@localhost:5432/openlearnquest"
    secret_key: str = "change-me-in-production-use-openssl-rand-hex-32"
    algorithm: str = "HS256"
    access_token_expire_minutes: int = 60 * 24 * 7  # 7 days
    anthropic_api_key: str = ""
    admin_key: str = "change-me-admin-key"
    debug: bool = False
    frontend_origin: str = "http://localhost:5173"
    # Testing only: comma-separated account emails that see every curriculum
    # unit unlocked (progress itself stays real). Leave empty for a class.
    unlock_all_units_for: str = ""
    # Misconception-driven remediation (docs/designs/misconception-npc-implementation.md):
    #   off    — nothing recorded, nothing changes
    #   shadow — tag served items, record evidence, diagnose, log the remediation
    #            that WOULD run; serving is unchanged
    #   ab     — as shadow, and half the students (hash of user id) get remediation
    #   on     — every student gets remediation
    misconception_mode: str = "off"
    # What a student who gets remediation (on / the ab 'targeted' arm) receives,
    # comma-separated: tutor (the tutor is told the misconception), remediation
    # (targeted questions), feedback (the analysis card's "What your choice did").
    # A study that varies ONLY the tutor sets "tutor".
    misconception_channels: str = "tutor,remediation,feedback"
    # Where tags come from: execution (behaviour on the harness boards, unless a
    # teacher labelled the edit) or reviewed (teacher-confirmed labels only).
    misconception_tags: str = "execution"
    # Where find_bug / ordering questions come from:
    #   any      — the class-shared AI pool, then live generation, then authored content
    #   authored — authored content only (_BUGS, TEMPLATES distractors): no pool row,
    #              no model call. A study sets this so every option a student can
    #              pick is one a teacher can label (the pool adds ~450 more edits).
    # fill_blank is always authored. An unknown value refuses to start: a typo must
    # not quietly serve the pool during a study.
    question_source: str = "any"
    # "Teach Quinn", the elective where the student teaches an AI classmate
    # (services/npc_agent.py). Off by default: it shows a new screen to students.
    npc_enabled: bool = False
    # The starting-point lab (services/adaptive_controller.py, the AI Tutor
    # Controller's P1): a few diagram tasks, one suggested first exercise, one
    # trial. Off by default: it shows students a new screen. Always closed while
    # STUDY_ENABLED is on, whatever this says (it would change what one arm sees).
    adaptive_lab_enabled: bool = False
    # What the lab does after a wrong answer on its shared exercise (P2's teaching):
    #   on     — the questions, one-step demos and back-to-the-blank loop
    #   shadow — the plain result, as for any other exercise; the log records what
    #            the teaching WOULD have done (roll out: shadow first, check, then on)
    # An unknown value refuses to start.
    adaptive_lab_teach: str = "on"
    # A research pilot of the lab (P3): the lab asks for its own consent
    # (app/data/adaptive/consent.json) before the first task, and the server
    # refuses to start unless the lab's tasks and rules match the frozen versions
    # (app/data/adaptive/frozen.json, `lab_tool.py freeze`). Export with lab_tool.py.
    adaptive_lab_pilot: bool = False
    # The classroom study (services/study.py). Off by default: nothing changes.
    # On: consent first, then a pre-test, then a stored random assignment
    # (stratified by the pre-test), then practice; post / delayed tests when
    # STUDY_TESTS opens them. The arms only differ under MISCONCEPTION_MODE=ab.
    study_enabled: bool = False
    #   between   — each student is in one arm for the whole course
    #   crossover — the arm alternates by unit (half start targeted, half control)
    study_design: str = "between"
    # Which tests are open, comma-separated: "pre", then "pre,post" at the end of
    # the course, then "pre,post,delayed" 1-2 weeks later. The pre-test is always open.
    study_tests: str = "pre"
    # The Tutor Agent (services/teaching/, docs/tutor-agent/engineering/tutor-agent-development-zh.md):
    #   off    — nothing changes; every /api/teaching route is closed (default)
    #   shadow — the lessons are open and the rule teaches everyone; for a student on an
    #            agent policy the model is also asked (paid), its proposal is only logged
    #   on     — the lessons are open; each student is taught by the policy stored for them
    # Always closed while STUDY_ENABLED or ADAPTIVE_LAB_PILOT is on.
    tutor_agent_mode: str = "off"
    # Who decides the next teaching step: rule (the Game Master + lab rules),
    # agent (the model, current question only), agent_memory (the model with the
    # student's evidence profile and memory). Study arms are stored per student.
    tutor_agent_policy: str = "rule"
    # Memory (TA3), each can be switched off on its own: episode retrieval for the
    # planner's context (the episodes are still recorded), and a model's retelling of a
    # closed episode (off: the fixed template only; model: a background Haiku call whose
    # output is checked before it is used).
    tutor_agent_episodes: bool = True
    tutor_agent_memory_summary: str = "off"
    # The off switch for the model (TA6): off = the Tutor Agent calls no model at all.
    # Every plan, those already running too, gets the rule's decision (each logged as a
    # fallback, reason model_off); episode retellings stay on the template. A plan keeps
    # the policy it was given. Switch the model off first, then the entry
    # (TUTOR_AGENT_MODE=off): docs/tutor-agent/engineering/tutor-agent-runbook-zh.md.
    tutor_agent_model: str = "on"
    # How a student's starting point is found, the same for every group, never with a model:
    #   on    — the first lesson's warm-up (TA6.5 phase D, services/teaching/placement.py):
    #           two to four of the starting-point lab's diagram questions before the first
    #           lesson question (default)
    #   first — placement first (TA6.6 phase B, placement_first.py): "Find your starting
    #           point" can be opened before any unit; a unit card opens its lesson directly
    #   off   — neither (the first question comes first)
    # A warm-up or a placement already under way goes on under the way it began.
    tutor_agent_placement: str = "on"
    # Which units a lesson may be opened in, the same for every group (TA6.6 phase D):
    #   ordered — the course's own order: a unit opens once every unit before it is done (default)
    #   open    — any of the five units at any time (services/teaching/learning_path.py)
    # Only for lessons on /api/teaching. Competitive mode, the old game and the classroom
    # study keep their locks, and no account's record changes: this is not
    # UNLOCK_ALL_UNITS_FOR. The whole TA6.6 experience is `open` with
    # TUTOR_AGENT_PLACEMENT=first. A lesson opened while it was open goes on, is graded and
    # counts after a switch back.
    tutor_agent_map: str = "ordered"
    # What Mira suggests next (TA6.6 Phases E to G, services/teaching/next_step.py):
    #   off — the map suggests the place the starting-point questions gave, and a lesson
    #         goes on in the course's own order (default)
    #   on  — the map's suggestion is one exercise chosen from everything on record, a mistake
    #         or an answer with help is followed by a new question on the same idea, and after
    #         each question Mira says what she suggests next. Group A gets a fixed rule. An
    #         agent policy's planner chooses from the same list (never while the model is off)
    # Has an effect only while a part of TA6.6 is on (TUTOR_AGENT_MAP=open or
    # TUTOR_AGENT_PLACEMENT=first). It is read at every step, so an open lesson
    # follows it too: what was on screen stays, and the next step is the course's own when it is
    # off. Its rules and words are unreviewed drafts: do not open it to students.
    tutor_agent_path: str = "off"

    @field_validator("tutor_agent_mode")
    @classmethod
    def _known_tutor_agent_mode(cls, v: str) -> str:
        v = (v or "off").strip().lower()
        if v not in ("off", "shadow", "on"):
            raise ValueError(f"TUTOR_AGENT_MODE must be 'off', 'shadow' or 'on', not {v!r}")
        return v

    @field_validator("tutor_agent_policy")
    @classmethod
    def _known_tutor_agent_policy(cls, v: str) -> str:
        v = (v or "rule").strip().lower()
        if v not in ("rule", "agent", "agent_memory"):
            raise ValueError(f"TUTOR_AGENT_POLICY must be 'rule', 'agent' or 'agent_memory', not {v!r}")
        return v

    @field_validator("tutor_agent_model")
    @classmethod
    def _known_tutor_agent_model(cls, v: str) -> str:
        v = (v or "on").strip().lower()
        if v not in ("on", "off"):
            raise ValueError(f"TUTOR_AGENT_MODEL must be 'on' or 'off', not {v!r}")
        return v

    @field_validator("tutor_agent_placement")
    @classmethod
    def _known_tutor_agent_placement(cls, v: str) -> str:
        v = (v or "on").strip().lower()
        if v not in ("on", "off", "first"):
            raise ValueError(f"TUTOR_AGENT_PLACEMENT must be 'on', 'off' or 'first', not {v!r}")
        return v

    @field_validator("tutor_agent_map")
    @classmethod
    def _known_tutor_agent_map(cls, v: str) -> str:
        v = (v or "ordered").strip().lower()
        if v not in ("ordered", "open"):
            raise ValueError(f"TUTOR_AGENT_MAP must be 'ordered' or 'open', not {v!r}")
        return v

    @field_validator("tutor_agent_path")
    @classmethod
    def _known_tutor_agent_path(cls, v: str) -> str:
        v = (v or "off").strip().lower()
        if v not in ("off", "on"):
            raise ValueError(f"TUTOR_AGENT_PATH must be 'off' or 'on', not {v!r}")
        return v

    @field_validator("tutor_agent_memory_summary")
    @classmethod
    def _known_memory_summary(cls, v: str) -> str:
        v = (v or "off").strip().lower()
        if v not in ("off", "model"):
            raise ValueError(f"TUTOR_AGENT_MEMORY_SUMMARY must be 'off' or 'model', not {v!r}")
        return v

    @field_validator("study_design")
    @classmethod
    def _known_study_design(cls, v: str) -> str:
        v = (v or "between").strip().lower()
        if v not in ("between", "crossover"):
            raise ValueError(f"STUDY_DESIGN must be 'between' or 'crossover', not {v!r}")
        return v

    @field_validator("study_tests")
    @classmethod
    def _known_study_tests(cls, v: str) -> str:
        parts = [p.strip().lower() for p in (v or "").split(",") if p.strip()]
        bad = [p for p in parts if p not in ("pre", "post", "delayed")]
        if bad:
            raise ValueError(f"STUDY_TESTS takes pre, post, delayed — not {bad}")
        return ",".join(dict.fromkeys(["pre"] + parts))

    @property
    def unlock_all_emails(self) -> set[str]:
        # exact addresses, matched exactly: registration keeps an email's case, so a
        # case-insensitive match would let "Shi.Kun@..." inherit the test account's units
        return {e.strip() for e in self.unlock_all_units_for.split(",") if e.strip()}

    @field_validator("question_source")
    @classmethod
    def _known_question_source(cls, v: str) -> str:
        v = (v or "any").strip().lower()
        if v not in ("any", "authored"):
            raise ValueError(f"QUESTION_SOURCE must be 'any' or 'authored', not {v!r}")
        return v

    @field_validator("adaptive_lab_teach")
    @classmethod
    def _known_lab_teach(cls, v: str) -> str:
        v = (v or "on").strip().lower()
        if v not in ("on", "shadow"):
            raise ValueError(f"ADAPTIVE_LAB_TEACH must be 'on' or 'shadow', not {v!r}")
        return v

    @property
    def authored_only(self) -> bool:
        """QUESTION_SOURCE=authored: no question pool, no live generation."""
        return self.question_source == "authored"


settings = Settings()

if settings.unlock_all_emails:
    import logging
    logging.getLogger(__name__).warning(
        "UNLOCK_ALL_UNITS_FOR is set: all units are unlocked for %s (testing only)",
        ", ".join(sorted(settings.unlock_all_emails)))

if settings.study_enabled:
    import logging
    logging.getLogger(__name__).warning(
        "STUDY_ENABLED: design=%s, tests open=%s, MISCONCEPTION_MODE=%s%s", settings.study_design,
        settings.study_tests, settings.misconception_mode,
        "" if (settings.misconception_mode or "").strip().lower() == "ab"
        else " (not 'ab': both arms get the same tutor)")

if settings.authored_only:
    import logging
    logging.getLogger(__name__).warning(
        "QUESTION_SOURCE=authored: find_bug/ordering come from authored content only "
        "(no question pool, no live generation)")

if "change-me" in settings.secret_key:
    import warnings
    warnings.warn(
        "SECRET_KEY is using the default insecure value. "
        "Set SECRET_KEY in your .env file: openssl rand -hex 32",
        stacklevel=1,
    )

if "change-me" in settings.admin_key:
    import warnings
    warnings.warn(
        "ADMIN_KEY is using the default insecure value. "
        "Set ADMIN_KEY in your .env file.",
        stacklevel=1,
    )
