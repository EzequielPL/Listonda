"""Actualización desde la ventana hasta los archivos, sin servicios externos."""

import os
from pathlib import Path
from unittest.mock import Mock

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings  # noqa: E402

from spotyurl import download, youtube  # noqa: E402
from spotyurl.gui import Ajustes, MainWindow, workers  # noqa: E402
from spotyurl.models import Status, Track  # noqa: E402
from spotyurl.spotify import SpotifyError  # noqa: E402

ORIGEN = "https://open.spotify.com/playlist/abc"


def enlace(letra):
    return "https://www.youtube.com/watch?v=" + letra * 11


def archivos(carpeta):
    return {p.relative_to(carpeta): p.read_bytes() for p in carpeta.rglob("*") if p.is_file()}


@pytest.mark.parametrize("caso", ["completa", "incompleta", "total_incorrecto", "sin_id", "apple"])
@pytest.mark.usefixtures("limpiar_ventanas")
def test_actualizar_descarga_desde_ventana(tmp_path, monkeypatch, caso, app):
    ajustes = Ajustes(QSettings(str(tmp_path / "prueba.ini"), QSettings.IniFormat))
    ajustes["out_dir"] = str(tmp_path / "enlaces")
    ajustes["use_cache"] = False
    carpeta = tmp_path / "Lista"
    descargas = []
    origen = "https://music.apple.com/do/playlist/lista/pl.u-ABC" if caso == "apple" else ORIGEN
    prefijo = "am" if caso == "apple" else "sp"

    def tema(i):
        if caso == "apple":
            return Track(i, ["Grupo"], apple_music_id=i)
        return Track(i, ["Grupo"], spotify_id=i)

    def descargar(url, opts, cancel):
        descargas.append(url)
        ruta = Path(opts["outtmpl"].replace("%(ext)s", "mp3"))
        ruta.write_bytes(url.encode())
        return {"requested_downloads": [{"filepath": str(ruta)}]}

    monkeypatch.setattr(download, "_descargar_una", descargar)
    monkeypatch.setattr(download, "_leer_url", Mock(side_effect=OSError("sin red")))
    monkeypatch.setattr(download, "ffmpeg_path", lambda: None)
    inicial = [tema(i) for i in "ABC"]
    for track in inicial:
        track.youtube_url = enlace(track.title)
    assert len(download.download_tracks(inicial, carpeta, origen=origen).ok) == 3
    antes = archivos(carpeta)
    descargas.clear()

    def extraer(url, cfg, *, on_track, on_name, on_verified, **kwargs):
        assert url == origen and cfg.exigir_total
        on_name("Lista")
        tracks = [tema(i) for i in "CAD"]
        on_track(tracks[0])
        if caso == "incompleta":
            raise SpotifyError("Lectura incompleta")
        if caso == "sin_id":
            tracks[-1].spotify_id = ""
        on_verified(4 if caso == "total_incorrecto" else len(tracks))
        return tracks

    def buscar(self, track, *args, **kwargs):
        track.youtube_url, track.status = enlace(track.title), Status.OK

    monkeypatch.setattr(workers, "fetch_tracks", extraer)
    monkeypatch.setattr(youtube.YouTubeMatcher, "match", buscar)
    ventana = MainWindow(ajustes)
    errores = []
    monkeypatch.setattr(ventana, "_confirmar_actualizacion", lambda *args: True)
    monkeypatch.setattr(ventana, "_on_error", errores.append)
    try:
        ventana._actualizar_descarga(carpeta)
        conversion = ventana.worker
        assert conversion.wait(5000)
        app.processEvents()  # finished inicia la descarga solo si la lectura fue válida
        if caso not in ("completa", "apple"):
            if caso == "incompleta":
                assert errores == ["Lectura incompleta"] and not ventana.model.tracks
            else:
                assert len(errores) == 1 and "Quitadas" in errores[0]
            assert ventana.worker is None
            assert not descargas and archivos(carpeta) == antes
            assert not (tmp_path / "enlaces").exists()
            return

        assert conversion.reutilizadas == 2 and ventana.total_verificado == 3
        descarga = ventana.worker
        assert isinstance(descarga, workers.DownloadWorker)
        assert descarga.wait(5000)
        app.processEvents()
        assert ventana.worker is None and not errores
        assert descargas == [enlace("D")]
        quitada = Path("02 - Grupo - B.mp3")
        assert (carpeta / "Quitadas" / quitada).read_bytes() == antes[quitada]
        temas = download.leer_manifiesto(carpeta)["canciones"]
        assert set(temas) == {f"{prefijo}:{i}" for i in "CAD"}
        nombres = [f"{n:02d} - Grupo - {i}.mp3" for n, i in enumerate("CAD", 1)]
        for i, nombre in zip("CAD", nombres):
            assert temas[f"{prefijo}:{i}"]["archivo"] == nombre
            # El etiquetado ID3 añade metadatos al principio del archivo.
            assert (carpeta / nombre).read_bytes().endswith(enlace(i).encode())
        lista = (carpeta / "Lista.m3u8").read_text(encoding="utf-8")
        assert [linea for linea in lista.splitlines() if linea.endswith(".mp3")] == nombres
    finally:
        if ventana.worker is not None:
            ventana.worker.cancel.set()
            ventana.worker.wait()
            app.processEvents()
        ventana.close()
