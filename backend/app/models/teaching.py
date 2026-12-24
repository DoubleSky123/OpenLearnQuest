"""
The Tutor Agent's own records (services/teaching/, docs/tutor-agent/engineering/tutor-agent-development-zh.md
section 03). They never write course data (mastery, attempts, XP, misconceptions,
the study, the lab): the old routes refuse a `ti_` instance id.

teaching_runs       one learning plan. Leaving and coming back resumes it; only an
                    explicit restart starts a new one. `revision` is a compare-and-set
                    counter (two tabs can never both move it). `state` is the server's
                    checkpoint of what is on screen. One ACTIVE run per (user, module,
                    scope): active_slot is "1" while active and NULL after, and NULLs
                    never collide in a unique index.
teaching_instances  every item the server built for the student: the board, what the
                    page may show (public_payload) and what it may never show
                    (private_grading: answers, option tags). prepared -> issued ->
                    shown -> closed.
teaching_events     the facts, append-only, in the student's own order (seq per user,
                    module and scope). Nothing here is ever updated; a correction is a
                    new event.
teaching_requests   one row per accepted request: a resend with the same request_id
                    gets the stored response (no second grading, no second model call);
                    the same id with other content is refused.
learner_profiles    one row per (user, module, scope): the seq counter (TA1) and the
                    projected student state (TA2+), always rebuildable from the events.
learning_evidence   what each fact says about a skill or a misconception (TA2), derived
                    from the events by a versioned projection; never edited, only added.
learning_episodes   one difficulty and what happened around it (TA3): the fact that
                    opened it, what the student saw and did, how it ended, and later
                    retests that refer back to it. Derived from the facts (they carry
                    the episode id), so it can always be rebuilt.
mastery_assessments one recorded judgement (TA4): a skill, an operation or the basic
                    scope is unknown / learning / provisional / verified / needs_check
                    at a cut of the facts, under a rubric version, with the evidence it
                    accepted, the counter-evidence and what is still missing. Written
                    with its `assessment_recorded` fact, only when a judgement changes.
teaching_decisions  one decision about what comes next (TA5): the trigger, the candidate
                    set, what the model was shown, the rule's own proposal (the fallback),
                    the model's business answer, the guard's verdict, what actually ran
                    and who ran it, with versions, latency and usage. A shadow decision
                    is only this row: it never runs.
"""
from datetime import datetime

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from .base import Base


# None is SQL NULL, not the JSON value null: `col IS NOT NULL` must mean "has a value" on
# Postgres and SQLite alike (decisions.used counts the rows the planner was asked for).
NULLABLE_JSON = JSON(none_as_null=True)
class TeachingRun(Base):
    __tablename__ = "teaching_runs"
    __table_args__ = (UniqueConstraint("user_id", "module_id", "scope", "active_slot",
                                       name="uq_teaching_runs_one_active"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    module_id: Mapped[str] = mapped_column(String(32), nullable=False)
    scope: Mapped[str] = mapped_column(String(48), nullable=False)
    objective: Mapped[str | None] = mapped_column(String(64), nullable=True)
    assigned_policy: Mapped[str] = mapped_column(String(16), nullable=False)   # rule | agent | agent_memory
    revision: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    screen: Mapped[str] = mapped_column(String(16), nullable=False)
    state: Mapped[dict] = mapped_column(JSON, nullable=False)
    current_instance_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    pending_decision_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="active")   # active | ended
    active_slot: Mapped[str | None] = mapped_column(String(1), nullable=True)
    started_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    ended_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    # TA6.5: a lesson of the regular game (a unit chosen on the path) is a run too. Its
    # closed exercises become course attempts in this game session (teaching/course.py).
    course_session_id: Mapped[str | None] = mapped_column(String, ForeignKey("game_sessions.id", ondelete="SET NULL"),
                                                          nullable=True)
    policy_version: Mapped[str | None] = mapped_column(String(48), nullable=True)   # the policy's version at start
    focus: Mapped[dict | None] = mapped_column(NULLABLE_JSON, nullable=True)        # {"operation": ...} the student chose


class TeachingAssignment(Base):
    """Which teaching policy a student is taught by (TA6.5 section 3): resolved on the
    server before any teaching that differs by policy, then kept for every later run
    (refresh, resume, another device). A request, a route, a chat message or a changed
    default never moves a student: in development the policy is TUTOR_AGENT_POLICY's
    when the student first needs one, and `teaching_tool.py assign` is the only way
    to change it (the history stays in `detail`). Formal study randomisation is TA7."""
    __tablename__ = "teaching_assignments"
    __table_args__ = (UniqueConstraint("user_id", "module_id", "scope", name="uq_teaching_assignments_scope"),)

    id: Mapped[str] = mapped_column(String(40), primary_key=True)                # tas_<hex>
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    module_id: Mapped[str] = mapped_column(String(32), nullable=False)
    scope: Mapped[str] = mapped_column(String(48), nullable=False)
    policy: Mapped[str] = mapped_column(String(16), nullable=False)               # rule | agent | agent_memory
    policy_version: Mapped[str] = mapped_column(String(48), nullable=False)
    source: Mapped[str] = mapped_column(String(12), nullable=False)               # config | tool
    detail: Mapped[dict] = mapped_column(JSON, nullable=False)                    # {config, history: [...]}
    assigned_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class TeachingInstance(Base):
    __tablename__ = "teaching_instances"

    id: Mapped[str] = mapped_column(String(40), primary_key=True)            # ti_<hex>
    run_id: Mapped[str] = mapped_column(String(40), ForeignKey("teaching_runs.id", ondelete="CASCADE"),
                                        nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    item_key: Mapped[str] = mapped_column(String(64), nullable=False)        # lab:tail | op:insertAtTail:fill_blank
    family_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    exposure_key: Mapped[str] = mapped_column(String(96), nullable=False, index=True)
    bank_version: Mapped[str] = mapped_column(String(32), nullable=False)
    board_seed: Mapped[str | None] = mapped_column(String(40), nullable=True)
    board_json: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    public_payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    private_grading: Mapped[dict] = mapped_column(JSON, nullable=False)
    purpose: Mapped[str] = mapped_column(String(16), nullable=False)          # practice | probe | transfer | review | challenge | demo
    skill_map_version: Mapped[str | None] = mapped_column(String(16), nullable=True)
    status: Mapped[str] = mapped_column(String(12), nullable=False, default="prepared")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    issued_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    shown_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class TeachingEvent(Base):
    __tablename__ = "teaching_events"
    __table_args__ = (
        UniqueConstraint("run_id", "revision", "ordinal", name="uq_teaching_events_run_revision_ordinal"),
        UniqueConstraint("user_id", "module_id", "scope", "seq", name="uq_teaching_events_user_seq"),
    )

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    module_id: Mapped[str] = mapped_column(String(32), nullable=False)
    scope: Mapped[str] = mapped_column(String(48), nullable=False)
    run_id: Mapped[str] = mapped_column(String(40), ForeignKey("teaching_runs.id", ondelete="CASCADE"),
                                        nullable=False, index=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    revision: Mapped[int] = mapped_column(Integer, nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    request_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    request_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    instance_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    episode_id: Mapped[str | None] = mapped_column(String(40), nullable=True, index=True)
    kind: Mapped[str] = mapped_column(String(32), nullable=False)
    payload_version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    payload: Mapped[dict] = mapped_column(JSON, nullable=False)
    decision_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    consent_epoch_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class TeachingRequest(Base):
    __tablename__ = "teaching_requests"
    __table_args__ = (UniqueConstraint("user_id", "request_id", name="uq_teaching_requests_user_request"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    scope: Mapped[str] = mapped_column(String(48), nullable=False)
    run_id: Mapped[str | None] = mapped_column(String(40), ForeignKey("teaching_runs.id", ondelete="CASCADE"),
                                               nullable=True, index=True)
    request_id: Mapped[str] = mapped_column(String(40), nullable=False)
    digest: Mapped[str] = mapped_column(String(64), nullable=False)
    accepted_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    response: Mapped[dict] = mapped_column(JSON, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class LearnerProfile(Base):
    __tablename__ = "learner_profiles"
    __table_args__ = (UniqueConstraint("user_id", "module_id", "scope", name="uq_learner_profiles_scope"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    module_id: Mapped[str] = mapped_column(String(32), nullable=False)
    scope: Mapped[str] = mapped_column(String(48), nullable=False)
    last_seq: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    projected_seq: Mapped[int] = mapped_column(Integer, nullable=False, default=0)   # events folded into the state below
    state_version: Mapped[str | None] = mapped_column(String(32), nullable=True)
    kc_states: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    misconception_states: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    recent_exposures: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    memory_state: Mapped[dict | None] = mapped_column(JSON, nullable=True)        # TA3: open episodes, checkpoint
    assessment_state: Mapped[dict | None] = mapped_column(JSON, nullable=True)    # TA4: last judgements, ledger
    next_goals: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class LearningEvidence(Base):
    """What one fact says about one skill or one misconception (doc 3.2, 4.3; TA2).
    Derived by services/teaching/projection.py from teaching_events alone, so it can
    always be rebuilt; `source_version` = the projection + catalog version that derived
    it (a new version adds rows, never rewrites old ones). A row that does not count
    says why (`exclusion_reason`); `counted` = it is one of the samples the skill's
    estimate uses right now."""
    __tablename__ = "learning_evidence"
    __table_args__ = (UniqueConstraint("event_id", "kc_id", "target_id", "source_version",
                                       name="uq_learning_evidence_once"),
                      Index("ix_learning_evidence_user_scope_kc", "user_id", "scope", "kc_id"))

    id: Mapped[str] = mapped_column(String(40), primary_key=True)
    event_id: Mapped[str] = mapped_column(String(40), ForeignKey("teaching_events.id", ondelete="CASCADE"),
                                          nullable=False, index=True)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    module_id: Mapped[str] = mapped_column(String(32), nullable=False)
    scope: Mapped[str] = mapped_column(String(48), nullable=False)
    run_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    instance_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    kc_id: Mapped[str] = mapped_column(String(16), nullable=False)
    target_id: Mapped[str] = mapped_column(String(96), nullable=False)
    family_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    misconception_id: Mapped[str | None] = mapped_column(String(48), nullable=True)
    direction: Mapped[int] = mapped_column(Integer, nullable=False)            # +1 / -1 / 0
    classification: Mapped[str] = mapped_column(String(32), nullable=False)
    is_primary: Mapped[bool] = mapped_column(Boolean, nullable=False)
    eligible: Mapped[bool] = mapped_column(Boolean, nullable=False)
    counted: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    exclusion_reason: Mapped[str | None] = mapped_column(String(48), nullable=True)
    opportunity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    support_before: Mapped[list | None] = mapped_column(JSON, nullable=True)
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    source_version: Mapped[str] = mapped_column(String(32), nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class LearningEpisode(Base):
    """One difficulty (doc 5.2; TA3): opened by the first wrong answer or help request
    on an item, closed with the item (resolved / unresolved / interrupted). The record
    of what happened (`observations`) is never rewritten; what we guess it means is
    kept apart (`hypotheses`, each with the fact that suggested it); later answers on
    the same family refer back to it (`followups`; `recurred` when the same mistake
    came back after it was resolved). services/teaching/memory.py derives every row
    from the facts, which carry the episode id."""
    __tablename__ = "learning_episodes"
    __table_args__ = (Index("ix_learning_episodes_user_scope_kc", "user_id", "scope", "kc_id"),
                      Index("ix_learning_episodes_user_scope_family", "user_id", "scope", "family_id"))

    id: Mapped[str] = mapped_column(String(40), primary_key=True)             # ep_<hex>, from the facts
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    module_id: Mapped[str] = mapped_column(String(32), nullable=False)
    scope: Mapped[str] = mapped_column(String(48), nullable=False)
    run_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    instance_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    item_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    operation: Mapped[str | None] = mapped_column(String(32), nullable=True)
    target_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    kc_id: Mapped[str | None] = mapped_column(String(16), nullable=True)
    family_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    status: Mapped[str] = mapped_column(String(16), nullable=False)         # open | resolved | unresolved | interrupted
    recurred: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    opened_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    closed_seq: Mapped[int | None] = mapped_column(Integer, nullable=True)
    opened_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    trigger: Mapped[dict] = mapped_column(JSON, nullable=False)
    hypotheses: Mapped[list] = mapped_column(JSON, nullable=False)
    observations: Mapped[list] = mapped_column(JSON, nullable=False)
    followups: Mapped[list] = mapped_column(JSON, nullable=False)
    summary: Mapped[str] = mapped_column(Text, nullable=False)              # a fixed template over the record
    # optional (TUTOR_AGENT_MEMORY_SUMMARY=model): a model's short retelling, checked before use:
    # {text, refs, basis (the episode it read), status ok|rejected|failed, reason, model, version}
    model_summary: Mapped[dict | None] = mapped_column(NULLABLE_JSON, nullable=True)
    source_version: Mapped[str] = mapped_column(String(32), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class MasteryAssessment(Base):
    """One recorded judgement (doc 6.1-6.3; TA4), written by
    services/teaching/assessment.py with the `assessment_recorded` fact it mirrors
    (`event_id`), only when a subject's judgement changed. `kc_id` names the subject:
    a skill (KC03), an operation (op:insertAtTail) or the basic scope
    (scope:singly.basics.v1). Every list holds evidence ids (`le_`) that a replay of
    the facts gives back; `candidate_ids` are what a caller proposed (empty for the
    server's own judgement). Never edited: a later judgement supersedes it."""
    __tablename__ = "mastery_assessments"
    __table_args__ = (UniqueConstraint("user_id", "module_id", "scope", "kc_id", "as_of_seq", "rubric_version",
                                       name="uq_mastery_assessments_point"),
                      Index("ix_mastery_assessments_user_scope_subject", "user_id", "scope", "kc_id"))

    id: Mapped[str] = mapped_column(String(40), primary_key=True)             # ma_<hex>
    event_id: Mapped[str] = mapped_column(String(40), ForeignKey("teaching_events.id", ondelete="CASCADE"),
                                          nullable=False, unique=True)
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    module_id: Mapped[str] = mapped_column(String(32), nullable=False)
    scope: Mapped[str] = mapped_column(String(48), nullable=False)
    kc_id: Mapped[str] = mapped_column(String(48), nullable=False)          # the subject
    kind: Mapped[str] = mapped_column(String(12), nullable=False)           # skill | operation | scope
    as_of_seq: Mapped[int] = mapped_column(Integer, nullable=False)          # the cut of the facts it read
    recorded_seq: Mapped[int] = mapped_column(Integer, nullable=False)       # its own fact's seq
    assessed_at: Mapped[datetime] = mapped_column(DateTime, nullable=False)  # the clock it judged with
    candidate_ids: Mapped[list] = mapped_column(JSON, nullable=False)
    accepted_ids: Mapped[list] = mapped_column(JSON, nullable=False)
    counter_ids: Mapped[list] = mapped_column(JSON, nullable=False)
    excluded: Mapped[list] = mapped_column(JSON, nullable=False)
    missing_requirements: Mapped[list] = mapped_column(JSON, nullable=False)
    result: Mapped[str] = mapped_column(String(16), nullable=False)
    previous: Mapped[str | None] = mapped_column(String(16), nullable=True)
    detail: Mapped[dict | None] = mapped_column(JSON, nullable=True)        # retention, coverage, next_allowed
    rubric_version: Mapped[str] = mapped_column(String(16), nullable=False)
    validator_version: Mapped[str] = mapped_column(String(16), nullable=False)
    source_version: Mapped[str] = mapped_column(String(32), nullable=False)
    supersedes_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    trigger: Mapped[str] = mapped_column(String(12), nullable=False)        # facts | clock
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)


class TeachingDecision(Base):
    """One decision (doc 7.1-7.3, 8.4; TA5), written by services/teaching/decisions.py.

    `status`: requested (an agent decision waiting for the planner) -> executed (it ran,
    or the rule's ran in its place: `executor` says which) / prepared (the next item was
    built ahead, not yet on screen) / stale (the student moved first: nothing ran) /
    superseded (the rule decided because the agent was not ready) / shadow (logged only,
    never run). `candidates` and `input` are exactly what the policy saw; `rule_proposal`
    is the fallback computed from the same eligible set; `proposal` is the model's
    business answer (no reasoning is asked for or kept); `verdict` = {ok, reason, detail}
    with reason one of guards.REASONS. Rows are written once and finished once.
    `client` = who answered the planner's call (anthropic = a live call, fake = the
    tests or the load test, NULL = no call); `rendered` = what the page was given when
    the decision's move ran (Mira's line, the help it carries, the screen; never the
    student's words), so proposed, rendered and seen (a help_shown fact) stay apart."""
    __tablename__ = "teaching_decisions"
    __table_args__ = (Index("ix_teaching_decisions_run_revision", "run_id", "base_revision"),
                      Index("ix_teaching_decisions_user_created", "user_id", "created_at"))

    id: Mapped[str] = mapped_column(String(40), primary_key=True)             # td_<hex>
    user_id: Mapped[str] = mapped_column(String, ForeignKey("users.id", ondelete="CASCADE"), nullable=False, index=True)
    module_id: Mapped[str] = mapped_column(String(32), nullable=False)
    scope: Mapped[str] = mapped_column(String(48), nullable=False)
    run_id: Mapped[str] = mapped_column(String(40), ForeignKey("teaching_runs.id", ondelete="CASCADE"),
                                        nullable=False, index=True)
    instance_id: Mapped[str | None] = mapped_column(String(40), nullable=True)   # the item on screen (in-item)
    trigger: Mapped[str] = mapped_column(String(24), nullable=False)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)               # between | in_item
    mode: Mapped[str] = mapped_column(String(8), nullable=False)                # on | shadow
    policy: Mapped[str] = mapped_column(String(16), nullable=False)             # the run's assigned policy
    executor: Mapped[str | None] = mapped_column(String(16), nullable=True)     # script | rule | agent | none
    status: Mapped[str] = mapped_column(String(16), nullable=False)
    base_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    as_of_seq: Mapped[int] = mapped_column(Integer, nullable=False)
    candidates: Mapped[list] = mapped_column(JSON, nullable=False)
    input: Mapped[dict | None] = mapped_column(NULLABLE_JSON, nullable=True)             # what the model was shown
    trace: Mapped[dict | None] = mapped_column(NULLABLE_JSON, nullable=True)             # aliases -> ids, what was left out
    rule_proposal: Mapped[dict] = mapped_column(JSON, nullable=False)
    proposal: Mapped[dict | None] = mapped_column(NULLABLE_JSON, nullable=True)
    verdict: Mapped[dict | None] = mapped_column(NULLABLE_JSON, nullable=True)
    executed: Mapped[dict | None] = mapped_column(NULLABLE_JSON, nullable=True)
    error: Mapped[str | None] = mapped_column(String(24), nullable=True)
    fallback_reason: Mapped[str | None] = mapped_column(String(32), nullable=True)
    model: Mapped[str | None] = mapped_column(String(48), nullable=True)
    versions: Mapped[dict] = mapped_column(JSON, nullable=False)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    usage: Mapped[dict | None] = mapped_column(NULLABLE_JSON, nullable=True)
    client: Mapped[str | None] = mapped_column(String(16), nullable=True)                # anthropic | fake
    rendered: Mapped[dict | None] = mapped_column(NULLABLE_JSON, nullable=True)          # what the page was given
    replaces_id: Mapped[str | None] = mapped_column(String(40), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, nullable=False)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
