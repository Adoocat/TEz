"""Saved API searches and new-paper alerts (Task 62): search_query.saved,
alert_frequency_days and alert_seen_at; search_run.initiated_via gains "alert".

SQLite cannot change a CHECK constraint, so batch mode rebuilds `search_run`; the rebuild drops
its append-only triggers, which are taken down first and put back afterwards (as in 0015).

Revision ID: 0030
Revises: 0029
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0030"
down_revision: str | None = "0029"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

OLD = ("gui", "cli")
NEW = (*OLD, "alert")


def _via(values: Sequence[str]) -> sa.Enum:
    return sa.Enum(
        *values,
        name="initiated_via",
        native_enum=False,
        create_constraint=True,
        length=max(len(v) for v in values),
    )


def _triggers(action: str) -> None:
    for operation in ("update", "delete"):
        if action == "drop":
            op.execute(f"DROP TRIGGER search_run_append_only_{operation}")
        else:
            op.execute(
                f"CREATE TRIGGER search_run_append_only_{operation}"
                f" BEFORE {operation.upper()} ON search_run"
                " BEGIN SELECT RAISE(ABORT, 'append-only table: search_run'); END"
            )


def _change(old: Sequence[str], new: Sequence[str]) -> None:
    _triggers("drop")
    with op.batch_alter_table("search_run", schema=None) as batch_op:
        batch_op.alter_column(
            "initiated_via", existing_type=_via(old), type_=_via(new), existing_nullable=False
        )
    _triggers("create")


def upgrade() -> None:
    with op.batch_alter_table("search_query", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column("saved", sa.Boolean(), nullable=False, server_default=sa.false())
        )
        batch_op.add_column(
            sa.Column("alert_frequency_days", sa.Integer(), nullable=False, server_default="7")
        )
        batch_op.add_column(sa.Column("alert_seen_at", sa.String(length=32), nullable=True))
    _change(OLD, NEW)


def downgrade() -> None:
    # A library with alert runs cannot go back: the CHECK fails and nothing changes.
    _change(NEW, OLD)
    with op.batch_alter_table("search_query", schema=None) as batch_op:
        batch_op.drop_column("alert_seen_at")
        batch_op.drop_column("alert_frequency_days")
        batch_op.drop_column("saved")
