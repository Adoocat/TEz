"""DOAJ article search (https://doaj.org/api/docs, API v4), ADR 0039.

Checked on 2026-12-29 against the documentation and live calls: free, no key for searching;
`GET /api/search/articles/{query}` with `page` (from 1) and `pageSize`, which the API caps at 50;
results beyond the first 1000 are refused with HTTP 400; two requests a second, with up to five
queued in a burst. The query is an Elasticsearch query string, with wildcards, regular
expressions, fuzzy and proximity search disabled. Article metadata is under a CC0 waiver.

DOAJ lists only articles of fully open-access journals, from every field, so each record is a
journal article and its full text is open: the link DOAJ gives becomes the record's URL, and a
PDF link its `oa_url`.
"""

import re
from typing import Any, ClassVar
from urllib.parse import quote

from tez.modules.library.models import IdentifierScheme, VenueType
from tez.modules.search.providers.base import (
    OnWait,
    Page,
    PagedProvider,
    SearchRequest,
    as_dict,
    as_list,
)
from tez.modules.search.providers.query import to_doaj
from tez.modules.search.schemas import NormalizedRecord, RecordAuthor
from tez.shared.http import HttpClient, SourcePolicy
from tez.shared.text import strip_markup

API_HOST = "doaj.org"
_URL = f"https://{API_HOST}/api/search/articles/"
_RATE = 1.0  # half the stated two a second: other users share the IP at labs and campuses
_PAGE_SIZE = 50  # the API's cap: a larger pageSize is answered with 50
REACHABLE = 1000  # the API refuses pages past its first 1000 results
_EARLIEST_YEAR = 1800
_LATEST_YEAR = 3000
_TOTAL = re.compile(r"^\d+$")


def doaj_policy() -> SourcePolicy:
    return SourcePolicy(name=DoajProvider.name, requests_per_second=_RATE)


def _clean(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return " ".join(strip_markup(value).split()) or None


def _first(value: Any) -> Any:
    items = as_list(value)
    return items[0] if items else None


def _author(author: dict[str, Any]) -> RecordAuthor:
    # API v4.1 lists affiliations; older records and uploads may still have one `affiliation`.
    affiliation = _first(author.get("affiliations")) or author.get("affiliation")
    orcid = author.get("orcid_id")
    return RecordAuthor(
        display_name=_clean(author.get("name")) or "",
        affiliation=_clean(affiliation),
        orcid=orcid if isinstance(orcid, str) and orcid else None,
    )


def _doi(bibjson: dict[str, Any]) -> str | None:
    for identifier in as_list(bibjson.get("identifier")):
        entry = as_dict(identifier)
        if str(entry.get("type", "")).lower() == "doi" and entry.get("id"):
            return str(entry["id"])
    return None


def _links(bibjson: dict[str, Any]) -> tuple[str | None, str | None]:
    """The full-text page, and a PDF if DOAJ names one."""
    page: str | None = None
    pdf: str | None = None
    for link in as_list(bibjson.get("link")):
        entry = as_dict(link)
        url = entry.get("url")
        if entry.get("type") != "fulltext" or not isinstance(url, str):
            continue
        if str(entry.get("content_type", "")).upper() == "PDF":
            pdf = pdf or url
        page = page or url
    return page, pdf


def _pages(bibjson: dict[str, Any]) -> str | None:
    start, end = bibjson.get("start_page"), bibjson.get("end_page")
    if start and end and start != end:
        return f"{start}-{end}"
    return str(start) if start else None


def map_article(article: dict[str, Any]) -> NormalizedRecord:
    bibjson = as_dict(article.get("bibjson"))
    journal = as_dict(bibjson.get("journal"))
    page, pdf = _links(bibjson)
    article_id = article.get("id")
    doaj_page = f"https://doaj.org/article/{article_id}" if article_id else None
    language = _first(journal.get("language"))
    return NormalizedRecord.model_validate(
        {
            "title": _clean(bibjson.get("title")),
            "authors": tuple(_author(as_dict(a)) for a in as_list(bibjson.get("author"))),
            "year": bibjson.get("year"),
            "identifiers": {IdentifierScheme.DOI: _doi(bibjson)},
            "abstract": _clean(bibjson.get("abstract")),
            "venue": _clean(journal.get("title")),
            "venue_type": VenueType.JOURNAL,
            "volume": journal.get("volume"),
            "issue": journal.get("number"),
            "pages": _pages(bibjson),
            "language": language.lower() if isinstance(language, str) else None,
            "url": page or doaj_page,
            "oa_url": pdf,
        }
    )


def query_with_years(request: SearchRequest, translated: str) -> str:
    if request.year_from is None and request.year_to is None:
        return translated
    # An open end would need `*`, which DOAJ refuses as a wildcard.
    start = request.year_from or _EARLIEST_YEAR
    end = request.year_to or _LATEST_YEAR
    return f"({translated}) AND bibjson.year:[{start} TO {end}]"


class DoajProvider(PagedProvider):
    name: str = "doaj"
    page_size: ClassVar[int] = _PAGE_SIZE

    def __init__(self, http: HttpClient) -> None:
        super().__init__(http, doaj_policy())

    def translate(self, request: SearchRequest) -> str:
        query = to_doaj(request.query)
        return query_with_years(request, query) if query else query

    async def fetch_page(
        self,
        request: SearchRequest,
        translated: str,
        cursor: str | int | None,
        size: int,
        on_wait: OnWait | None,
    ) -> Page:
        page = int(cursor or 1)
        # The query is a path segment: everything but `/` is escaped, as DOAJ escapes `/` itself.
        url = _URL + quote(translated, safe="/")
        # One size for every page, so page numbers keep counting the same records.
        per_page = min(self.page_size, request.limit)
        params = {"page": page, "pageSize": per_page}
        response = await self._http.get(self._policy, url, params=params, on_wait=on_wait)
        body = self.json_object(response)
        if "results" not in body:
            raise self.bad_response("no_results")
        results = as_list(body.get("results"))
        total = body.get("total")
        total_reported = int(str(total)) if _TOTAL.match(str(total)) else None
        reached = page * per_page
        more = bool(results) and reached < min(total_reported or 0, REACHABLE)
        return Page(
            items=results[:size],
            raw=response.text,
            total=total_reported,
            next_cursor=page + 1 if more else None,
        )

    def map_item(self, item: Any) -> NormalizedRecord:
        return map_article(as_dict(item))
