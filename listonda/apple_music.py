"""Importación de metadatos de páginas públicas de Apple Music."""

import json
import re
import threading
from dataclasses import dataclass
from urllib.parse import parse_qs, quote, urlsplit
from urllib.request import Request, urlopen

from .models import SourceError, Track

_PATH = re.compile(r"/[a-zA-Z]{2}/(album|playlist)/(?:[^/]+/)?([A-Za-z0-9._-]+)/?")
_DATA = re.compile(r"""<script\b[^>]*\bid=["']serialized-server-data["'][^>]*>(.*?)</script>""", re.S)


@dataclass(frozen=True)
class AppleSource:
    kind: str
    id: str
    url: str
    provider = "Apple Music"


def parse_apple(text: str) -> AppleSource | None:
    try:
        url = urlsplit(text.strip())
    except ValueError:
        return None
    if url.scheme not in ("http", "https") or url.netloc.lower() != "music.apple.com":
        return None
    match = _PATH.fullmatch(url.path)
    if not match or "i" in parse_qs(url.query):
        return None  # Un álbum con ?i= identifica una canción concreta.
    kind, ident = match.groups()
    if not re.fullmatch(r"[0-9]+" if kind == "album" else r"pl\.[\w-]+", ident):
        return None
    return AppleSource(kind, ident, "https://music.apple.com" + quote(url.path, safe="/%-._~"))


def _parse_page(html: str, source: AppleSource) -> tuple[str, list[Track]]:
    match = _DATA.search(html)
    if not match:
        raise SourceError("Apple Music no mostró la lista. Comprueba que sea pública y esté disponible en tu región.")
    try:
        sections = json.loads(match[1])["data"][0]["data"]["sections"]
        header = next(s for s in sections if s.get("itemKind") == "containerDetailHeaderLockup")["items"][0]
        desc = header["contentDescriptor"]
        if desc["kind"] != source.kind or str(desc["identifiers"]["storeAdamID"]) != source.id:
            raise SourceError("Apple Music devolvió una lista distinta a la solicitada.")
        name = header["title"].strip()
        total = int(header["trackCount"])
        rows = [row for s in sections if s.get("itemKind") == "trackLockup" for row in s["items"]]
        if not name or not rows or len(rows) != total:
            raise SourceError(f"Apple Music mostró {len(rows)} de {total} canciones. No se importó la lista.")
        tracks = []
        for pos, row in enumerate(rows, 1):
            song = row["contentDescriptor"]
            ident = str(song["identifiers"]["storeAdamID"])
            title = row["title"].strip()
            artists = [a["title"].strip() for a in row.get("subtitleLinks") or [] if a.get("title")]
            if not artists and row.get("artistName"):
                artists = [row["artistName"].strip()]
            if song["kind"] != "song" or not ident.isdecimal() or not title or not artists or not all(artists):
                raise SourceError(f"Apple Music no permite identificar la canción {pos}. No se importó la lista.")
            albums = row.get("tertiaryLinks") or []
            album = name if source.kind == "album" else (albums[0].get("title", "") if albums else "")
            ms = row.get("duration")
            tracks.append(Track(title, artists, round(ms / 1000) if ms else None,
                                album=album, apple_music_id=ident))
        return name, tracks
    except (KeyError, IndexError, StopIteration, ValueError, TypeError, AttributeError) as exc:
        raise SourceError("No se pudo interpretar la lista pública de Apple Music.") from exc


def fetch_apple(source: AppleSource, cfg, on_track=None, on_log=None, on_name=None,
                cancel=None, on_verified=None) -> list[Track]:
    cancel = cancel or threading.Event()
    if cancel.is_set():
        return []
    if on_log:
        on_log(f"Abriendo {source.url}")
    request = Request(source.url, headers={"User-Agent": "Mozilla/5.0"})
    try:
        with urlopen(request, timeout=cfg.timeout_ms / 1000) as response:
            html = response.read().decode("utf-8")
    except (OSError, UnicodeError) as exc:
        raise SourceError("No se pudo abrir Apple Music. Comprueba el enlace público y tu conexión.") from exc
    name, tracks = _parse_page(html, source)
    if cancel.is_set():
        return []
    if on_name:
        on_name(name)
    if on_track:
        for track in tracks:
            if cancel.is_set():
                return []
            on_track(track)
    if on_verified and not cancel.is_set():
        on_verified(len(tracks))
    return tracks
