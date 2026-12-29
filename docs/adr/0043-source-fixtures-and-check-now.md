# 0043 · Sources that answer from files, and "Check now"

- **Status:** accepted (2026-12-29)
- **Task:** 70 (Phase 4 closing)

## Context

Task 70's acceptance is an end-to-end run in one session: a saved search, its alert, the new paper in screening, then the paper in the citation graph.

Two things stood in the way:

- **No test may reach the network** (CLAUDE.md). The unit tests replace the sources with fakes passed in by hand. The E2E tests drive a real `tez-backend serve` with its worker, and those processes build their sources themselves, so nothing could be handed in.
- **An alert runs only when it falls due**, and only when the app starts (`queue_due`, Task 62). An E2E run would have had to move the due date back through the database and then restart the server.

## Decision

1. **`TEZ_SOURCE_FIXTURES=<folder>`.**
   - With this setting, `open_providers` makes each source a `FixtureProvider`. It answers from `<folder>/<source>.json`, a file of the form `{"total": n, "records": [<NormalizedRecord>, ...]}`.
   - The file is read on every search, so a test changes what the next search or alert finds by writing it again.
   - A source with no file finds nothing. A broken file is a source error with reason `fixture`, recorded like any other source error (rule 5).
   - The app never sets the variable. A warning is logged whenever the fixtures are in use.
   - The E2E global setup points it at a temporary folder and passes the folder to the tests as `TEZ_E2E_FIXTURES`.
2. **"Check now".**
   - `POST /searches/queries/{id}/check` queues the `search.alerts` job for one saved search (payload `query_id`), whatever its due date.
   - One run is queued at a time (dedupe key `search:alert:<id>`).
   - The saved-search controls get a **Check now** button. When the job finishes, the app refreshes the saved searches and their new-paper badges.
   - The run counts as an alert run (`initiated_via = alert`) and moves the next due date forward, the same as a scheduled one.

## Consequences

- **The E2E test runs the whole flow.** `e2e/alerts.spec.ts` covers search, saving the query, the alert, the new paper, screening and the graph. It needs no network and no restart.
- **"Check now" is also useful to a user.** It is the "is there anything new?" button that the owner's alerts lacked between periods.
- **The fixture switch is a test hook inside the product.** It is off unless the environment variable is set, and only the providers' factory reads it. Citation look-ups (OpenAlex and Semantic Scholar references) do not use it, so the E2E graph shows the alert's paper as a node, without citation edges. The demo library already has made-up edges (Task 60).
- **The test found a UI race.** A search that ends before its first results request returns kept showing "No results": TanStack Query joins an invalidation to a first fetch that is still on its way. `useSearchProgress` now cancels that fetch before invalidating.
