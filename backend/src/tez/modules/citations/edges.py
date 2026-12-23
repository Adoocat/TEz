"""Writing citation edges: one row per citing → cited pair, the sources that reported it listed.

Both ends must be library papers (kept, not in the trash) and different; anything else a source
reports is dropped here, so no caller can store an edge leaving the library. The structure
module calls this after GROBID reads a PDF's reference list; the refresh job after a web source
answers.
"""

from collections.abc import Iterable

from sqlalchemy import select
from sqlalchemy.orm import Session

from tez.modules.citations.models import CitationEdge, EdgeSource
from tez.modules.library.paper_service import PaperService


def _with(sources: Iterable[str], source: EdgeSource) -> list[str]:
    return sorted({*sources, source.value})


def _without(sources: Iterable[str], source: EdgeSource) -> list[str]:
    return sorted(set(sources) - {source.value})


def set_cited(
    session: Session, citing_id: str, source: EdgeSource, cited_ids: Iterable[str]
) -> int:
    """What `source` says `citing_id` cites now: its earlier word on this paper is replaced.

    Returns the number of library papers it cites by this source.
    """
    library = PaperService(session).library_ids()
    # A paper outside the library cites nothing here.
    wanted = {p for p in cited_ids if p in library and p != citing_id and citing_id in library}
    edges = {
        edge.cited_paper_id: edge
        for edge in session.scalars(
            select(CitationEdge).where(CitationEdge.citing_paper_id == citing_id)
        )
    }
    for cited_id, edge in edges.items():
        if cited_id in wanted:
            if source.value not in edge.sources:
                edge.sources = _with(edge.sources, source)
        elif source.value in edge.sources:
            remaining = _without(edge.sources, source)
            if remaining:
                edge.sources = remaining
            else:
                session.delete(edge)
    for cited_id in wanted - edges.keys():
        session.add(
            CitationEdge(citing_paper_id=citing_id, cited_paper_id=cited_id, sources=[source.value])
        )
    session.flush()
    return len(wanted)


def add_citing(
    session: Session, cited_id: str, source: EdgeSource, citing_ids: Iterable[str]
) -> int:
    """Papers `source` says cite `cited_id`. Only adds: such a list may be cut short.

    Returns the number of library papers citing it by this source.
    """
    library = PaperService(session).library_ids()
    if cited_id not in library:
        return 0
    wanted = {p for p in citing_ids if p in library and p != cited_id}
    edges = {
        edge.citing_paper_id: edge
        for edge in session.scalars(
            select(CitationEdge).where(
                CitationEdge.cited_paper_id == cited_id,
                CitationEdge.citing_paper_id.in_(wanted),
            )
        )
    }
    for citing_id in wanted:
        edge = edges.get(citing_id)
        if edge is None:
            session.add(
                CitationEdge(
                    citing_paper_id=citing_id, cited_paper_id=cited_id, sources=[source.value]
                )
            )
        elif source.value not in edge.sources:
            edge.sources = _with(edge.sources, source)
    session.flush()
    return len(wanted)
