"""Task 59 against recorded real answers (Task 36's): of the papers a library paper cites, only
those in the library become edges. These tests never reach the network."""

import asyncio
from collections.abc import Iterator
from pathlib import Path

import pytest

from tests.unit.providers.conftest import no_sleep
from tests.unit.providers.test_citations import DOI, LIMIT
from tez.modules.citations import service
from tez.modules.library.models import IdentifierScheme
from tez.modules.library.paper_service import PaperService
from tez.modules.library.repository import LibraryRepository
from tez.modules.library.service import Library, open_library
from tez.modules.snowballing.sources import OpenAlexCitations, SemanticScholarCitations
from tez.shared.http import HttpClient


@pytest.fixture(scope="module")
def vcr_cassette_dir() -> str:
    return str(Path(__file__).parents[2] / "cassettes" / "citations")


@pytest.fixture
def library(tmp_path: Path) -> Iterator[Library]:
    opened = open_library(tmp_path / "lib", create=True)
    yield opened
    opened.close()


def paper(library: Library, title: str, doi: str, *, keep: bool = True) -> str:
    with library.db.write_session() as session:
        made = LibraryRepository(session).add_paper(
            title, identifiers=[(IdentifierScheme.DOI, doi)]
        )
        if keep:
            PaperService(session).keep([made.id])
        return made.id


async def refresh_with_recorded_sources(library: Library) -> None:
    async with HttpClient(sleep=no_sleep) as http:
        sources = {
            "openalex": OpenAlexCitations(http),
            "semantic_scholar": SemanticScholarCitations(http),
        }
        await service.refresh(library.db, sources, everything=False)


@pytest.mark.vcr(
    "test_openalex_finds_a_seed_by_doi_and_follows_its_references.yaml",
    "test_semantic_scholar_follows_references_and_citations.yaml",
)
def test_only_references_in_the_library_become_edges(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(service, "LIMIT", LIMIT)  # as many as were recorded
    seed = paper(library, "Modern code review: a case study at Google", DOI)
    # One reference each source returned; a third returned but only a search result here.
    bias = paper(library, "Bias in analytic research", "10.1016/0021-9681(79)90012-2")
    review = paper(
        library, "Review participation in modern code review", "10.1007/s10664-016-9452-6"
    )
    paper(library, "Qualitative data analysis", "10.1016/s0272-4944(05)80231-2", keep=False)

    asyncio.run(refresh_with_recorded_sources(library))

    found = {
        (e.citing_paper_id, e.cited_paper_id): [s.value for s in e.sources]
        for e in service.edge_list(library.db)
    }
    assert found == {(seed, bias): ["openalex"], (seed, review): ["semantic_scholar"]}
