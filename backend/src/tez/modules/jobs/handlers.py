"""The worker's job types. Feature tasks add theirs here (PDF text, Unpaywall, ...)."""

import time
from typing import Any

from tez.modules.anchors.service import read_text
from tez.modules.backup.service import BACKUP_JOB, backup_job
from tez.modules.citations.queue import REFRESH_JOB
from tez.modules.citations.service import refresh_job
from tez.modules.files.open_access import FETCH_JOB, fetch_open_access
from tez.modules.files.service import EXTRACT_JOB, INSPECT_JOB, inspect_attachment
from tez.modules.integrity.service import CHECK_JOB, check_job
from tez.modules.jobs.registry import JobContext, Registry
from tez.modules.search.alerts import ALERTS_JOB, alerts_job
from tez.modules.snowballing.service import SNOWBALL_JOB, snowball_job
from tez.modules.structure.service import READ_JOB, read_structure

registry = Registry()
registry.handler(INSPECT_JOB)(inspect_attachment)
registry.handler(EXTRACT_JOB)(read_text)
registry.handler(FETCH_JOB)(fetch_open_access)
registry.handler(BACKUP_JOB)(backup_job)
registry.handler(SNOWBALL_JOB)(snowball_job)
registry.handler(READ_JOB)(read_structure)
registry.handler(REFRESH_JOB)(refresh_job)
registry.handler(CHECK_JOB)(check_job)
registry.handler(ALERTS_JOB)(alerts_job)


@registry.handler("diagnostics.sleep")
def diagnostics_sleep(payload: dict[str, Any], ctx: JobContext) -> None:
    """Does nothing for a while, reporting progress: checks the queue end to end."""
    steps = int(payload.get("steps", 10))
    seconds = float(payload.get("seconds", 0.5))
    for step in range(1, steps + 1):
        if ctx.cancelled:
            return
        time.sleep(seconds)
        ctx.report(step / steps)
