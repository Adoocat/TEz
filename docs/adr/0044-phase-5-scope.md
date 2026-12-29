# 0044 — Phase 5 scope: installer and everyday use

- **Status:** Accepted
- **Date:** 2026-12-29
- **Task:** none (planning decision between Phase 4 and Phase 5)

## Context

Phase 4 (tasks 58–70) is done. ADR 0038 moved packaging ahead of AI. The reason: until now TEz has run only in the development setup (`pnpm dev`), so neither the owner nor the lab could use it for real.

Phase 5 has to take TEz from that setup to an app that someone in the lab can install and keep using. Its outline in `docs/plan.md` left four questions open:

- code signing;
- automatic updates, which need a new network host;
- how to read Zotero;
- whether macOS and Linux belong in this phase.

## Decision

Phase 5 is tasks 71–86, in six groups:

- **A · package:** backend bundle, `tez` console program, Windows installer, Windows CI and the release workflow;
- **B · first run:** welcome screen and library picker, setup wizard;
- **C · everyday use:** automatic backups, the diagnostics bundle, desktop save dialogs and OS notifications, automatic updates, code signing;
- **D · Zotero:** import and export;
- **E · macOS and Linux:** their packages;
- **F · closing:** a full trial on a clean machine and an install guide.

The details are in `docs/plan.md` → "Aşama 5 görevleri". The owner chose the recommended answer to each open question:

1. **Code signing: unsigned first.** Windows SmartScreen will warn on the first run, and the README explains the "Run anyway" step. An application to SignPath Foundation (free signing for open-source projects) is made later. No paid certificate.
2. **Updates: checked at startup, and the check can be turned off.** The Tauri updater reads a signed update manifest from GitHub Releases, and an update installs only after the user agrees. Nothing about the library is sent. Task 80 adds GitHub to rule 1's network list in CLAUDE.md, with its own ADR.
3. **Zotero: the Zotero 7 local API.** Zotero offers a read-only API on this computer while it is running, once the user ticks a box in Zotero's settings. Nothing leaves the computer, and TEz never reads Zotero's database file, whose schema can change.
4. **macOS and Linux at the end, built in CI.** Unsigned `.dmg` and AppImage builds are made in CI after Windows is done. A lab member with a Mac or a Linux machine tries them by hand.

Two things stay out of Phase 5:

- **Alerts in the background.** There is no background service and no OS scheduler (rule 1). Alerts still run only while the app is open; what is new is that they can raise an OS notification.
- **The browser connector** (ADR 0019) comes after Phase 6.

## Consequences

- **The order follows the risk.** Packaging (71–74) comes first because everything after it is tested in the installed app, and WebView2 behaviour left over from Phases 3 and 4 is checked there.
- **Unsigned builds carry a cost.** Each new version will meet SmartScreen until it builds reputation or is signed. The install guide has to explain this to the lab.
- **The update check is TEz's first network call that serves the app rather than a search.** It reads only the release manifest and can be turned off.
