# 0038 — Phase 4 scope, and packaging before AI

- **Status:** Accepted
- **Date:** 2026-12-23
- **Task:** none (planning decision between Phase 3 and Phase 4)

## Context

Phase 3 (tasks S2, 43–57) closed the critical path of a review: search → screening → reading → matrix. The original plan had six phases and gave the last three, in outline:

- **Phase 4:** the citation graph and alerts on saved queries.
- **Phase 5:** AI (LLM provider, semantic search, sourced answers, matrix suggestions).
- **Phase 6:** the installer and system integration (`tez` on PATH, "Open with TEz", `tez://`), Zotero.

Some parts of these phases are already in the schema but unused: `search_query.alert_enabled` and `alert_last_run_at`, `smart_collection` and `paper.retraction_status`. Retraction is marked only when a search returns a paper, and never checked again. There is no `citation_edge` table.

The app runs only from a development checkout (`pnpm dev`, `pnpm dev:desktop`). The plan's largest risk is not technical: the tool can delay the thesis it is meant to serve. The project's order of users is the owner first, then lab colleagues.

## Decision

**Phase 4, "discovery and monitoring"**, has tasks 58–70 (detailed in `docs/plan.md`):

- **58:** a hands-on trial of Phase 3 in the desktop app and with a real local GROBID.
- **59–61:** the citation network. Library-internal edges come from OpenAlex, Semantic Scholar and GROBID references. They are drawn on a graph screen (Sigma.js and graphology, both MIT), and the inspector gets a "Citations" tab.
- **62–64:** monitoring.
  - Saved API searches with new-paper alerts.
  - A refresh reminder for saved external searches.
  - A retraction and erratum check.
- **65–68:** new API sources: DOAJ, ERIC, CORE and DergiPark. Each one still needs its own approval and ADR (ADR 0019). DergiPark becomes a file-road preset if its terms do not allow an API client.
- **69:** smart collections.
- **70:** closing.

Alerts run only while the app is open. Each run is a new `search_run`, so searches stay append-only (rule 3). A run that fell due while the app was closed runs once at the next start. New records do not enter a review by themselves: the user adds them. Records left out count in PRISMA as found but not added.

**Phases 5 and 6 swap places:**

- **Phase 5:** installation and daily use. It covers the Windows installer, a welcome screen with a library picker, the setup wizard and system integration. It also covers scheduled backups, a diagnostics bundle, Windows CI, updates, the code-signing decision and Zotero. macOS and Linux come after Windows.
- **Phase 6:** AI, together with the "thesis bridge": a chapter draft built from notes and matrix rows (design 5.10).

No seventh phase is planned. The browser connector (ADR 0019) stays a separate decision after Phase 6.

## Consequences

- An installable build reaches the owner and lab colleagues before AI work starts. AI is the most open-ended phase, and real use will shape it.
- Forward references in `docs/plan.md`, `docs/progress.md` and code comments now say Phase 5 for packaging and Phase 6 for AI. Earlier ADRs keep their original wording. Where an earlier ADR says "Phase 5" for AI or "Phase 6" for packaging, read it through this ADR.
- AI elements stay hidden until Phase 6, one phase longer than first planned.
- Phase 4 adds network use only through sources already allowed (OpenAlex, Semantic Scholar, Crossref) until tasks 65–68. Each of those tasks updates rule 1's list in `CLAUDE.md` when its source is added.
