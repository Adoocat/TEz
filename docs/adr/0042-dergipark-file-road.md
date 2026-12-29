# 0042 — DergiPark through the file road, not as an API source

- **Status:** Accepted
- **Date:** 2026-12-29
- **Task:** 68 (Phase 4 · C, last of four new sources; ADR 0019's order)

## Context

DergiPark, run by TÜBİTAK ULAKBİM, hosts most Turkish academic journals and their articles. Reviews in Turkey in every field need it. ADR 0019 expected it to come through OAI-PMH, possibly early, "since its terms are open". The plan's Task 68 says to check its terms of use and OAI-PMH first. If they fit, DergiPark becomes a provider; if not, it is added as a file-road preset (Task 26). The owner approved the four new sources on 2026-12-29 (ADR 0039).

What we checked (2026-12-29), at dergipark.org.tr:

- **OAI-PMH** answers at `/api/public/oai/` (`Identify` and `ListSets`, one set per journal).
  - OAI-PMH is a harvesting protocol: it lists records by date and set, and it cannot search.
  - Searching through it means copying all of DergiPark first. The site's own rules forbid that: "Search is for individual queries made on behalf of a user, not for bulk harvesting, crawling or archiving" (robots.txt).
  - robots.txt also disallows `/api/` for every agent.
- **The search JSON API** (`/{tr|en}/search/api/article`) is documented in the site's `llms.txt`.
  - It is meant for "AI assistants" searching "on behalf of a user". It gives 24 results a page and only the first 500. The rules ask for one request at least every two seconds, and for links to the article pages.
  - robots.txt allows the API only for named assistant agents (ChatGPT-User, Claude-User, Perplexity-User and others). For every other agent (`User-agent: *`) it disallows `/search`, `/tr/search` and `/en/search`, and so the API under them.
  - TEz is a program of its own, not one of those agents. It cannot honestly claim one of their names.
- **Export** of search results (CSV, Excel and citations) is offered on the site to signed-in users. robots.txt and `llms.txt` say login-only endpoints are not for automated tools. A user who exports their own search by hand is using the site as intended.
- No separate terms of use for these endpoints were found beyond robots.txt and `llms.txt`.

## Decision

- **DergiPark is not an API source.**
  - The rules the site publishes allow its search API only to the agents it names, and close it to everyone else.
  - OAI-PMH would mean bulk harvesting, which they forbid.
  - ADR 0019's rule applies ("No scraping… a source with unclear terms is not added").
  - CLAUDE.md rule 1's network list does not change.
- **DergiPark joins the file road**, as TR Dizin and YÖK Tez did:
  - It is a known database in the import and saved-search menus, with its search page for "Open site" (Task 27).
  - Its export guide: sign in, run the search, export the results as a citation file (RIS or BibTeX), and import it.
  - Saved external searches, the "N new since the last import" count and the import reminder (Task 63) work for it as for every other database.
- **No tested import preset yet.** A preset is added only when it is tested against a real export file (Task 26). We had no signed-in export to test with. Until then, a RIS or BibTeX export comes in through the general formats. DergiPark's CSV and Excel exports wait for a sample file from the owner.
- **This can be reopened.** Written permission from DergiPark (ULAKBİM) for TEz to use the search API, or a public API for third-party tools, would reopen the question. Either is a new decision (owner approval + ADR). Asking is the owner's call.

## Consequences

- Task 68's acceptance asks for the conditions decision in an ADR and tests of the chosen road. This ADR records the decision. The frontend tests cover DergiPark in the database menu, its export guide and its "Open site" address. Its imports go through the RIS and BibTeX readers' existing tests.
- Turkish journals still reach searches through OpenAlex, Crossref and DOAJ (ADR 0039), which index many DergiPark journals with DOIs.
