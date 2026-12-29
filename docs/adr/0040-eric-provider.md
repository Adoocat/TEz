# 0040 — ERIC as a search source

- **Status:** Accepted
- **Date:** 2026-12-29
- **Task:** 66 (Phase 4 · C, second of four new sources; ADR 0019's order)

## Context

ERIC (Education Resources Information Center) is the U.S. Institute of Education Sciences' index of education research. It covers journal articles, reports, conference papers, books and theses from around the world, many with a free full text on ERIC itself. Systematic reviews in education list it as a core database next to Scopus and Web of Science. CLAUDE.md rule 1 limits network access to a named list. ADR 0019 named ERIC as a candidate. The owner approved it with DOAJ, CORE and DergiPark on 2026-12-29 (ADR 0039).

What we checked (2026-12-29). The API page (eric.ed.gov/?api) draws its reference with a script that did not load for us. So these facts come from ERIC's FAQ and copyright pages and from live calls:

- **Access:** `GET https://api.ies.ed.gov/eric/` with `search`, `fields`, `start`, `rows` and `format=json`. No key or account is needed.
- **Paging:** `rows` is capped at 2000 (a larger value returns 2000). `start` reaches deep: offset 100,000 answered.
- **Answer:** Solr's shape, `response.numFound`, `response.start`, `response.docs`. A query Solr cannot parse is answered with HTTP 200 and an `error` object.
- **Query syntax:**
  - Solr syntax, with `field:term` (`title`, `description`, `author`, `subject` for thesaurus descriptors, `source`, `publicationtype`, `publicationdateyear`), AND/OR/NOT, quotes, `*` wildcards, and ranges with open ends (`[2020 TO *]`).
  - The FAQ warns that between words with no operator the API means OR, not AND as on the website. A live call agrees: `teacher education` has about four times the hits of `teacher AND education`.
  - No stemming.
- **Rate limit:** none stated.
- **Terms:**
  - The FAQ says ERIC is free, with no registration, and that IES makes the ERIC metadata available to the public.
  - Copyright in the indexed works stays with their holders; ERIC holds none.
  - We found no rule against automated use of the API, which IES publishes for exactly this.
  - TEz keeps metadata and abstracts in the user's own library and links to the full texts, as with every other source.

## Decision

- An `EricProvider` behind `PagedProvider` (ADR 0008):
  - 500 records a page, offset paging;
  - one request a second, since no limit is stated and labs share an IP;
  - an `error` body becomes a source error (`query_error`).
- Query translation (`to_eric`):
  - AND/OR/NOT, quotes, parentheses and `*` pass through;
  - the AND between bare words is written out, because ERIC would read OR;
  - a term with another Solr special character is searched as a phrase (`"COVID-19"`);
  - PubMed field tags become ERIC fields: `[ti]` → `title:`; `[tiab]` → `(title:x OR description:x)`; `[ab]` → `description:`; `[au]` → `author:`; `[ta]` → `source:`; MeSH and `[ot]` → `subject:`, ERIC's thesaurus descriptors;
  - years become `AND publicationdateyear:[from TO to]`, with `*` for an open end.
- Mapping:
  - Publication types become venue types: journal articles, conference papers and proceedings, books and collected works, and theses (doctoral or master's). Anything else (reports, guides…) is a report.
  - A DOI is read from the record's `url` when it is a doi.org link. An ISBN is kept.
  - Journal volume, issue and pages come from ERIC's citation (`v45 n2 p266-281 2022`).
  - A thesis's `source` is its distributor (ProQuest), not a venue, so it is left out.
  - Language names become ISO 639-1 codes for the common languages; an unlisted name is left out.
  - The record's ERIC page is its URL. When ERIC may give out the full text (`e_fulltextauth` = 1), `files.eric.ed.gov/fulltext/{id}.pdf` is the `oa_url`.
- Deduplication needs nothing new: ERIC records merge with other sources' by DOI, ISBN or title.
- Source chip, on by default like the other sources. `tez search --sources eric`. CLAUDE.md rule 1 lists ERIC.
- ERIC is not added to the theses-only filter (Task 28) yet; see the consequences.

## Consequences

- ERIC is narrower than the other sources (education), yet its chip is on by default. A review outside education gets few ERIC hits, and turns the chip off if they are noise.
- ERIC lists many theses (74,000 doctoral dissertations). Sending the theses-only filter to ERIC as a `publicationtype` clause is a small follow-up (noted in progress, "Later").
- Authors come as one display name each (`Family, Given`). ERIC gives no ORCID or affiliation.
