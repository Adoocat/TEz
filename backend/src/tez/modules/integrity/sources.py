"""Where retractions and corrections are learned (Task 64): Crossref and OpenAlex.

Crossref lists the notices that update a work (`updated-by`: retraction, correction, expression
of concern...); OpenAlex says whether a work is retracted (`is_retracted`). Both are asked about
many DOIs in one request. Each source sits behind a small protocol so the check can be tested
with recorded answers or fakes.
"""

from collections.abc import AsyncGenerator, Sequence
from contextlib import asynccontextmanager
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

from tez.modules.search.providers.base import as_dict, as_list
from tez.modules.search.providers.crossref import crossref_policy
from tez.modules.search.providers.openalex import openalex_policy
from tez.modules.search.providers.registry import SourceAccess, secret_headers
from tez.shared.http import HttpClient
from tez.shared.text import strip_markup

# Small enough for a URL, large enough to check a library in a few requests.
BATCH = 40
_CROSSREF = "https://api.crossref.org/works"
_OPENALEX = "https://api.openalex.org/works"


class NoticeKind(StrEnum):
    RETRACTION = "retraction"
    EXPRESSION_OF_CONCERN = "expression_of_concern"
    CORRECTION = "correction"


# Crossref's update types, by what they mean for the work updated.
_CROSSREF_KINDS = {
    "retraction": NoticeKind.RETRACTION,
    "withdrawal": NoticeKind.RETRACTION,
    "removal": NoticeKind.RETRACTION,
    "expression_of_concern": NoticeKind.EXPRESSION_OF_CONCERN,
    "correction": NoticeKind.CORRECTION,
    "erratum": NoticeKind.CORRECTION,
    "corrigendum": NoticeKind.CORRECTION,
}


@dataclass(frozen=True)
class Notice:
    kind: NoticeKind
    doi: str


@dataclass(frozen=True)
class NoticeWork:
    title: str
    year: int | None


class UpdateSource(Protocol):
    async def notices(self, dois: Sequence[str]) -> dict[str, list[Notice]]:
        """Each DOI's notices, by lower-case DOI; a DOI the source does not know is left out."""
        ...

    async def works(self, dois: Sequence[str]) -> dict[str, NoticeWork]:
        """Titles of notices, by lower-case DOI."""
        ...


class RetractedSource(Protocol):
    async def retracted(self, dois: Sequence[str]) -> set[str]:
        """The DOIs (lower case) the source says are retracted."""
        ...


def _doi_filter(dois: Sequence[str]) -> str:
    return ",".join(f"doi:{doi}" for doi in dois)


class CrossrefUpdates:
    def __init__(self, http: HttpClient, *, email: str | None = None) -> None:
        self._http = http
        self._policy = crossref_policy(polite=email is not None)
        self._email = email

    async def _items(self, dois: Sequence[str], select: str) -> list[dict[str, Any]]:
        params: dict[str, Any] = {"filter": _doi_filter(dois), "rows": len(dois), "select": select}
        if self._email:
            params["mailto"] = self._email
        response = await self._http.get(self._policy, _CROSSREF, params=params)
        message = as_dict(as_dict(response.json()).get("message"))
        return [as_dict(item) for item in as_list(message.get("items"))]

    async def notices(self, dois: Sequence[str]) -> dict[str, list[Notice]]:
        found: dict[str, list[Notice]] = {}
        for item in await self._items(dois, "DOI,updated-by"):
            doi = str(item.get("DOI") or "").lower()
            notices: list[Notice] = []
            for update in as_list(item.get("updated-by")):
                update = as_dict(update)
                kind = _CROSSREF_KINDS.get(str(update.get("type") or ""))
                notice_doi = str(update.get("DOI") or "").lower()
                if kind is not None and notice_doi and Notice(kind, notice_doi) not in notices:
                    notices.append(Notice(kind, notice_doi))
            if doi:
                found[doi] = notices
        return found

    async def works(self, dois: Sequence[str]) -> dict[str, NoticeWork]:
        found: dict[str, NoticeWork] = {}
        for item in await self._items(dois, "DOI,title,issued"):
            title = as_list(item.get("title"))
            parts = as_list(as_dict(item.get("issued")).get("date-parts"))
            first = as_list(parts[0]) if parts else []
            year = first[0] if first and isinstance(first[0], int) else None
            if title and isinstance(title[0], str):
                found[str(item.get("DOI") or "").lower()] = NoticeWork(strip_markup(title[0]), year)
        return found


class OpenAlexRetracted:
    def __init__(self, http: HttpClient, *, has_key: bool = False) -> None:
        self._http = http
        self._policy = openalex_policy(has_key=has_key)

    async def retracted(self, dois: Sequence[str]) -> set[str]:
        params = {
            "filter": "doi:" + "|".join(dois),
            "select": "doi,is_retracted",
            "per-page": len(dois),
        }
        response = await self._http.get(self._policy, _OPENALEX, params=params)
        results = as_list(as_dict(response.json()).get("results"))
        return {
            str(as_dict(r).get("doi") or "").lower().removeprefix("https://doi.org/")
            for r in results
            if as_dict(r).get("is_retracted") is True
        }


@dataclass(frozen=True)
class IntegritySources:
    updates: UpdateSource
    retracted: RetractedSource


@asynccontextmanager
async def open_sources(access: SourceAccess) -> AsyncGenerator[IntegritySources]:
    async with HttpClient(secret_headers=secret_headers(access)) as http:
        yield IntegritySources(
            CrossrefUpdates(http, email=access.email),
            OpenAlexRetracted(http, has_key=access.openalex_key is not None),
        )
