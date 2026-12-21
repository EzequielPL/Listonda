"""Funciones del núcleo que usan la GUI y la versión web (sin PySide6, sin red)."""

import subprocess
import sys
from pathlib import Path

import pytest

from listonda import download
from listonda.download import calcular_eta, download_tracks, texto_restante
from listonda.export import ruta_autoguardado
from listonda.manifiesto import contar_quitadas
from listonda.models import Track
from listonda.youtube import url_youtube, youtube_id


def _t(title, sid=""):
    return Track(title=title, artists=["A"], spotify_id=sid, youtube_url=f"https://www.youtube.com/watch?v={title}")


@pytest.fixture
def descargas(monkeypatch):
    """Sin red ni ffmpeg: cada descarga crea un .mp3 vacío."""
    monkeypatch.setattr(download, "ffmpeg_path", lambda: None)
    monkeypatch.setattr(download, "_leer_url", lambda url: (_ for _ in ()).throw(OSError("sin red")))

    def descargar(url, opts, cancel):
        ruta = Path(opts["outtmpl"].replace("%%", "%").replace("%(ext)s", "mp3"))
        ruta.write_bytes(b"")
        return {"requested_downloads": [{"filepath": str(ruta)}]}

    monkeypatch.setattr(download, "_descargar_una", descargar)


# ── youtube_id / url_youtube ────────────────────────────────────────────────

@pytest.mark.parametrize("texto", [
    "https://www.youtube.com/watch?v=dQw4w9WgXcQ",
    "youtube.com/watch?feature=share&v=dQw4w9WgXcQ&t=10",
    "https://youtu.be/dQw4w9WgXcQ?si=abc",
    "https://m.youtube.com/shorts/dQw4w9WgXcQ",
    "  mira esto: https://music.youtube.com/watch?v=dQw4w9WgXcQ&list=RD  ",
])
def test_youtube_id(texto):
    assert youtube_id(texto) == "dQw4w9WgXcQ"


@pytest.mark.parametrize("texto", ["", "hola", "https://vimeo.com/123", "https://youtube.com/watch?v=corto",
                                   "https://open.spotify.com/track/abc"])
def test_youtube_id_no_es_enlace(texto):
    assert youtube_id(texto) is None


def test_url_youtube():
    assert url_youtube("dQw4w9WgXcQ") == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    assert url_youtube(youtube_id("https://youtu.be/dQw4w9WgXcQ")) == "https://www.youtube.com/watch?v=dQw4w9WgXcQ"


# ── ruta_autoguardado ───────────────────────────────────────────────────────

def test_ruta_autoguardado(tmp_path):
    primera = ruta_autoguardado(tmp_path, "Mi lista: 2024")
    assert primera.parent == tmp_path and primera.suffix == ".txt"
    primera.write_text("x", encoding="utf-8")
    assert ruta_autoguardado(tmp_path, "Mi lista: 2024") == primera   # se sobrescribe
    sin_nombre = ruta_autoguardado(str(tmp_path), "")
    assert sin_nombre.name.startswith("youtube_links_") and not sin_nombre.exists()


# ── contar_quitadas ─────────────────────────────────────────────────────────

def test_contar_quitadas(tmp_path, descargas):
    b, c, d = _t("B", "id1"), _t("C", "id2"), _t("D", "id3")
    assert contar_quitadas(tmp_path, [b]) == 0   # sin manifiesto
    download_tracks([b, c, d], tmp_path)
    assert contar_quitadas(tmp_path, [b, c, d]) == 0
    assert contar_quitadas(tmp_path, [b]) == 2
    (tmp_path / "02 - A - C.mp3").unlink()   # sin archivo ya no cuenta
    assert contar_quitadas(tmp_path, [b]) == 1


# ── DownloadResult.m3u8 ─────────────────────────────────────────────────────

def test_resultado_trae_ruta_m3u8(tmp_path, descargas):
    r = download_tracks([_t("B", "id1")], tmp_path / "L", album="Mi: lista")
    assert r.m3u8 is not None and r.m3u8.exists() and r.m3u8.parent == tmp_path / "L"
    assert r.m3u8.suffix == ".m3u8"
    assert download_tracks([_t("B", "id1")], tmp_path / "otra", lista_m3u=False).m3u8 is None
    assert download_tracks([], tmp_path / "vacia").m3u8 is None


# ── Tiempo restante ─────────────────────────────────────────────────────────

def test_calcular_eta():
    assert calcular_eta([], 10, 0) is None
    assert calcular_eta([10.0, 20.0], 10, 2) == 120.0            # media 15 × 8 que faltan
    assert calcular_eta([10.0, 20.0], 10, 2, en_curso=5.0) == 115.0
    assert calcular_eta([10.0], 10, 2, en_curso=60.0) == 70.0    # lo en curso resta como mucho una media
    assert calcular_eta([10.0], 3, 3, en_curso=4.0) == 0.0        # nunca negativo


def test_texto_restante_en_el_nucleo():
    assert texto_restante(10) == "queda menos de 1 min"
    assert texto_restante(130) == "quedan ~2 min"
    assert texto_restante(3720) == "quedan ~1 h 02 min"


# ── El núcleo no importa PySide6 ────────────────────────────────────────────

def test_nucleo_sin_pyside6():
    codigo = ("import sys; import listonda.youtube, listonda.export, listonda.manifiesto, listonda.download, "
              "listonda.spotify, listonda.cli; "
              "assert not any(m.split('.')[0] in ('PySide6', 'pyperclip') for m in sys.modules), "
              "[m for m in sys.modules if m.startswith(('PySide6', 'pyperclip'))]")
    subprocess.run([sys.executable, "-c", codigo], check=True, cwd=Path(__file__).resolve().parent.parent)
