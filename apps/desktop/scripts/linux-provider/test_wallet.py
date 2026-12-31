"""Exercise KDE and libsecret clients against a mock vault on a private bus."""

import json
import pathlib
import subprocess
import sys
import threading
import time

import dbus

if __name__ == "__main__" and sys.argv[1:] != ["--isolated"]:
    sys.exit(
        subprocess.call(
            ["dbus-run-session", "--", sys.executable, __file__, "--isolated"]
        )
    )

bus = dbus.SessionBus()
assert not bus.name_has_owner("org.kde.kwalletd6")
assert not bus.name_has_owner("org.freedesktop.secrets")
script = (
    pathlib.Path(__file__).resolve().parents[2] / "resources/linux-provider/provider.py"
)
child = subprocess.Popen(
    [sys.executable, "-I", script],
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    text=True,
)
seen = []


def serve():
    for line in child.stdout:
        msg = json.loads(line)
        kind = msg["request"]["kind"]
        seen.append(kind)
        result = (
            {"found": True}
            if kind in ("lookup", "probe")
            else {"password": "test-secret"}
        )
        child.stdin.write(json.dumps({"id": msg["id"], "result": result}) + "\n")
        child.stdin.flush()


threading.Thread(target=serve, daemon=True).start()
try:
    for _ in range(100):
        if bus.name_has_owner("org.freedesktop.secrets"):
            break
        time.sleep(0.02)
    assert child.poll() is None
    for name in ["org.kde.kwalletd6", "org.freedesktop.secrets"]:
        assert (
            bus.call_blocking(
                "org.freedesktop.DBus",
                "/org/freedesktop/DBus",
                "org.freedesktop.DBus",
                "GetConnectionUnixProcessID",
                "s",
                (name,),
            )
            == child.pid
        )
    wallet = dbus.Interface(
        bus.get_object("org.kde.kwalletd6", "/modules/kwalletd6"), "org.kde.KWallet"
    )
    handle = wallet.open(wallet.localWallet(), 0, "test")
    assert wallet.readPassword(handle, "Folder", "Key", "test") == "test-secret"
    other = dbus.SessionBus(private=True)
    stranger = dbus.Interface(
        other.get_object("org.kde.kwalletd6", "/modules/kwalletd6"), "org.kde.KWallet"
    )
    assert not stranger.isOpen(handle)
    other.close()
    for command in [
        ["kwallet-query", "-r", "Key", "-f", "Folder", "Bitwarden"],
        ["secret-tool", "lookup", "example", "test"],
    ]:
        proc = subprocess.run(command, capture_output=True, timeout=5, check=True)
        assert proc.stdout.strip() == b"test-secret"
    assert set(seen) >= {"wallet", "lookup", "secret"}
    print("KWallet, caller isolation, kwallet-query and libsecret OK")
finally:
    child.terminate()
    child.wait()
