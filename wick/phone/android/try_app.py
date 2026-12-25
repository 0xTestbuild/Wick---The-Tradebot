"""Uses the installed app on an emulator or a phone like an owner: python wick/phone/android/try_app.py pictures/

It starts Wick, waits for real prices, closes the app, and looks whether trading goes on in the background, after a killed
process and after a restart of the phone. It needs adb.
"""
import re
import subprocess
import sys
import time
from pathlib import Path

APP = "com.wick.trader"
OUT = Path(sys.argv[1] if len(sys.argv) > 1 else "pictures")


def adb(*a: str, check: bool = True) -> bytes:
    return subprocess.run(["adb", *a], check=check, capture_output=True, timeout=120).stdout


def screen() -> str:
    adb("shell", "uiautomator", "dump", "/sdcard/screen.xml", check=False)
    return adb("exec-out", "cat", "/sdcard/screen.xml", check=False).decode(errors="replace")


def attribute(node: str, name: str) -> str:
    """Android writes a value that holds a double quote between single ones."""
    m = re.search(rf""" {name}=(?:"([^"]*)"|'([^']*)')""", node)
    return (m[1] or m[2] or "") if m else ""


def place(node: str) -> tuple[int, int] | None:
    a, b, c, d = map(int, re.search(r'bounds="\[(\d+),(\d+)\]\[(\d+),(\d+)\]"', node).groups())
    return ((a + c) // 2, (b + d) // 2) if c > a and d > b else None


def wick_failed() -> str:
    """Android's own records of a crash or a hang of Wick. They outlive a restart of the phone."""
    x = "".join(adb("shell", "dumpsys", "dropbox", "--print", tag, check=False).decode(errors="replace") for tag in ("data_app_anr", "data_app_crash", "data_app_native_crash"))
    return x[-6000:] if APP in x else ""


def find(pattern: str, seconds: float = 60) -> tuple[int, int]:
    """The middle of the first thing on the screen whose text fits."""
    end = time.monotonic() + seconds
    while True:
        x = screen()
        for n in re.findall(r"<node [^>]*>", x):
            t = attribute(n, "text") or attribute(n, "content-desc")
            if re.search(pattern, t) and place(n):
                return place(n)
        if time.monotonic() > end:
            picture("failed")
            print(re.findall(r' text="([^"]+)"', x))
            print(wick_failed())
            print(adb("logcat", "-d", "-t", "400", check=False).decode(errors="replace"))
            raise SystemExit(f"Not on the screen: {pattern}")
        time.sleep(1)


def tap(pattern: str, seconds: float = 60) -> None:
    x, y = find(pattern, seconds)
    adb("shell", "input", "tap", str(x), str(y))
    time.sleep(1.5)


def picture(name: str) -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / f"{name}.png").write_bytes(adb("exec-out", "screencap", "-p"))


def notification(x: str | None = None) -> str:
    """All of Wick's notifications. The bot can really trade during the test, and then the alert stands beside the running service."""
    x = adb("shell", "dumpsys", "notification", "--noredact").decode(errors="replace") if x is None else x
    own = [r for r in x.split("NotificationRecord(")[1:] if re.match(rf"\S+ pkg={re.escape(APP)}\b", r)]
    found = [re.search(r"android\.title=\w+ \((.*?)\)\s*\n.*?android\.text=\w+ \((.*?)\)\s*\n", r, re.S) for r in own]
    return "; ".join(f"{m[1]} | {m[2]}" for m in found if m)


def until(what: str, done, seconds: float) -> None:
    end = time.monotonic() + seconds
    while not done():
        if time.monotonic() > end:
            picture("failed")
            print(wick_failed())
            print(adb("logcat", "-d", "-t", "400", check=False).decode(errors="replace"))
            raise SystemExit(f"Did not happen: {what}. Notification: {notification()}")
        time.sleep(2)


def service() -> bool:
    return b"TradeService" in adb("shell", "dumpsys", "activity", "services", APP)


def main() -> None:
    # On a slow emulator "Pixel Launcher isn't responding" would lie over the app and catch the touches. Hangs of Wick are looked up at the end
    adb("shell", "settings", "put", "global", "hide_error_dialogs", "1")
    adb("shell", "am", "force-stop", "com.google.android.apps.nexuslauncher", check=False)      # closes such a box that is already there
    adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity")
    find("Please read the Terms of Use first", 120)
    picture("0-terms")
    tap("I am 18 or older")
    tap("^Agree and continue$")
    find("Who trades for you", 60)
    picture("1-first-start")
    tap("Start with Tux Terminal")
    tap("^Allow$", 20)
    find("Trading for you")
    find(r"\$1,000\.00")
    picture("2-home")
    tap("^Market$")
    find("^(Up|Down) .*%", 90)                       # a live price from the internet
    picture("3-market")
    print("Prices arrived")
    adb("shell", "input", "keyevent", "HOME")
    until("the notification of the running service", lambda: "Tux Terminal is trading for you" in notification(), 60)
    print("In the background:", notification())
    adb("shell", "cmd", "statusbar", "expand-notifications")
    time.sleep(2)
    picture("4-notification")
    adb("shell", "cmd", "statusbar", "collapse")
    # the phone sleeps deeply, and the alarm still brings the next look
    adb("shell", "dumpsys", "battery", "unplug")
    adb("logcat", "-c")
    adb("shell", "dumpsys", "deviceidle", "force-idle", check=False)
    until("an alarm for the next look", lambda: APP.encode() in adb("shell", "dumpsys", "alarm"), 30)
    adb("shell", "dumpsys", "deviceidle", "unforce", check=False)
    adb("shell", "dumpsys", "battery", "reset")
    # the page comes back with the same account
    adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity")
    tap("^More$")
    tap("^Phone")
    find("Last look in the background", 30)
    picture("5-phone")
    adb("shell", "am", "force-stop", APP)
    adb("shell", "am", "start", "-W", "-n", f"{APP}/.MainActivity")
    find("Trading for you", 90)
    print("Goes on after a restart of the app")
    tap("^Live account$")
    find("Binance.US", 20)
    picture("6-live-account")
    adb("shell", "input", "keyevent", "HOME")
    time.sleep(3)
    adb("reboot")
    subprocess.run(["adb", "wait-for-device"], check=True, timeout=300)
    until("the phone's start", lambda: adb("shell", "getprop", "sys.boot_completed", check=False).strip() == b"1", 300)
    adb("shell", "input", "keyevent", "82", check=False)
    until("trading after a restart of the phone", lambda: service() and "Tux Terminal is trading for you" in notification(), 180)
    print("Goes on after a restart of the phone:", notification())
    errors = [x for x in adb("logcat", "-d").decode(errors="replace").splitlines() if "FATAL EXCEPTION" in x or "Traceback" in x]
    assert not errors, errors
    assert not wick_failed(), wick_failed()
    print("Everything worked")


if __name__ == "__main__":
    main()
