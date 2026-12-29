import getpass
import subprocess
import sys
from pathlib import Path

import pytest

from tez.core.private_file import write_private_text


def _entries(path: Path) -> list[str]:
    acl = subprocess.run(["icacls", str(path)], capture_output=True, text=True, check=True).stdout
    return [line for line in acl.splitlines() if ":(" in line]


@pytest.mark.skipif(sys.platform != "win32", reason="Windows ACLs")
def test_explicit_group_entries_are_removed_too(tmp_path: Path) -> None:
    # What an elevated Python 3.13 process gets on a new file in a 0o700 folder (GitHub's
    # Windows runners): explicit SYSTEM, Administrators and OWNER RIGHTS entries.
    target = tmp_path / "instance.json"
    tmp = target.with_name(target.name + ".tmp")
    original_touch = Path.touch

    def touch_with_groups(self: Path, *args: object, **kwargs: object) -> None:
        original_touch(self)
        if self == tmp:
            grants = ["*S-1-5-18:F", "*S-1-5-32-544:F", "*S-1-3-4:F"]
            subprocess.run(
                ["icacls", str(self), "/grant", *grants], check=True, capture_output=True
            )

    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(Path, "touch", touch_with_groups)
        write_private_text(target, '{"token": "secret"}')

    entries = _entries(target)
    assert len(entries) == 1, entries
    assert getpass.getuser().lower() in entries[0].lower()
    assert target.read_text(encoding="utf-8") == '{"token": "secret"}'
