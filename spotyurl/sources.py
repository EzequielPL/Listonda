"""Selección del proveedor para la consola y la interfaz gráfica."""

from . import spotify
from .apple_music import AppleSource, fetch_apple, parse_apple
from .models import SourceError, Track


def parse_source(text: str) -> spotify.Source | AppleSource | None:
    if "music.apple.com" in text.lower():
        return parse_apple(text)
    if "spotify" in text.lower():
        return spotify.parse_source(text)
    return None


def fetch_tracks(url: str, cfg: spotify.ScrapeConfig | None = None, **callbacks) -> list[Track]:
    source = parse_source(url)
    if isinstance(source, AppleSource):
        return fetch_apple(source, cfg or spotify.ScrapeConfig(), **callbacks)
    if source is None:
        raise SourceError("Usa una playlist o un álbum público de Spotify o Apple Music.")
    return spotify.fetch_tracks(source.url, cfg, **callbacks)
