"""Task 62: saved API searches and new-paper alerts. No network: the sources are fakes that
answer two runs of the same search with two fixed answers.

Acceptance: the difference between two runs is right (only papers no earlier search returned
are new); an alert that fell due while the app was closed runs once when it opens; PRISMA
counts the alert's search run.
"""

import asyncio
from collections.abc import AsyncGenerator, Iterator, Sequence
from contextlib import asynccontextmanager
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from tests.conftest import AUTH, TOKEN
from tests.unit.test_search_api import Fake, record
from tez.core.config import Settings
from tez.core.db import utcnow
from tez.main import create_app
from tez.modules.jobs.models import ProcessingJob
from tez.modules.library.service import Library, open_library
from tez.modules.prisma import service as prisma_service
from tez.modules.reviews import service as reviews_service
from tez.modules.reviews.models import ReviewMethod
from tez.modules.reviews.repository import ReviewsRepository
from tez.modules.search import alerts, queries
from tez.modules.search.models import InitiatedVia, SearchQuery, SearchRun
from tez.modules.search.providers.base import ProviderResult, SearchProvider, SearchRequest
from tez.modules.search.providers.registry import SourceAccess
from tez.modules.search.schemas import SavedSearchUpdate
from tez.modules.search.service import run_search
from tez.modules.settings.secrets import MemorySecretStore

FIRST = (
    record("Storks on chimneys", identifiers={"doi": "10.1000/storks"}),
    record("Herons of the delta", identifiers={"doi": "10.1000/herons"}),
)
# A week later: one paper again, and two the first run did not return.
SECOND = (
    record("Herons of the delta", identifiers={"doi": "10.1000/herons"}),
    record("Ibises in winter", identifiers={"doi": "10.1000/ibises"}),
    record("Egrets at dawn", identifiers={"doi": "10.1000/egrets"}),
)


def answering(records: Sequence[object]) -> Fake:
    return Fake("openalex", ProviderResult("openalex", "q", records=tuple(records)))  # type: ignore[arg-type]


def factory_for(fake: Fake):
    @asynccontextmanager
    async def factory(
        names: Sequence[str], access: SourceAccess
    ) -> AsyncGenerator[Sequence[SearchProvider]]:
        assert list(names) == ["openalex"]
        yield [fake]

    return factory


@pytest.fixture
def library(tmp_path: Path) -> Iterator[Library]:
    opened = open_library(tmp_path / "lib", create=True)
    yield opened
    opened.close()


@pytest.fixture
def review_id(library: Library) -> str:
    with library.db.write_session() as session:
        return ReviewsRepository(session).add_review("SLR", method=ReviewMethod.PRISMA2020).id


def first_search(library: Library, review_id: str) -> tuple[str, str]:
    """The search from the search screen; returns (search id, query id)."""
    search_id = asyncio.run(
        run_search(
            library.db,
            library.path,
            review_id,
            SearchRequest("wading birds", year_from=2020),
            [answering(FIRST)],
        )
    )
    overview = queries.overview(library.db, search_id)
    assert overview is not None and overview.query_id is not None
    return search_id, overview.query_id


def alert_on(library: Library, query_id: str) -> None:
    alerts.update_saved(
        library.db, query_id, SavedSearchUpdate(name="Wading birds", alert_enabled=True)
    )


def fall_due(library: Library, query_id: str) -> None:
    """A week passes."""
    with library.db.write_session() as session:
        query = session.get(SearchQuery, query_id)
        assert query is not None and query.alert_last_run_at is not None
        query.alert_last_run_at -= timedelta(days=7)


def run_due(library: Library) -> list[str | None]:
    factory = factory_for(answering(SECOND))
    return [
        asyncio.run(alerts.run_alert(library.db, library.path, query_id, factory, SourceAccess()))
        for query_id in alerts.due(library.db)
    ]


def test_only_papers_no_earlier_search_returned_are_new(library: Library, review_id: str) -> None:
    first, query_id = first_search(library, review_id)
    alert_on(library, query_id)
    assert alerts.due(library.db) == []  # the first alert run is a period away

    fall_due(library, query_id)
    [second] = run_due(library)

    assert second is not None and second != first
    rows = {row.title: row.new for row in queries.result_rows(library.db, second)}
    assert rows == {"Herons of the delta": False, "Ibises in winter": True, "Egrets at dawn": True}
    # The first search's papers were new when it ran.
    assert all(row.new for row in queries.result_rows(library.db, first))
    with library.db.session() as session:
        run = session.scalars(select(SearchRun).where(SearchRun.search_id == second)).one()
        assert (run.initiated_via, run.query_id) == (InitiatedVia.ALERT, query_id)

    [saved] = alerts.saved_searches(library.db, review_id)
    assert (saved.name, saved.sources, saved.latest_search_id) == (
        "Wading birds",
        ["openalex"],
        second,
    )
    assert saved.new_count == 2


def test_new_papers_wait_for_approval_and_the_badge_clears(
    library: Library, review_id: str
) -> None:
    _, query_id = first_search(library, review_id)
    alert_on(library, query_id)
    fall_due(library, query_id)
    [second] = run_due(library)
    assert second is not None
    rows = queries.result_rows(library.db, second)
    ibises = next(r.paper_id for r in rows if r.title.startswith("Ibises"))

    # Nothing entered the review on its own.
    assert reviews_service.paper_ids_in_review(library.db, review_id) == set()
    reviews_service.add_papers(library.db, review_id, [ibises], second)
    assert alerts.saved_searches(library.db, review_id)[0].new_count == 1

    assert alerts.mark_seen(library.db, query_id).new_count == 0


def test_prisma_counts_the_alert_run(library: Library, review_id: str) -> None:
    first, query_id = first_search(library, review_id)
    alert_on(library, query_id)
    fall_due(library, query_id)
    [second] = run_due(library)
    assert second is not None
    taken = [r.paper_id for r in queries.result_rows(library.db, first)]
    reviews_service.add_papers(library.db, review_id, taken, first)

    counts = prisma_service.counts(library.db, review_id).databases
    # 2 + 3 records identified; herons twice; ibises and egrets found but not taken in.
    assert (counts.identified, counts.duplicates, counts.not_taken) == (5, 1, 2)
    assert [(s.source, s.runs, s.identified) for s in counts.sources] == [("openalex", 2, 5)]


def test_a_due_alert_runs_once_when_the_app_opens(library: Library, review_id: str) -> None:
    _, query_id = first_search(library, review_id)
    alert_on(library, query_id)
    fall_due(library, query_id)

    # What the app does on start (main.py, with the worker): queue the due alerts. A second
    # start before the job ran does not queue it twice.
    first_job = alerts.queue_due(library.db)
    second_job = alerts.queue_due(library.db)
    assert first_job is not None and first_job == second_job

    run_due(library)
    assert alerts.due(library.db) == []
    assert alerts.queue_due(library.db) is None
    with library.db.session() as session:
        assert session.query(ProcessingJob).filter_by(type=alerts.ALERTS_JOB).count() == 1


def test_the_api_saves_sets_the_alert_and_lists(library: Library, review_id: str) -> None:
    _, query_id = first_search(library, review_id)
    app = create_app(
        token=TOKEN, settings=Settings(), library=library, secret_store=MemorySecretStore()
    )
    with TestClient(app, headers=AUTH) as client:
        assert client.get("/searches/saved", params={"review_id": review_id}).json() == []
        saved = client.patch(f"/searches/queries/{query_id}", json={"name": "Birds", "saved": True})
        alert = client.patch(
            f"/searches/queries/{query_id}", json={"alert_enabled": True, "frequency_days": 30}
        )
        listed = client.get("/searches/saved", params={"review_id": review_id}).json()
        bad = client.patch(f"/searches/queries/{query_id}", json={"frequency_days": 0})
        missing = client.post("/searches/queries/nope/seen")
        unsaved = client.patch(f"/searches/queries/{query_id}", json={"saved": False}).json()

    assert saved.status_code == 200 and saved.json()["alert_enabled"] is False
    assert (alert.json()["alert_enabled"], alert.json()["frequency_days"]) == (True, 30)
    assert alert.json()["last_run_at"] is not None
    assert [(s["name"], s["query"]) for s in listed] == [("Birds", "wading birds")]
    assert bad.status_code == 422
    assert missing.status_code == 404
    assert missing.json()["error"]["code"] == "search.query_not_found"
    assert unsaved["alert_enabled"] is False


def test_an_alert_runs_from_utc_now(library: Library, review_id: str) -> None:
    """A saved search with its alert just on is not due; a period later it is."""
    _, query_id = first_search(library, review_id)
    alert_on(library, query_id)
    assert alerts.due(library.db, utcnow() + timedelta(days=6)) == []
    assert alerts.due(library.db, utcnow() + timedelta(days=7, minutes=1)) == [query_id]
