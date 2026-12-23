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


class CitationRow(BaseModel):
    """A paper in another paper's references or among those citing it."""

    # Set when the paper is in the library.
    paper_id: str | None
    title: str
    first_author: str | None
    year: int | None
    doi: str | None
    # Where it was found: the web sources asked now, or edges kept before (GROBID among them).
    sources: list[str]


class SourceFailure(BaseModel):
    source: str
    code: str


class PaperCitations(BaseModel):
    """A paper's references and the papers citing it, library papers first (Task 61)."""

    references: list[CitationRow]
    cited_by: list[CitationRow]
    # Sources that could not answer; their library edges are still listed.
    errors: list[SourceFailure]
