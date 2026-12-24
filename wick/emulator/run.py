"""Virtual Wick: runs the unchanged robot firmware on simulated electronics, with a page to turn, press and hold.

python wick/emulator/run.py --lib wick/dist/CIRCUITPY/lib [--port 7411] [--web 7412] [--model tux]
The robot's USB port is a TCP port on this computer: socket://127.0.0.1:7411
"""
import argparse
import hashlib
import io
import json
import os
import runpy
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

HERE = Path(__file__).resolve().parent
FIRMWARE = HERE.parent / "firmware"


def handler(world, web):
    ok_hosts = {f"127.0.0.1:{web}", f"localhost:{web}"}

    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def reply(self, body, kind="application/json", code=200):
            self.send_response(code)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def allowed(self):
            """Only this computer's own page may press the buttons, not another website open in the browser."""
            origin = self.headers.get("Origin")
            good = self.headers.get("Host") in ok_hosts and (origin is None or origin.split("//")[-1] in ok_hosts)
            if not good:
                self.reply(b"{}", code=403)
            return good

        def do_GET(self):
            if not self.allowed():
                return
            path = self.path.split("?")[0]
            if path == "/":
                self.reply((HERE / "page.html").read_bytes(), "text/html; charset=utf-8")
            elif path == "/screen.png":
                b = io.BytesIO()
                world.screen.save(b, "PNG")
                self.reply(b.getvalue(), "image/png")
            elif path == "/state":
                raw = world.screen.tobytes() if world.screen else b""
                self.reply(json.dumps({"lights": world.lights, "duty": world.duty, "usb": world.usb, "frame": hashlib.md5(raw).hexdigest(), "words": world.words, "setup": world.usb_setup,
                                       "display": world.display_args, "sent": len(world.link.log), "looks": world.looks}).encode())
            elif path == "/sent":
                self.reply(b"".join(world.link.log[-200:]), "text/plain")
            else:
                self.reply(b"{}", code=404)

        def do_POST(self):
            if not self.allowed() or self.headers.get("Content-Type") != "application/json":
                return
            m = json.loads(self.rfile.read(min(4096, int(self.headers.get("Content-Length", 0)))))
            if "turn" in m:
                world.dial_position -= int(m["turn"])
            if "dial" in m:
                world.dial_pressed = bool(m["dial"])
            if m.get("tap"):
                world.dial_tap = True
            if "pause" in m:
                world.pause_pressed = bool(m["pause"])
            if "dial_present" in m:
                world.dial_present = bool(m["dial_present"])
            if "usb" in m:
                world.usb = bool(m["usb"])
                if not world.usb:
                    world.link.drop()
            self.reply(b"{}")

    return H


def main():
    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--lib", type=Path, default=HERE.parent / "dist" / "CIRCUITPY" / "lib", help="folder with the CircuitPython libraries (.py)")
    a.add_argument("--port", type=int, default=7411)
    a.add_argument("--web", type=int, default=7412)
    a.add_argument("--model", default="shiftforge")
    a.add_argument("--quit-with-parent", action="store_true")
    a = a.parse_args()
    if not (a.lib / "neopixel.py").exists():
        sys.exit(f"{a.lib} has no CircuitPython libraries. Run: python wick/tools/build_firmware.py")
    os.environ["WICK_MODEL"] = a.model
    sys.path[:0] = [str(HERE / "shims"), str(FIRMWARE), str(a.lib)]
    import world
    world.link = world.Link(a.port)
    server = ThreadingHTTPServer(("127.0.0.1", a.web), None)
    server.RequestHandlerClass = handler(world, server.server_port)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    if a.quit_with_parent:
        def watch():
            sys.stdin.buffer.read()     # ends when the parent does, however it ended, also on Windows
            os._exit(0)
        threading.Thread(target=watch, daemon=True).start()
    runpy.run_path(str(FIRMWARE / "boot.py"))
    print(json.dumps({"port": world.link.port, "web": server.server_port, "url": f"http://127.0.0.1:{server.server_port}/"}), flush=True)
    try:
        runpy.run_path(str(FIRMWARE / "code.py"))
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
