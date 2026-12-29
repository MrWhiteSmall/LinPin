"""GNOME portal helper. Keep the screencast session alive only during capture."""

import os, sys, dbus
from dbus.mainloop.glib import DBusGMainLoop
from gi.repository import GLib
from urllib.parse import urlparse, unquote

DBusGMainLoop(set_as_default=True)
bus = dbus.SessionBus()
name = "org.freedesktop.portal.Desktop"
obj = bus.get_object(name, "/org/freedesktop/portal/desktop")
loop = GLib.MainLoop()


def request(method, *args):
    path = method(*args)
    reply = []

    def done(status, data):
        reply.extend((status, data))
        loop.quit()

    match = bus.add_signal_receiver(
        done, "Response", "org.freedesktop.portal.Request", path=path
    )
    loop.run()
    match.remove()
    if reply[0]:
        sys.exit(2)
    return reply[1]


if len(sys.argv) == 1:
    result = request(
        dbus.Interface(obj, "org.freedesktop.portal.Screenshot").Screenshot,
        "",
        {"interactive": dbus.Boolean(True)},
    )
    print(unquote(urlparse(result["uri"]).path))
else:
    import gi

    gi.require_version("Gst", "1.0")
    from gi.repository import Gst

    Gst.init(None)
    portal = dbus.Interface(obj, "org.freedesktop.portal.ScreenCast")
    session = dbus.ObjectPath(
        request(
            portal.CreateSession, {"session_handle_token": "linpin" + str(os.getpid())}
        )["session_handle"]
    )
    request(
        portal.SelectSources,
        session,
        {"types": dbus.UInt32(3), "cursor_mode": dbus.UInt32(1)},
    )
    stream = request(portal.Start, session, "", dbus.Dictionary({}, signature="sv"))[
        "streams"
    ][0][0]
    fd = portal.OpenPipeWireRemote(session, dbus.Dictionary({}, signature="sv")).take()
    pipe = Gst.parse_launch(
        f"pipewiresrc fd={fd} path={stream} do-timestamp=true ! videoconvert ! video/x-raw,format=RGB ! appsink name=sink max-buffers=1 drop=true sync=false"
    )
    sink = pipe.get_by_name("sink")
    from PIL import Image

    path = sys.argv[1]

    def frame():
        sample = sink.emit("try-pull-sample", 0)
        if sample:
            cap = sample.get_caps().get_structure(0)
            w, h = cap.get_value("width"), cap.get_value("height")
            b = sample.get_buffer()
            img = Image.frombytes(
                "RGB",
                (w, h),
                b.extract_dup(0, b.get_size()),
                "raw",
                "RGB",
                (3 * w + 3) & ~3,
            )
            img.save(path + ".tmp", "BMP")
            os.replace(path + ".tmp", path)
        return True

    GLib.timeout_add(220, frame)
    pipe.set_state(Gst.State.PLAYING)
    try:

        def ended(bus, msg):
            if msg.type in (Gst.MessageType.EOS, Gst.MessageType.ERROR):
                loop.quit()

        messages = pipe.get_bus()
        messages.add_signal_watch()
        messages.connect("message", ended)
        loop.run()
    finally:
        pipe.set_state(Gst.State.NULL)
