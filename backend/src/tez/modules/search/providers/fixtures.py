"""Sources that answer from files on this computer, for end-to-end tests and demos (ADR 0043).

With `TEZ_SOURCE_FIXTURES` set to a folder, every source answers from `<folder>/<source>.json`
instead of the network: `{"total": 2, "records": [<NormalizedRecord>, ...]}`. The file is read
on every search, so a test can change what the next search (or alert) finds. A source with no
file finds nothing. Nothing in the app sets the variable: only a test or a demo does.
"""

import json
import logging
from collections.abc import Sequence
from pathlib import Path
from typing import Any, cast

from pydantic import ValidationError

from tez.core.errors import ErrorCode, TezError
from tez.modules.search.providers.base import OnWait, ProviderResult, SearchRequest
from tez.modules.search.schemas import NormalizedRecord

logger = logging.getLogger(__name__)


class FixtureProvider:
    """A source named like a real one, answering from its file in the fixtures folder."""

    def __init__(self, name: str, folder: Path) -> None:
        self.name = name
        self._file = folder / f"{name}.json"

    async def search(
        self, request: SearchRequest, *, on_wait: OnWait | None = None
    ) -> ProviderResult:
        if not self._file.is_file():
            return ProviderResult(self.name, request.query, total_reported=0)
        raw = self._file.read_text(encoding="utf-8")
        try:
            answer = cast(dict[str, Any], json.loads(raw))
            records = tuple(
                NormalizedRecord.model_validate(record)
                for record in cast(list[Any], answer.get("records", []))
            )
        except (ValueError, TypeError, AttributeError, ValidationError) as exc:
            logger.warning("bad source fixture", extra={"source": self.name, "error": repr(exc)})
            error = TezError(
                ErrorCode.SOURCE_BAD_RESPONSE, {"source": self.name, "reason": "fixture"}
            )
            return ProviderResult(self.name, request.query, error=error)
        total = answer.get("total")
        return ProviderResult(
            source=self.name,
            translated_query=request.query,
            records=records[: request.limit],
            total_reported=total if isinstance(total, int) else len(records),
            raw_pages=(raw,),
        )


def fixture_providers(names: Sequence[str], folder: Path) -> list[FixtureProvider]:
    return [FixtureProvider(name, folder) for name in names]
