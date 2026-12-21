"""Importación de playlists de YouTube. Sin red: se sustituye la llamada a yt-dlp."""

import threading

import pytest

from listonda import youtube_playlist
from listonda.export import from_csv, to_csv
from listonda.manifiesto import aplicar_manifiesto, clave_track
from listonda.models import SourceError, Status, Track
from listonda.sources import fetch_tracks, parse_source
from listonda.spotify import ScrapeConfig
from listonda.youtube_playlist import separar_titulo

ID = "PLMC9KNkIncKtPzgY-5rmhvj7fax8fdxoj"
URL = f"https://www.youtube.com/playlist?list={ID}"


def _video(vid, titulo="Ana - Uno (Official Video)", canal="Ana", duracion=200.4):
    return {"id": vid * 11, "title": titulo, "channel": canal, "duration": duracion}


@pytest.fixture
def lista(monkeypatch):
    info = {"title": "Mi lista", "playlist_count": 2, "entries": [_video("a"), _video("b", "Dos", "Beto - Topic")]}
    monkeypatch.setattr(youtube_playlist, "_abrir", lambda url, timeout: info)
    return info


@pytest.mark.parametrize("url", [
    URL, f"https://music.youtube.com/playlist?list={ID}&si=x", f"https://youtu.be/dQw4w9WgXcQ?list={ID}",
    f"https://www.youtube.com/watch?v=dQw4w9WgXcQ&list={ID}&index=2",
])
def test_enlaces_validos(url):
    src = parse_source(url)
    assert (src.provider, src.kind, src.url) == ("YouTube", "playlist", URL)


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ",                       # un vídeo suelto
    "https://www.youtube.com/playlist?list=RDdQw4w9WgXcQ",               # mezcla sin su vídeo: YouTube no la abre
    "https://www.youtube.com/playlist?list=WL", "https://www.youtube.com/playlist?list=LL",
    f"https://ejemplo.com/playlist?list={ID}", f"https://youtube.com.ejemplo.com/playlist?list={ID}", "hola",
])
def test_enlaces_no_importables(url):
    assert parse_source(url) is None


@pytest.mark.parametrize("url", [
    "https://www.youtube.com/watch?v=K5KAc5CoCuk&list=RDK5KAc5CoCuk&start_radio=1",
    "https://youtu.be/K5KAc5CoCuk?list=RDK5KAc5CoCuk", "https://music.youtube.com/watch?v=K5KAc5CoCuk&list=RDK5KAc5CoCuk",
])
def test_enlaces_de_mezclas(url):
    src = parse_source(url)
    assert (src.kind, src.url) == ("mezcla", "https://www.youtube.com/watch?v=K5KAc5CoCuk&list=RDK5KAc5CoCuk")
    assert parse_source(src.url) == src   # es la que se guarda en Recientes y en la carpeta


MEZCLA = "https://www.youtube.com/watch?v=K5KAc5CoCuk&list=RDK5KAc5CoCuk"


def test_mezcla_sin_fin_se_corta_y_no_repite(lista):
    import itertools

    lista["playlist_count"] = None
    lista["entries"] = ({**_video("a"), "id": f"{n // 2:011d}"} for n in itertools.count())   # cada una, dos veces
    totales = []
    tracks = fetch_tracks(MEZCLA, on_verified=totales.append)
    assert len(tracks) == len({t.youtube_id for t in tracks}) == youtube_playlist.MAX_MEZCLA
    assert totales == []   # nunca sirve para mover canciones a «Quitadas»
    lista["entries"] = itertools.cycle([_video("a"), _video("b")])   # da vueltas a las mismas
    assert len(fetch_tracks(MEZCLA)) == 2
    lista["entries"] = [_video("a")]
    with pytest.raises(SourceError, match="Quitadas"):
        fetch_tracks(MEZCLA, ScrapeConfig(exigir_total=True))


def test_importa_con_los_enlaces_puestos(lista):
    nombres, recibidas, totales = [], [], []
    tracks = fetch_tracks(URL, on_name=nombres.append, on_track=recibidas.append, on_verified=totales.append)
    assert nombres == ["Mi lista"] and totales == [2] and tracks == recibidas
    uno, dos = tracks
    assert (uno.title, uno.artists, uno.duration_s) == ("Uno", ["Ana"], 200)
    assert uno.youtube_url == "https://www.youtube.com/watch?v=" + "a" * 11
    assert uno.status == Status.OK and uno.source_id == "a" * 11 and uno.album == ""
    assert (dos.title, dos.artists) == ("Dos", ["Beto"])


def test_album_de_youtube_music(lista):
    lista["title"] = "Album - Disco"
    tracks = fetch_tracks("https://music.youtube.com/playlist?list=OLAK5uy_" + "x" * 33)
    assert {t.album for t in tracks} == {"Disco"}


def test_videos_no_disponibles_impiden_mover_quitadas(lista):
    lista["entries"].append(_video("c", "[Private video]", None, None))
    lista["playlist_count"] = 3
    totales, log = [], []
    assert len(fetch_tracks(URL, on_verified=totales.append, on_log=log.append)) == 2
    assert totales == [] and any("1 vídeos privados" in m for m in log)
    with pytest.raises(SourceError, match="Quitadas"):
        fetch_tracks(URL, ScrapeConfig(exigir_total=True))


def test_errores_y_cancelacion(lista, monkeypatch):
    cancel = threading.Event()
    assert fetch_tracks(URL, cancel=cancel, on_track=lambda _t: cancel.set()) == []
    lista["entries"] = []
    with pytest.raises(SourceError, match="no tiene vídeos"):
        fetch_tracks(URL)

    def falla(url, timeout):
        raise RuntimeError("HTTP Error 400")
    monkeypatch.setattr(youtube_playlist, "_abrir", falla)
    with pytest.raises(SourceError, match="no mostró la lista"):
        fetch_tracks(URL)


@pytest.mark.parametrize("titulo, canal, esperado", [
    ("ROSÉ & Bruno Mars - APT. (Official Music Video)", "ROSÉ", ("APT.", ["ROSÉ & Bruno Mars"])),
    ("BELLAKEO (Video Oficial) - Peso Pluma, Anitta", "Peso Pluma", ("BELLAKEO", ["Peso Pluma", "Anitta"])),
    ("Passenger | Let Her Go (Official Video)", "Passenger", ("Let Her Go", ["Passenger"])),
    ("MIRA - Ladida | Lyric Video", "MIRA", ("Ladida", ["MIRA"])),
    ("Adele - Hello (Live)", "AdeleVEVO", ("Hello (Live)", ["Adele"])),
    ("Creep (Official Live Video)", "Radiohead", ("Creep (Official Live Video)", ["Radiohead"])),
    ("Hello", "AdeleVEVO", ("Hello", ["Adele"])),
    ("(Official Video)", "", ("(Official Video)", [])),
])
def test_separar_titulo(titulo, canal, esperado):
    assert separar_titulo(titulo, canal) == esperado


def test_la_clave_no_cambia_al_elegir_otra_version(tmp_path):
    t = Track("Uno", ["Ana"], youtube_id="a" * 11, youtube_url="https://www.youtube.com/watch?v=" + "z" * 11,
              status=Status.MANUAL)
    assert clave_track(t) == "yt:" + "a" * 11
    to_csv([t], tmp_path / "l.csv")
    assert clave_track(from_csv(tmp_path / "l.csv")[1][0]) == clave_track(t)
    nueva = Track("Uno", ["Ana"], youtube_id="a" * 11, youtube_url="original", status=Status.OK)
    aplicar_manifiesto([nueva], {"canciones": {clave_track(t): {"youtube_url": t.youtube_url, "manual": True}}})
    assert (nueva.youtube_url, nueva.status) == (t.youtube_url, Status.MANUAL)
