"""
Importación de playlists y álbumes públicos de YouTube y YouTube Music con yt-dlp.

Las canciones ya traen su vídeo, así que no hay que buscarlas. El título y el
artista se deducen del título del vídeo y del canal («Artista - Título (Official
Video)»): sirven para nombrar y etiquetar los archivos.
"""

import re
import threading
from dataclasses import dataclass
from urllib.parse import parse_qs, urlsplit

from .models import SourceError, Status, Track
from .youtube import normalizar, titulo_pide_version, url_youtube

_HOSTS = {"youtube.com", "www.youtube.com", "m.youtube.com", "music.youtube.com", "youtu.be"}
# PL… playlists, OL… álbumes de YouTube Music, UU/FL… listas de un canal. Quedan fuera las
# privadas (WL «Ver más tarde», LL/LM «Me gusta»)
_RE_ID = re.compile(r"(?:PL|OLAK5uy_|UU|FL)[\w-]{10,}")
# RD… mezclas («Mix»): una radio que YouTube genera a partir de un vídeo. No tienen fin (se
# importan las primeras) y solo se abren junto al vídeo, no como playlist?list=…
_RE_MEZCLA = re.compile(r"RD[\w-]{2,}")
_RE_VIDEO = re.compile(r"[\w-]{11}")
MAX_MEZCLA = 50
_NO_DISPONIBLES = {"[private video]", "[deleted video]", "[unavailable video]"}

_RUIDO = re.compile(
    r"\b(official|oficial|video|audio|videoclip|lyrics?|letra|visuali[sz]er|mv|hd|hq|4k|8k|1080p|720p)\b")
_PARENTESIS = re.compile(r"\s*[\(\[【]([^)\]】]*)[\)\]】]")
_GUION = re.compile(r"\s+[-–—]\s+")
_CANAL = re.compile(r"\s+-\s+Topic$|\s*VEVO$|\s+(?:Official|Oficial)$", re.I)


@dataclass(frozen=True)
class YouTubeSource:
    kind: str   # "playlist" | "album" | "mezcla"
    id: str
    video: str = ""   # vídeo del que parte la mezcla
    provider = "YouTube"

    @property
    def url(self) -> str:
        if self.kind == "mezcla":
            return f"https://www.youtube.com/watch?v={self.video}&list={self.id}"
        return f"https://www.youtube.com/playlist?list={self.id}"


def parse_youtube(text: str) -> YouTubeSource | None:
    """Enlace de una playlist (también watch?v=…&list=…), o None si no lo es o no se puede importar."""
    try:
        url = urlsplit(text.strip())
    except ValueError:
        return None
    if url.scheme not in ("http", "https") or url.netloc.lower() not in _HOSTS:
        return None
    consulta = parse_qs(url.query)
    ident = (consulta.get("list") or [""])[0]
    if _RE_MEZCLA.fullmatch(ident):
        video = url.path.strip("/") if url.netloc.lower() == "youtu.be" else (consulta.get("v") or [""])[0]
        return YouTubeSource("mezcla", ident, video) if _RE_VIDEO.fullmatch(video) else None
    if not _RE_ID.fullmatch(ident):
        return None
    return YouTubeSource("album" if ident.startswith("OLAK5uy_") else "playlist", ident)


def _es_ruido(texto: str) -> bool:
    return bool(_RUIDO.search(normalizar(texto))) and not titulo_pide_version(texto)


def separar_titulo(titulo: str, canal: str) -> tuple[str, list[str]]:
    """
    ('ROSÉ & Bruno Mars - APT. (Official Music Video)', 'ROSÉ') -> ('APT.', ['ROSÉ & Bruno Mars']).
    Conserva los paréntesis que dicen de qué versión se trata («Live», «Remix»…).
    """
    titulo = re.sub("[\u200b\u2060\ufeff]", "", titulo).strip()   # espacios invisibles
    limpio = _PARENTESIS.sub(lambda m: "" if _es_ruido(m[1]) else m[0], titulo)
    # «Artista - Título | Official Video»
    trozos = [t for i, t in enumerate(limpio.split(" | ")) if i == 0 or not _es_ruido(t)]
    limpio = " ".join(" | ".join(trozos).split()) or titulo
    autor = _CANAL.sub("", canal.strip())
    if canal.endswith(" - Topic"):   # canales automáticos: el título es solo el de la canción
        return limpio, [autor]
    partes = _GUION.split(limpio, maxsplit=1)
    if len(partes) == 1 and autor and normalizar(limpio.split(" | ")[0]) == normalizar(autor):
        partes = limpio.split(" | ", 1)   # «Passenger | Let Her Go»
    if len(partes) == 2 and all(p.strip() for p in partes):
        izq, der = (p.strip() for p in partes)
        norm = normalizar(autor)
        if norm and norm in normalizar(der) and norm not in normalizar(izq):
            izq, der = der, izq   # «Título - Artista»
        return der, [a.strip() for a in izq.split(", ") if a.strip()]
    return limpio, [autor] if autor else []


def _abrir(url: str, timeout: float) -> dict:
    """Metadatos de la lista; "entries" se va leyendo por páginas al recorrerlo."""
    from yt_dlp import YoutubeDL

    ydl = YoutubeDL({"quiet": True, "no_warnings": True, "extract_flat": True, "socket_timeout": timeout,
                     "logger": _SinSalida()})
    return ydl.extract_info(url, download=False, process=False) or {}


class _SinSalida:
    """yt-dlp escribe los errores en la consola aunque se capturen."""

    def debug(self, msg): pass
    info = warning = error = debug


def fetch_youtube(source: YouTubeSource, cfg, on_track=None, on_log=None, on_name=None,
                  cancel=None, on_verified=None) -> list[Track]:
    cancel = cancel or threading.Event()
    log = on_log or (lambda _msg: None)
    if cancel.is_set():
        return []
    log(f"Abriendo {source.url}")
    try:
        info = _abrir(source.url, cfg.timeout_ms / 1000)
        nombre = re.sub(r"^Album - ", "", (info.get("title") or "").strip())
        if nombre and on_name:
            on_name(nombre)
        tracks, omitidas = [], 0
        mezcla, vistos, repetidas = source.kind == "mezcla", set(), 0
        for entrada in info.get("entries") or []:
            if cancel.is_set():
                return []
            if mezcla:
                # YouTube repite canciones y puede no parar nunca
                if len(tracks) >= MAX_MEZCLA or repetidas >= MAX_MEZCLA:
                    break
                if (entrada or {}).get("id") in vistos:
                    repetidas += 1
                    continue
                vistos.add((entrada or {}).get("id"))
            titulo = ((entrada or {}).get("title") or "").strip()
            if not (entrada or {}).get("id") or not titulo or titulo.lower() in _NO_DISPONIBLES:
                omitidas += 1
                continue
            cancion, artistas = separar_titulo(titulo, entrada.get("channel") or entrada.get("uploader") or "")
            track = Track(
                title=cancion, artists=artistas,
                duration_s=round(entrada["duration"]) if entrada.get("duration") else None,
                album=nombre if source.kind == "album" else "",
                youtube_url=url_youtube(entrada["id"]), youtube_title=titulo,
                status=Status.OK, youtube_id=entrada["id"],
            )
            tracks.append(track)
            if on_track:
                on_track(track)
    except Exception as exc:   # yt-dlp lanza DownloadError, pero también errores de red sueltos
        raise SourceError("YouTube no mostró la lista. Comprueba el enlace, que sea pública o no listada "
                          "y tu conexión.") from exc
    if cancel.is_set():
        return []
    if not tracks:
        raise SourceError("La lista de YouTube no tiene vídeos disponibles.")

    if omitidas:
        log(f"{omitidas} vídeos privados o eliminados no se importaron.")
    if mezcla:
        # Cambia cada vez que se abre: nunca sirve para saber qué canciones se han quitado
        if cfg.exigir_total:
            raise SourceError("Las mezclas de YouTube cambian cada vez. Repite sin mover canciones a «Quitadas».")
        log(f"Es una mezcla de YouTube: se importan las primeras {len(tracks)} canciones. Si la vuelves a "
            "convertir, pueden ser otras.")
        return tracks
    total = info.get("playlist_count")
    if omitidas or total != len(tracks):
        # Una canción que falta aquí puede seguir en la lista: no se debe mover su archivo
        if cfg.exigir_total:
            raise SourceError("No se pudo verificar que la lista de YouTube esté completa. "
                              "Repite sin mover canciones a «Quitadas».")
        log("No se pudo verificar que la lista de YouTube esté completa.")
    elif on_verified:
        on_verified(total)
    return tracks
