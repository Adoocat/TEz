"""DOAJ: mapping checked against recorded real responses and a hand-written article; its
records merge with other sources' by DOI (Task 65)."""

from typing import Any

import pytest

from tests.unit.providers.conftest import run_with_http
from tez.modules.library.models import IdentifierScheme, VenueType
from tez.modules.search.dedup import PaperIndex, candidate_from
from tez.modules.search.models import MatchMethod, RunStatus
from tez.modules.search.providers.base import ProviderResult, SearchRequest
from tez.modules.search.providers.doaj import DoajProvider, doaj_policy, map_article
from tez.modules.search.providers.query import to_doaj
from tez.modules.search.schemas import NormalizedRecord


class SmallPages(DoajProvider):
    page_size = 2


def search(request: SearchRequest, provider: type[DoajProvider] = DoajProvider) -> ProviderResult:
    return run_with_http(lambda http: provider(http).search(request))


@pytest.mark.vcr
def test_search_maps_a_real_response() -> None:
    result = search(
        SearchRequest(
            '"systematic review" AND teacher [tiab] NOT mathematics',
            year_from=2020,
            year_to=2024,
            limit=3,
        )
    )

    assert result.status is RunStatus.OK
    assert result.translated_query == (
        '("systematic review" AND (title:teacher OR abstract:teacher) NOT mathematics)'
        " AND bibjson.year:[2020 TO 2024]"
    )
    assert len(result.records) == 3
    assert result.total_reported is not None and result.total_reported >= 3
    for record in result.records:
        assert record.title
        assert record.venue_type is VenueType.JOURNAL
        assert record.venue
        assert record.year is not None and 2020 <= record.year <= 2024
        assert record.url


@pytest.mark.vcr
def test_paging_follows_the_page_number() -> None:
    result = search(SearchRequest('"öğretmen adayları" AND tutum', limit=3), SmallPages)

    assert len(result.records) == 3
    assert len(result.raw_pages) == 2
    assert len({r.title for r in result.records}) == 3


@pytest.mark.vcr
def test_a_query_with_no_hits_is_an_empty_run() -> None:
    result = search(SearchRequest('"zqxjvbnmtezyok" AND "kwpzrtyunfound"', limit=3))

    assert result.status is RunStatus.OK
    assert result.records == ()
    assert result.total_reported == 0


def test_the_rate_stays_under_the_stated_limit() -> None:
    assert doaj_policy().requests_per_second == 1


def test_paging_stops_at_the_reachable_thousand() -> None:
    assert DoajProvider.page_size * 20 == 1000


@pytest.mark.parametrize(
    ("query", "expected"),
    [
        ('"code review" AND (LLM OR GPT) NOT survey', '"code review" AND (LLM OR GPT) NOT survey'),
        ("COVID-19 AND children", '"COVID-19" AND children'),
        (
            "asthma [tiab] OR yilmaz[au]",
            "(title:asthma OR abstract:asthma) OR bibjson.author.name:yilmaz",
        ),
        ('"distance education"[ot] AND turkey', 'bibjson.keywords:"distance education" AND turkey'),
        # DOAJ refuses wildcards and fuzzy search: the marks are dropped, the words kept.
        ("teach* AND learn~", "teach AND learn"),
        ('"Anxiety"[MeSH] NOT pain[sb]', '"Anxiety" NOT pain'),
        ("10.1000/xyz", '"10.1000/xyz"'),
        ("öğretmen eğitimi", "öğretmen AND eğitimi"),
    ],
)
def test_query_translation(query: str, expected: str) -> None:
    assert to_doaj(query) == expected


def test_years_need_both_ends_as_doaj_refuses_an_open_range() -> None:
    provider = DoajProvider.__new__(DoajProvider)

    assert provider.translate(SearchRequest("x", year_from=2021)) == (
        "(x) AND bibjson.year:[2021 TO 3000]"
    )
    assert provider.translate(SearchRequest("x", year_to=2010)) == (
        "(x) AND bibjson.year:[1800 TO 2010]"
    )


ARTICLE: dict[str, Any] = {
    "id": "abc123",
    "bibjson": {
        "title": "Uzaktan <i>eğitimde</i> öğretmen algıları",
        "abstract": " Amaç:  algıları\n incelemek. ",
        "year": "2023",
        "start_page": "201",
        "end_page": "209",
        "identifier": [
            {"id": "1300-0000", "type": "pissn"},
            {"id": "10.5555/egitim.2023", "type": "doi"},
        ],
        "journal": {
            "title": "Eğitim ve Bilim",
            "volume": "48",
            "number": "3",
            "language": ["TR", "EN"],
            "publisher": "TED",
        },
        "author": [
            {
                "name": "Ayşe Yılmaz",
                "affiliations": ["Hacettepe Üniversitesi"],
                "orcid_id": "https://orcid.org/0000-0002-1825-0097",
            },
            {"name": "Mehmet Kaya", "affiliation": "Ankara Üniversitesi"},
            {"name": ""},
        ],
        "link": [
            {"type": "fulltext", "content_type": "HTML", "url": "https://dergi.example/a"},
            {"type": "fulltext", "content_type": "PDF", "url": "https://dergi.example/a.pdf"},
        ],
    },
}


def test_an_article_is_mapped_field_by_field() -> None:
    record = map_article(ARTICLE)

    assert record.title == "Uzaktan eğitimde öğretmen algıları"
    assert record.abstract == "Amaç: algıları incelemek."
    assert record.year == 2023
    assert (record.venue, record.venue_type) == ("Eğitim ve Bilim", VenueType.JOURNAL)
    assert (record.volume, record.issue, record.pages) == ("48", "3", "201-209")
    assert record.identifiers == {IdentifierScheme.DOI: "10.5555/egitim.2023"}
    assert record.url == "https://dergi.example/a"
    assert record.oa_url == "https://dergi.example/a.pdf"
    assert record.language == "tr"
    first, second = record.authors
    assert (first.display_name, first.affiliation) == ("Ayşe Yılmaz", "Hacettepe Üniversitesi")
    assert first.orcid is not None and first.orcid.endswith("0000-0002-1825-0097")
    # Records from before API v4.1 have a single affiliation.
    assert (second.display_name, second.affiliation) == ("Mehmet Kaya", "Ankara Üniversitesi")


def test_without_a_full_text_link_the_doaj_page_is_the_url() -> None:
    record = map_article({"id": "xyz", "bibjson": {"title": "T", "year": "2024"}})

    assert record.url == "https://doaj.org/article/xyz"
    assert record.oa_url is None
    assert record.identifiers == {}


def test_its_records_merge_with_other_sources_by_doi() -> None:
    from_openalex = NormalizedRecord(
        title="Teachers' perceptions of distance education",
        identifiers={IdentifierScheme.DOI: "10.5555/EGITIM.2023"},
    )
    index = PaperIndex([candidate_from("paper-1", from_openalex)])

    match = index.match(map_article(ARTICLE))

    assert (match.method, match.paper_id) == (MatchMethod.DOI, "paper-1")
