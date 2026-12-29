# PyInstaller spec for `tez-backend`: one onedir build (ADR 0001, Task 71).
#
# Build with `pnpm build:backend` (scripts/build-backend.mjs), which also runs the smoke test.
# The bundle is `backend/dist/tez-backend/`: `tez-backend(.exe)` and its `_internal/` folder.
#
# Besides what PyInstaller finds by following imports, the bundle needs:
# - the Alembic migrations as source files (Alembic reads them from disk, ADR 0003);
# - the CSL styles TEz ships (`tez/modules/export/styles`) and citeproc-py's own data
#   (locales, schema);
# - keyring's backends and uvicorn's protocol modules, which are imported by name at run time.
# ruff: noqa
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_submodules

HERE = Path(SPECPATH)  # noqa: F821 (PyInstaller defines SPECPATH)
SRC = HERE.parent / "src" / "tez"

datas = [
    (str(SRC / "migrations"), "tez/migrations"),
    (str(SRC / "modules" / "export" / "styles"), "tez/modules/export/styles"),
]
datas += collect_data_files("citeproc")

hiddenimports = [
    *collect_submodules("tez"),
    *collect_submodules("keyring.backends"),
    *collect_submodules("uvicorn"),
    "alembic.ddl.sqlite",
]

a = Analysis(  # noqa: F821
    [str(HERE / "entry.py")],
    pathex=[str(HERE.parent / "src")],
    datas=datas,
    hiddenimports=hiddenimports,
    excludes=["tkinter", "pytest", "IPython"],
    noarchive=False,
)
pyz = PYZ(a.pure)  # noqa: F821
exe = EXE(  # noqa: F821
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="tez-backend",
    console=True,
    upx=False,
)
coll = COLLECT(  # noqa: F821
    exe,
    a.binaries,
    a.datas,
    name="tez-backend",
    upx=False,
)
