"""Register one KDE shortcut while the desktop vault is unlocked."""

import signal
import sys

import dbus
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

try:
    from gi.repository.GLibUnix import signal_add
except ImportError:
    signal_add = GLib.unix_signal_add

SERVICE = "org.kde.kglobalaccel"
COMPONENT = "bitwarden_autotype"
ACTION = "autotype"
MODIFIERS = {"Control": 0x04000000, "Alt": 0x08000000, "Super": 0x10000000}


def key_code(keys):
    *mods, letter = keys
    if (
        not 1 <= len(mods) <= 2
        or len(set(mods)) != len(mods)
        or not "A" <= letter <= "Z"
        or len(letter) != 1
    ):
        raise ValueError("Invalid shortcut")
    return ord(letter) | sum(MODIFIERS[key] for key in mods)


# KGlobalAccel's programmatic invokeShortcut emits a press without a release.
# Never start an input request from that signal alone.
def released(component, action, timestamp, sender=None):
    if sender == owner and component == COMPONENT and action == ACTION:
        print("activate", flush=True)


if __name__ == "__main__":
    key = key_code(sys.argv[1:])
    DBusGMainLoop(set_as_default=True)
    loop = GLib.MainLoop()
    bus = dbus.SessionBus()
    owner = bus.get_name_owner(SERVICE)
    api = dbus.Interface(bus.get_object(owner, "/kglobalaccel"), "org.kde.KGlobalAccel")
    action_id = [COMPONENT, ACTION, "Bitwarden", "Bitwarden Auto-Type"]
    signal_add(GLib.PRIORITY_DEFAULT, signal.SIGTERM, loop.quit)
    GLib.io_add_watch(sys.stdin, GLib.IO_HUP | GLib.IO_ERR, lambda *_: loop.quit())
    api.doRegister(action_id)
    try:
        # KGlobalAccel SetPresent | NoAutoloading: use the current app setting.
        if list(api.setShortcut(action_id, [key], 2 | 4)) != [key]:
            raise SystemExit(1)
        bus.add_signal_receiver(
            released,
            "globalShortcutReleased",
            "org.kde.kglobalaccel.Component",
            bus_name=owner,
            path=api.getComponent(COMPONENT),
            sender_keyword="sender",
        )
        print("ready", flush=True)
        loop.run()
    finally:
        api.unregister(COMPONENT, ACTION)
