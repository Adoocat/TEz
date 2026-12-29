// `pnpm build:desktop`: the Windows installer (Task 73).
//
//   1. the backend bundle (`pnpm build:backend`, with its smoke test; `--skip-backend` reuses
//      backend/dist/tez-backend/ as it is);
//   2. tez-backend.exe copied to src-tauri/binaries/ under Tauri's sidecar name
//      (tez-backend-<target triple>.exe); its _internal/ folder goes in as a resource;
//   3. the `tez` console program (cargo build --release --bin tez-cli), copied to
//      src-tauri/binaries/tez.exe and installed as bin\tez.exe;
//   4. `tauri build`: the web UI, the app, and the NSIS installer in
//      src-tauri/target/release/bundle/nsis/.
import { spawnSync } from "node:child_process";
import { copyFileSync, existsSync, mkdirSync, readdirSync } from "node:fs";
import path from "node:path";

import { root } from "./lib/run.mjs";

const tauri = path.join(root, "apps", "desktop", "src-tauri");
const bundle = path.join(root, "backend", "dist", "tez-backend");
const exe = process.platform === "win32" ? ".exe" : "";

function run(command, args, what, cwd = root) {
  const done = spawnSync(command, args, {
    cwd,
    stdio: "inherit",
    shell: process.platform === "win32",
  });
  if (done.status !== 0) {
    console.error(`build:desktop: ${what} failed`);
    process.exit(done.status ?? 1);
  }
}

function hostTriple() {
  const done = spawnSync("rustc", ["-vV"], { encoding: "utf8" });
  const host = /^host: (\S+)$/m.exec(done.stdout ?? "")?.[1];
  if (!host) {
    console.error("build:desktop: cannot read the Rust target triple (rustc -vV)");
    process.exit(1);
  }
  return host;
}

if (!process.argv.includes("--skip-backend")) {
  run("node", [path.join(root, "scripts", "build-backend.mjs")], "the backend bundle");
}
if (!existsSync(path.join(bundle, `tez-backend${exe}`))) {
  console.error("build:desktop: no backend bundle; run without --skip-backend");
  process.exit(1);
}

const binaries = path.join(tauri, "binaries");
mkdirSync(binaries, { recursive: true });
copyFileSync(
  path.join(bundle, `tez-backend${exe}`),
  path.join(binaries, `tez-backend-${hostTriple()}${exe}`),
);

const manifest = path.join(tauri, "Cargo.toml");
run(
  "cargo",
  ["build", "--release", "--bin", "tez-cli", "--manifest-path", manifest],
  "the tez program",
);
copyFileSync(
  path.join(tauri, "target", "release", `tez-cli${exe}`),
  path.join(binaries, `tez${exe}`),
);
// The sidecar and its files exist only now, so they are named only here: tauri-build checks
// every path in tauri.conf.json on each cargo build, `cargo test` included.
run(
  "pnpm",
  ["--filter", "@tez/desktop", "tauri", "build", "--config", "src-tauri/tauri.installer.json"],
  "tauri build",
);

const out = path.join(tauri, "target", "release", "bundle", "nsis");
const installers = existsSync(out) ? readdirSync(out).filter((f) => f.endsWith(".exe")) : [];
console.log(
  `build:desktop: ${installers.map((f) => path.join(out, f)).join(", ") || "no installer"}`,
);
