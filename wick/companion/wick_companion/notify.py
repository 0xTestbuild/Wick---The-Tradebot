"""Messages outside the window: the computer's own notifications, and the owner's phone through the free app ntfy.

ntfy needs no account. A long random name is the only way to the messages, so they never say an amount of money.
"""
from __future__ import annotations

import json
import os
import secrets
import shutil
import subprocess
import sys
import threading
from collections.abc import Callable
from typing import Any

from .exchange import NoAnswer, http

NTFY = "https://ntfy.sh"
_WINDOWS = """
[Windows.UI.Notifications.ToastNotificationManager, Windows.UI.Notifications, ContentType = WindowsRuntime] | Out-Null
$x = [Windows.UI.Notifications.ToastNotificationManager]::GetTemplateContent([Windows.UI.Notifications.ToastTemplateType]::ToastText02)
$t = $x.GetElementsByTagName('text')
$t.Item(0).AppendChild($x.CreateTextNode($env:WICK_TITLE)) | Out-Null
$t.Item(1).AppendChild($x.CreateTextNode($env:WICK_TEXT)) | Out-Null
$id = '{1AC14E77-02E7-4E5D-B744-2EB1AE5198B7}\\WindowsPowerShell\\v1.0\\powershell.exe'
[Windows.UI.Notifications.ToastNotificationManager]::CreateToastNotifier($id).Show([Windows.UI.Notifications.ToastNotification]::new($x))
"""


def command(title: str, text: str, system: str = sys.platform) -> tuple[list[str], dict[str, str]] | None:
    """What shows a notification here. The words are passed as values, never as a part of a script."""
    if system == "win32":
        return ["powershell", "-NoProfile", "-NonInteractive", "-Command", _WINDOWS], {"WICK_TITLE": title, "WICK_TEXT": text}
    if system == "darwin":
        return ["osascript", "-e", "on run a", "-e", "display notification (item 2 of a) with title (item 1 of a)", "-e", "end run", "--", title, text], {}
    return ["notify-send", "--app-name=Wick", "--", title, text], {}


def desktop(title: str, text: str) -> bool:
    c, more = command(title, text)
    if not shutil.which(c[0]):
        return False
    try:
        return subprocess.run(c, env={**os.environ, **more}, capture_output=True, timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).returncode == 0
    except (OSError, subprocess.TimeoutExpired):
        return False


def topic() -> str:
    return "wick-" + secrets.token_hex(16)


def phone(where: str, title: str, text: str, send: Callable[..., tuple[int, bytes]] = http) -> bool:
    try:
        return send("POST", NTFY, {"Content-Type": "application/json"}, json.dumps({"topic": where, "title": title, "message": text}).encode())[0] == 200
    except (NoAnswer, ValueError):
        return False


def aside(f: Callable[[], Any]) -> None:
    """In its own thread, so that no stop and no order waits for a message."""
    threading.Thread(target=f, daemon=True, name="message").start()
