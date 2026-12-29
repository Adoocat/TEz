"""Task 63 acceptance: a saved external search is due for a new export once its last search at
the database is older than the review's threshold. Nothing goes to the network."""

from collections.abc import Iterator
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest
from fastapi.testclient import TestClient

from tests.conftest import AUTH, TOKEN
from tests.unit.test_external_searches import ENTRIES, bib, import_into, save
from tez.core.config import Settings
from tez.main import create_app
from tez.modules.library.service import Library, open_library
from tez.modules.reviews.models import ReviewMethod
from tez.modules.reviews.repository import ReviewsRepository
from tez.modules.search import external
from tez.modules.settings.secrets import MemorySecretStore

NOW = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)


@pytest.fixture
def library(tmp_path: Path) -> Library:
    return open_library(tmp_path / "lib", create=True)


@pytest.fixture
def client(library: Library) -> Iterator[TestClient]:
    app = create_app(
        token=TOKEN, settings=Settings(), library=library, secret_store=MemorySecretStore()
    )
    with TestClient(app, headers=AUTH, raise_server_exceptions=False) as c:
        yield c


@pytest.fixture
def review_id(library: Library) -> str:
    with library.db.write_session() as session:
        return ReviewsRepository(session).add_review("SLR", method=ReviewMethod.PRISMA2020).id


def days_ago(days: int) -> str:
    return (datetime.now(UTC) - timedelta(days=days)).date().isoformat()


def listed(client: TestClient, review_id: str) -> list[dict[str, Any]]:
    response = client.get("/searches/external", params={"review_id": review_id})
    assert response.status_code == 200, response.text
    return response.json()


@pytest.mark.parametrize(
    ("days", "threshold", "due"),
    [
        (29, 30, False),
        (30, 30, True),
        (31, 30, True),
        (0, 1, False),
        (1, 1, True),
        (400, None, False),
    ],
)
def test_a_search_is_due_once_its_last_search_reaches_the_threshold(
    days: int, threshold: int | None, due: bool
) -> None:
    assert external.reminder_due(days, threshold) is due


def test_days_since_counts_whole_days_and_never_goes_below_zero() -> None:
    assert external.days_since(NOW - timedelta(days=30, hours=23), NOW) == 30
    assert external.days_since(NOW - timedelta(hours=23), NOW) == 0
    assert external.days_since(NOW + timedelta(hours=5), NOW) == 0


def test_a_review_reminds_after_30_days_by_default(client: TestClient, review_id: str) -> None:
    review = client.get(f"/reviews/{review_id}").json()

    assert review["external_reminder_days"] == 30


def test_an_old_import_is_due_and_a_recent_one_is_not(client: TestClient, review_id: str) -> None:
    old = save(client, review_id)
    recent = save(client, review_id, query="ERIC: teacher education", source="ERIC")
    import_into(client, review_id, old["id"], bib(*ENTRIES), days_ago(45))
    import_into(client, review_id, recent["id"], bib(*ENTRIES), days_ago(3))

    rows = {row["id"]: row for row in listed(client, review_id)}

    assert (rows[old["id"]]["days_since_search"], rows[old["id"]]["reminder_due"]) == (45, True)
    assert (rows[recent["id"]]["days_since_search"], rows[recent["id"]]["reminder_due"]) == (
        3,
        False,
    )


def test_the_threshold_is_set_per_review(
    client: TestClient, library: Library, review_id: str
) -> None:
    with library.db.write_session() as session:
        other = ReviewsRepository(session).add_review("Other", method=ReviewMethod.PRISMA2020).id
    mine = save(client, review_id)
    theirs = save(client, other)
    import_into(client, review_id, mine["id"], bib(*ENTRIES), days_ago(45))
    import_into(client, other, theirs["id"], bib(*ENTRIES), days_ago(45))

    response = client.put(f"/reviews/{review_id}/external-reminder", json={"days": 60})

    assert response.status_code == 200, response.text
    assert response.json()["external_reminder_days"] == 60
    assert listed(client, review_id)[0]["reminder_due"] is False
    assert listed(client, other)[0]["reminder_due"] is True


def test_turning_the_reminder_off_clears_every_due_search(
    client: TestClient, review_id: str
) -> None:
    saved = save(client, review_id)
    import_into(client, review_id, saved["id"], bib(*ENTRIES), days_ago(400))

    client.put(f"/reviews/{review_id}/external-reminder", json={"days": None})

    assert listed(client, review_id)[0]["reminder_due"] is False
    assert client.get(f"/reviews/{review_id}").json()["external_reminder_days"] is None


def test_a_never_imported_search_counts_from_when_it_was_saved(
    client: TestClient, review_id: str
) -> None:
    saved = save(client, review_id)

    assert (saved["days_since_search"], saved["reminder_due"]) == (0, False)


@pytest.mark.parametrize("days", [0, 366])
def test_the_threshold_stays_within_a_day_and_a_year(
    client: TestClient, review_id: str, days: int
) -> None:
    response = client.put(f"/reviews/{review_id}/external-reminder", json={"days": days})

    assert response.status_code == 422


def test_a_missing_review_has_no_reminder(client: TestClient) -> None:
    response = client.put("/reviews/missing/external-reminder", json={"days": 30})

    assert response.status_code == 404
    assert response.json()["error"]["code"] == "review.not_found"
