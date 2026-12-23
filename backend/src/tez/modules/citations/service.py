"""The `citations.refresh` job: library papers' citations from the web and from GROBID (Task 59).

For each library paper and web source (OpenAlex, Semantic Scholar) the job asks for the
paper's references and keeps those that are library papers; `edges` drops the rest. A paper
new to a library whose other papers were already looked up is asked for its citing papers
too, since their reference lists were read before it arrived. GROBID's reference lists are read
again for papers added since. Each look-up is recorded in `citation_check`, a failure with its
error code, and a failure leaves the paper's edges as they were.

Without `all`, the job takes the papers never looked up, and looks again when it is done, so a
paper added while it ran is not missed. With `all`, every library paper is looked up again.
"""

import asyncio
import logging
from collections.abc import AsyncIterator, Callable, Mapping
from dataclasses import dataclass
from typing import Any

from sqlalchemy import select

from tez.core.db import Database, utcnow
from tez.core.errors import ErrorCode, TezError
from tez.modules.citations import edges
from tez.modules.citations.models import CitationCheck, CitationEdge, EdgeSource
from tez.modules.citations.queue import refresh_all
from tez.modules.citations.schemas import (
    CitationEdgeView,
    CitationGraph,
    CitationRow,
    GraphEdge,
    GraphNode,
    PaperCitations,
    RefreshStarted,
    SourceFailure,
)
from tez.modules.jobs.registry import JobContext
from tez.modules.library import organize
from tez.modules.library.models import IdentifierScheme
from tez.modules.library.paper_service import PaperCard, PaperService
from tez.modules.screening import service as screening_service
from tez.modules.search import service as search_service
from tez.modules.search.dedup import PaperIndex
from tez.modules.search.providers.base import ProviderResult
from tez.modules.search.providers.registry import read_access
from tez.modules.search.schemas import NormalizedRecord
from tez.modules.settings import service as settings_service
from tez.modules.settings.secrets import KeyringSecretStore
from tez.modules.snowballing.sources import (
    CITATION_SOURCES,
    CitationSource,
    Direction,
    Seed,
    open_citation_sources,
)
from tez.modules.structure import service as structure_service
from tez.shared.text import normalize_title

logger = logging.getLogger(__name__)

# The most papers asked for in one look-up: one page at either source, even without a key.
LIMIT = 200
_EDGE_SOURCES = {name: EdgeSource(name) for name in CITATION_SOURCES}
# A paper either source can be asked about has one of these.
_TRACEABLE = (
    IdentifierScheme.OPENALEX,
    IdentifierScheme.S2,
    IdentifierScheme.DOI,
    IdentifierScheme.ARXIV,
)


@dataclass(frozen=True)
class _Step:
    paper_id: str
    source: str
    forward: bool


def _library_ids(db: Database) -> set[str]:
    with db.session() as session:
        return PaperService(session).library_ids()


def _checked(db: Database) -> set[tuple[str, str]]:
    with db.session() as session:
        rows = session.execute(select(CitationCheck.paper_id, CitationCheck.source))
        return {(paper_id, source) for paper_id, source in rows}


def _plan(
    db: Database, names: list[str], everything: bool, done: set[tuple[str, str]]
) -> list[_Step]:
    """The look-ups still to do: every library paper's, or those never done, minus `done`."""
    library = _library_ids(db)
    checked = {(p, s) for p, s in _checked(db) if p in library}
    steps: list[_Step] = []
    for name in names:
        earlier = {p for p, s in checked if s == name}
        for paper_id in sorted(library):
            if (paper_id, name) in done:
                continue
            if everything or (paper_id, name) not in checked:
                # Papers looked up before this one arrived could not keep their edge to it.
                forward = not everything and bool(earlier)
                steps.append(_Step(paper_id, name, forward))
    return steps


def _seed(db: Database, paper_id: str) -> Seed | None:
    with db.session() as session:
        card = PaperService(session).cards([paper_id]).get(paper_id)
        return Seed(paper_id, dict(card.identifiers)) if card is not None else None


async def _ask(source: CitationSource, seed: Seed, direction: Direction) -> ProviderResult:
    """One source's answer. Whatever goes wrong in there stays in there."""
    try:
        return await source.citations(seed, direction, limit=LIMIT)
    except Exception as exc:  # A bug in one source must not stop the job.
        logger.exception("citation source crashed", extra={"source": source.name})
        error = TezError(ErrorCode.INTERNAL_UNEXPECTED, {"source": source.name, "error": repr(exc)})
        return ProviderResult(source.name, "", error=error)


def _matched(index: PaperIndex, result: ProviderResult) -> list[str]:
    found = (index.match(record).paper_id for record in result.records)
    return [paper_id for paper_id in found if paper_id is not None]


def _record_check(db: Database, paper_id: str, source: str, error: TezError | None) -> None:
    with db.write_session() as session:
        check = session.scalar(
            select(CitationCheck).where(
                CitationCheck.paper_id == paper_id, CitationCheck.source == source
            )
        )
        if check is None:
            check = CitationCheck(paper_id=paper_id, source=source, checked_at=utcnow())
            session.add(check)
        check.checked_at = utcnow()
        check.error = error.code.value if error is not None else None


async def _look_up(db: Database, step: _Step, source: CitationSource, index: PaperIndex) -> None:
    seed = await asyncio.to_thread(_seed, db, step.paper_id)
    if seed is None:
        return
    if not any(scheme in seed.identifiers for scheme in _TRACEABLE):
        unidentified = TezError(ErrorCode.SNOWBALL_SEED_UNIDENTIFIED, {"source": step.source})
        await asyncio.to_thread(_record_check, db, step.paper_id, step.source, unidentified)
        return
    edge_source = _EDGE_SOURCES[step.source]
    backward = await _ask(source, seed, Direction.BACKWARD)
    error = backward.error
    if error is None:
        cited = _matched(index, backward)
        with db.write_session() as session:
            edges.set_cited(session, step.paper_id, edge_source, cited)
    if error is None and step.forward:
        forward = await _ask(source, seed, Direction.FORWARD)
        error = forward.error
        citing = _matched(index, forward)
        with db.write_session() as session:
            edges.add_citing(session, step.paper_id, edge_source, citing)
    if error is not None:
        logger.info(
            "citations not looked up",
            extra={"source": step.source, "paper_id": step.paper_id, "code": error.code},
        )
    await asyncio.to_thread(_record_check, db, step.paper_id, step.source, error)


def _rematch(db: Database) -> None:
    with db.write_session() as session:
        structure_service.rematch_references(session)


async def refresh(
    db: Database,
    sources: Mapping[str, CitationSource],
    *,
    everything: bool,
    report: Callable[[float], None] = lambda _: None,
    cancelled: Callable[[], bool] = lambda: False,
) -> None:
    """Look up citations until no paper this job is for is left."""
    await asyncio.to_thread(_rematch, db)
    names = [name for name in CITATION_SOURCES if name in sources]
    done: set[tuple[str, str]] = set()
    while steps := await asyncio.to_thread(_plan, db, names, everything, done):
        # Papers added since the last pass are in a new index.
        index = await asyncio.to_thread(search_service.paper_index, db)
        for number, step in enumerate(steps, start=1):
            if cancelled():
                return
            await _look_up(db, step, sources[step.source], index)
            done.add((step.paper_id, step.source))
            report(number / (len(steps) + 1))
        everything = False
        # Papers added while this pass ran may be in GROBID references read before.
        await asyncio.to_thread(_rematch, db)
    report(1.0)


def refresh_job(payload: dict[str, Any], ctx: JobContext) -> None:
    """The `citations.refresh` job."""
    email = settings_service.read_settings(ctx.db).sources_email
    access = read_access(KeyringSecretStore(), email)

    async def run() -> None:
        async with open_citation_sources(CITATION_SOURCES, access) as sources:
            await refresh(
                ctx.db,
                sources,
                everything=bool(payload.get("all")),
                report=ctx.report,
                cancelled=lambda: ctx.cancelled,
            )

    asyncio.run(run())


# --- the API -----------------------------------------------------------------------------


def start_refresh(db: Database) -> RefreshStarted:
    with db.write_session() as session:
        return RefreshStarted(job_id=refresh_all(session))


def edge_list(db: Database, paper_id: str | None = None) -> list[CitationEdgeView]:
    """Every edge in the library, or those to and from one paper."""
    query = select(CitationEdge).order_by(CitationEdge.citing_paper_id, CitationEdge.cited_paper_id)
    if paper_id is not None:
        query = query.where(
            (CitationEdge.citing_paper_id == paper_id) | (CitationEdge.cited_paper_id == paper_id)
        )
    with db.session() as session:
        return [
            CitationEdgeView(
                citing_paper_id=edge.citing_paper_id,
                cited_paper_id=edge.cited_paper_id,
                sources=[EdgeSource(s) for s in edge.sources],
            )
            for edge in session.scalars(query)
        ]


def _label(card: PaperCard | None, title: str, year: int | None) -> str:
    author = card.first_author if card is not None else None
    name = (author.family or author.display_name) if author is not None else title[:30]
    return f"{name} {year}" if year is not None else name


def graph(
    db: Database,
    *,
    year_from: int | None = None,
    year_to: int | None = None,
    collection_id: str | None = None,
    review_id: str | None = None,
) -> CitationGraph:
    """Library papers that pass the filters, and the citations among them.

    A year range leaves out papers without a year; `review_id` keeps the papers included in
    that review, at either stage.
    """
    rows = organize.list_papers(db, collection_id=collection_id)
    if year_from is not None:
        rows = [r for r in rows if r.year is not None and r.year >= year_from]
    if year_to is not None:
        rows = [r for r in rows if r.year is not None and r.year <= year_to]
    if review_id is not None:
        included = screening_service.included_papers(db, review_id)
        rows = [r for r in rows if r.id in included]
    shown = {r.id for r in rows}
    with db.session() as session:
        cards = PaperService(session).cards(shown)
        pairs = session.execute(select(CitationEdge.citing_paper_id, CitationEdge.cited_paper_id))
        all_edges = [(citing, cited) for citing, cited in pairs]
    cited_by: dict[str, int] = {}
    for _, cited in all_edges:
        cited_by[cited] = cited_by.get(cited, 0) + 1
    rows.sort(key=lambda r: r.id)
    return CitationGraph(
        nodes=[
            GraphNode(
                id=r.id,
                title=r.title,
                label=_label(cards.get(r.id), r.title, r.year),
                year=r.year,
                cited_by=cited_by.get(r.id, 0),
            )
            for r in rows
        ],
        edges=[
            GraphEdge(source=citing, target=cited)
            for citing, cited in all_edges
            if citing in shown and cited in shown
        ],
    )


# --- one paper's references and citing papers (Task 61) ------------------------------------


@dataclass
class _Found:
    paper_id: str | None
    title: str
    first_author: str | None
    year: int | None
    doi: str | None
    sources: set[str]

    def row(self) -> CitationRow:
        return CitationRow(
            paper_id=self.paper_id,
            title=self.title,
            first_author=self.first_author,
            year=self.year,
            doi=self.doi,
            sources=sorted(self.sources),
        )


def _key(paper_id: str | None, doi: str | None, title: str) -> str:
    if paper_id is not None:
        return f"paper:{paper_id}"
    if doi:
        return f"doi:{doi.lower()}"
    return f"title:{normalize_title(title)}"


def _from_record(record: NormalizedRecord, paper_id: str | None, source: str) -> _Found:
    author = record.authors[0] if record.authors else None
    return _Found(
        paper_id=paper_id,
        title=record.title,
        first_author=(author.family or author.display_name) if author is not None else None,
        year=record.year,
        doi=record.identifiers.get(IdentifierScheme.DOI),
        sources={source},
    )


def _add(found: dict[str, _Found], item: _Found) -> None:
    key = _key(item.paper_id, item.doi, item.title)
    known = found.get(key)
    if known is None:
        found[key] = item
    else:
        known.sources |= item.sources


def _kept(db: Database, paper_id: str) -> tuple[dict[str, list[str]], dict[str, list[str]]]:
    """The library edges kept from and to the paper, by the other paper, with their sources."""
    cites: dict[str, list[str]] = {}
    cited_by: dict[str, list[str]] = {}
    with db.session() as session:
        rows = session.scalars(
            select(CitationEdge).where(
                (CitationEdge.citing_paper_id == paper_id)
                | (CitationEdge.cited_paper_id == paper_id)
            )
        )
        for edge in rows:
            if edge.citing_paper_id == paper_id:
                cites[edge.cited_paper_id] = list(edge.sources)
            else:
                cited_by[edge.citing_paper_id] = list(edge.sources)
    return cites, cited_by


def _library_rows(db: Database, kept: Mapping[str, list[str]]) -> list[_Found]:
    with db.session() as session:
        cards = PaperService(session).cards(kept)
    rows: list[_Found] = []
    for paper_id, sources in kept.items():
        card = cards.get(paper_id)
        if card is None:
            continue
        author = card.first_author
        rows.append(
            _Found(
                paper_id=paper_id,
                title=card.paper.title,
                first_author=(author.family or author.display_name) if author else None,
                year=card.paper.year,
                doi=card.identifiers.get(IdentifierScheme.DOI),
                sources=set(sources),
            )
        )
    return rows


def _ordered(found: dict[str, _Found]) -> list[CitationRow]:
    """Library papers first, then the newest, then by title."""
    items = sorted(found.values(), key=lambda f: normalize_title(f.title))
    items.sort(key=lambda f: (f.paper_id is None, -(f.year or 0)))
    return [f.row() for f in items]


async def paper_citations(
    db: Database, paper_id: str, sources: Mapping[str, CitationSource]
) -> PaperCitations:
    """What the sources say the paper cites and is cited by, marking the library's papers.

    Edges kept before are listed even when a source cannot be reached now.
    """
    seed = await asyncio.to_thread(_seed, db, paper_id)
    if seed is None:
        raise TezError(ErrorCode.PAPER_NOT_FOUND, {"paper_id": paper_id}, status=404)
    names = [name for name in CITATION_SOURCES if name in sources]
    errors: list[SourceFailure] = []
    references: dict[str, _Found] = {}
    cited_by: dict[str, _Found] = {}
    if any(scheme in seed.identifiers for scheme in _TRACEABLE):
        library = await asyncio.to_thread(_library_ids, db)
        index = await asyncio.to_thread(search_service.paper_index, db)
        asks = [(name, d) for name in names for d in (Direction.BACKWARD, Direction.FORWARD)]
        answers = await asyncio.gather(*(_ask(sources[n], seed, d) for n, d in asks))
        failed: set[str] = set()
        for (name, direction), answer in zip(asks, answers, strict=True):
            if answer.error is not None:
                if name not in failed:
                    failed.add(name)
                    errors.append(SourceFailure(source=name, code=answer.error.code.value))
                continue
            into = references if direction is Direction.BACKWARD else cited_by
            for record in answer.records:
                matched = index.match(record).paper_id
                if matched == paper_id:
                    continue
                in_library = matched if matched in library else None
                _add(into, _from_record(record, in_library, name))
    else:
        code = ErrorCode.SNOWBALL_SEED_UNIDENTIFIED.value
        errors.extend(SourceFailure(source=name, code=code) for name in names)
    cites, citing = await asyncio.to_thread(_kept, db, paper_id)
    for item in await asyncio.to_thread(_library_rows, db, cites):
        _add(references, item)
    for item in await asyncio.to_thread(_library_rows, db, citing):
        _add(cited_by, item)
    return PaperCitations(
        references=_ordered(references), cited_by=_ordered(cited_by), errors=errors
    )


async def open_web_sources(db: Database) -> AsyncIterator[dict[str, CitationSource]]:
    """The web citation sources, with the user's keys; the API's default."""
    email = await asyncio.to_thread(lambda: settings_service.read_settings(db).sources_email)
    access = read_access(KeyringSecretStore(), email)
    async with open_citation_sources(CITATION_SOURCES, access) as sources:
        yield sources
