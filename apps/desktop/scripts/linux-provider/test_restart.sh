#!/usr/bin/env bash
# Requires Plasma 6. Never use the login session's bus or wallet data.
set -eu
cd "$(dirname "$0")/../.."
HOME="$(mktemp -d)"
export HOME QT_QPA_PLATFORM=offscreen
trap 'rm -rf -- "$HOME"' EXIT
export XDG_CONFIG_HOME="$HOME/.config" XDG_DATA_HOME="$HOME/.local/share" XDG_CACHE_HOME="$HOME/.cache" XDG_RUNTIME_DIR="$HOME/runtime"
mkdir -pm700 "$XDG_CONFIG_HOME" "$XDG_DATA_HOME" "$XDG_RUNTIME_DIR"
dbus-run-session -- timeout 40 node <<'JS'
const { spawn, execFileSync } = require("node:child_process");
const { once } = require("node:events");
const { createInterface } = require("node:readline");
const assert = require("node:assert/strict");
const preference = process.env.HOME + "/linux-wallet-provider";
const kde = "kde";
const bw = "bitwarden";
async function launch(...steps) {
  const child = spawn("/usr/bin/python3", ["-I", "resources/linux-provider/provider.py", "--managed", "--preference", preference],
    {stdio: ["pipe", "pipe", "inherit", "pipe"]});
  const lines = createInterface({input: child.stdout});
  try {
    for (const [command, expected, autoTakeover] of steps) {
      child.stdio[3].write(command);
      const [line] = await once(lines, "line");
      assert.deepEqual(JSON.parse(line).status, {wallet: expected, secret: expected, autoTakeover, ok: true});
    }
  } finally {
    child.kill();
    await once(child, "exit");
  }
}
(async () => {
  for (const name of ["org.kde.kwalletd6", "org.kde.secretservicecompat"]) {
    execFileSync("busctl", ["--user", "call", "org.freedesktop.DBus", "/org/freedesktop/DBus", "org.freedesktop.DBus", "StartServiceByName", "su", name, "0"]);
  }
  await launch(["?", kde, false], ["B", bw, true]);
  await launch(["?", bw, true], ["K", kde, false]);
  await launch(["?", kde, false]);
  console.log("KDE takeover and opt-out survive restart");
})();
JS
