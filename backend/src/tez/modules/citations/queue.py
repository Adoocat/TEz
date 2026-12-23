"""Queueing the citation look-up: kept apart so the library can call it without a cycle.

Adding papers to the library queues one `citations.refresh` job for the papers whose citations
were never looked up. A job already waiting or running takes them too: it looks again for such
papers until none is left.
"""

from sqlalchemy.orm import Session

from tez.core.config import Settings
from tez.modules.jobs import service as jobs_service

REFRESH_JOB = "citations.refresh"
NEW_PAPERS = "citations:new"
ALL_PAPERS = "citations:all"


def follow_new_papers(session: Session) -> None:
    """Queue the look-up for papers just added, unless this process is told not to.

    `TEZ_FOLLOW_CITATIONS=false` keeps a process off the web (the end-to-end tests).
    """
    if not Settings().follow_citations:
        return
    jobs_service.enqueue(session, REFRESH_JOB, {"all": False}, dedupe_key=NEW_PAPERS)


def refresh_all(session: Session) -> str:
    """Queue a look-up of every library paper again; returns the job's id."""
    return jobs_service.enqueue(session, REFRESH_JOB, {"all": True}, dedupe_key=ALL_PAPERS)
