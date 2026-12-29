"""How old a saved external search's last search may get before the review reminds the user to
import a new export: review.external_reminder_days (Task 63).

Revision ID: 0031
Revises: 0030
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0031"
down_revision: str | None = "0030"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    with op.batch_alter_table("review") as batch:
        batch.add_column(
            sa.Column("external_reminder_days", sa.Integer(), nullable=True, server_default="30")
        )


def downgrade() -> None:
    with op.batch_alter_table("review") as batch:
        batch.drop_column("external_reminder_days")
