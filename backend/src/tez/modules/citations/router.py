from typing import Annotated

from fastapi import APIRouter, Depends

from tez.modules.citations import service
from tez.modules.citations.schemas import CitationEdgeView, CitationGraph, RefreshStarted
from tez.modules.library.router import get_library
from tez.modules.library.service import Library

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
