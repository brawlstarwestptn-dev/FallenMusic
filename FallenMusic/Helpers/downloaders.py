# MIT License
#
# Copyright (c) 2023 AnonymousX1025
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.

import os
import re

import requests
from yt_dlp import YoutubeDL

from FallenMusic.Helpers.cookies import cookie_opts

try:
    from youtube_search import YoutubeSearch
except Exception:  # pragma: no cover
    YoutubeSearch = None

# yt-dlp YouTube player clients, tried in order when a request is blocked.
PLAYER_CLIENTS = ["mweb", "android_vr", "web_safari", "tv_embedded"]

# Override with comma separated lists via env.
PIPED_INSTANCES = [
    i.strip().rstrip("/")
    for i in os.getenv(
        "PIPED_INSTANCES",
        "https://pipedapi.kavin.rocks,https://pipedapi.adminforge.de",
    ).split(",")
    if i.strip()
]
INVIDIOUS_INSTANCES = [
    i.strip().rstrip("/")
    for i in os.getenv(
        "INVIDIOUS_INSTANCES", "https://inv.nadeko.net,https://yewtu.be"
    ).split(",")
    if i.strip()
]
_TIMEOUT = 15
_YT_ID = re.compile(r"(?:v=|youtu\.be/|/shorts/|/embed/)([\w-]{11})")


def _base_opts(client=None, cookies=True):
    opts = {
        "format": "bestaudio/best",
        "outtmpl": "downloads/%(id)s.%(ext)s",
        "geo_bypass": True,
        "nocheckcertificate": True,
        "quiet": True,
        "no_warnings": True,
        "prefer_ffmpeg": True,
        "postprocessors": [
            {
                "key": "FFmpegExtractAudio",
                "preferredcodec": "mp3",
                "preferredquality": "320",
            }
        ],
    }
    if cookies:
        opts.update(cookie_opts())
    if client:
        opts["extractor_args"] = {"youtube": {"player_client": [client]}}
    return opts


def _attempts():
    """(client, use_cookies) combos: cookies first if configured, then
    each player client without cookies."""
    out = []
    if cookie_opts():
        out.append((None, True))
        out += [(c, True) for c in PLAYER_CLIENTS]
    out += [(c, False) for c in PLAYER_CLIENTS]
    return out


def video_id(url: str):
    m = _YT_ID.search(url or "")
    return m.group(1) if m else None


def _yt_dlp_audio(url: str):
    last = None
    for client, cookies in _attempts():
        try:
            with YoutubeDL(_base_opts(client, cookies)) as y:
                info = y.extract_info(url, download=False)
                if info and info.get("entries"):
                    info = next((e for e in info["entries"] if e), None)
                if not info or not info.get("id"):
                    raise RuntimeError("yt-dlp returned no result")
                x_file = os.path.join("downloads", f"{info['id']}.mp3")
                if os.path.exists(x_file):
                    return x_file
                y.download([info.get("webpage_url") or url])
                if os.path.exists(x_file):
                    return x_file
                raise RuntimeError("download produced no file")
        except Exception as ex:
            last = ex
    raise last or RuntimeError("yt-dlp failed")


def _download_stream(stream_url: str, name: str) -> str:
    os.makedirs("downloads", exist_ok=True)
    path = os.path.join("downloads", name)
    with requests.get(stream_url, stream=True, timeout=_TIMEOUT) as r:
        r.raise_for_status()
        with open(path, "wb") as f:
            for chunk in r.iter_content(1 << 16):
                f.write(chunk)
    if os.path.getsize(path) == 0:
        os.remove(path)
        raise RuntimeError("empty stream")
    return path


def _piped_audio(vid: str):
    for base in PIPED_INSTANCES:
        try:
            data = requests.get(f"{base}/streams/{vid}", timeout=_TIMEOUT).json()
            streams = [s for s in data.get("audioStreams") or [] if s.get("url")]
            if streams:
                best = max(streams, key=lambda s: s.get("bitrate") or 0)
                return _download_stream(best["url"], f"{vid}.m4a")
        except Exception:
            continue
    return None


def _invidious_audio(vid: str):
    for base in INVIDIOUS_INSTANCES:
        try:
            data = requests.get(f"{base}/api/v1/videos/{vid}", timeout=_TIMEOUT).json()
            fmts = [
                f
                for f in data.get("adaptiveFormats") or []
                if str(f.get("type", "")).startswith("audio") and f.get("url")
            ]
            if fmts:
                best = max(fmts, key=lambda f: int(f.get("bitrate") or 0))
                return _download_stream(best["url"], f"{vid}.m4a")
        except Exception:
            continue
    return None


def _soundcloud_audio(query: str):
    try:
        return _yt_dlp_audio(f"scsearch1:{query}")
    except Exception:
        return None


def audio_dl(url: str, title: str = None) -> str:
    """Download audio for a YouTube url. Falls back to Piped, Invidious and
    finally SoundCloud if YouTube blocks us. Raises RuntimeError if all fail."""
    try:
        return _yt_dlp_audio(url)
    except Exception as ex:
        err = ex
    vid = video_id(url)
    if vid:
        for fn in (_piped_audio, _invidious_audio):
            path = fn(vid)
            if path:
                return path
    q = title
    if not q:
        try:
            with YoutubeDL({"quiet": True, "skip_download": True, "extract_flat": True}) as y:
                q = (y.extract_info(url, download=False) or {}).get("title")
        except Exception:
            q = None
    if q:
        path = _soundcloud_audio(q)
        if path:
            return path
    raise RuntimeError(f"all audio sources failed: {err}")


def _fmt_duration(sec):
    try:
        sec = int(sec)
    except (TypeError, ValueError):
        return "0:00"
    h, rem = divmod(sec, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _search_youtube(query: str, limit: int):
    if YoutubeSearch is None:
        return []
    res = YoutubeSearch(query, max_results=limit).to_dict() or []
    return [
        {
            "id": r.get("id"),
            "title": r.get("title") or "",
            "url": f"https://youtube.com{r['url_suffix']}",
            "thumbnail": (r.get("thumbnails") or [None])[0],
            "duration": r.get("duration") or "0:00",
        }
        for r in res
        if r.get("url_suffix")
    ]


def _search_piped(query: str, limit: int):
    for base in PIPED_INSTANCES:
        try:
            data = requests.get(
                f"{base}/search",
                params={"q": query, "filter": "videos"},
                timeout=_TIMEOUT,
            ).json()
            out = []
            for r in data.get("items") or []:
                vid = video_id("https://youtube.com" + str(r.get("url", "")))
                if vid:
                    out.append(
                        {
                            "id": vid,
                            "title": r.get("title") or "",
                            "url": f"https://youtube.com/watch?v={vid}",
                            "thumbnail": r.get("thumbnail"),
                            "duration": _fmt_duration(r.get("duration")),
                        }
                    )
            if out:
                return out[:limit]
        except Exception:
            continue
    return []


def _search_invidious(query: str, limit: int):
    for base in INVIDIOUS_INSTANCES:
        try:
            data = requests.get(
                f"{base}/api/v1/search",
                params={"q": query, "type": "video"},
                timeout=_TIMEOUT,
            ).json()
            out = [
                {
                    "id": r["videoId"],
                    "title": r.get("title") or "",
                    "url": f"https://youtube.com/watch?v={r['videoId']}",
                    "thumbnail": f"https://i.ytimg.com/vi/{r['videoId']}/hqdefault.jpg",
                    "duration": _fmt_duration(r.get("lengthSeconds")),
                }
                for r in (data if isinstance(data, list) else [])
                if r.get("videoId")
            ]
            if out:
                return out[:limit]
        except Exception:
            continue
    return []


def _search_soundcloud(query: str, limit: int):
    try:
        opts = {"quiet": True, "no_warnings": True, "extract_flat": True}
        with YoutubeDL(opts) as y:
            info = y.extract_info(f"scsearch{limit}:{query}", download=False) or {}
        return [
            {
                "id": e.get("id"),
                "title": e.get("title") or "",
                "url": e.get("url") or e.get("webpage_url"),
                "thumbnail": (e.get("thumbnails") or [{}])[-1].get("url"),
                "duration": _fmt_duration(e.get("duration")),
            }
            for e in (info.get("entries") or [])
            if e and (e.get("url") or e.get("webpage_url"))
        ][:limit]
    except Exception:
        return []


def search_tracks(query: str, limit: int = 5):
    """Search YouTube, then Piped, Invidious, SoundCloud. Returns a list of
    dicts (id, title, url, thumbnail, duration); empty list if nothing found.
    Never raises IndexError."""
    for fn in (_search_youtube, _search_piped, _search_invidious, _search_soundcloud):
        try:
            res = fn(query, limit)
        except Exception:
            res = []
        if res:
            return res
    return []
