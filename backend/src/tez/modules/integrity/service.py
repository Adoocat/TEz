"""The `integrity.check` job and its API (Task 64): are library papers retracted or corrected?

Library papers with a DOI are asked about in batches: Crossref for the notices that update them,
OpenAlex for `is_retracted`. A retraction or an expression of concern sets
`paper.retraction_status`; each notice becomes a paper outside the library, related to the
paper it updates (`retraction_of` or `erratum_of`), so the inspector can name it.

A flag is only ever raised: a later check, search or import that says nothing about a
retraction does not clear it (a source forgetting a notice is likelier than a retraction being
undone). Without `all`, the job checks papers never checked or last checked a week ago or more;
`weekly` queues that when the app starts.
"""

import asyncio
import logging
from collections.abc import Callable, Sequence
from datetime import timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from tez.core.db import Database, utcnow
from tez.core.errors import TezError
from tez.modules.integrity.models import IntegrityCheck
from tez.modules.integrity.schemas import CheckStarted, FlaggedPaper, IntegrityReport, NoticeView
from tez.modules.integrity.sources import (
    BATCH,
    IntegritySources,
    Notice,
    NoticeKind,
    NoticeWork,
    open_sources,
)
from tez.modules.jobs import service as jobs_service
from tez.modules.jobs.registry import JobContext
from tez.modules.library.models import (
    IdentifierScheme,
    Paper,
    PaperIdentifier,
    PaperRelation,
    RelationKind,
    RetractionStatus,
)
from tez.modules.library.paper_service import PaperService
from tez.modules.library.repository import LibraryRepository
from tez.modules.screening import service as screening_service
from tez.modules.search.providers.registry import read_access
from tez.modules.settings import service as settings_service
from tez.modules.settings.secrets import KeyringSecretStore

logger = logging.getLogger(__name__)

CHECK_JOB = "integrity.check"
WEEK = timedelta(days=7)
_RANK = {
    RetractionStatus.NONE: 0,
    RetractionStatus.EXPRESSION_OF_CONCERN: 1,
    RetractionStatus.RETRACTED: 2,
}
_STATUS = {
    NoticeKind.RETRACTION: RetractionStatus.RETRACTED,
    NoticeKind.EXPRESSION_OF_CONCERN: RetractionStatus.EXPRESSION_OF_CONCERN,
}
_RELATION = {
    NoticeKind.RETRACTION: RelationKind.RETRACTION_OF,
    NoticeKind.CORRECTION: RelationKind.ERRATUM_OF,
}


def _targets(db: Database, everything: bool) -> list[tuple[str, str]]:
    """(paper id, lower-case DOI) of the library papers to check."""
    with db.session() as session:
        library = PaperService(session).library_ids()
        rows = session.execute(
            select(PaperIdentifier.paper_id, PaperIdentifier.value).where(
                PaperIdentifier.scheme == IdentifierScheme.DOI
            )
        )
        dois = {paper_id: value.lower() for paper_id, value in rows if paper_id in library}
        if everything:
            return sorted(dois.items())
        since = utcnow() - WEEK
        recent = set(
            session.scalars(
                select(IntegrityCheck.paper_id).where(
                    IntegrityCheck.checked_at >= since, IntegrityCheck.error.is_(None)
                )
            )
        )
    return sorted((p, d) for p, d in dois.items() if p not in recent)


def _notice_paper(
    repository: LibraryRepository, notice: Notice, works: dict[str, NoticeWork]
) -> str:
    found = repository.find_by_identifier(IdentifierScheme.DOI, notice.doi)
    if found is not None:
        return found.id
    work = works.get(notice.doi)
    # Crossref names nearly every notice; the DOI stands in when it does not.
    title = work.title if work is not None else notice.doi
    made = repository.add_paper(
        title,
        identifiers=[(IdentifierScheme.DOI, notice.doi)],
        year=work.year if work is not None else None,
    )
    return made.id


def _relate(session: Session, notice_id: str, paper_id: str, kind: RelationKind) -> None:
    exists = session.scalar(
        select(PaperRelation.id).where(
            PaperRelation.from_paper_id == notice_id,
            PaperRelation.to_paper_id == paper_id,
            PaperRelation.kind == kind,
        )
    )
    if exists is None and notice_id != paper_id:
        LibraryRepository(session).add_relation(notice_id, paper_id, kind)


def _apply(
    db: Database,
    batch: Sequence[tuple[str, str]],
    notices: dict[str, list[Notice]],
    retracted: set[str],
    works: dict[str, NoticeWork],
    error: TezError | None,
) -> None:
    now = utcnow()
    with db.write_session() as session:
        repository = LibraryRepository(session)
        for paper_id, doi in batch:
            paper = session.get(Paper, paper_id)
            if paper is None:
                continue
            found = notices.get(doi, [])
            statuses = [_STATUS[n.kind] for n in found if n.kind in _STATUS]
            if doi in retracted:
                statuses.append(RetractionStatus.RETRACTED)
            for status in statuses:
                if _RANK[status] > _RANK[paper.retraction_status]:
                    paper.retraction_status = status
            for notice in found:
                relation = _RELATION.get(notice.kind)
                if relation is not None and notice.doi != doi:
                    _relate(session, _notice_paper(repository, notice, works), paper_id, relation)
            check = session.scalar(
                select(IntegrityCheck).where(IntegrityCheck.paper_id == paper_id)
            )
            if check is None:
                check = IntegrityCheck(paper_id=paper_id, checked_at=now)
                session.add(check)
            check.checked_at = now
            check.error = error.code.value if error is not None else None


async def check(
    db: Database,
    sources: IntegritySources,
    *,
    everything: bool,
    report: Callable[[float], None] = lambda _: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> None:
    """Check the library papers due (or all of them) and record what is found."""
    targets = await asyncio.to_thread(_targets, db, everything)
    batches = [targets[i : i + BATCH] for i in range(0, len(targets), BATCH)]
    for number, batch in enumerate(batches, start=1):
        if cancelled():
            return
        dois = [doi for _, doi in batch]
        error: TezError | None = None
        notices: dict[str, list[Notice]] = {}
        retracted: set[str] = set()
        works: dict[str, NoticeWork] = {}
        try:
            notices = await sources.updates.notices(dois)
            linked = sorted({n.doi for found in notices.values() for n in found})
            if linked:
                works = await sources.updates.works(linked)
        except TezError as failure:
            error = failure
        try:
            retracted = await sources.retracted.retracted(dois)
        except TezError as failure:
            error = error or failure
        if error is not None:
            logger.info("integrity check incomplete", extra={"code": error.code})
        await asyncio.to_thread(_apply, db, batch, notices, retracted, works, error)
        report(number / len(batches))
    report(1.0)


def check_job(payload: dict[str, Any], ctx: JobContext) -> None:
    """The `integrity.check` job."""
    email = settings_service.read_settings(ctx.db).sources_email
    access = read_access(KeyringSecretStore(), email)

    async def run() -> None:
        async with open_sources(access) as sources:
            await check(
                ctx.db,
                sources,
                everything=bool(payload.get("all")),
                report=ctx.report,
                cancelled=lambda: ctx.cancelled,
            )

    asyncio.run(run())


# --- queueing and the API -------------------------------------------------------------------


def start_check(db: Database) -> CheckStarted:
    """Check every library paper again, in the worker."""
    with db.write_session() as session:
        job_id = jobs_service.enqueue(session, CHECK_JOB, {"all": True}, dedupe_key="integrity:all")
    return CheckStarted(job_id=job_id)


def weekly(db: Database) -> str | None:
    """Queue the check of papers due, if any is; called when the app starts."""
    if not _targets(db, everything=False):
        return None
    with db.write_session() as session:
        return jobs_service.enqueue(session, CHECK_JOB, {"all": False}, dedupe_key="integrity:due")


def integrity_report(db: Database, review_id: str | None = None) -> IntegrityReport:
    """Flagged library papers (retracted, of concern, corrected), and when checks last ran.

    With `review_id`, only the papers included in that review.
    """
    with db.session() as session:
        library = PaperService(session).library_ids()
        if review_id is not None:
            library &= set(screening_service.included_papers(db, review_id))
        last = session.scalar(
            select(IntegrityCheck.checked_at).order_by(IntegrityCheck.checked_at.desc())
        )
        relations = session.execute(
            select(
                PaperRelation.to_paper_id, PaperRelation.from_paper_id, PaperRelation.kind
            ).where(PaperRelation.kind.in_([RelationKind.RETRACTION_OF, RelationKind.ERRATUM_OF]))
        ).all()
        notices_of: dict[str, list[tuple[str, RelationKind]]] = {}
        for paper_id, notice_id, kind in relations:
            if paper_id in library:
                notices_of.setdefault(paper_id, []).append((notice_id, kind))
        flagged_ids = set(notices_of) | {
            p.id
            for p in session.scalars(
                select(Paper).where(Paper.retraction_status != RetractionStatus.NONE)
            )
            if p.id in library
        }
        cards = PaperService(session).cards(
            flagged_ids | {n for v in notices_of.values() for n, _ in v}
        )
        papers: list[FlaggedPaper] = []
        for paper_id in flagged_ids:
            card = cards.get(paper_id)
            if card is None:
                continue
            notices = [
                NoticeView(
                    kind="retraction" if kind == RelationKind.RETRACTION_OF else "correction",
                    doi=cards[n].identifiers.get(IdentifierScheme.DOI) if n in cards else None,
                    title=cards[n].paper.title if n in cards else "",
                )
                for n, kind in notices_of.get(paper_id, [])
            ]
            papers.append(
                FlaggedPaper(
                    paper_id=paper_id,
                    title=card.paper.title,
                    year=card.paper.year,
                    doi=card.identifiers.get(IdentifierScheme.DOI),
                    retraction_status=card.paper.retraction_status,
                    notices=notices,
                )
            )
    # Retracted first, then of concern, then corrected only; by title within.
    papers.sort(key=lambda f: (-_RANK[f.retraction_status], f.title.lower()))
    return IntegrityReport(last_checked_at=last, papers=papers)
