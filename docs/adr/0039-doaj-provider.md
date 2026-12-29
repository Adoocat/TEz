# 0039 — DOAJ as a search source

- **Status:** Accepted
- **Date:** 2026-12-29
- **Task:** 65 (Phase 4 · C, first of four new sources; ADR 0019's order)

## Context

The Directory of Open Access Journals (DOAJ) indexes articles of fully open-access, peer-reviewed journals in every field and many languages, Turkish included. It reaches journals that OpenAlex and Crossref cover thinly, especially in the humanities, social sciences and education, and every record it returns has an open full text. CLAUDE.md rule 1 limits network access to a named list. ADR 0019 named DOAJ as a candidate. The owner approved DOAJ, ERIC, CORE and DergiPark together on 2026-12-29, on the condition that each source's terms are checked and a source whose terms do not fit is not added.

What we checked (2026-12-29), in the documentation (doaj.org/api/docs, API v4; the FAQ; the terms, version 1.6) and with live calls:

- **Access:** `GET https://doaj.org/api/search/articles/{query}`. Searching needs no key: keys are for publishers who upload.
- **Paging:** `page` (from 1) and `pageSize`. Live calls show `pageSize` capped at 50: a larger value is answered with 50. Results past the first 1000 are refused with HTTP 400 ("You cannot access results beyond 1000 records via this API"). The data dump and OAI-PMH are offered for more.
- **Rate limit:** two requests a second on all routes. Up to five more requests are queued as a burst.
- **Query syntax:** an Elasticsearch query string. Wildcards, regular expressions, fuzzy and proximity search are refused ("Query contains disallowed Lucene features"). `AND`/`OR`/`NOT`, quotes and parentheses work. Fields work as `title:`, `abstract:`, `bibjson.author.name:`, `bibjson.keywords:` and `bibjson.journal.title:`. Years work as `bibjson.year:[a TO b]`; an open end (`*`) is refused. Two words without an operator do not mean AND (fewer hits than with `AND`).
- **Terms:** article and journal metadata are under a CC0 waiver. The terms set no rule against automated use. The FAQ says the metadata may be collected and reused without attribution. The DOAJ name and logo are protected trade names. TEz uses the name only to say where a record came from, as for every other source.

## Decision

- A `DoajProvider` behind `PagedProvider` (ADR 0008). It makes one call per page, with the query escaped into the path.
  - Pages hold up to 50 records; the API caps them there.
  - The page size is the same for every page of a search, so page numbers keep counting the same records.
  - Paging stops at 1000 records, the most the API serves. The total DOAJ reports is still recorded, so PRISMA and the search history show how many there were.
- Policy: one request a second, half the stated limit, because labs and campuses share one IP (as for Europe PMC, ADR 0021).
- Query translation (`to_doaj`):
  - AND/OR/NOT, quotes and parentheses pass through, and the AND the parser adds between words is written out.
  - A term with a character that means something in Elasticsearch (`COVID-19`, `10.1000/x`) is searched as a phrase.
  - `*`, `?`, `~` and `\` are dropped, keeping the words, because DOAJ refuses them. The recorded query shows exactly what was asked.
  - PubMed field tags become DOAJ fields: `[ti]` → `title:`; `[tiab]` → `(title:x OR abstract:x)`; `[ab]`; `[au]` → `bibjson.author.name:`; `[ta]` → `bibjson.journal.title:`; `[ot]` → `bibjson.keywords:`. Any other tag is dropped and its term searched as is.
  - Years are added as `AND bibjson.year:[from TO to]`, with 1800 and 3000 for an open end.
- Mapping:
  - The DOI, if any, is the only identifier.
  - Every record is a journal article, with journal, volume, number and pages.
  - The journal's first language is taken.
  - Authors keep their name, first affiliation and ORCID. API v4.1 lists `affiliations`; older records have a single `affiliation`.
  - The first full-text link is the URL; without one, the record's DOAJ page is used. A link marked PDF is the `oa_url`.
- Deduplication needs nothing new: DOAJ records merge with other sources' by DOI.
- Source chip, on by default like the other general sources. `tez search --sources doaj`. CLAUDE.md rule 1 lists DOAJ.
- DOAJ is not a theses source: the theses-only filter (Task 28) still refuses it.

## Consequences

- A search with every source finds many open-access articles twice. Deduplication merges them by DOI, and PRISMA counts the duplicates per source as usual.
- A DOAJ run of a broad query holds at most 1000 records, even when DOAJ reports more. The run's total says how many there were. A user who needs all of them narrows the query, or imports the DOAJ data dump through the file road.
- Truncation (`teach*`) has no DOAJ equivalent; the word is searched as written.
