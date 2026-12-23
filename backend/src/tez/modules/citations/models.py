"""Citation edges between library papers, and when each paper's citations were last looked up
(plan, data model; Task 59).

An edge is stored only when both papers are in the library: a reference to a paper outside it
is not kept. One edge is one row, whatever number of sources reported it; `sources` lists them.
"""

from datetime import datetime
from enum import StrEnum

from sqlalchemy import JSON, ForeignKey, String, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from tez.core.db import Base, TimestampMixin, UtcDateTime


class EdgeSource(StrEnum):
    """Where an edge came from: a web source's reference list or GROBID's reading of the PDF."""

    OPENALEX = "openalex"
    SEMANTIC_SCHOLAR = "semantic_scholar"
    GROBID = "grobid"


class CitationEdge(TimestampMixin, Base):
    __tablename__ = "citation_edge"
    __table_args__ = (UniqueConstraint("citing_paper_id", "cited_paper_id"),)

    citing_paper_id: Mapped[str] = mapped_column(ForeignKey("paper.id", ondelete="CASCADE"))
    cited_paper_id: Mapped[str] = mapped_column(
        ForeignKey("paper.id", ondelete="CASCADE"), index=True
    )
    # Sorted `EdgeSource` values, e.g. ["grobid", "openalex"]; never empty (the row goes instead).
    sources: Mapped[list[str]] = mapped_column(JSON)


class CitationCheck(TimestampMixin, Base):
    """A paper's citations looked up at one web source: when, and the error if it failed."""

    __tablename__ = "citation_check"
    __table_args__ = (UniqueConstraint("paper_id", "source"),)

    paper_id: Mapped[str] = mapped_column(ForeignKey("paper.id", ondelete="CASCADE"))
    source: Mapped[str] = mapped_column(String(32))
    checked_at: Mapped[datetime] = mapped_column(UtcDateTime)
    # An error code when the last look-up failed (snowball.seed_not_found, source.unavailable...).
    error: Mapped[str | None] = mapped_column(String(64))
