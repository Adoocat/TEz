"""Smart collections' filters (Task 69): a versioned JSON a saved library filter is kept as.

`filter_version` says which shape `filter_json` has. Reading upgrades an older shape to the
current one; a shape newer than this program knows is reported, never guessed at, so a
library opened by an older TEz does not show the wrong papers.

Version 1 is the library filter bar of Tasks 19 and 28 (years, reading status, tag, PDF,
publication type) with the date a paper was added and its retraction status.
"""

from datetime import datetime, timedelta
from typing import Any

from pydantic import ValidationError

from tez.core.errors import ErrorCode, TezError
from tez.modules.library.models import RetractionStatus, ThesisType, VenueType
from tez.modules.library.schemas import LibraryPaperRow, PublicationType, SmartFilter

CURRENT_VERSION = 1


def read_filter(version: int, data: dict[str, Any]) -> SmartFilter:
    """The filter stored as `data` in shape `version`, in the current shape."""
    if version < 1 or version > CURRENT_VERSION:
        raise TezError(
            ErrorCode.SMART_FILTER_UNREADABLE,
            {"version": version, "supported": CURRENT_VERSION},
            status=422,
        )
    # Upgrades from older shapes go here, oldest first, when a version 2 exists.
    try:
        return SmartFilter.model_validate(data)
    except ValidationError as exc:
        raise TezError(
            ErrorCode.SMART_FILTER_UNREADABLE,
            {"version": version, "errors": len(exc.errors())},
            status=422,
        ) from exc


def _has_type(row: LibraryPaperRow, wanted: PublicationType) -> bool:
    if wanted == "thesis_masters":
        return row.venue_type == VenueType.THESIS and row.thesis_type == ThesisType.MASTERS
    if wanted == "thesis_doctoral":
        return row.venue_type == VenueType.THESIS and row.thesis_type == ThesisType.DOCTORAL
    return row.venue_type is not None and row.venue_type.value == wanted


def matches(row: LibraryPaperRow, smart: SmartFilter, now: datetime) -> bool:
    """Whether the paper is in the collection (the filter bar's `applyFilters`, plus two)."""
    if smart.year_from is not None and (row.year is None or row.year < smart.year_from):
        return False
    if smart.year_to is not None and (row.year is None or row.year > smart.year_to):
        return False
    if smart.reading_status is not None and row.reading_status != smart.reading_status:
        return False
    if smart.tag_id is not None and smart.tag_id not in row.tag_ids:
        return False
    if smart.pdf != "any" and (smart.pdf == "has") != (row.pdf != "none"):
        return False
    if smart.publication_type is not None and not _has_type(row, smart.publication_type):
        return False
    if smart.added_within_days is not None:
        since = now - timedelta(days=smart.added_within_days)
        if row.added_at is None or row.added_at < since:
            return False
    return not (smart.retracted_only and row.retraction_status == RetractionStatus.NONE)
