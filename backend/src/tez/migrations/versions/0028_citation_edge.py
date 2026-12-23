"""Citation edges between library papers and their look-ups: citation_edge, citation_check
(Task 59).

Revision ID: 0028
Revises: 0027
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0028"
down_revision: str | None = "0027"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "citation_check",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("paper_id", sa.String(length=36), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("checked_at", sa.String(length=32), nullable=False),
        sa.Column("error", sa.String(length=64), nullable=True),
        sa.Column("created_at", sa.String(length=32), nullable=False),
        sa.Column("updated_at", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(
            ["paper_id"],
            ["paper.id"],
            name=op.f("fk_citation_check_paper_id_paper"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_citation_check")),
        sa.UniqueConstraint("paper_id", "source", name=op.f("uq_citation_check_paper_id_source")),
    )
    op.create_table(
        "citation_edge",
        sa.Column("id", sa.String(length=36), nullable=False),
        sa.Column("citing_paper_id", sa.String(length=36), nullable=False),
        sa.Column("cited_paper_id", sa.String(length=36), nullable=False),
        sa.Column("sources", sa.JSON(), nullable=False),
        sa.Column("created_at", sa.String(length=32), nullable=False),
        sa.Column("updated_at", sa.String(length=32), nullable=False),
        sa.ForeignKeyConstraint(
            ["cited_paper_id"],
            ["paper.id"],
            name=op.f("fk_citation_edge_cited_paper_id_paper"),
            ondelete="CASCADE",
        ),
        sa.ForeignKeyConstraint(
            ["citing_paper_id"],
            ["paper.id"],
            name=op.f("fk_citation_edge_citing_paper_id_paper"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_citation_edge")),
        sa.UniqueConstraint(
            "citing_paper_id",
            "cited_paper_id",
            name=op.f("uq_citation_edge_citing_paper_id_cited_paper_id"),
        ),
    )
    with op.batch_alter_table("citation_edge", schema=None) as batch_op:
        batch_op.create_index(
            batch_op.f("ix_citation_edge_cited_paper_id"), ["cited_paper_id"], unique=False
        )


def downgrade() -> None:
    with op.batch_alter_table("citation_edge", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_citation_edge_cited_paper_id"))

    op.drop_table("citation_edge")
    op.drop_table("citation_check")
