"""Task 70: "Check now" runs one saved search's alert at once, and sources can answer from
files for end-to-end tests and demos (ADR 0043). No network."""

import asyncio
import json
from collections.abc import Iterator
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from tests.conftest import AUTH, TOKEN
from tests.unit.test_search_alerts import alert_on, first_search
from tez.core.config import Settings
from tez.main import create_app
from tez.modules.jobs.models import ProcessingJob
from tez.modules.library.service import Library, open_library
from tez.modules.reviews.models import ReviewMethod
from tez.modules.reviews.repository import ReviewsRepository
from tez.modules.search import alerts
from tez.modules.search.models import InitiatedVia, SearchRun
from tez.modules.search.providers.base import SearchRequest
from tez.modules.search.providers.fixtures import FixtureProvider
from tez.modules.search.providers.registry import SourceAccess, open_providers
from tez.modules.settings.secrets import MemorySecretStore

STORKS = {"title": "Storks on chimneys", "identifiers": {"doi": "10.1000/storks"}, "year": 2024}
IBISES = {"title": "Ibises in winter", "identifiers": {"doi": "10.1000/ibises"}, "year": 2025}


@pytest.fixture
def library(tmp_path: Path) -> Iterator[Library]:
    opened = open_library(tmp_path / "lib", create=True)
    yield opened
    opened.close()


@pytest.fixture
def review_id(library: Library) -> str:
    with library.db.write_session() as session:
        return ReviewsRepository(session).add_review("SLR", method=ReviewMethod.PRISMA2020).id


@pytest.fixture
def client(library: Library) -> Iterator[TestClient]:
    app = create_app(
        token=TOKEN, settings=Settings(), library=library, secret_store=MemorySecretStore()
    )
    with TestClient(app, headers=AUTH, raise_server_exceptions=False) as c:
        yield c


def write(folder: Path, source: str, *records: dict[str, object]) -> None:
    folder.mkdir(parents=True, exist_ok=True)
    body = {"total": len(records), "records": list(records)}
    (folder / f"{source}.json").write_text(json.dumps(body), encoding="utf-8")


def test_check_now_queues_one_run_of_that_saved_search(
    client: TestClient, library: Library, review_id: str
) -> None:
    _, query_id = first_search(library, review_id)
    alert_on(library, query_id)

    first = client.post(f"/searches/queries/{query_id}/check")
    again = client.post(f"/searches/queries/{query_id}/check")

    assert first.status_code == 202, first.text
    assert again.json()["job_id"] == first.json()["job_id"]  # one queued run at a time
    with library.db.session() as session:
        jobs = session.scalars(select(ProcessingJob)).all()
        assert [(j.type, j.payload_json) for j in jobs] == [
            (alerts.ALERTS_JOB, {"query_id": query_id})
        ]


def test_an_unsaved_or_unknown_search_cannot_be_checked(
    client: TestClient, library: Library, review_id: str
) -> None:
    _, query_id = first_search(library, review_id)

    unsaved = client.post(f"/searches/queries/{query_id}/check")
    unknown = client.post("/searches/queries/missing/check")

    assert unsaved.status_code == 404
    assert unknown.json()["error"]["code"] == "search.query_not_found"


def test_a_fixture_source_answers_from_its_file_read_on_every_search(tmp_path: Path) -> None:
    provider = FixtureProvider("openalex", tmp_path)
    write(tmp_path, "openalex", STORKS)

    first = asyncio.run(provider.search(SearchRequest("birds")))
    write(tmp_path, "openalex", STORKS, IBISES)
    second = asyncio.run(provider.search(SearchRequest("birds", limit=1)))

    assert [r.title for r in first.records] == ["Storks on chimneys"]
    assert (first.translated_query, first.total_reported) == ("birds", 1)
    assert [r.title for r in second.records] == ["Storks on chimneys"]
    assert second.total_reported == 2


def test_a_source_without_a_file_finds_nothing_and_a_broken_file_is_a_source_error(
    tmp_path: Path,
) -> None:
    missing = asyncio.run(FixtureProvider("doaj", tmp_path).search(SearchRequest("x")))
    (tmp_path / "eric.json").write_text("{not json", encoding="utf-8")
    broken = asyncio.run(FixtureProvider("eric", tmp_path).search(SearchRequest("x")))

    assert (missing.records, missing.error) == ((), None)
    assert broken.error is not None and broken.error.params["reason"] == "fixture"


def test_open_providers_uses_the_fixtures_only_when_the_folder_is_set(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    async def names() -> list[str]:
        async with open_providers(["openalex", "doaj"], SourceAccess()) as providers:
            return [type(p).__name__ for p in providers]

    real = asyncio.run(names())
    monkeypatch.setenv("TEZ_SOURCE_FIXTURES", str(tmp_path))
    fixed = asyncio.run(names())

    assert real == ["OpenAlexProvider", "DoajProvider"]
    assert fixed == ["FixtureProvider", "FixtureProvider"]


def test_an_alert_run_from_fixtures_is_an_alert_search_run(
    library: Library, review_id: str, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _, query_id = first_search(library, review_id)
    alert_on(library, query_id)
    folder = tmp_path / "fixtures"
    write(folder, "openalex", STORKS, IBISES)
    monkeypatch.setenv("TEZ_SOURCE_FIXTURES", str(folder))

    search_id = asyncio.run(
        alerts.run_alert(library.db, library.path, query_id, open_providers, SourceAccess())
    )

    with library.db.session() as session:
        run = session.scalars(select(SearchRun).where(SearchRun.search_id == search_id)).one()
        assert (run.source, run.initiated_via, run.retrieved_count) == (
            "openalex",
            InitiatedVia.ALERT,
            2,
        )
