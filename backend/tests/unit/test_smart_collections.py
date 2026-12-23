"""Task 69: smart collections, saved library filters with a versioned JSON.

Acceptance: a test for each kind of filter; a filter of an older version is read. Version 1
is the first; a version newer than this program knows is reported, never guessed at.
"""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import AUTH, TOKEN
from tez.core.config import Settings
from tez.core.errors import ErrorCode, TezError
from tez.main import create_app
from tez.modules.library import organize, smart
from tez.modules.library.models import (
    ReadingStatus,
    RetractionStatus,
    SmartCollection,
    ThesisType,
    VenueType,
)
from tez.modules.library.paper_service import PaperService
from tez.modules.library.repository import LibraryRepository
from tez.modules.library.schemas import LibraryPaperRow, SmartFilter
from tez.modules.library.service import Library, open_library
from tez.modules.settings.secrets import MemorySecretStore

NOW = datetime(2026, 12, 23, 12, 0, tzinfo=UTC)


def row(**overrides: Any) -> LibraryPaperRow:
    fields: dict[str, Any] = {
        "id": "p",
        "title": "Storks",
        "first_author": None,
        "author_count": 0,
        "year": 2020,
        "venue": None,
        "venue_type": VenueType.JOURNAL,
        "thesis_type": None,
        "doi": None,
        "citekey": None,
        "citation_count": None,
        "reading_status": ReadingStatus.UNREAD,
        "tag_ids": [],
        "collection_ids": [],
        "pdf": "none",
        "added_at": NOW - timedelta(days=3),
        "retraction_status": RetractionStatus.NONE,
    }
    return LibraryPaperRow(**(fields | overrides))


def kept(wanted: dict[str, Any], *rows: LibraryPaperRow) -> list[bool]:
    smart_filter = smart.read_filter(1, wanted)
    return [smart.matches(r, smart_filter, NOW) for r in rows]


def test_years() -> None:
    papers = row(year=2018), row(year=2021), row(year=None)
    assert kept({"year_from": 2020}, *papers) == [False, True, False]
    assert kept({"year_to": 2020}, *papers) == [True, False, False]
    assert kept({}, *papers) == [True, True, True]


def test_reading_status() -> None:
    papers = row(reading_status=ReadingStatus.UNREAD), row(reading_status=ReadingStatus.READ)
    assert kept({"reading_status": "read"}, *papers) == [False, True]


def test_tag() -> None:
    papers = row(tag_ids=["t1", "t2"]), row(tag_ids=["t2"])
    assert kept({"tag_id": "t1"}, *papers) == [True, False]


def test_pdf() -> None:
    papers = row(pdf="ok"), row(pdf="needs_ocr"), row(pdf="none")
    assert kept({"pdf": "has"}, *papers) == [True, True, False]
    assert kept({"pdf": "none"}, *papers) == [False, False, True]


def test_publication_type() -> None:
    papers = (
        row(venue_type=VenueType.JOURNAL),
        row(venue_type=VenueType.THESIS, thesis_type=ThesisType.DOCTORAL),
        row(venue_type=VenueType.THESIS, thesis_type=None),
        row(venue_type=None),
    )
    assert kept({"publication_type": "journal"}, *papers) == [True, False, False, False]
    assert kept({"publication_type": "thesis"}, *papers) == [False, True, True, False]
    assert kept({"publication_type": "thesis_doctoral"}, *papers) == [False, True, False, False]


def test_added_date() -> None:
    papers = row(added_at=NOW - timedelta(days=3)), row(added_at=NOW - timedelta(days=40))
    assert kept({"added_within_days": 30}, *papers) == [True, False]


def test_retraction() -> None:
    papers = (
        row(retraction_status=RetractionStatus.NONE),
        row(retraction_status=RetractionStatus.RETRACTED),
        row(retraction_status=RetractionStatus.EXPRESSION_OF_CONCERN),
    )
    assert kept({"retracted_only": True}, *papers) == [False, True, True]


def test_filters_combine() -> None:
    papers = row(year=2022, tag_ids=["t1"]), row(year=2022), row(year=2010, tag_ids=["t1"])
    assert kept({"year_from": 2020, "tag_id": "t1"}, *papers) == [True, False, False]


def test_an_unknown_version_or_shape_is_reported_not_guessed() -> None:
    with pytest.raises(TezError) as newer:
        smart.read_filter(smart.CURRENT_VERSION + 1, {})
    assert newer.value.code == ErrorCode.SMART_FILTER_UNREADABLE
    with pytest.raises(TezError) as damaged:
        smart.read_filter(1, {"year_from": "soon"})
    assert damaged.value.code == ErrorCode.SMART_FILTER_UNREADABLE
    with pytest.raises(TezError):
        smart.read_filter(1, {"colour": "blue"})  # no such field in version 1


# --- through the database and the API -----------------------------------------------------


@pytest.fixture
def library(tmp_path: Path) -> Iterator[Library]:
    opened = open_library(tmp_path / "lib", create=True)
    yield opened
    opened.close()


def paper(library: Library, title: str, year: int, *, keep: bool = True) -> str:
    with library.db.write_session() as session:
        made = LibraryRepository(session).add_paper(title, year=year)
        if keep:
            PaperService(session).keep([made.id])
        return made.id


def test_a_version_1_filter_stored_before_is_read(library: Library) -> None:
    old = paper(library, "Storks", 2015)
    new = paper(library, "Herons", 2023)
    with library.db.write_session() as session:
        saved = SmartCollection(name="Recent", filter_json={"year_from": 2020}, filter_version=1)
        session.add(saved)
        session.flush()
        saved_id = saved.id

    [view] = organize.list_smart_collections(library.db)
    shown = organize.list_papers(library.db, smart_collection_id=saved_id)

    assert view.filter == SmartFilter(year_from=2020) and view.paper_count == 1
    assert [r.id for r in shown] == [new]
    assert old not in [r.id for r in shown]


def test_a_newer_version_is_listed_without_a_count(library: Library) -> None:
    with library.db.write_session() as session:
        session.add(SmartCollection(name="Future", filter_json={"x": 1}, filter_version=99))

    [view] = organize.list_smart_collections(library.db)

    assert view.filter is None and view.paper_count is None
    assert view.error_code == "smart_collection.filter_unreadable"


def test_the_api_saves_lists_renames_and_deletes(library: Library) -> None:
    paper(library, "Storks", 2015)
    recent = paper(library, "Herons", 2023)
    paper(library, "Cranes", 2024, keep=False)  # a search candidate, not in the library
    app = create_app(
        token=TOKEN, settings=Settings(), library=library, secret_store=MemorySecretStore()
    )
    with TestClient(app, headers=AUTH) as client:
        made = client.post(
            "/smart-collections", json={"name": "Since 2020", "filter": {"year_from": 2020}}
        )
        smart_id = made.json()["id"]
        papers = client.get("/papers", params={"smart_collection_id": smart_id})
        renamed = client.patch(f"/smart-collections/{smart_id}", json={"name": "Recent"})
        bad = client.post(
            "/smart-collections",
            json={"name": "Backwards", "filter": {"year_from": 2024, "year_to": 2020}},
        )
        deleted = client.delete(f"/smart-collections/{smart_id}")
        listed = client.get("/smart-collections")
        gone = client.get("/papers", params={"smart_collection_id": smart_id})

    assert made.status_code == 201
    assert made.json()["paper_count"] == 1 and made.json()["filter_version"] == 1
    assert [r["id"] for r in papers.json()] == [recent]
    assert renamed.json()["name"] == "Recent"
    assert bad.status_code == 422
    assert deleted.status_code == 204 and listed.json() == []
    assert gone.status_code == 404
    assert gone.json()["error"]["code"] == "smart_collection.not_found"
