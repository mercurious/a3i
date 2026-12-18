import sys, dbus, dbus.service
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib
DBusGMainLoop(set_as_default=True)
loop = GLib.MainLoop()
class R(dbus.service.Object):
    @dbus.service.method("org.a3i.Damage", in_signature="s", out_signature="")
    def report(self, s):
        print(s, flush=True); GLib.idle_add(loop.quit)
bus = dbus.SessionBus(); name = dbus.service.BusName("org.a3i.Damage", bus); R(bus, "/r")
GLib.timeout_add_seconds(int(sys.argv[1]), loop.quit); loop.run()
