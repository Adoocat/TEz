"""Saved API searches and new-paper alerts (Task 62).

Every search already has its `search_query` row (one per query text and filters in a review);
saving it names it and lists it in the sidebar. An alert runs the saved search again in the
worker once `alert_frequency_days` have passed since its last run, from the sources its earlier
runs asked. Each source writes a new `search_run` (`initiated_via = alert`), so PRISMA counts
the records it identified.

Only records no earlier search of the review returned are "new". They enter the review only
when the user adds them ("Add to review"); until then PRISMA counts them among the records
found but not taken in. The sidebar badge counts new papers from alert runs after the user last
opened the alert's results (`alert_seen_at`) that are not yet in the review.

There is no scheduler: due alerts are queued when the app starts, so an alert that fell due
while the app was closed runs once when it opens.
"""

import asyncio
import logging
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from tez.core.db import Database, utcnow
from tez.core.errors import ErrorCode, TezError
from tez.modules.jobs import service as jobs_service
from tez.modules.jobs.registry import JobContext
from tez.modules.reviews.service import paper_ids_in_review
from tez.modules.search.models import InitiatedVia, RunMethod, SearchQuery, SearchRun
from tez.modules.search.providers.base import SearchRequest
from tez.modules.search.providers.registry import (
    SOURCE_NAMES,
    ProviderFactory,
    SourceAccess,
    open_providers,
    read_access,
)
from tez.modules.search.queries import new_paper_ids
from tez.modules.search.schemas import SavedSearchUpdate, SavedSearchView
from tez.modules.search.service import run_search
from tez.modules.settings import service as settings_service
from tez.modules.settings.secrets import KeyringSecretStore

logger = logging.getLogger(__name__)

ALERTS_JOB = "search.alerts"
# What a source returns at most for an alert run: as much as a search from the search screen.
ALERT_LIMIT = 1000


def _query(session: Session, query_id: str) -> SearchQuery:
    query = session.get(SearchQuery, query_id)
    if query is None or query.external_source is not None:
        raise TezError(ErrorCode.SEARCH_QUERY_NOT_FOUND, {"query_id": query_id}, status=404)
    return query


def _database_runs(session: Session, query_id: str) -> list[SearchRun]:
    return list(
        session.scalars(
            select(SearchRun)
            .where(SearchRun.query_id == query_id, SearchRun.method == RunMethod.DATABASE)
            .order_by(SearchRun.executed_at, SearchRun.id)
        )
    )


def _sources(session: Session, query_id: str) -> list[str]:
    """The sources the saved search asked, in a stable order."""
    asked = {run.source for run in _database_runs(session, query_id)}
    return [name for name in SOURCE_NAMES if name in asked]


def _view(db: Database, session: Session, query: SearchQuery) -> SavedSearchView:
    runs = _database_runs(session, query.id)
    latest = runs[-1].search_id if runs else None
    seen = query.alert_seen_at
    in_review = paper_ids_in_review(db, query.review_id)
    unseen = {
        run.search_id
        for run in runs
        if run.initiated_via is InitiatedVia.ALERT
        and run.search_id is not None
        and (seen is None or run.executed_at > seen)
    }
    fresh: set[str] = set()
    for search_id in unseen:
        fresh |= new_paper_ids(session, search_id)
    filters: dict[str, Any] = dict(query.filters_json or {})
    return SavedSearchView(
        query_id=query.id,
        review_id=query.review_id,
        name=query.name,
        query=query.query_text,
        filters=filters,
        sources=_sources(session, query.id),
        alert_enabled=query.alert_enabled,
        frequency_days=query.alert_frequency_days,
        last_run_at=query.alert_last_run_at,
        latest_search_id=latest,
        new_count=len(fresh - in_review),
    )


def saved_searches(db: Database, review_id: str) -> list[SavedSearchView]:
    with db.session() as session:
        queries = session.scalars(
            select(SearchQuery)
            .where(
                SearchQuery.review_id == review_id,
                SearchQuery.saved.is_(True),
                SearchQuery.external_source.is_(None),
            )
            .order_by(SearchQuery.name, SearchQuery.id)
        )
        return [_view(db, session, query) for query in queries]


def update_saved(db: Database, query_id: str, update: SavedSearchUpdate) -> SavedSearchView:
    """Save, rename, unsave a search, or set its alert."""
    with db.write_session() as session:
        query = _query(session, query_id)
        if update.name is not None:
            query.name = update.name
        if update.saved is not None:
            query.saved = update.saved
            if not update.saved:
                query.alert_enabled = False
        if update.alert_enabled is not None:
            if update.alert_enabled and not query.saved:
                query.saved = True
            if update.alert_enabled and not query.alert_enabled:
                # The alert starts now: its first run is one period away, not at once.
                query.alert_last_run_at = query.alert_last_run_at or utcnow()
            query.alert_enabled = update.alert_enabled
        if update.frequency_days is not None:
            query.alert_frequency_days = update.frequency_days
        session.flush()
        return _view(db, session, query)


def mark_seen(db: Database, query_id: str) -> SavedSearchView:
    """The user opened the alert's results: what is new so far is no longer counted."""
    with db.write_session() as session:
        query = _query(session, query_id)
        query.alert_seen_at = utcnow()
        session.flush()
        return _view(db, session, query)


def due(db: Database, now: datetime | None = None) -> list[str]:
    """Saved searches whose alert has fallen due, oldest first."""
    now = now or utcnow()
    with db.session() as session:
        queries = session.scalars(
            select(SearchQuery).where(
                SearchQuery.alert_enabled.is_(True),
                SearchQuery.saved.is_(True),
                SearchQuery.external_source.is_(None),
            )
        )
        found = [
            (q.alert_last_run_at or datetime.min.replace(tzinfo=now.tzinfo), q.id)
            for q in queries
            if q.alert_last_run_at is None
            or q.alert_last_run_at + timedelta(days=q.alert_frequency_days) <= now
        ]
    return [query_id for _, query_id in sorted(found)]


def queue_due(db: Database) -> str | None:
    """Queue the run of due alerts, if any is; called when the app starts."""
    if not due(db):
        return None
    with db.write_session() as session:
        return jobs_service.enqueue(session, ALERTS_JOB, {}, dedupe_key="search:alerts")


def _request(query: SearchQuery) -> SearchRequest:
    filters = query.filters_json or {}
    year_from = filters.get("year_from")
    year_to = filters.get("year_to")
    return SearchRequest(
        query=query.query_text,
        year_from=year_from if isinstance(year_from, int) else None,
        year_to=year_to if isinstance(year_to, int) else None,
        limit=ALERT_LIMIT,
        theses_only=filters.get("theses_only") is True,
    )


async def run_alert(
    db: Database,
    library_path: Path,
    query_id: str,
    factory: ProviderFactory,
    access: SourceAccess,
) -> str | None:
    """Run one saved search again from the sources it asked; returns the new search id."""

    def prepare() -> tuple[str, SearchRequest, list[str]]:
        with db.session() as session:
            query = _query(session, query_id)
            return query.review_id, _request(query), _sources(session, query_id)

    review_id, request, sources = await asyncio.to_thread(prepare)
    search_id: str | None = None
    if sources:
        async with factory(sources, access) as providers:
            search_id = await run_search(
                db,
                library_path,
                review_id,
                request,
                providers,
                initiated_via=InitiatedVia.ALERT,
            )
    else:
        logger.info("alert has no source to ask", extra={"query_id": query_id})

    def ran() -> None:
        with db.write_session() as session:
            _query(session, query_id).alert_last_run_at = utcnow()

    # A failed source is on record in its run; the alert waits a period either way.
    await asyncio.to_thread(ran)
    return search_id


def check_now(db: Database, query_id: str) -> str:
    """Queue a saved search's alert run now, whatever its due date ("Check now")."""
    with db.write_session() as session:
        query = _query(session, query_id)
        if not query.saved:
            raise TezError(ErrorCode.SEARCH_QUERY_NOT_FOUND, {"query_id": query_id}, status=404)
        return jobs_service.enqueue(
            session, ALERTS_JOB, {"query_id": query_id}, dedupe_key=f"search:alert:{query_id}"
        )


def alerts_job(payload: dict[str, Any], ctx: JobContext) -> None:
    """The `search.alerts` job: every due alert, once; or one saved search, asked by the user."""
    email = settings_service.read_settings(ctx.db).sources_email
    access = read_access(KeyringSecretStore(), email)
    asked = payload.get("query_id")
    pending = [asked] if isinstance(asked, str) else due(ctx.db)

    async def run() -> None:
        for number, query_id in enumerate(pending, start=1):
            if ctx.cancelled:
                return
            await run_alert(ctx.db, ctx.library_path, query_id, open_providers, access)
            ctx.report(number / len(pending))

    asyncio.run(run())
