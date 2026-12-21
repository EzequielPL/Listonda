"""Selección del proveedor para la consola y la interfaz gráfica."""

from . import spotify
from .apple_music import AppleSource, fetch_apple, parse_apple
from .models import SourceError, Track
from .youtube_playlist import YouTubeSource, fetch_youtube, parse_youtube


def parse_source(text: str) -> spotify.Source | AppleSource | YouTubeSource | None:
    if "music.apple.com" in text.lower():
        return parse_apple(text)
    if "spotify" in text.lower():
        return spotify.parse_source(text)
    return parse_youtube(text)


def fetch_tracks(url: str, cfg: spotify.ScrapeConfig | None = None, **callbacks) -> list[Track]:
    source = parse_source(url)
    if isinstance(source, AppleSource):
        return fetch_apple(source, cfg or spotify.ScrapeConfig(), **callbacks)
    if isinstance(source, YouTubeSource):
        return fetch_youtube(source, cfg or spotify.ScrapeConfig(), **callbacks)
    if source is None:
        raise SourceError("Usa una playlist o un álbum público de Spotify, Apple Music o YouTube.")
    return spotify.fetch_tracks(source.url, cfg, **callbacks)
