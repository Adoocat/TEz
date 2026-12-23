"""Task 59: citation edges inside the library, from OpenAlex, Semantic Scholar and GROBID.

Acceptance: the same edge from three sources is one row listing them; a citation leaving the
library is not stored; tests use recorded answers (here fakes; `providers/test_citation_edges`
replays real ones) and never reach the network.
"""

import asyncio
from collections.abc import AsyncIterator, Iterator, Mapping
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from tests.conftest import AUTH, TOKEN
from tez.core.config import Settings
from tez.core.errors import ErrorCode, TezError
from tez.main import create_app
from tez.modules.citations import edges, service
from tez.modules.citations.models import CitationCheck, EdgeSource
from tez.modules.citations.queue import REFRESH_JOB
from tez.modules.citations.router import web_sources
from tez.modules.jobs.models import ProcessingJob
from tez.modules.library import organize
from tez.modules.library.models import IdentifierScheme
from tez.modules.library.paper_service import PaperService
from tez.modules.library.repository import LibraryRepository
from tez.modules.library.service import Library, open_library
from tez.modules.reviews.models import Decision, RecordOrigin, ReviewMethod, ScreeningStage
from tez.modules.reviews.repository import ReviewsRepository
from tez.modules.screening.service import ScreeningService
from tez.modules.search.providers.base import DEFAULT_LIMIT, OnWait, ProviderResult
from tez.modules.search.schemas import NormalizedRecord
from tez.modules.settings.secrets import MemorySecretStore
from tez.modules.snowballing.sources import CitationSource, Direction, Seed


def doi_of(title: str) -> str:
    return f"10.5555/{title.lower().replace(' ', '-')}"


class FakeSource:
    """Answers from a table: (title of the paper asked about, direction) -> titles."""

    def __init__(
        self,
        name: str,
        answers: Mapping[tuple[str, Direction], list[str]],
        error: TezError | None = None,
    ) -> None:
        self.name = name
        self.answers = answers
        self.error = error
        self.asked: list[tuple[str, Direction]] = []

    async def citations(
        self,
        seed: Seed,
        direction: Direction,
        *,
        limit: int = DEFAULT_LIMIT,
        on_wait: OnWait | None = None,
    ) -> ProviderResult:
        title = seed.identifiers[IdentifierScheme.DOI].removeprefix("10.5555/").replace("-", " ")
        self.asked.append((title, direction))
        if self.error is not None:
            return ProviderResult(self.name, "", error=self.error)
        records = tuple(
            NormalizedRecord(title=t, identifiers={IdentifierScheme.DOI: doi_of(t)})
            for t in self.answers.get((title, direction), [])
        )
        return ProviderResult(self.name, f"{direction}:{title}", records=records)


@pytest.fixture
def library(tmp_path: Path) -> Iterator[Library]:
    opened = open_library(tmp_path / "lib", create=True)
    yield opened
    opened.close()


def paper(library: Library, title: str, *, keep: bool = True) -> str:
    """A paper; `keep=False` leaves it outside the library, as a search result not kept."""
    with library.db.write_session() as session:
        made = LibraryRepository(session).add_paper(
            title, identifiers=[(IdentifierScheme.DOI, doi_of(title))]
        )
        if keep:
            PaperService(session).keep([made.id])
        return made.id


def refresh(library: Library, *sources: FakeSource, everything: bool = False) -> None:
    by_name: dict[str, CitationSource] = {s.name: s for s in sources}
    asyncio.run(service.refresh(library.db, by_name, everything=everything))


def edge_set(library: Library) -> dict[tuple[str, str], list[str]]:
    return {
        (e.citing_paper_id, e.cited_paper_id): [s.value for s in e.sources]
        for e in service.edge_list(library.db)
    }


def test_the_same_edge_from_three_sources_is_one_row_listing_them(library: Library) -> None:
    citing, cited = paper(library, "storks"), paper(library, "herons")
    outside = paper(library, "cranes", keep=False)
    openalex = FakeSource(
        "openalex", {("storks", Direction.BACKWARD): ["herons", "cranes", "never seen"]}
    )
    s2 = FakeSource("semantic_scholar", {("storks", Direction.BACKWARD): ["herons"]})
    with library.db.write_session() as session:  # what GROBID read in the PDF
        edges.set_cited(session, citing, EdgeSource.GROBID, [cited, outside])

    refresh(library, openalex, s2)

    assert edge_set(library) == {(citing, cited): ["grobid", "openalex", "semantic_scholar"]}
    assert service.edge_list(library.db, outside) == []


def test_a_paper_added_later_is_linked_both_ways(library: Library) -> None:
    storks, herons = paper(library, "storks"), paper(library, "herons")
    source = FakeSource(
        "openalex",
        {
            ("storks", Direction.BACKWARD): ["herons", "egrets"],
            ("egrets", Direction.BACKWARD): ["storks"],
            ("egrets", Direction.FORWARD): ["storks", "herons"],
        },
    )
    refresh(library, source)
    assert edge_set(library) == {(storks, herons): ["openalex"]}
    assert ("storks", Direction.FORWARD) not in source.asked  # nobody was looked up before

    source.asked.clear()
    egrets = paper(library, "egrets")
    refresh(library, source)

    # Only the new paper is asked about, both ways: the others' lists were read without it.
    assert source.asked == [("egrets", Direction.BACKWARD), ("egrets", Direction.FORWARD)]
    assert edge_set(library) == {
        (storks, herons): ["openalex"],
        (egrets, storks): ["openalex"],
        (storks, egrets): ["openalex"],
        (herons, egrets): ["openalex"],
    }


def test_a_source_taking_back_a_reference_removes_only_its_word(library: Library) -> None:
    storks, herons = paper(library, "storks"), paper(library, "herons")
    answers = {("storks", Direction.BACKWARD): ["herons"]}
    openalex, s2 = FakeSource("openalex", answers), FakeSource("semantic_scholar", answers)
    refresh(library, openalex, s2)
    assert edge_set(library) == {(storks, herons): ["openalex", "semantic_scholar"]}

    refresh(library, FakeSource("openalex", {}), s2, everything=True)
    assert edge_set(library) == {(storks, herons): ["semantic_scholar"]}

    refresh(library, FakeSource("semantic_scholar", {}), everything=True)
    assert edge_set(library) == {}


def test_a_failed_look_up_is_recorded_and_changes_nothing(library: Library) -> None:
    storks, herons = paper(library, "storks"), paper(library, "herons")
    refresh(library, FakeSource("openalex", {("storks", Direction.BACKWARD): ["herons"]}))

    down = TezError(ErrorCode.SOURCE_UNAVAILABLE, {"source": "openalex"})
    refresh(library, FakeSource("openalex", {}, error=down), everything=True)

    assert edge_set(library) == {(storks, herons): ["openalex"]}
    with library.db.session() as session:
        errors = {c.paper_id: c.error for c in session.scalars(select(CitationCheck))}
    assert errors == {storks: "source.unavailable", herons: "source.unavailable"}


def test_a_paper_without_identifiers_is_recorded_not_asked(library: Library) -> None:
    with library.db.write_session() as session:
        bare = LibraryRepository(session).add_paper("A paper known by its title only")
        PaperService(session).keep([bare.id])
    source = FakeSource("openalex", {})

    refresh(library, source)

    with library.db.session() as session:
        check = session.scalar(select(CitationCheck))
    assert check is not None and check.error == ErrorCode.SNOWBALL_SEED_UNIDENTIFIED.value


def test_adding_papers_queues_one_look_up(
    library: Library, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("TEZ_FOLLOW_CITATIONS", "true")
    paper(library, "storks")
    paper(library, "herons")
    with library.db.write_session() as session:
        PaperService(session).keep([paper(library, "egrets", keep=False)])

    with library.db.session() as session:
        jobs = session.scalars(select(ProcessingJob).where(ProcessingJob.type == REFRESH_JOB))
        assert [job.payload_json for job in jobs] == [{"all": False}]


def test_the_api_lists_edges_and_queues_a_full_refresh(library: Library) -> None:
    storks, herons = paper(library, "storks"), paper(library, "herons")
    paper(library, "cranes")
    refresh(library, FakeSource("openalex", {("storks", Direction.BACKWARD): ["herons"]}))
    app = create_app(
        token=TOKEN, settings=Settings(), library=library, secret_store=MemorySecretStore()
    )
    with TestClient(app, headers=AUTH) as client:
        listed = client.get("/citations")
        one = client.get("/citations", params={"paper_id": herons})
        queued = client.post("/citations/refresh")
        again = client.post("/citations/refresh")

    edge = {"citing_paper_id": storks, "cited_paper_id": herons, "sources": ["openalex"]}
    assert listed.json() == [edge] and one.json() == [edge]
    assert queued.status_code == 202
    assert again.json()["job_id"] == queued.json()["job_id"]  # one at a time


def test_the_graph_keeps_the_papers_passing_the_filters(library: Library) -> None:
    # Task 60: nodes sized by library citations (counted in the whole library), edges among
    # the papers shown, filtered by years, a collection or a review's included papers.
    ids: dict[str, str] = {}
    for title, year in (("storks", 2019), ("herons", 2021), ("egrets", 2024), ("cranes", None)):
        ids[title] = paper(library, title)
        with library.db.write_session() as session:
            made = LibraryRepository(session).get_paper(ids[title])
            assert made is not None
            made.year = year
    with library.db.write_session() as session:
        edges.set_cited(session, ids["herons"], EdgeSource.OPENALEX, [ids["storks"]])
        edges.set_cited(session, ids["egrets"], EdgeSource.OPENALEX, [ids["storks"], ids["herons"]])
        edges.set_cited(session, ids["cranes"], EdgeSource.OPENALEX, [ids["storks"]])

    whole = service.graph(library.db)
    assert {n.id: n.cited_by for n in whole.nodes} == {
        ids["storks"]: 3,
        ids["herons"]: 1,
        ids["egrets"]: 0,
        ids["cranes"]: 0,
    }
    assert len(whole.edges) == 4
    assert {n.label for n in whole.nodes} >= {"storks 2019", "cranes"}

    recent = service.graph(library.db, year_from=2020, year_to=2024)
    assert {n.id for n in recent.nodes} == {ids["herons"], ids["egrets"]}
    assert [(e.source, e.target) for e in recent.edges] == [(ids["egrets"], ids["herons"])]
    assert {n.cited_by for n in recent.nodes} == {1, 0}  # still counted in the whole library

    shelf = organize.create_collection(library.db, "Shelf", None)
    organize.add_to_collection(library.db, shelf.id, [ids["storks"], ids["cranes"]])
    in_shelf = service.graph(library.db, collection_id=shelf.id)
    assert [(e.source, e.target) for e in in_shelf.edges] == [(ids["cranes"], ids["storks"])]

    with library.db.write_session() as session:
        reviews = ReviewsRepository(session)
        review = reviews.add_review("SLR", method=ReviewMethod.PRISMA2020).id
        for title in ("storks", "egrets"):
            reviews.add_record(review, ids[title], RecordOrigin.DATABASE, "search-1")
        ScreeningService(session).decide(
            review, ids["storks"], ScreeningStage.TITLE_ABSTRACT, Decision.INCLUDE
        )
    included = service.graph(library.db, review_id=review)
    assert [n.id for n in included.nodes] == [ids["storks"]] and included.edges == []


def citations_of(library: Library, paper_id: str, *sources: FakeSource) -> dict[str, object]:
    """GET /citations/papers/{id} with the given sources in place of the web."""
    app = create_app(
        token=TOKEN, settings=Settings(), library=library, secret_store=MemorySecretStore()
    )

    async def fakes() -> AsyncIterator[dict[str, CitationSource]]:
        yield {s.name: s for s in sources}

    app.dependency_overrides[web_sources] = fakes
    with TestClient(app, headers=AUTH) as client:
        response = client.get(f"/citations/papers/{paper_id}")
    assert response.status_code == 200, response.text
    body: dict[str, object] = response.json()
    return body


def rows(body: dict[str, object], key: str) -> list[tuple[str, bool, list[str]]]:
    listed = body[key]
    assert isinstance(listed, list)
    return [(r["title"], r["paper_id"] is not None, r["sources"]) for r in listed]  # pyright: ignore[reportUnknownVariableType, reportUnknownMemberType]


def test_a_paper_s_citations_mark_library_papers_first(library: Library) -> None:
    # Task 61: the inspector's Citations tab. Both sources are asked both ways; a paper both
    # name is one row; library papers come first; the paper itself is never listed.
    storks = paper(library, "storks")
    herons = paper(library, "herons")
    paper(library, "cranes", keep=False)  # found in a search, not kept
    openalex = FakeSource(
        "openalex",
        {
            ("storks", Direction.BACKWARD): ["herons", "cranes", "ibises", "storks"],
            ("storks", Direction.FORWARD): ["egrets"],
        },
    )
    s2 = FakeSource("semantic_scholar", {("storks", Direction.BACKWARD): ["ibises"]})

    body = citations_of(library, storks, openalex, s2)

    assert rows(body, "references") == [
        ("herons", True, ["openalex"]),
        ("cranes", False, ["openalex"]),
        ("ibises", False, ["openalex", "semantic_scholar"]),
    ]
    assert rows(body, "cited_by") == [("egrets", False, ["openalex"])]
    assert body["errors"] == []
    references = body["references"]
    assert isinstance(references, list)
    assert references[0]["paper_id"] == herons  # the row leads to the library paper


def test_kept_edges_are_listed_when_a_source_cannot_answer(library: Library) -> None:
    storks = paper(library, "storks")
    paper(library, "herons")
    refresh(library, FakeSource("openalex", {("herons", Direction.BACKWARD): ["storks"]}))
    offline = TezError(ErrorCode.SOURCE_NETWORK, {})

    body = citations_of(
        library, storks, FakeSource("openalex", {}, offline), FakeSource("semantic_scholar", {})
    )

    assert rows(body, "cited_by") == [("herons", True, ["openalex"])]
    assert body["errors"] == [{"source": "openalex", "code": "source.network"}]


def test_an_unknown_paper_is_not_found(library: Library) -> None:
    app = create_app(
        token=TOKEN, settings=Settings(), library=library, secret_store=MemorySecretStore()
    )

    async def fakes() -> AsyncIterator[dict[str, CitationSource]]:
        yield {}

    app.dependency_overrides[web_sources] = fakes
    with TestClient(app, headers=AUTH) as client:
        response = client.get("/citations/papers/nope")
    assert response.status_code == 404
    assert response.json()["error"]["code"] == "paper.not_found"
