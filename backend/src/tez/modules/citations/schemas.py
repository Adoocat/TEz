from pydantic import BaseModel

from tez.modules.citations.models import EdgeSource


class CitationEdgeView(BaseModel):
    """One library paper citing another, and the sources that say so."""

    citing_paper_id: str
    cited_paper_id: str
    sources: list[EdgeSource]


class RefreshStarted(BaseModel):
    job_id: str
