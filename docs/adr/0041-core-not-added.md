# 0041 — CORE is not added as a search source

- **Status:** Accepted
- **Date:** 2026-12-29
- **Task:** 67 (Phase 4 · C, third of four new sources; ADR 0019's order)

## Context

CORE (core.ac.uk) aggregates open-access papers and theses from university and subject repositories worldwide. ADR 0019 named it as a candidate, mainly to reach theses in repositories, Turkish universities' among them. The owner approved it with DOAJ, ERIC and DergiPark on 2026-12-29. The approval came on the condition that a source whose terms do not fit is not added and the decision is written down (plan, Phase 4 · C).

What we checked (2026-12-29):

- **The API works without a key.** A live call to `GET https://api.core.ac.uk/v3/search/works` answered with results. Its headers announce a limit of 10 (`x-ratelimit-limit`) and a retry time. The documentation pages (api.core.ac.uk/docs/v3, core.ac.uk/services/api) refuse non-browser clients.
- **The terms (core.ac.uk/terms)** say:
  - **A licence is needed.** "You need to obtain a licence to use other CORE datasets as well as the CORE API", though many users are eligible for a free one.
  - **Software like TEz must contact CORE first.** Developers must contact CORE, whatever their free-licence eligibility, if they develop software using CORE data that "is intended for the benefit of everyone but related to the functionality provided by one of CORE's existing services, such as … search, discovery system". TEz is a search and discovery tool used by many people, so it falls in this group.
  - **Free use is personal or for research on CORE data.** It covers individuals "in your own personal capacity", and public research organisations "pursuing research on CORE data". A program shipped to lab colleagues fits neither.
  - **The data is for machine processing.** It is "in no way intended for the purposes of reading the original publications, but for machine processing only". Screening and reading are exactly what TEz does with search results.
  - **Expressive content will be restricted.** CORE says it is reviewing its licensing. Factual metadata will become openly reusable (CC0 or ODC-0), and abstracts and full texts will come under conditional access.

## Decision

- **CORE is not added.** Its terms do not allow TEz, as software for everyone that searches CORE, without a licence agreement with CORE. ADR 0019's rule applies: "A source with unclear terms is not added until the terms are clear."
  - TEz does not ask the user for a CORE key as a workaround. The terms bind the software, not only the key holder.
  - CLAUDE.md rule 1's network list does not change.
- **Theses stay covered by the other roads:**
  - OpenAlex `dissertation` works, behind the theses-only filter (Task 28);
  - ERIC's theses (ADR 0040);
  - the file road for YÖK Tez and repositories (Task 26);
  - the grey-literature branch of PRISMA.
- **This can be reopened.** Two things would reopen the question: CORE's planned CC0 licence for factual metadata, or a written licence from CORE for TEz. Either is a new decision (owner approval + ADR). Asking CORE is the owner's call; TEz's code does not depend on it.

## Consequences

- Plan Task 67's acceptance ("the theses-only filter also goes to CORE") is not met by design. The task is closed with this ADR, as the plan allows for a source whose terms do not fit.
- No code changes with this ADR.
