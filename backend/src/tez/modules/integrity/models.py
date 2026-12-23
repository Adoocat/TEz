"""When each library paper was last checked for retractions and corrections (Task 64).

What a check finds is kept on the paper itself (`paper.retraction_status`) and as relations to
the notices (`paper_relation`: `retraction_of`, `erratum_of`); this table only says when.
"""

from datetime import datetime

from sqlalchemy import ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column

from tez.core.db import Base, TimestampMixin, UtcDateTime


class IntegrityCheck(TimestampMixin, Base):
    __tablename__ = "integrity_check"

    paper_id: Mapped[str] = mapped_column(ForeignKey("paper.id", ondelete="CASCADE"), unique=True)
    checked_at: Mapped[datetime] = mapped_column(UtcDateTime)
    # The error code of a check that failed; its findings, if any, stay as they were.
    error: Mapped[str | None] = mapped_column(String(64))
