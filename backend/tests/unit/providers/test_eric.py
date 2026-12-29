"""ERIC: mapping checked against recorded real responses and hand-written records; its records
merge with other sources' by DOI (Task 66)."""

import asyncio
from typing import Any, cast

import httpx2
import pytest

from tests.unit.providers.conftest import run_with_http
from tez.modules.library.models import IdentifierScheme, ThesisType, VenueType
from tez.modules.search.dedup import PaperIndex, candidate_from
from tez.modules.search.models import MatchMethod, RunStatus
from tez.modules.search.providers.base import ProviderResult, SearchRequest
from tez.modules.search.providers.eric import EricProvider, eric_policy, map_doc
from tez.modules.search.providers.query import to_eric
from tez.modules.search.schemas import NormalizedRecord
from tez.shared.http import HttpClient


class SmallPages(EricProvider):
    page_size = 2


def search(request: SearchRequest, provider: type[EricProvider] = EricProvider) -> ProviderResult:
    return run_with_http(lambda http: provider(http).search(request))


@pytest.mark.vcr
def test_search_maps_a_real_response() -> None:
    result = search(
        SearchRequest(
            '"teacher education" AND online [tiab] NOT mathematics',
            year_from=2020,
            year_to=2024,
            limit=3,
        )
    )

    assert result.status is RunStatus.OK
    assert result.translated_query == (
        '("teacher education" AND (title:online OR description:online) NOT mathematics)'
        " AND publicationdateyear:[2020 TO 2024]"
    )
    assert len(result.records) == 3
    assert result.total_reported is not None and result.total_reported >= 3
    for record in result.records:
        assert record.title
        assert record.year is not None and 2020 <= record.year <= 2024
        assert record.url and record.url.startswith("https://eric.ed.gov/?id=")


@pytest.mark.vcr
def test_paging_follows_the_offset() -> None:
    result = search(SearchRequest("teacher AND burnout", limit=3), SmallPages)

    assert len(result.records) == 3
    assert len(result.raw_pages) == 2
    assert len({r.title for r in result.records}) == 3


@pytest.mark.vcr
def test_a_query_with_no_hits_is_an_empty_run() -> None:
    result = search(SearchRequest('"zqxjvbnmtezyok" AND "kwpzrtyunfound"', limit=3))

    assert result.status is RunStatus.OK
    assert result.records == ()
    assert result.total_reported == 0


class SolrError:
    """ERIC answers a query Solr cannot parse with HTTP 200 and an `error` object."""

    async def get(self, *_: Any, **__: Any) -> httpx2.Response:
        return httpx2.Response(200, json={"error": {"msg": "SyntaxError", "code": 400}})


def test_a_query_error_is_a_source_error() -> None:
    provider = EricProvider(cast(HttpClient, SolrError()))

    result = asyncio.run(provider.search(SearchRequest("x", limit=3)))

    assert result.status is RunStatus.ERROR
    assert result.error is not None and result.error.params["reason"] == "query_error"


def test_the_rate_stays_at_one_request_a_second() -> None:
    assert eric_policy().requests_per_second == 1


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ('"code review" AND (LLM OR GPT) NOT survey', '"code review" AND (LLM OR GPT) NOT survey'),
        # ERIC reads two bare words as OR: the AND is written out.
        ("teacher burnout", "teacher AND burnout"),
        ("COVID-19 AND teach*", '"COVID-19" AND teach*'),
        (
            "bullying [tiab] OR yilmaz[au]",
            "(title:bullying OR description:bullying) OR author:yilmaz",
        ),
        ('"Teacher Attitudes"[MeSH] NOT pain[sb]', 'subject:"Teacher Attitudes" NOT pain'),
    ],
)
def test_query_translation(query: str, expected: str) -> None:
    assert to_eric(query) == expected


def test_an_open_year_range_keeps_its_open_end() -> None:
    provider = EricProvider.__new__(EricProvider)

    assert provider.translate(SearchRequest("x", year_from=2021)) == (
        "(x) AND publicationdateyear:[2021 TO *]"
    )


ARTICLE: dict[str, Any] = {
    "id": "EJ1354548",
    "title": "Poverty-Aware Teacher Education",
    "author": ["Steinberg, Shoshana", "Krumer-Nevo, Michal"],
    "description": "Education is   considered a path &amp; more.",
    "source": "European Journal of Teacher Education",
    "sourceid": "v45 n2 p266-281 2022",
    "publicationtype": ["Journal Articles", "Reports - Research"],
    "publicationdateyear": 2022,
    "language": ["English"],
    "url": "http://dx.doi.org/10.1080/02619768.2020.1827390",
    "e_fulltextauth": 0,
}

THESIS: dict[str, Any] = {
    "id": "ED659154",
    "title": "A Survey of Early Career Counselors&apos; Experiences",
    "author": ["Janet K. Kempf"],
    "source": "ProQuest LLC",
    "sourceid": "Ph.D. Dissertation, The University of Toledo",
    "publicationtype": ["Dissertations/Theses - Doctoral Dissertations"],
    "publicationdateyear": 2023,
    "language": ["English"],
    "isbn": ["979-8-3831-8571-1"],
    "url": "https://gateway.proquest.com/openurl?x=1",
    "e_fulltextauth": 0,
}


def test_a_journal_article_is_mapped_field_by_field() -> None:
    record = map_doc(ARTICLE)

    assert record.title == "Poverty-Aware Teacher Education"
    assert record.abstract == "Education is considered a path & more."
    assert record.year == 2022
    assert (record.venue, record.venue_type) == (
        "European Journal of Teacher Education",
        VenueType.JOURNAL,
    )
    assert (record.volume, record.issue, record.pages) == ("45", "2", "266-281")
    assert record.identifiers == {IdentifierScheme.DOI: "10.1080/02619768.2020.1827390"}
    assert record.language == "en"
    assert record.url == "https://eric.ed.gov/?id=EJ1354548"
    assert record.oa_url is None
    assert [a.display_name for a in record.authors] == [
        "Steinberg, Shoshana",
        "Krumer-Nevo, Michal",
    ]


def test_a_doctoral_dissertation_is_a_doctoral_thesis() -> None:
    record = map_doc(THESIS)

    assert (record.venue_type, record.thesis_type) == (VenueType.THESIS, ThesisType.DOCTORAL)
    assert record.title == "A Survey of Early Career Counselors' Experiences"
    # ProQuest is the distributor, not a venue.
    assert record.venue is None
    assert record.identifiers == {IdentifierScheme.ISBN: "979-8-3831-8571-1"}
    assert (record.volume, record.pages) == (None, None)


def test_a_full_text_on_eric_is_its_pdf() -> None:
    record = map_doc({"id": "ED474682", "title": "T", "e_fulltextauth": 1})

    assert record.oa_url == "https://files.eric.ed.gov/fulltext/ED474682.pdf"
    assert record.venue_type is VenueType.REPORT


@pytest.mark.parametrize(
    ("types", "expected"),
    [
        (["Speeches/Meeting Papers"], VenueType.CONFERENCE),
        (["Books"], VenueType.BOOK),
        (["Dissertations/Theses - Masters Theses"], VenueType.THESIS),
        (["Guides - Classroom - Teacher"], VenueType.REPORT),
    ],
)
def test_publication_types(types: list[str], expected: VenueType) -> None:
    assert map_doc({"id": "ED1", "title": "T", "publicationtype": types}).venue_type is expected


def test_its_records_merge_with_other_sources_by_doi() -> None:
    from_crossref = NormalizedRecord(
        title="Poverty-aware teacher education",
        identifiers={IdentifierScheme.DOI: "10.1080/02619768.2020.1827390"},
    )
    index = PaperIndex([candidate_from("paper-1", from_crossref)])

    match = index.match(map_doc(ARTICLE))

    assert (match.method, match.paper_id) == (MatchMethod.DOI, "paper-1")
