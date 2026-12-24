"""The Tutor Agent (docs/tutor-agent/engineering/tutor-agent-development-zh.md).

contracts   what a client may send, what the server records (event kinds, actions)
tasks       the items the agent can serve: lab tasks and authored game questions,
            split into what the page may show and what only the server sees
grading     server-side judging of every submission
events      the append-only facts, their order and idempotency
orchestrator  one request = one transaction: judge, record, decide, show

Nothing here writes course data (mastery, attempts, XP, misconceptions, the
study, the lab). projection / assessment never import a model client.
"""
