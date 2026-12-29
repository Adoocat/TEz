"""ERIC search (https://eric.ed.gov/?api, the IES API at api.ies.ed.gov/eric), ADR 0040.

Checked on 2026-12-29 (the API page renders its reference with a script; the FAQ and live
calls): free, no key or account; `search`, `fields`, `start` and `rows`, which the API caps at
2000; `format=json` answers Solr's shape (`response.numFound`, `response.docs`). The query is
Solr syntax: `field:term`, AND/OR/NOT, quotes, wildcards, ranges. Between words with no
operator the API means OR, not AND as on the website. A broken query is answered with HTTP 200
and an `error` object.

ERIC indexes education research of every kind: journal articles, reports, conference papers,
books and theses. A record whose full text ERIC may give out (`e_fulltextauth`) has its PDF at
files.eric.ed.gov.
"""

import html
import re
from typing import Any, ClassVar

from tez.modules.library.models import IdentifierScheme, ThesisType, VenueType
from tez.modules.search.providers.base import (
    OnWait,
    Page,
    PagedProvider,
    SearchRequest,
    as_dict,
    as_list,
)
from tez.modules.search.providers.query import to_eric
from tez.modules.search.schemas import NormalizedRecord, RecordAuthor
from tez.shared.http import HttpClient, SourcePolicy
from tez.shared.text import strip_markup

API_HOST = "api.ies.ed.gov"
_URL = f"https://{API_HOST}/eric/"
_RATE = 1.0  # no stated limit: one a second, as other users share the IP at labs and campuses
_FIELDS = (
    "id,title,author,description,source,sourceid,publicationdateyear,publicationtype,"
    "language,url,e_fulltextauth,isbn,peerreviewed"
)
_DOI = re.compile(r"(?:doi\.org/|doi:)(10\.\d{4,9}/\S+)", re.IGNORECASE)
_VOLUME = re.compile(r"\bv(\w+)")
_ISSUE = re.compile(r"\bn(\w+)")
_PAGES = re.compile(r"\bp(\d+(?:-\d+)?)")
# ERIC's publication types, most specific first; anything else is a report.
_TYPES: tuple[tuple[str, VenueType, ThesisType | None], ...] = (
    ("dissertations/theses - doctoral", VenueType.THESIS, ThesisType.DOCTORAL),
    ("dissertations/theses - masters", VenueType.THESIS, ThesisType.MASTERS),
    ("dissertations/theses", VenueType.THESIS, None),
    ("journal articles", VenueType.JOURNAL, None),
    ("speeches/meeting papers", VenueType.CONFERENCE, None),
    ("collected works - proceedings", VenueType.CONFERENCE, None),
    ("books", VenueType.BOOK, None),
    ("collected works - general", VenueType.BOOK, None),
)
# The languages ERIC names most, as ISO 639-1; another name is left out.
_LANGUAGES = {
    "english": "en",
    "spanish": "es",
    "french": "fr",
    "german": "de",
    "turkish": "tr",
    "portuguese": "pt",
    "chinese": "zh",
    "arabic": "ar",
    "russian": "ru",
    "japanese": "ja",
    "korean": "ko",
    "italian": "it",
    "dutch": "nl",
    "indonesian": "id",
}


def eric_policy() -> SourcePolicy:
    return SourcePolicy(name=EricProvider.name, requests_per_second=_RATE)


def _clean(value: Any) -> str | None:
    if not isinstance(value, str):
        return None
    return " ".join(html.unescape(strip_markup(value)).split()) or None


def _kind(types: list[str]) -> tuple[VenueType, ThesisType | None]:
    lowered = [t.lower() for t in types]
    for prefix, venue_type, thesis_type in _TYPES:
        if any(t.startswith(prefix) for t in lowered):
            return venue_type, thesis_type
    return VenueType.REPORT, None


def _citation(sourceid: str | None) -> dict[str, str | None]:
    """Volume, issue and pages from ERIC's citation, e.g. "v45 n2 p266-281 2022"."""
    text = sourceid or ""

    def part(pattern: re.Pattern[str]) -> str | None:
        found = pattern.search(text)
        return found.group(1) if found else None

    return {"volume": part(_VOLUME), "issue": part(_ISSUE), "pages": part(_PAGES)}


def map_doc(doc: dict[str, Any]) -> NormalizedRecord:
    eric_id = doc.get("id")
    types = [str(t) for t in as_list(doc.get("publicationtype"))]
    venue_type, thesis_type = _kind(types)
    link = doc.get("url") if isinstance(doc.get("url"), str) else None
    doi = _DOI.search(link or "")
    language = next(iter(as_list(doc.get("language"))), None)
    is_journal = venue_type is VenueType.JOURNAL
    citation = _citation(doc.get("sourceid")) if is_journal else {}
    isbn = next(iter(as_list(doc.get("isbn"))), None)
    return NormalizedRecord.model_validate(
        {
            "title": _clean(doc.get("title")),
            "authors": tuple(
                RecordAuthor(display_name=name)
                for name in (_clean(a) for a in as_list(doc.get("author")))
                if name
            ),
            "year": doc.get("publicationdateyear"),
            "identifiers": {
                IdentifierScheme.DOI: doi.group(1).rstrip(".") if doi else None,
                IdentifierScheme.ISBN: isbn,
            },
            "abstract": _clean(doc.get("description")),
            # A thesis's "source" is its distributor (ProQuest), not a venue.
            "venue": _clean(doc.get("source")) if venue_type is not VenueType.THESIS else None,
            "venue_type": venue_type,
            "thesis_type": thesis_type,
            **citation,
            "language": _LANGUAGES.get(str(language).lower()) if language else None,
            "url": f"https://eric.ed.gov/?id={eric_id}" if eric_id else link,
            "oa_url": (
                f"https://files.eric.ed.gov/fulltext/{eric_id}.pdf"
                if eric_id and doc.get("e_fulltextauth") == 1
                else None
            ),
        }
    )


def query_with_years(request: SearchRequest, translated: str) -> str:
    if request.year_from is None and request.year_to is None:
        return translated
    start = request.year_from or "*"
    end = request.year_to or "*"
    return f"({translated}) AND publicationdateyear:[{start} TO {end}]"


class EricProvider(PagedProvider):
    name: str = "eric"
    page_size: ClassVar[int] = 500

    def __init__(self, http: HttpClient) -> None:
        super().__init__(http, eric_policy())

    def translate(self, request: SearchRequest) -> str:
        query = to_eric(request.query)
        return query_with_years(request, query) if query else query

    async def fetch_page(
        self,
        request: SearchRequest,
        translated: str,
        cursor: str | int | None,
        size: int,
        on_wait: OnWait | None,
    ) -> Page:
        start = int(cursor or 0)
        params: dict[str, Any] = {
            "search": translated,
            "fields": _FIELDS,
            "start": start,
            "rows": size,
            "format": "json",
        }
        response = await self._http.get(self._policy, _URL, params=params, on_wait=on_wait)
        body = self.json_object(response)
        if "error" in body:
            raise self.bad_response("query_error")
        answer = as_dict(body.get("response"))
        if "docs" not in answer:
            raise self.bad_response("no_docs")
        docs = as_list(answer.get("docs"))
        found = answer.get("numFound")
        total = found if isinstance(found, int) else None
        reached = start + len(docs)
        return Page(
            items=docs,
            raw=response.text,
            total=total,
            next_cursor=reached if docs and total is not None and reached < total else None,
        )

    def map_item(self, item: Any) -> NormalizedRecord:
        return map_doc(as_dict(item))
