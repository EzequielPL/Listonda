"""Importación de Apple Music sin credenciales, navegador ni red."""

import io
import json
import threading

import pytest

from spotyurl import apple_music, cli
from spotyurl.export import from_csv, to_csv
from spotyurl.manifiesto import claves_unicas
from spotyurl.models import SourceError, Status
from spotyurl.sources import fetch_tracks, parse_source

ALBUM = "https://music.apple.com/do/album/prueba/123"
PLAYLIST = "https://music.apple.com/es/playlist/mi-lista/pl.u-ABC123"


def pagina(url, total=2):
    src = parse_source(url)
    header = {"title": "Mi lista", "trackCount": total, "contentDescriptor": {
        "kind": src.kind, "identifiers": {"storeAdamID": src.id}}}
    row = {"title": "Mi canción", "artistName": "Ana", "duration": 184000,
           "tertiaryLinks": [{"title": "Disco"}],
           "contentDescriptor": {"kind": "song", "identifiers": {"storeAdamID": "987"}}}
    sections = [{"itemKind": "containerDetailHeaderLockup", "items": [header]},
                {"itemKind": "trackLockup", "items": [row, row]}]
    data = json.dumps({"data": [{"data": {"sections": sections}}]})
    return f'<script type="application/json" id="serialized-server-data">{data}</script>'.encode()


@pytest.mark.parametrize("url", [ALBUM, PLAYLIST])
def test_importar(monkeypatch, tmp_path, url):
    monkeypatch.setattr(apple_music, "urlopen", lambda *a, **k: io.BytesIO(pagina(url)))
    recibidas, nombres, totales = [], [], []
    assert parse_source(url + "?l=es&at=123").url == url
    tracks = fetch_tracks(url, on_track=recibidas.append, on_name=nombres.append, on_verified=totales.append)
    assert tracks == recibidas and nombres == ["Mi lista"] and totales == [2]
    assert tracks[0].album == ("Mi lista" if url == ALBUM else "Disco")
    assert tracks[0].artist == "Ana" and tracks[0].duration_s == 184
    ruta = tmp_path / "lista.csv"
    to_csv(tracks, ruta)
    _, copia = from_csv(ruta)
    assert claves_unicas(copia) == ["am:987", "am:987#2"]
    assert not copia[0].spotify_id


@pytest.mark.parametrize("url", [ALBUM + "?i=987", ALBUM.replace("/album/", "/song/"),
                                  PLAYLIST.replace(".com/", ".com.example/"), ALBUM.replace("123", "abc")])
def test_rechaza_otras_paginas(url):
    assert parse_source(url) is None


@pytest.mark.parametrize("html", [pagina(ALBUM, 3), pagina(PLAYLIST), b"<html></html>"])
def test_no_emite_filas_incompletas(monkeypatch, html):
    monkeypatch.setattr(apple_music, "urlopen", lambda *a, **k: io.BytesIO(html))
    recibidas = []
    with pytest.raises(SourceError):
        fetch_tracks(ALBUM, on_track=recibidas.append, on_verified=recibidas.append)
    assert not recibidas


def test_cancelacion(monkeypatch):
    monkeypatch.setattr(apple_music, "urlopen", lambda *a, **k: pytest.fail("Se accedió a la red"))
    evento = threading.Event()
    evento.set()
    assert fetch_tracks(PLAYLIST, cancel=evento) == []


def test_consola(monkeypatch, tmp_path):
    monkeypatch.setattr(apple_music, "urlopen", lambda *a, **k: io.BytesIO(pagina(PLAYLIST)))

    def buscar(self, track, **kw):
        track.youtube_url, track.status = "https://youtu.be/abcdefghijk", Status.OK

    monkeypatch.setattr(cli.YouTubeMatcher, "match", buscar)
    monkeypatch.setattr(cli.YouTubeMatcher, "save_cache", lambda self: None)
    assert cli.main([PLAYLIST, "--no-clipboard", "-o", str(tmp_path)]) == 0
    assert next(tmp_path.glob("*.txt")).read_text(encoding="utf-8").count("abcdefghijk") == 2
