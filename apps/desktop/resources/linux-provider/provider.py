"""Optional Bitwarden desktop credential endpoints. Only the parent holds the vault."""

import json
import os
import secrets
import select
import signal
import sys
import tempfile
from pathlib import Path

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

try:
    from gi.repository.GLibUnix import signal_add
except ImportError:  # Older GLib versions
    signal_add = GLib.unix_signal_add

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
    key = "wallet" if payload["kind"] in ("probe", "wallet") else "secret"
    if owner(key)[0] != "bitwarden":
        raise Unavailable()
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


# The control descriptor is inherited from Electron, never exported on D-Bus.
ENDPOINTS = {
    "wallet": ("org.kde.kwalletd6", "/usr/bin/kwalletd6", "org.kde.kwalletd6"),
    "secret": (
        "org.freedesktop.secrets",
        "/usr/bin/ksecretd",
        "org.kde.secretservicecompat",
    ),
}


def owner(key):
    name, executable, _ = ENDPOINTS[key]
    if not bus.name_has_owner(name):
        return "free", None
    unique = bus.get_name_owner(name)
    if unique == bus.get_unique_name():
        return "bitwarden", unique
    try:
        program, _ = requester(unique)
        if program == executable and os.stat(program).st_uid == 0:
            return "kde", unique
    except (OSError, dbus.DBusException):
        pass
    return "other", unique


def restore(keys):
    # Release only our own names. Re-activate KDE through the session bus.
    for key in keys:
        bus.release_name(ENDPOINTS[key][0])
    for key in keys:
        if owner(key)[0] == "free":
            try:
                bus.start_service_by_name(ENDPOINTS[key][2])
            except dbus.DBusException:
                pass
    return wait_for(keys, "kde")


def wait_for(keys, expected):
    import time

    deadline = time.monotonic() + 3
    while time.monotonic() < deadline:
        if all(owner(key)[0] == expected for key in keys):
            return True
        time.sleep(0.05)
    return False


def replace():
    previous = {key: owner(key) for key in ENDPOINTS}
    if any(state == "other" for state, _ in previous.values()):
        return False
    changed = []
    try:
        for key, (state, unique) in previous.items():
            if state == "bitwarden":
                continue
            name = ENDPOINTS[key][0]
            changed.append(key)
            result = bus.request_name(name, 0)
            if result == dbus.bus.REQUEST_NAME_REPLY_IN_QUEUE:
                # Only ask the verified KDE instance to exit, never a new owner.
                if state != "kde" or owner(key) != (state, unique):
                    raise RuntimeError("Owner changed")
                bus.call_blocking(
                    unique,
                    "/MainApplication",
                    "org.qtproject.Qt.QCoreApplication",
                    "quit",
                    "",
                    (),
                    timeout=2,
                )
            if not wait_for([key], "bitwarden"):
                raise RuntimeError("KDE did not release the service")
        switched.update(key for key in changed if previous[key][0] == "kde")
        return True
    except (dbus.DBusException, RuntimeError):
        for key in changed:
            bus.release_name(ENDPOINTS[key][0])
        restore([key for key in changed if previous[key][0] == "kde"])
        return False


def read_choice():
    if preference is None:
        return None
    try:
        value = preference.read_bytes()
    except FileNotFoundError:
        return None
    except OSError:
        return "kde"
    return "bitwarden" if value == b"bitwarden" else "kde"


def remember(value):
    global choice
    if preference is None:
        return
    # Replace atomically so interrupted writes cannot opt a profile into takeover.
    with tempfile.NamedTemporaryFile(dir=preference.parent, delete=False) as tmp:
        try:
            tmp.write(value.encode("ascii"))
            tmp.flush()
            os.fsync(tmp.fileno())
            os.replace(tmp.name, preference)
        finally:
            Path(tmp.name).unlink(missing_ok=True)
    choice = value


def control_ready(fd, condition):
    if condition & (GLib.IO_HUP | GLib.IO_ERR):
        loop.quit()
        return False
    command = os.read(3, 1)
    if not command:
        loop.quit()
        return False
    try:
        ok = True
        if command == b"B":
            ok = replace()
            if ok:
                remember("bitwarden")
        elif command == b"K":
            # Cancel future takeover even if KDE cannot be restarted now.
            remember("kde")
            targets = [key for key in ENDPOINTS if owner(key)[0] == "bitwarden"]
            if not all(
                ENDPOINTS[key][2] in bus.list_activatable_names() for key in targets
            ):
                ok = False
            else:
                for mapping in (sessions, logins):
                    for obj in mapping.values():
                        obj.remove_from_connection()
                    mapping.clear()
                for wallet in wallets:
                    wallet.handles.clear()
                ok = restore(targets)
                if ok:
                    switched.clear()
        status = {key: owner(key)[0] for key in ENDPOINTS}
        status["ok"] = ok
    except (dbus.DBusException, OSError):
        status = {"ok": False, "wallet": "unknown", "secret": "unknown"}
    status["autoTakeover"] = choice == "bitwarden"
    print(json.dumps({"status": status}), flush=True)
    return True


if __name__ == "__main__":
    DBusGMainLoop(set_as_default=True)
    bus = dbus.SessionBus()
    sessions, logins = {}, {}
    wallets = [Wallet(bus, "/modules/kwalletd6")]
    service = SecretService(bus, ROOT)
    preference = (
        Path(sys.argv[sys.argv.index("--preference") + 1])
        if "--preference" in sys.argv
        else None
    )
    choice = read_choice()
    if choice is None:
        # Preserve the original first-run behavior without displacing any owner.
        for name, _, _ in ENDPOINTS.values():
            bus.request_name(name, dbus.bus.NAME_FLAG_DO_NOT_QUEUE)
    bus.add_signal_receiver(
        disconnected, "NameOwnerChanged", "org.freedesktop.DBus", "org.freedesktop.DBus"
    )
    loop = GLib.MainLoop()
    GLib.io_add_watch(sys.stdin, GLib.IO_HUP | GLib.IO_ERR, lambda *_: loop.quit())
    if "--managed" in sys.argv:
        GLib.io_add_watch(3, GLib.IO_IN | GLib.IO_HUP | GLib.IO_ERR, control_ready)
    switched = set()
    signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, loop.quit)
    try:
        if choice == "bitwarden":
            try:
                replace()
            except dbus.DBusException:
                pass
        loop.run()
    finally:
        if switched:
            try:
                for name, _, _ in ENDPOINTS.values():
                    bus.release_name(name)
                restore(switched)
            except dbus.DBusException:
                pass
