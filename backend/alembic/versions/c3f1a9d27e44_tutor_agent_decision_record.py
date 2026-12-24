"""tutor agent decision record: who answered, what the page was given

TA6.5 phase E (section 9): a decision row also keeps which planner client answered
its call (`client`: anthropic = a live call, fake = the tests or the load test) and
what the page was given for it (`rendered`: Mira's line, the help it carries, the
screen), so a teacher can tell what was proposed, rendered and seen apart, and live,
fake, fallback and shadow decisions apart. Adds two nullable columns; the downgrade
removes exactly these.

Revision ID: c3f1a9d27e44
Revises: e6d099058319
Create Date: 2026-12-23 21:05:00

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa


revision: str = 'c3f1a9d27e44'
down_revision: Union[str, None] = 'e6d099058319'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column('teaching_decisions', sa.Column('client', sa.String(length=16), nullable=True))
    op.add_column('teaching_decisions', sa.Column('rendered', sa.JSON(), nullable=True))


def downgrade() -> None:
    op.drop_column('teaching_decisions', 'rendered')
    op.drop_column('teaching_decisions', 'client')
