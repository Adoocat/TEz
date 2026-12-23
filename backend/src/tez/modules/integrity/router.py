from typing import Annotated

from fastapi import APIRouter, Depends

from tez.modules.integrity import service
from tez.modules.integrity.schemas import CheckStarted, IntegrityReport
from tez.modules.library.router import get_library
from tez.modules.library.service import Library

router = APIRouter(prefix="/integrity", tags=["integrity"])

LibraryDep = Annotated[Library, Depends(get_library)]


@router.get("")
def integrity_report(library: LibraryDep, review_id: str | None = None) -> IntegrityReport:
    """Library papers flagged as retracted, of concern or corrected (Task 64)."""
    return service.integrity_report(library.db, review_id)


@router.post("/check", status_code=202)
def start_check(library: LibraryDep) -> CheckStarted:
    """Check every library paper with a DOI again, in the worker."""
    return service.start_check(library.db)
