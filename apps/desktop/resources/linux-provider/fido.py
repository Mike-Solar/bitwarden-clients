"""CTAPHID transport for Bitwarden. This device only exposes the FIDO usage page."""

import json
import os
import secrets
import select
import struct
import sys
import time

import cbor2

# FIDO Alliance usage page, 64-byte input/output reports, no keyboard usages.
DESCRIPTOR = bytes.fromhex(
    "06d0f10901a1010920150026ff007508954081020921150026ff00750895409102c0"
)
BROADCAST = 0xFFFFFFFF
PING, INIT, CBOR, CANCEL, KEEPALIVE, ERROR = 0x81, 0x86, 0x90, 0x91, 0xBB, 0xBF
INFO = {
    1: ["FIDO_2_0"],
    3: bytes(16),
    4: {"rk": True, "up": True, "uv": True, "plat": False},
    5: 4096,
}


def encode(value):
    return cbor2.dumps(value, canonical=True)


def packets(channel, command, data):
    yield struct.pack(">IBH57s", channel, command, len(data), data[:57])
    for index, offset in enumerate(range(57, len(data), 59)):
        yield struct.pack(">IB59s", channel, index, data[offset : offset + 59])


def credential_request(op, args):
    create = op == 1
    rp = args[2]["id"] if create else args[1]
    digest = args[1] if create else args[2]
    if (
        not isinstance(rp, str)
        or not rp
        or len(rp) > 253
        or not rp.isascii()
        or not all(
            part
            and len(part) <= 63
            and part[0] != "-"
            and part[-1] != "-"
            and all(c.isalnum() or c == "-" for c in part)
            for part in rp.split(".")
        )
    ):
        raise ValueError()
    if not isinstance(digest, bytes) or len(digest) != 32:
        raise ValueError()
    descriptors = args.get(5 if create else 3, [])
    ids = []
    for entry in descriptors:
        if (
            entry["type"] != "public-key"
            or not isinstance(entry["id"], bytes)
            or not entry["id"]
        ):
            raise ValueError()
        ids.append(list(entry["id"]))
    # Never use a silent assertion or rely on a caller's claim of verification.
    request = {
        "context": secrets.token_hex(16),
        "rpId": rp,
        "clientDataHash": list(digest),
        "userVerification": "required",
        "clientWindow": {"position": {"x": 0, "y": 0}},
    }
    if create:
        user = args[3]
        if (
            not isinstance(user["id"], bytes)
            or not 1 <= len(user["id"]) <= 64
            or not isinstance(user["name"], str)
        ):
            raise ValueError()
        if not any(alg["type"] == "public-key" and alg["alg"] == -7 for alg in args[4]):
            raise ValueError()
        request.update(
            userHandle=list(user["id"]),
            userName=user["name"],
            excludedCredentials=ids,
            supportedAlgorithms=[-7],
        )
    else:
        request["allowedCredentials"] = ids
    return {"kind": "create" if create else "get", "request": request}


def credential_response(kind, result):
    if kind == "create":
        obj = cbor2.loads(bytes(result["attestationObject"]))
        response = {1: obj["fmt"], 2: obj["authData"], 3: obj["attStmt"]}
    else:
        response = {
            1: {"type": "public-key", "id": bytes(result["credentialId"])},
            2: bytes(result["authenticatorData"]),
            3: bytes(result["signature"]),
        }
        if result["userHandle"]:
            response[4] = {"id": bytes(result["userHandle"])}
    if len(response[2]) < 37 or response[2][32] & 5 != 5:
        raise ValueError()
    return b"\0" + encode(response)


class Device:
    def __init__(self, fd):
        self.fd = fd
        self.channels = set()
        self.pending = self.fragment = None

    def send(self, channel, command, payload):
        for packet in packets(channel, command, payload):
            os.write(self.fd, struct.pack("=IH64s", 12, 64, packet))

    def error(self, channel, code):
        self.send(channel, ERROR, bytes([code]))

    def cancel(self):
        if self.pending:
            print(json.dumps({"cancel": self.pending[1]}), flush=True)
            self.pending = None

    def receive(self, packet):
        channel, command = struct.unpack_from(">IB", packet)
        if not channel or (
            channel not in self.channels
            and not (command == INIT and channel == BROADCAST)
        ):
            self.error(channel, 11)
            return
        if self.pending and channel != self.pending[0]:
            self.error(channel, 6)
            return
        if self.fragment and channel != self.fragment[0]:
            self.error(channel, 6)
            return
        if command & 0x80:
            if self.fragment and command != INIT:
                self.fragment = None
                self.error(channel, 4)
                return
            length = int.from_bytes(packet[5:7], "big")
            if length > 4096:
                self.error(channel, 3)
                return
            data, sequence = packet[7:], 0
        else:
            if not self.fragment:
                return
            _, previous, length, data, sequence, _ = self.fragment
            if sequence != command:
                self.fragment = None
                self.error(channel, 4)
                return
            command, data, sequence = previous, data + packet[5:], sequence + 1
        self.fragment = None
        if len(data) < length:
            self.fragment = channel, command, length, data, sequence, time.monotonic()
            return
        data = data[:length]
        if command == INIT:
            if len(data) != 8:
                self.error(channel, 3)
                return
            self.cancel()
            assigned = channel
            if channel == BROADCAST:
                assigned = secrets.randbelow(BROADCAST - 1) + 1
                if len(self.channels) >= 256:
                    self.channels.pop()
                self.channels.add(assigned)
            self.send(
                channel, INIT, data + struct.pack(">IBBBBB", assigned, 2, 1, 0, 0, 12)
            )
        elif command == CANCEL:
            if self.pending:
                self.cancel()
                self.send(channel, CBOR, b"\x2d")
        elif self.pending:
            self.error(channel, 6)
        elif command == PING:
            self.send(channel, PING, data)
        elif command != CBOR or not data:
            self.error(channel, 1)
        elif data == b"\x04":
            self.send(channel, CBOR, b"\0" + encode(INFO))
        elif data[0] in (1, 2):
            try:
                args = cbor2.loads(
                    data[1:],
                    max_depth=10,
                    allow_indefinite=False,
                    allow_duplicate_keys=False,
                )
                options = args.get(7 if data[0] == 1 else 5, {})
                if options.get("up") is False or (8 if data[0] == 1 else 6) in args:
                    self.send(channel, CBOR, b"\x2b")
                    return
                request = credential_request(data[0], args)
                token = request["request"]["context"]
                self.pending = channel, token, request["kind"], time.monotonic()
                print(json.dumps({"id": token, "request": request}), flush=True)
            except (
                ValueError,
                TypeError,
                KeyError,
                AttributeError,
                cbor2.CBORDecodeError,
            ):
                self.send(channel, CBOR, b"\x12")
        else:
            self.send(channel, CBOR, b"\x01")

    def reply(self, message):
        if not self.pending or message.get("id") != self.pending[1]:
            return
        channel, _, kind, _ = self.pending
        self.pending = None
        try:
            payload = credential_response(kind, message["result"])
        except (TypeError, KeyError, ValueError, cbor2.CBORDecodeError):
            payload = b"\x27"
        self.send(channel, CBOR, payload)

    def run(self):
        create = struct.pack(
            "=I128s64s64sHHIIII",
            11,
            b"Bitwarden FIDO2",
            b"",
            b"Bitwarden",
            len(DESCRIPTOR),
            3,
            0,
            0,
            1,
            0,
        )
        os.write(self.fd, create + DESCRIPTOR)
        if "--managed" in sys.argv:
            print(json.dumps({"deviceReady": True}), flush=True)
        while True:
            ready, _, _ = select.select([self.fd, sys.stdin], [], [], 0.08)
            if sys.stdin in ready:
                line = sys.stdin.readline()
                if not line:
                    return
                self.reply(json.loads(line))
            if self.fd in ready:
                event = os.read(self.fd, 4380)
                if int.from_bytes(event[:4], sys.byteorder) == 6:
                    length = int.from_bytes(event[4100:4102], sys.byteorder)
                    if length == 64 or (length == 65 and event[4] == 0):
                        self.receive(event[4 + length - 64 : 4 + length])
            if self.fragment and time.monotonic() - self.fragment[-1] > 0.5:
                self.error(self.fragment[0], 5)
                self.fragment = None
            if self.pending:
                if time.monotonic() - self.pending[3] > 90:
                    self.send(self.pending[0], CBOR, b"\x2f")
                    self.cancel()
                else:
                    self.send(self.pending[0], KEEPALIVE, b"\x02")


if __name__ == "__main__":
    fd = os.open("/dev/uhid", os.O_RDWR | os.O_CLOEXEC)
    try:
        Device(fd).run()
    finally:
        os.close(fd)
