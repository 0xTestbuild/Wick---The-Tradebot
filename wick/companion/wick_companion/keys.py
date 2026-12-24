"""Keys live in the operating system's own store: Credential Manager, Keychain or Secret Service. Never in a file, a log or the page."""
from __future__ import annotations

SERVICE = "Wick companion"
DATA = "alpaca-practice"            # also read for the prices of shares. Every platform's key has the platform's name


class NoStore(RuntimeError):
    pass


STORE = None                        # the phone app puts the phone's own key store here


def _store():
    if STORE is not None:
        return STORE
    import keyring
    from keyring.backends import fail, null
    k = keyring.get_keyring()
    if isinstance(k, (fail.Keyring, null.Keyring)) or "plaintext" in type(k).__name__.lower() or "file" in type(k).__module__.lower():
        raise NoStore("This computer offers no safe place for keys. On Linux, install and unlock GNOME Keyring or KWallet.")
    return keyring


def save(name: str, key: str, secret: str) -> None:
    from .platforms import PLATFORMS
    if name not in PLATFORMS:
        raise NoStore("Unknown account")
    if name.startswith("oanda"):
        secret = secret or "one token, no secret"        # beside the token: the account that the app uses
    from .signin import SIGNED_IN
    if name == DATA and key != SIGNED_IN and not key.startswith("PK"):
        raise ValueError("Use the key of your Alpaca paper account. It starts with PK.")
    said = key + ("" if name.startswith("oanda") else secret)
    if not (10 < len(key) < 100 and 10 < len(secret) < 200 and said.isascii() and said.isprintable() and " " not in said):
        raise ValueError("That does not look like a key and its secret")
    _store().set_password(SERVICE, name, key + "\n" + secret)


def load(name: str) -> tuple[str, str] | None:
    try:
        v = _store().get_password(SERVICE, name)
    except Exception:               # a locked or missing store means: no key
        return None
    k, _, s = (v or "").partition("\n")
    return (k, s) if s else None


def forget(name: str) -> None:
    k = _store()
    if k.get_password(SERVICE, name) is not None:
        k.delete_password(SERVICE, name)
