"""Optional Bitwarden desktop credential endpoints. Only the parent holds the vault."""

import json
import os
import secrets
import select
import sys

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

WALLET = "org.kde.KWallet"
ROOT = "/org/freedesktop/secrets"
SERVICE = "org.freedesktop.Secret.Service"
ITEM = "org.freedesktop.Secret.Item"
METHOD = dbus.service.method


class Unavailable(dbus.DBusException):
    _dbus_error_name = "org.freedesktop.DBus.Error.AccessDenied"
    include_traceback = False


def requester(sender):
    pid = bus.call_blocking(
        "org.freedesktop.DBus",
        "/org/freedesktop/DBus",
        "org.freedesktop.DBus",
        "GetConnectionUnixProcessID",
        "s",
        (sender,),
    )
    return os.readlink(f"/proc/{pid}/exe"), pid


def call(payload):
    nonce = secrets.token_hex(16)
    print(json.dumps({"id": nonce, "request": payload}), flush=True)
    if not select.select([sys.stdin], [], [], 95)[0]:
        sys.exit(1)
    reply = json.loads(sys.stdin.readline())
    if reply.get("id") != nonce or not reply.get("result"):
        raise Unavailable()
    return reply["result"]


class Wallet(dbus.service.Object):
    def __init__(self, connection, path):
        super().__init__(connection, path)
        self.handles = {}

    @METHOD(WALLET, in_signature="", out_signature="b")
    def isEnabled(self):
        return True

    @METHOD(WALLET, in_signature="", out_signature="s")
    def localWallet(self):
        return "Bitwarden"

    @METHOD(WALLET, in_signature="", out_signature="s")
    def networkWallet(self):
        return "Bitwarden"

    @METHOD(WALLET, in_signature="", out_signature="as")
    def wallets(self):
        return ["Bitwarden"]

    @dbus.service.signal(WALLET, signature="ii")
    def walletAsyncOpened(self, transaction, handle):
        pass

    @METHOD(WALLET, in_signature="sxsb", out_signature="i", sender_keyword="sender")
    def openAsync(self, wallet, window, app, handle_session, sender=None):
        handle = self.open(wallet, window, app, sender)
        transaction = secrets.randbelow(2147483646) + 1
        GLib.idle_add(self.walletAsyncOpened, transaction, handle)
        return transaction

    @METHOD(WALLET, in_signature="sxs", out_signature="i", sender_keyword="sender")
    def open(self, wallet, window, app, sender=None):
        if wallet != "Bitwarden":
            return -1
        handle = secrets.randbelow(2147483646) + 1
        self.handles[sender] = handle
        return handle

    @METHOD(WALLET, in_signature="i", out_signature="b", sender_keyword="sender")
    def isOpen(self, handle, sender=None):
        return self.handles.get(sender) == handle

    @METHOD(WALLET, in_signature="ibs", out_signature="i", sender_keyword="sender")
    def close(self, handle, force, app, sender=None):
        if not self.isOpen(handle, sender):
            return -1
        del self.handles[sender]
        return 0

    @METHOD(WALLET, in_signature="iss", out_signature="b", sender_keyword="sender")
    def hasFolder(self, handle, folder, app, sender=None):
        return self.isOpen(handle, sender) and bool(
            call({"kind": "probe", "folder": folder}).get("found")
        )

    @METHOD(WALLET, in_signature="isss", out_signature="b", sender_keyword="sender")
    def hasEntry(self, handle, folder, key, app, sender=None):
        return self.isOpen(handle, sender) and bool(
            call({"kind": "probe", "folder": folder, "key": key}).get("found")
        )

    @METHOD(WALLET, in_signature="isss", out_signature="i", sender_keyword="sender")
    def entryType(self, handle, folder, key, app, sender=None):
        return 1 if self.hasEntry(handle, folder, key, app, sender) else 0

    @METHOD(WALLET, in_signature="isss", out_signature="s", sender_keyword="sender")
    def readPassword(self, handle, folder, key, app, sender=None):
        if not self.isOpen(handle, sender) or not key or len(folder) + len(key) > 512:
            raise Unavailable()
        exe, pid = requester(sender)
        return call(
            {
                "kind": "wallet",
                "folder": folder,
                "key": key,
                "caller": f"{exe} (PID {pid})",
            }
        )["password"]


class Session(dbus.service.Object):
    def __init__(self, owner):
        self.owner = owner
        super().__init__(bus, ROOT + "/session/s" + secrets.token_hex(16))

    @METHOD(
        "org.freedesktop.Secret.Session",
        in_signature="",
        out_signature="",
        sender_keyword="sender",
    )
    def Close(self, sender=None):
        if self.owner != sender:
            raise Unavailable()
        sessions.pop(sender, None)
        self.remove_from_connection()


class Login(dbus.service.Object):
    def __init__(self, owner, attributes):
        self.owner = owner
        self.attributes = attributes
        super().__init__(bus, ROOT + "/collection/bitwarden/i" + secrets.token_hex(16))

    @METHOD(ITEM, in_signature="o", out_signature="(oayays)", sender_keyword="sender")
    def GetSecret(self, session, sender=None):
        if (
            sender != self.owner
            or sender not in sessions
            or sessions[sender].__dbus_object_path__ != session
        ):
            raise Unavailable()
        exe, pid = requester(sender)
        password = call(
            {
                "kind": "secret",
                "attributes": self.attributes,
                "caller": f"{exe} (PID {pid})",
            }
        )["password"]
        return (
            session,
            dbus.ByteArray(b""),
            dbus.ByteArray(password.encode()),
            "text/plain; charset=utf-8",
        )


class SecretService(dbus.service.Object):
    @METHOD(SERVICE, in_signature="sv", out_signature="vo", sender_keyword="sender")
    def OpenSession(self, algorithm, value, sender=None):
        if algorithm != "plain":
            raise dbus.DBusException(
                "Unsupported algorithm", name="org.freedesktop.DBus.Error.NotSupported"
            )
        if sender in sessions:
            sessions[sender].Close(sender)
        sessions[sender] = Session(sender)
        return dbus.String(""), sessions[sender].__dbus_object_path__

    @METHOD(
        SERVICE, in_signature="a{ss}", out_signature="aoao", sender_keyword="sender"
    )
    def SearchItems(self, attributes, sender=None):
        if not attributes or len(json.dumps(attributes)) > 1024:
            return [], []
        if sender in logins:
            logins.pop(sender).remove_from_connection()
        if not call({"kind": "lookup", "attributes": attributes}).get("found"):
            return [], []
        logins[sender] = Login(sender, attributes)
        return [logins[sender].__dbus_object_path__], []

    @METHOD(
        SERVICE,
        in_signature="aoo",
        out_signature="a{o(oayays)}",
        sender_keyword="sender",
    )
    def GetSecrets(self, paths, session, sender=None):
        login = logins.get(sender)
        if not login or list(paths) != [login.__dbus_object_path__]:
            return {}
        return {paths[0]: login.GetSecret(session, sender)}


def disconnected(name, old, new):
    if not name.startswith(":") or new:
        return
    for mapping in (sessions, logins):
        if name in mapping:
            mapping.pop(name).remove_from_connection()
    for wallet in wallets:
        wallet.handles.pop(name, None)


if __name__ == "__main__":
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    sessions, logins, wallets = {}, {}, []
    names, providers = [], []
    for name, path in [
        ("org.kde.kwalletd6", "/modules/kwalletd6"),
        ("org.freedesktop.secrets", ROOT),
    ]:
        try:
            names.append(dbus.service.BusName(name, bus, do_not_queue=True))
        except dbus.exceptions.NameExistsException:
            print(name + " already active", file=sys.stderr)
            continue
        if path == ROOT:
            providers.append(SecretService(bus, path))
        else:
            wallets.append(Wallet(bus, path))
    if not names:
        sys.exit(1)
    bus.add_signal_receiver(
        disconnected, "NameOwnerChanged", "org.freedesktop.DBus", "org.freedesktop.DBus"
    )
    GLib.io_add_watch(sys.stdin, GLib.IO_HUP | GLib.IO_ERR, lambda *_: sys.exit(0))
    GLib.MainLoop().run()
