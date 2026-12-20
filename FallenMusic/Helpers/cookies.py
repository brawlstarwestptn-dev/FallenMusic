import base64
import binascii
import os
import tempfile

_COOKIE_PATH = None


def _resolve():
    """Return a cookies.txt path from COOKIES_FILE (path) or YT_COOKIES
    (file path, or base64 / raw Netscape cookie text). None if unset."""
    global _COOKIE_PATH
    if _COOKIE_PATH:
        return _COOKIE_PATH

    path = os.getenv("COOKIES_FILE")
    if path and os.path.isfile(path):
        _COOKIE_PATH = path
        return path

    raw = os.getenv("YT_COOKIES") or (path if path and not os.path.isfile(path) else None)
    if not raw:
        return None
    raw = raw.strip()
    if os.path.isfile(raw):
        _COOKIE_PATH = raw
        return raw

    if "\t" in raw or raw.startswith("# "):
        text = raw
    else:
        try:
            text = base64.b64decode(raw, validate=False).decode("utf-8")
        except (binascii.Error, UnicodeDecodeError):
            return None

    fd, tmp = tempfile.mkstemp(prefix="yt_cookies_", suffix=".txt")
    with os.fdopen(fd, "w") as f:
        f.write(text)
    _COOKIE_PATH = tmp
    return tmp


def cookie_opts():
    path = _resolve()
    return {"cookiefile": path} if path else {}
