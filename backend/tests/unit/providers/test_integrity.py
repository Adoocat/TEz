"""Task 64 against recorded real answers from Crossref and OpenAlex: a retracted paper, a
corrected one and a clean one. These tests never reach the network.

Acceptance: the three are told apart; a flag once raised is not lost to a later look-up.
"""

import asyncio
from collections.abc import Iterator, Sequence
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests.conftest import AUTH, TOKEN
from tests.unit.providers.conftest import no_sleep
from tez.core.config import Settings
from tez.core.errors import ErrorCode, TezError
from tez.main import create_app
from tez.modules.integrity import service
from tez.modules.integrity.models import IntegrityCheck
from tez.modules.integrity.sources import (
    CrossrefUpdates,
    IntegritySources,
    Notice,
    NoticeWork,
    OpenAlexRetracted,
)
from tez.modules.jobs.models import ProcessingJob
from tez.modules.library import organize
from tez.modules.library.models import IdentifierScheme, RetractionStatus
from tez.modules.library.paper_service import PaperService
from tez.modules.library.repository import LibraryRepository
from tez.modules.library.service import Library, open_library
from tez.modules.settings.secrets import MemorySecretStore
from tez.shared.http import HttpClient

RETRACTED = "10.1177/1758835919874651"
RETRACTION_NOTICE = "10.1177/17588359211061903"
CORRECTED = "10.1371/journal.pone.0161231"
CORRECTION_NOTICE = "10.1371/journal.pone.0301214"
CLEAN = "10.1038/nature14539"


@pytest.fixture
def library(tmp_path: Path) -> Iterator[Library]:
    opened = open_library(tmp_path / "lib", create=True)
    yield opened
    opened.close()


def paper(library: Library, title: str, doi: str) -> str:
    with library.db.write_session() as session:
        made = LibraryRepository(session).add_paper(
            title, identifiers=[(IdentifierScheme.DOI, doi)]
        )
        PaperService(session).keep([made.id])
        return made.id


def check_with_recorded_sources(library: Library, *, everything: bool = True) -> None:
    async def run() -> None:
        async with HttpClient(sleep=no_sleep) as http:
            sources = IntegritySources(CrossrefUpdates(http), OpenAlexRetracted(http))
            await service.check(library.db, sources, everything=everything)

    asyncio.run(run())


@pytest.mark.vcr
def test_retracted_corrected_and_clean_papers_are_told_apart(library: Library) -> None:
    retracted = paper(library, "Downregulation of LINC", RETRACTED)
    corrected = paper(library, "Virus-like nanoparticle vaccine", CORRECTED)
    clean = paper(library, "Deep learning", CLEAN)

    check_with_recorded_sources(library)

    pulled = organize.paper_detail(library.db, retracted)
    assert pulled.retraction_status == RetractionStatus.RETRACTED
    assert [(r.relation, r.title.lower().startswith("retraction")) for r in pulled.related] == [
        ("retraction", True)
    ]
    fixed = organize.paper_detail(library.db, corrected)
    assert fixed.retraction_status == RetractionStatus.NONE
    assert [r.relation for r in fixed.related] == ["erratum"]
    assert organize.paper_detail(library.db, clean).related == []

    report = service.integrity_report(library.db)
    assert [(p.paper_id, p.retraction_status) for p in report.papers] == [
        (retracted, RetractionStatus.RETRACTED),
        (corrected, RetractionStatus.NONE),
    ]
    assert [n.doi for n in report.papers[0].notices] == [RETRACTION_NOTICE]
    assert [n.kind for n in report.papers[1].notices] == ["correction"]
    assert report.last_checked_at is not None
    # The notices are papers outside the library: no list shows them.
    shown = {row.id for row in organize.list_papers(library.db)}
    assert shown == {retracted, corrected, clean}


class Silent:
    """Sources that know nothing: what a later look-up may well say."""

    async def notices(self, dois: Sequence[str]) -> dict[str, list[Notice]]:
        return {doi: [] for doi in dois}

    async def works(self, dois: Sequence[str]) -> dict[str, NoticeWork]:
        return {}

    async def retracted(self, dois: Sequence[str]) -> set[str]:
        return set()


class Offline(Silent):
    async def retracted(self, dois: Sequence[str]) -> set[str]:
        raise TezError(ErrorCode.SOURCE_NETWORK, {"source": "openalex"})


@pytest.mark.vcr
def test_a_flag_once_raised_stays(library: Library) -> None:
    retracted = paper(library, "Downregulation of LINC", RETRACTED)
    paper(library, "Virus-like nanoparticle vaccine", CORRECTED)
    paper(library, "Deep learning", CLEAN)
    check_with_recorded_sources(library)

    silent = Silent()
    asyncio.run(service.check(library.db, IntegritySources(silent, silent), everything=True))
    # The next search finds the paper again, with nothing said about a retraction.
    with library.db.write_session() as session:
        PaperService(session).fill_missing(retracted, identifiers={}, is_retracted=False)

    pulled = organize.paper_detail(library.db, retracted)
    assert pulled.retraction_status == RetractionStatus.RETRACTED
    assert [r.relation for r in pulled.related] == ["retraction"]


def test_a_failed_check_is_recorded_and_due_again(library: Library) -> None:
    storks = paper(library, "Storks", "10.5555/storks")
    offline = Offline()

    asyncio.run(service.check(library.db, IntegritySources(offline, offline), everything=True))

    with library.db.session() as session:
        check = session.query(IntegrityCheck).one()
        assert (check.paper_id, check.error) == (storks, "source.network")
    # A failed check does not count as done for the week.
    assert service.weekly(library.db) is not None


def test_the_api_reports_and_queues_one_check(library: Library) -> None:
    paper(library, "Storks", "10.5555/storks")
    app = create_app(
        token=TOKEN, settings=Settings(), library=library, secret_store=MemorySecretStore()
    )
    with TestClient(app, headers=AUTH) as client:
        report = client.get("/integrity")
        first = client.post("/integrity/check")
        second = client.post("/integrity/check")
        # Read while the app still has the library open (it closes it on shutdown).
        with library.db.session() as session:
            queued = session.query(ProcessingJob).filter_by(type=service.CHECK_JOB).count()

    assert report.json() == {"last_checked_at": None, "papers": []}
    assert first.status_code == 202
    assert second.json()["job_id"] == first.json()["job_id"]
    assert queued == 1


def test_the_weekly_check_queues_only_papers_due(library: Library) -> None:
    paper(library, "Storks", "10.5555/storks")
    silent = Silent()
    asyncio.run(service.check(library.db, IntegritySources(silent, silent), everything=True))

    assert service.weekly(library.db) is None  # checked just now
