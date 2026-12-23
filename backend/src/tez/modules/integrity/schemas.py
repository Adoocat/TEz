from datetime import datetime
from typing import Literal

from pydantic import BaseModel

from tez.modules.library.models import RetractionStatus


class NoticeView(BaseModel):
    kind: Literal["retraction", "correction"]
    doi: str | None
    title: str


class FlaggedPaper(BaseModel):
    """A library paper retracted, under an expression of concern, or corrected."""

    paper_id: str
    title: str
    year: int | None
    doi: str | None
    retraction_status: RetractionStatus
    notices: list[NoticeView]


class IntegrityReport(BaseModel):
    # None until a check has run.
    last_checked_at: datetime | None
    papers: list[FlaggedPaper]


class CheckStarted(BaseModel):
    job_id: str
