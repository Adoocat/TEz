from pydantic import BaseModel

from tez.modules.citations.models import EdgeSource


class CitationEdgeView(BaseModel):
    """One library paper citing another, and the sources that say so."""

    citing_paper_id: str
    cited_paper_id: str
    sources: list[EdgeSource]


class RefreshStarted(BaseModel):
    job_id: str


class GraphNode(BaseModel):
    """A library paper in the citation graph."""

    id: str
    title: str
    # "Yılmaz 2024": the first author's family name and the year, for the node's label.
    label: str
    year: int | None
    # Library papers citing it, in the whole library (the node's size).
    cited_by: int


class GraphEdge(BaseModel):
    source: str  # the citing paper
    target: str  # the cited paper


class CitationGraph(BaseModel):
    """The papers that pass the filters and the citations among them."""

    nodes: list[GraphNode]
    edges: list[GraphEdge]
