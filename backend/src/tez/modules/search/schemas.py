"""`NormalizedRecord`: one paper as any source or import file describes it (plan, Task 10).

Sources send messy data. An impossible optional value (a year 0, a blank venue, a link that
is not a web link) means "unknown" and becomes None, so one bad field does not lose a paper.
A record with no title is unusable and is rejected. So is an unknown scheme or venue type:
those come from our own mapping code, not from the source, so they are bugs.

Identifiers are kept as the source sent them; deduplication normalizes them (Task 12).
"""

import re
from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Any, Self

from pydantic import (
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    field_validator,
    model_validator,
)

from tez.core.errors import ErrorDetail
from tez.modules.library.models import IdentifierScheme, ThesisType, VenueType
from tez.modules.search.models import InitiatedVia, MatchMethod, RunStatus
from tez.shared.text import normalize_title

_MIN_YEAR = 1000
_SHORT_FIELD_LENGTH = 32  # paper.volume, paper.issue, paper.pages
_ORCID = re.compile(r"(?:https?://(?:www\.)?orcid\.org/)?(\d{4}-\d{4}-\d{4}-\d{3}[\dX])")
_WEB_LINK = re.compile(r"https?://\S+", re.IGNORECASE)
_LATEST_PLAUSIBLE_YEAR_AHEAD = 2  # Journals date issues ahead of publication.


def _blank_to_none(value: Any) -> Any:
    if isinstance(value, str):
        return value.strip() or None
    return value


def _short_or_none(value: Any) -> Any:
    value = _blank_to_none(value)
    if isinstance(value, str) and len(value) > _SHORT_FIELD_LENGTH:
        return None
    return value


def _web_link_or_none(value: Any) -> Any:
    value = _blank_to_none(value)
    if isinstance(value, str) and _WEB_LINK.fullmatch(value) is None:
        return None
    return value


def _orcid_or_none(value: Any) -> Any:
    value = _blank_to_none(value)
    if not isinstance(value, str):
        return value
    match = _ORCID.fullmatch(value)
    return match.group(1) if match else None


Text = Annotated[str | None, BeforeValidator(_blank_to_none)]
ShortText = Annotated[str | None, BeforeValidator(_short_or_none)]
WebLink = Annotated[str | None, BeforeValidator(_web_link_or_none)]


# ISO 639-2 (bibliographic and terminology forms) to ISO 639-1, for the languages search
# sources return most; a code not listed is kept as it came.
_ISO_639_2_TO_1: dict[str, str] = {
    "ara": "ar",
    "aze": "az",
    "bul": "bg",
    "cat": "ca",
    "ces": "cs",
    "cze": "cs",
    "chi": "zh",
    "zho": "zh",
    "dan": "da",
    "deu": "de",
    "ger": "de",
    "dut": "nl",
    "nld": "nl",
    "ell": "el",
    "gre": "el",
    "eng": "en",
    "eus": "eu",
    "baq": "eu",
    "fas": "fa",
    "per": "fa",
    "fin": "fi",
    "fra": "fr",
    "fre": "fr",
    "glg": "gl",
    "heb": "he",
    "hin": "hi",
    "hrv": "hr",
    "hun": "hu",
    "ind": "id",
    "ita": "it",
    "jpn": "ja",
    "kaz": "kk",
    "kor": "ko",
    "kur": "ku",
    "lat": "la",
    "may": "ms",
    "msa": "ms",
    "nor": "no",
    "pol": "pl",
    "por": "pt",
    "ron": "ro",
    "rum": "ro",
    "rus": "ru",
    "slk": "sk",
    "slo": "sk",
    "slv": "sl",
    "spa": "es",
    "srp": "sr",
    "swe": "sv",
    "tha": "th",
    "tur": "tr",
    "ukr": "uk",
    "uzb": "uz",
    "vie": "vi",
}


class RecordAuthor(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    display_name: str
    family: Text = None
    given: Text = None
    orcid: Annotated[str | None, BeforeValidator(_orcid_or_none)] = None
    affiliation: Text = None


class NormalizedRecord(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    title: str = Field(min_length=1)
    authors: tuple[RecordAuthor, ...] = ()
    year: int | None = None
    identifiers: dict[IdentifierScheme, str] = Field(default_factory=dict[IdentifierScheme, str])
    abstract: Text = None
    venue: Text = None
    venue_type: VenueType | None = None
    thesis_type: ThesisType | None = None
    volume: ShortText = None
    issue: ShortText = None
    pages: ShortText = None
    language: Text = None
    url: WebLink = None
    oa_url: WebLink = None
    citation_count: int | None = None
    is_retracted: bool = False

    @property
    def title_norm(self) -> str:
        return normalize_title(self.title)

    @field_validator("title", mode="before")
    @classmethod
    def _collapse_title(cls, value: Any) -> Any:
        return " ".join(value.split()) if isinstance(value, str) else value

    @field_validator("authors", mode="before")
    @classmethod
    def _drop_nameless_authors(cls, value: Any) -> Any:
        if not isinstance(value, list | tuple):
            return value
        return tuple(a for a in value if _author_name(a))  # pyright: ignore[reportUnknownVariableType, reportUnknownArgumentType]

    @field_validator("year", mode="after")
    @classmethod
    def _plausible_year(cls, value: int | None) -> int | None:
        latest = datetime.now(UTC).year + _LATEST_PLAUSIBLE_YEAR_AHEAD
        return value if value is not None and _MIN_YEAR <= value <= latest else None

    @field_validator("citation_count", mode="after")
    @classmethod
    def _non_negative(cls, value: int | None) -> int | None:
        return value if value is not None and value >= 0 else None

    @field_validator("language", mode="after")
    @classmethod
    def _lower_language(cls, value: str | None) -> str | None:
        if value is None:
            return None
        code = value.lower()
        # PubMed and Europe PMC send ISO 639-2 ("eng"), OpenAlex ISO 639-1 ("en"): keep one
        # code per language, so the language filter does not list English twice.
        return _ISO_639_2_TO_1.get(code, code)

    @field_validator("identifiers", mode="before")
    @classmethod
    def _drop_blank_identifiers(cls, value: Any) -> Any:
        if not isinstance(value, dict):
            return value
        stripped = {k: _blank_to_none(v) for k, v in value.items()}  # pyright: ignore[reportUnknownVariableType]
        return {k: v for k, v in stripped.items() if v is not None}  # pyright: ignore[reportUnknownVariableType]


def _author_name(author: Any) -> bool:
    name: Any = "?"  # Not an author at all: let validation report it.
    if isinstance(author, RecordAuthor):
        name = author.display_name
    elif isinstance(author, dict):
        name = author.get("display_name")  # pyright: ignore[reportUnknownMemberType, reportUnknownVariableType]
    return not isinstance(name, str) or bool(name.strip())


# --- API ------------------------------------------------------------------------------

MAX_RESULTS_PER_SOURCE = 5000


class SourceState(StrEnum):
    WAITING = "waiting"
    SEARCHING = "searching"
    RATE_LIMITED = "rate_limited"
    DONE = "done"
    PARTIAL = "partial"
    FAILED = "failed"


class SearchStart(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    review_id: str
    query: str = Field(min_length=1, max_length=4000)
    sources: list[str] = Field(min_length=1)
    year_from: int | None = None
    year_to: int | None = None
    limit: int = Field(default=1000, ge=1, le=MAX_RESULTS_PER_SOURCE)
    # Only theses (Task 28): sent to the sources that can filter by type.
    theses_only: bool = False
    # `tez search` says "cli", so the record shows where the search was started (plan).
    initiated_via: InitiatedVia = InitiatedVia.GUI

    @model_validator(mode="after")
    def _years_in_order(self) -> Self:
        if (
            self.year_from is not None
            and self.year_to is not None
            and self.year_from > self.year_to
        ):
            raise ValueError("year_from is after year_to")
        return self


class SearchStarted(BaseModel):
    search_id: str
    sources: list[str]


class SourceProgress(BaseModel):
    source: str
    state: SourceState
    retrieved: int | None = None
    total_reported: int | None = None
    # While rate limited: how long this wait lasts, for a countdown.
    wait_seconds: float | None = None
    error_code: str | None = None


class RunView(BaseModel):
    source: str
    status: RunStatus
    translated_query: str | None
    executed_at: datetime
    total_reported: int | None
    retrieved_count: int
    error: ErrorDetail | None


class SearchOverview(BaseModel):
    search_id: str
    review_id: str
    # The query row the search ran (None for an import without one): what "Save query" saves.
    query_id: str | None = None
    # For an import: the query the user ran at the source, if they gave it.
    query: str
    # Set for an imported export file (Task 15); a search asked of sources has none.
    file_name: str | None = None
    filters: dict[str, Any] | None
    initiated_via: InitiatedVia
    started_at: datetime
    runs: list[RunView]
    retrieved: int
    unique: int
    duplicates: int
    in_library: int


class ResultSource(BaseModel):
    source: str
    rank: int
    match_method: MatchMethod
    match_score: float | None


class SearchResultRow(BaseModel):
    paper_id: str
    title: str
    first_author: str | None
    author_count: int
    year: int | None
    venue: str | None
    venue_type: VenueType | None
    thesis_type: ThesisType | None
    abstract: str | None
    citation_count: int | None
    doi: str | None
    arxiv_id: str | None
    url: str | None
    oa_url: str | None
    language: str | None
    is_retracted: bool
    in_library: bool
    in_review: bool
    sources: list[ResultSource]
    # No earlier search of the review had returned this paper (Task 62).
    new: bool = False


# --- saved external searches (Task 27) -------------------------------------------------


class ExternalSearchCreate(BaseModel):
    """A search the user runs on a database's own site, kept so it can be run again."""

    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    review_id: str
    # The database's name, as its imports log it in `search_run.source`.
    source: str = Field(min_length=1, max_length=64, examples=["Scopus"])
    query: str = Field(min_length=1, max_length=4000)
    # Defaults to the query.
    name: str | None = Field(default=None, max_length=200)


class ExternalSearchView(BaseModel):
    id: str
    review_id: str
    name: str
    source: str
    query: str
    created_at: datetime
    # Derived from its runs: every import of the search is one run.
    imports: int
    # The day the search last ran at the source, and what that import held.
    last_searched_at: datetime | None
    last_retrieved: int | None
    # Whole days since the last search at the database, or since saving if never imported.
    days_since_search: int
    # Old enough for the review's reminder (Task 63): time to import a new export.
    reminder_due: bool = False


class SinceLastImport(BaseModel):
    """How a new import of a saved external search compares with its earlier imports."""

    last_searched_at: datetime
    # Papers no earlier import of the search found.
    new: int


# --- saved searches and alerts (Task 62) ---------------------------------------------------

# How often an alert may run: daily at most, yearly at least.
ALERT_FREQUENCY_DAYS = (1, 365)


class SavedSearchView(BaseModel):
    query_id: str
    review_id: str
    name: str
    query: str
    filters: dict[str, Any]
    # The sources its runs asked; an alert asks them again.
    sources: list[str]
    alert_enabled: bool
    frequency_days: int
    last_run_at: datetime | None
    # The latest search of this query, to open its results.
    latest_search_id: str | None
    # New papers from alert runs since the user last looked, not yet in the review.
    new_count: int


class AlertCheckStarted(BaseModel):
    """The queued run of a saved search's alert; its progress comes as job events."""

    job_id: str


class SavedSearchUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

    name: str | None = Field(default=None, min_length=1, max_length=200)
    saved: bool | None = None
    alert_enabled: bool | None = None
    frequency_days: int | None = Field(
        default=None, ge=ALERT_FREQUENCY_DAYS[0], le=ALERT_FREQUENCY_DAYS[1]
    )
