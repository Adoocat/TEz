// `pnpm trial:installer [setup.exe]`: install, try and uninstall the Windows installer (Task 73).
//
// Installs silently for the current user (no administrator), then checks:
//   - the files are in place, and only bin\ (tez.exe) was put on the user's PATH;
//   - "Open with" entries for .pdf/.bib/.ris and folders, and the tez:// link;
//   - `tez --version`, and `tez` (opens the app on a throwaway library, given by TEZ_LIBRARY);
//   - `tez --json list` and `tez --json backup` through the open app's API, then
//     `tez --json list` on the library directly once the app is closed;
// uninstalls silently and checks that the PATH and registry are back as they were, and that
// the library folder is still there. Prints a JSON report; exits 1 if any check failed.
//
// Changes the real user PATH and registry while it runs: use it on a machine with no other
// TEz installed (it stops if it finds one).
import { execFileSync, spawnSync } from "node:child_process";
import { existsSync, mkdtempSync, readdirSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";

import { root } from "./lib/run.mjs";

if (process.platform !== "win32") {
  console.error("trial:installer: Windows only");
  process.exit(1);
}

const nsis = path.join(root, "apps", "desktop", "src-tauri", "target", "release", "bundle", "nsis");
const setup =
  process.argv[2] ??
  (existsSync(nsis)
    ? readdirSync(nsis)
        .filter((f) => f.endsWith("-setup.exe"))
        .map((f) => path.join(nsis, f))[0]
    : undefined);
if (!setup || !existsSync(setup)) {
  console.error("trial:installer: no installer; run `pnpm build:desktop` first");
  process.exit(1);
}

const dir = path.join(process.env.LOCALAPPDATA, "TEz");
const bin = path.join(dir, "bin");
const tez = path.join(bin, "tez.exe");
const classes = "HKCU\\Software\\Classes";
const report = { setup, dir, checks: {} };
let failed = false;

function check(name, ok, detail) {
  report.checks[name] = detail === undefined ? ok : { ok, detail };
  if (!ok) failed = true;
}

const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

async function until(what, ms) {
  const end = Date.now() + ms;
  while (Date.now() < end) {
    if (what()) return true;
    await sleep(500);
  }
  return false;
}

function reg(key, value) {
  const args = ["query", key, ...(value === undefined ? ["/ve"] : ["/v", value])];
  const done = spawnSync("reg", args, { encoding: "utf8" });
  return done.status === 0 ? done.stdout.trim() : null;
}

/** The user's Path as stored (`reg` does not expand %VARS%), with its type, or null. */
function userPath() {
  const out = reg("HKCU\\Environment", "Path");
  const found = out && /(REG_(?:EXPAND_)?SZ)\s+(.*)$/m.exec(out);
  return found ? { type: found[1], value: found[2] } : null;
}

/** What installing should make of `before`: ";<bin>" added, before a trailing ";". */
function withBin(before) {
  if (!before?.value) return { type: before?.type ?? "REG_EXPAND_SZ", value: bin };
  const value = before.value.endsWith(";")
    ? `${before.value.replace(/;+$/, "")};${bin};`
    : `${before.value};${bin}`;
  return { type: before.type, value };
}

const KEYS = [
  [`${classes}\\.pdf\\OpenWithProgids`, "TEz.File"],
  [`${classes}\\.bib\\OpenWithProgids`, "TEz.File"],
  [`${classes}\\.ris\\OpenWithProgids`, "TEz.File"],
  [`${classes}\\TEz.File\\shell\\open\\command`],
  [`${classes}\\Applications\\TEz.exe\\shell\\open\\command`],
  [`${classes}\\Directory\\shell\\TEz\\command`],
  [`${classes}\\tez\\shell\\open\\command`],
];

function snapshot() {
  return {
    path: userPath(),
    keys: Object.fromEntries(
      KEYS.map(([key, value]) => [`${key}:${value ?? ""}`, reg(key, value)]),
    ),
  };
}

function tezRun(args, env) {
  const done = spawnSync(tez, args, {
    encoding: "utf8",
    env: { ...process.env, ...env },
    timeout: 120_000, // a hung command fails the trial instead of stalling it
  });
  let json = null;
  try {
    json = JSON.parse(done.stdout);
  } catch {
    json = null;
  }
  return { code: done.status, json, stdout: done.stdout.trim(), stderr: done.stderr.trim() };
}

function appPids() {
  const out = execFileSync(
    "powershell",
    [
      "-NoProfile",
      "-Command",
      `Get-Process TEz,tez-backend -ErrorAction SilentlyContinue | Where-Object { $_.Path -like '${dir}\\*' } | ForEach-Object { $_.Id }; exit 0`,
    ],
    { encoding: "utf8" },
  );
  return out.split(/\s+/).filter(Boolean);
}

if (existsSync(dir) || reg(`${classes}\\tez\\shell\\open\\command`) !== null) {
  console.error(`trial:installer: TEz is already installed (${dir}); uninstall it first`);
  process.exit(1);
}

const before = snapshot();
const library = path.join(mkdtempSync(path.join(tmpdir(), "tez-trial-")), "TEz Library");
const env = { TEZ_LIBRARY: library, TEZ_LANG: "en" };

// Install.
const installed = spawnSync(setup, ["/S"], { stdio: "inherit" });
check("install_exit_0", installed.status === 0, installed.status);
for (const file of ["TEz.exe", "tez-backend.exe", "_internal", "bin\\tez.exe", "uninstall.exe"]) {
  check(`file ${file}`, existsSync(path.join(dir, file)));
}
const during = userPath();
const expected = withBin(before.path);
check("path_is_the_old_one_plus_bin", JSON.stringify(during) === JSON.stringify(expected), {
  expected,
  found: during,
});
const parts = (during?.value ?? "").split(";");
check("path_has_bin", parts.includes(bin));
check(
  "path_has_only_bin",
  !parts.includes(dir),
  parts.filter((p) => p.startsWith(dir)),
);
for (const [key, value] of KEYS) {
  check(
    `reg ${key.replace(`${classes}\\`, "")}${value ? ` ${value}` : ""}`,
    reg(key, value) !== null,
  );
}

// The console program, and the app it opens.
const version = tezRun(["--version"]);
check("tez_version", version.code === 0 && version.stdout.startsWith("tez "), version.stdout);
const opened = tezRun([], env);
check("tez_opens_the_app", opened.code === 0, opened.stderr || undefined);
const instance = path.join(library, ".tez", "instance.json");
check("app_started_its_backend", await until(() => existsSync(instance), 90_000), instance);

const listed = tezRun(["--json", "list"], env);
check(
  "list_through_the_app",
  listed.code === 0 && listed.json?.total === 0,
  listed.stderr || undefined,
);
const backup = tezRun(["--json", "backup"], env);
check(
  "backup_through_the_app",
  backup.code === 0 && existsSync(backup.json?.backup?.path ?? ""),
  backup.json?.backup?.path ?? backup.stderr,
);

for (const pid of appPids()) spawnSync("taskkill", ["/PID", pid, "/T", "/F"]);
check("app_closed", await until(() => appPids().length === 0, 20_000));
const direct = tezRun(["--json", "list"], env);
check("list_directly", direct.code === 0 && direct.json?.total === 0, direct.stderr || undefined);

// Uninstall. On its own, uninstall.exe copies itself to %TEMP% and returns before it is done;
// `_?=<folder>` runs it in place and waits, leaving only itself behind (removed here).
const uninstalled = spawnSync(path.join(dir, "uninstall.exe"), ["/S", `_?=${dir}`], {
  stdio: "inherit",
});
check("uninstall_exit_0", uninstalled.status === 0, uninstalled.status);
const left = existsSync(dir) ? readdirSync(dir, { recursive: true }) : [];
check(
  "files_removed",
  left.every((f) => f === "uninstall.exe"),
  left,
);
rmSync(dir, { recursive: true, force: true });
const after = snapshot();
check("path_restored", JSON.stringify(after.path) === JSON.stringify(before.path), {
  before: before.path,
  after: after.path,
});
for (const [name, value] of Object.entries(after.keys)) {
  check(
    `restored ${name.replace(`${classes}\\`, "")}`,
    value === before.keys[name],
    value ?? undefined,
  );
}
check("library_kept", existsSync(path.join(library, "library.sqlite")));

rmSync(path.dirname(library), { recursive: true, force: true });
console.log(JSON.stringify(report, null, 2));
console.log(failed ? "trial:installer: FAILED" : "trial:installer: all checks passed");
process.exit(failed ? 1 : 0);
