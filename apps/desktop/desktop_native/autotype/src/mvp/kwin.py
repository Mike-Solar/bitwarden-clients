"""Read one active window snapshot from Plasma 6 without logging its title."""

import os
import tempfile
import uuid

import dbus
import dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib

INTERFACE = "org.bitwarden.ActiveWindow"


class Snapshot(dbus.service.Object):
    result = None

    @dbus.service.method(
        INTERFACE, in_signature="ss", out_signature="", sender_keyword="sender"
    )
    def Report(self, window, title, sender=None):
        if sender == kwin:
            self.result = (str(window), str(title))
            loop.quit()


DBusGMainLoop(set_as_default=True)
bus = dbus.SessionBus()
kwin = bus.get_name_owner("org.kde.KWin")
loop = GLib.MainLoop()
snapshot = Snapshot(bus, "/Snapshot")
scripting = dbus.Interface(
    bus.get_object(kwin, "/Scripting", introspect=False), "org.kde.kwin.Scripting"
)
name = "bitwarden-" + uuid.uuid4().hex
# Only the bus-assigned destination is interpolated. No vault data enters KWin.
script = f"""
const w = workspace.activeWindow;
callDBus("{bus.get_unique_name()}", "/Snapshot", "org.bitwarden.ActiveWindow", "Report",
         w ? String(w.internalId) : "", w ? String(w.caption) : "");
"""
with tempfile.TemporaryDirectory(dir=os.environ["XDG_RUNTIME_DIR"]) as directory:
    path = os.path.join(directory, "snapshot.js")
    with open(path, "x", encoding="utf-8") as file:
        file.write(script)
    try:
        index = scripting.loadScript(path, name, timeout=1)
        if index < 0:
            raise SystemExit(1)
        obj = bus.get_object(kwin, f"/Scripting/Script{index}", introspect=False)
        dbus.Interface(obj, "org.kde.kwin.Script").run(timeout=1)
        GLib.timeout_add(1000, loop.quit)
        loop.run()
    finally:
        scripting.unloadScript(name, timeout=1)
if not snapshot.result:
    raise SystemExit(1)
window, title = snapshot.result
if not title.strip() or not uuid.UUID(window).int:
    raise SystemExit(1)
print(uuid.UUID(window))
print(title)
