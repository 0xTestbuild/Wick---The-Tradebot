"""The installed app on a Mac: an icon in the Dock that behaves like every other one.

A program without a window of its own looks stuck to macOS. Its icon jumps, and a second click on it does nothing, so an owner who closed
the page could not get it back. Here a click opens the page again, and Quit ends Wick properly. Only macOS's own libraries, through ctypes.
"""
from __future__ import annotations

import ctypes
import threading
from collections.abc import Callable
from typing import Any

P = ctypes.c_void_p
OPENED = ctypes.CFUNCTYPE(ctypes.c_bool, P, P, P, ctypes.c_bool)     # applicationShouldHandleReopen:hasVisibleWindows:
ENDING = ctypes.CFUNCTYPE(ctypes.c_ulong, P, P, P)                   # applicationShouldTerminate:
NOW = 1                                                              # NSTerminateNow


def run(work: Callable[[], None], opened: Callable[[], Any], stop: Callable[[], Any]) -> None:
    """Does the work in a thread and gives this one, the main thread, to macOS. Does not return: macOS ends the program."""
    objc = ctypes.CDLL("/usr/lib/libobjc.A.dylib")
    ctypes.CDLL("/System/Library/Frameworks/AppKit.framework/AppKit")
    for name, back, kinds in (("objc_getClass", P, [ctypes.c_char_p]), ("sel_registerName", P, [ctypes.c_char_p]), ("objc_allocateClassPair", P, [P, ctypes.c_char_p, ctypes.c_size_t]),
                              ("objc_registerClassPair", None, [P]), ("class_addMethod", ctypes.c_bool, [P, P, P, ctypes.c_char_p])):
        f = getattr(objc, name)
        f.restype, f.argtypes = back, kinds
    sel = objc.sel_registerName

    def send(to: Any, what: bytes, *a: Any, kinds: tuple[Any, ...] = ()) -> Any:
        return ctypes.CFUNCTYPE(P, P, P, *kinds)(("objc_msgSend", objc))(to, sel(what), *a)

    def worked() -> None:
        try:
            work()
        finally:
            send(app, b"performSelectorOnMainThread:withObject:waitUntilDone:", sel(b"terminate:"), None, False, kinds=(P, P, ctypes.c_bool))
    worker = threading.Thread(target=worked, name="wick")

    def on_open(*_: Any) -> bool:
        opened()
        return False

    def on_end(*_: Any) -> int:
        stop()
        worker.join(10)                             # the records are closed before the program ends
        return NOW
    calls = OPENED(on_open), ENDING(on_end)         # kept here, because macOS calls them later
    kind = objc.objc_allocateClassPair(objc.objc_getClass(b"NSObject"), b"WickDock", 0)
    objc.class_addMethod(kind, sel(b"applicationShouldHandleReopen:hasVisibleWindows:"), ctypes.cast(calls[0], P), b"B@:@B")
    objc.class_addMethod(kind, sel(b"applicationShouldTerminate:"), ctypes.cast(calls[1], P), b"Q@:@")
    objc.objc_registerClassPair(kind)
    send(send(objc.objc_getClass(b"NSAutoreleasePool"), b"alloc"), b"init")
    app = send(objc.objc_getClass(b"NSApplication"), b"sharedApplication")
    send(app, b"setDelegate:", send(send(kind, b"alloc"), b"init"), kinds=(P,))
    worker.start()
    send(app, b"run")
