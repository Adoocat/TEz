// `pnpm build:backend`: bundle the backend with PyInstaller (onedir, ADR 0001) and smoke-test
// the result. `--no-smoke` only builds.
//
//   backend/packaging/tez-backend.spec --pyinstaller--> backend/dist/tez-backend/
//   backend/packaging/smoke.py ------------------------> starts it, checks it, prints timings
import { spawnSync } from "node:child_process";
import path from "node:path";

import { root } from "./lib/run.mjs";

const backend = path.join(root, "backend");
const bundle = path.join(backend, "dist", "tez-backend");

function run(args, what) {
  const done = spawnSync("uv", args, { cwd: root, stdio: "inherit" });
  if (done.status !== 0) {
    console.error(`build:backend: ${what} failed`);
    process.exit(done.status ?? 1);
  }
}

run(
  [
    "run",
    "--project",
    "backend",
    "--group",
    "build",
    "pyinstaller",
    path.join(backend, "packaging", "tez-backend.spec"),
    "--noconfirm",
    "--clean",
    "--distpath",
    path.join(backend, "dist"),
    "--workpath",
    path.join(backend, "build", "pyinstaller"),
  ],
  "PyInstaller",
);
if (!process.argv.includes("--no-smoke")) {
  run(
    ["run", "--project", "backend", "python", path.join(backend, "packaging", "smoke.py"), bundle],
    "the smoke test",
  );
}
console.log(`build:backend: ${bundle}`);
