"""Smoke test of the bundled `tez-backend` (Task 71): does what was built work on its own?

    uv run --project backend python backend/packaging/smoke.py backend/dist/tez-backend

Starts the bundle the way the desktop app does (`serve --token-stdin`, ADR 0001) on a new
library in a temporary folder, with the sources answering from files (ADR 0043, no network),
and checks what only a complete bundle can do:

- the handshake, the token, and the schema migrations (Alembic reads them from disk);
- a search through the sources, recorded with its results;
- an import, and a bibliography in APA (the CSL styles and citeproc-py's locales);
- a backup run by the worker, which `serve` starts as a child of the same executable;
- shutting down, with the worker, when stdin closes;
- the `cli` mode (`tez-backend cli --help`).

Prints the timings and the bundle's size as JSON; exits 1 if any check fails.
"""

import base64
import json
import os
import secrets
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Any

import httpx2

READY_TIMEOUT = 60.0
JOB_TIMEOUT = 60.0
EXIT_TIMEOUT = 15.0

RECORD = {
    "title": "Stork nests on chimneys",
    "year": 2024,
    "identifiers": {"doi": "10.5555/smoke.0"},
    "authors": [{"display_name": "Ayşe Yılmaz", "family": "Yılmaz", "given": "Ayşe"}],
}
RIS = "\n".join(
    [
        "TY  - JOUR",
        "TI  - Herons of the delta",
        "AU  - Öztürk, İsmail",
        "PY  - 2023",
        "JO  - Journal of Wading Birds",
        "DO  - 10.5555/smoke.1",
        "ER  - ",
        "",
    ]
)


class SmokeError(Exception):
    pass


def check(condition: bool, what: str) -> None:
    if not condition:
        raise SmokeError(what)


def executable(bundle: Path) -> Path:
    name = "tez-backend.exe" if os.name == "nt" else "tez-backend"
    path = bundle / name
    check(path.is_file(), f"no {name} in {bundle}")
    return path


def bundle_size(bundle: Path) -> int:
    return sum(f.stat().st_size for f in bundle.rglob("*") if f.is_file())


def start(
    exe: Path, library: Path, fixtures: Path, token: str
) -> tuple[subprocess.Popen[str], int, float]:
    env = {
        **os.environ,
        "TEZ_SOURCE_FIXTURES": str(fixtures),
        "TEZ_FOLLOW_CITATIONS": "false",
        "TEZ_CHECK_RETRACTIONS": "false",
        "TEZ_RUN_ALERTS": "false",
    }
    started = time.perf_counter()
    process = subprocess.Popen(
        [str(exe), "serve", "--token-stdin", "--create", "--library", str(library)],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        env=env,
    )
    assert process.stdin is not None and process.stdout is not None
    process.stdin.write(token + "\n")
    process.stdin.flush()
    deadline = started + READY_TIMEOUT
    while time.perf_counter() < deadline:
        line = process.stdout.readline()
        if not line:
            raise SmokeError(f"the backend exited before it was ready ({process.wait()})")
        if line.startswith("TEZ_READY "):
            port = int(json.loads(line.removeprefix("TEZ_READY "))["port"])
            return process, port, time.perf_counter() - started
        if line.startswith("TEZ_ERROR "):
            raise SmokeError(f"the backend failed to start: {line.strip()}")
    raise SmokeError("no TEZ_READY in time")


def wait_for_job(client: httpx2.Client, job_id: str) -> dict[str, Any]:
    deadline = time.perf_counter() + JOB_TIMEOUT
    while time.perf_counter() < deadline:
        job = client.get(f"/jobs/{job_id}").json()
        if job["status"] in ("done", "failed", "cancelled"):
            return job
        time.sleep(0.5)
    raise SmokeError(f"job {job_id} did not finish in time")


def wait_for_results(client: httpx2.Client, search_id: str) -> list[dict[str, Any]]:
    deadline = time.perf_counter() + JOB_TIMEOUT
    while time.perf_counter() < deadline:
        overview = client.get(f"/searches/{search_id}")
        if overview.status_code == 200 and overview.json()["runs"]:
            return client.get(f"/searches/{search_id}/results").json()
        time.sleep(0.2)
    raise SmokeError("the search recorded nothing in time")


def exercise(port: int, token: str) -> None:
    base = f"http://127.0.0.1:{port}"
    check(httpx2.get(f"{base}/health").status_code == 401, "a request without the token passed")
    headers = {"Authorization": f"Bearer {token}"}
    with httpx2.Client(base_url=base, headers=headers, timeout=30.0) as client:
        check(client.get("/health").status_code == 200, "/health with the token failed")
        review = client.post("/reviews", json={"title": "Smoke test"}).json()

        started = client.post(
            "/searches",
            json={"review_id": review["id"], "query": "stork nests", "sources": ["openalex"]},
        )
        check(started.status_code == 202, f"search did not start: {started.text}")
        results = wait_for_results(client, started.json()["search_id"])
        check([r["title"] for r in results] == [RECORD["title"]], f"search results: {results}")

        imported = client.post(
            "/imports",
            json={
                "file_name": "smoke.ris",
                "content_base64": base64.b64encode(RIS.encode()).decode(),
                "add_to_library": True,
            },
        )
        check(imported.status_code < 300, f"import failed: {imported.text}")
        bibliography = client.post("/export/bibliography", json={"style": "apa", "locale": "tr-TR"})
        check(bibliography.status_code == 200, f"bibliography failed: {bibliography.text}")
        texts = [entry["text"] for entry in bibliography.json()["entries"]]
        check(any("Herons of the delta" in t and "Öztürk" in t for t in texts), f"APA: {texts}")

        backup = client.post("/backups")
        check(backup.status_code == 202, f"backup did not start: {backup.text}")
        job = wait_for_job(client, backup.json()["job_id"])
        check(job["status"] == "done", f"the worker's backup job: {job}")


def stop(process: subprocess.Popen[str]) -> float:
    assert process.stdin is not None
    started = time.perf_counter()
    process.stdin.close()
    try:
        process.wait(timeout=EXIT_TIMEOUT)
    except subprocess.TimeoutExpired as exc:
        process.kill()
        raise SmokeError("the backend did not exit when stdin closed") from exc
    return time.perf_counter() - started


def cli_help(exe: Path) -> float:
    started = time.perf_counter()
    done = subprocess.run(
        [str(exe), "cli", "--help"], capture_output=True, text=True, encoding="utf-8", check=False
    )
    check(done.returncode == 0 and "Usage" in done.stdout, f"cli --help: {done.stderr}")
    return time.perf_counter() - started


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__)
        return 2
    bundle = Path(argv[0]).resolve()
    exe = executable(bundle)
    token = secrets.token_hex(16)
    with tempfile.TemporaryDirectory(prefix="tez-smoke-") as folder:
        fixtures = Path(folder) / "sources"
        fixtures.mkdir()
        body = {"total": 1, "records": [RECORD]}
        (fixtures / "openalex.json").write_text(json.dumps(body), encoding="utf-8")
        process, port, ready = start(exe, Path(folder) / "library", fixtures, token)
        try:
            exercise(port, token)
        finally:
            exited = stop(process)
        report = {
            "bundle_mb": round(bundle_size(bundle) / 2**20, 1),
            "ready_s": round(ready, 2),
            "exit_s": round(exited, 2),
            "cli_help_s": round(cli_help(exe), 2),
        }
    print(json.dumps(report))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except SmokeError as error:
        print(f"smoke test failed: {error}", file=sys.stderr)
        sys.exit(1)
