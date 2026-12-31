"""Exercise a temporary UHID FIDO device with a mock vault, never an existing key."""

import json
import pathlib
import subprocess
import sys
import threading
import time

import cbor2
from fido2.hid import CTAPHID, open_device

provider = (
    pathlib.Path(__file__).resolve().parents[2] / "resources/linux-provider/fido.py"
)
nodes = pathlib.Path("/sys/class/hidraw")
before = set(nodes.iterdir())
child = subprocess.Popen(
    [sys.executable, "-I", provider],
    stdin=subprocess.PIPE,
    stdout=subprocess.PIPE,
    text=True,
)
seen = []


def reply():
    for line in child.stdout:
        msg = json.loads(line)
        if "cancel" in msg:
            seen.append("cancel")
            continue
        req = msg["request"]
        seen.append(req["kind"])
        assert req["request"]["rpId"] == "example.test"
        assert req["request"]["userVerification"] == "required"
        if len(seen) == 3:
            continue
        auth = bytes(32) + b"\x05" + bytes(4)
        if req["kind"] == "create":
            result = {
                "attestationObject": list(
                    cbor2.dumps({"fmt": "none", "authData": auth, "attStmt": {}})
                )
            }
        else:
            result = {
                "authenticatorData": list(auth),
                "signature": [1],
                "credentialId": [2],
                "userHandle": [3],
            }
        child.stdin.write(json.dumps({"id": msg["id"], "result": result}) + "\n")
        child.stdin.flush()


threading.Thread(target=reply, daemon=True).start()
try:
    time.sleep(0.8)
    (node,) = [
        p
        for p in set(nodes.iterdir()) - before
        if "HID_NAME=Bitwarden FIDO2\n" in (p / "device/uevent").read_text()
    ]
    dev = open_device("/dev/" + node.name)
    try:
        assert dev.ping(bytes(260)) == bytes(260)
        assert cbor2.loads(dev.call(CTAPHID.CBOR, b"\x04")[1:])[1] == ["FIDO_2_0"]
        create = {
            1: bytes(32),
            2: {"id": "example.test"},
            3: {"name": "alice", "id": b"a"},
            4: [{"type": "public-key", "alg": -7}],
        }
        get = {
            1: "example.test",
            2: bytes(32),
            3: [{"type": "public-key", "id": bytes(80)}],
        }
        response = dev.call(CTAPHID.CBOR, b"\x01" + cbor2.dumps(create))
        assert response[0] == 0 and cbor2.loads(response[1:])[1] == "none"
        response = dev.call(CTAPHID.CBOR, b"\x02" + cbor2.dumps(get))
        assert response[0] == 0 and cbor2.loads(response[1:])[3] == b"\x01"
        assert (
            dev.call(CTAPHID.CBOR, b"\x02" + cbor2.dumps({**get, 5: {"up": False}}))
            == b"\x2b"
        )
        event = threading.Event()
        threading.Timer(0.3, event.set).start()
        assert (
            dev.call(CTAPHID.CBOR, b"\x02" + cbor2.dumps(get), event=event) == b"\x2d"
        )
        time.sleep(0.1)
        assert seen == ["create", "get", "get", "cancel"], seen
        print("UHID, CTAPHID, CBOR, create, get, silent refusal, cancellation OK")
    finally:
        dev.close()
finally:
    child.stdin.close()
    child.wait(timeout=3)
