from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import APIRouter, Depends

from tez.modules.citations import service
from tez.modules.citations.schemas import (
    CitationEdgeView,
    CitationGraph,
    PaperCitations,
    RefreshStarted,
)
from tez.modules.library.router import get_library
from tez.modules.library.service import Library
from tez.modules.snowballing.sources import CitationSource

router = APIRouter(prefix="/citations", tags=["citations"])

LibraryDep = Annotated[Library, Depends(get_library)]


@router.get("")
def list_edges(library: LibraryDep, paper_id: str | None = None) -> list[CitationEdgeView]:
    """Citation edges inside the library, or those to and from one paper."""
    return service.edge_list(library.db, paper_id)


@router.get("/graph")
def citation_graph(
    library: LibraryDep,
    year_from: int | None = None,
    year_to: int | None = None,
    collection_id: str | None = None,
    review_id: str | None = None,
) -> CitationGraph:
    """The citation graph: library papers passing the filters and the citations among them."""
    return service.graph(
        library.db,
        year_from=year_from,
        year_to=year_to,
        collection_id=collection_id,
        review_id=review_id,
    )


@router.post("/refresh", status_code=202)
def refresh(library: LibraryDep) -> RefreshStarted:
    """Look up every library paper's citations again, in the worker."""
    return service.start_refresh(library.db)


async def web_sources(library: LibraryDep) -> AsyncIterator[dict[str, CitationSource]]:
    """OpenAlex and Semantic Scholar on one client; tests put fakes in its place."""
    async for sources in service.open_web_sources(library.db):
        yield sources


SourcesDep = Annotated[dict[str, CitationSource], Depends(web_sources)]


@router.get("/papers/{paper_id}")
async def paper_citations(
    paper_id: str, library: LibraryDep, sources: SourcesDep
) -> PaperCitations:
    """A paper's references and citing papers from the web sources, library papers marked."""
    return await service.paper_citations(library.db, paper_id, sources)
