"""Comportamiento dependiente del sistema operativo (Windows / macOS / Linux)."""

import os
import sys
from pathlib import Path

import pytest

from listonda import paths


@pytest.fixture
def home(tmp_path, monkeypatch):
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: tmp_path))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    return tmp_path


def test_app_data_dir_macos(home, monkeypatch):
    monkeypatch.setattr(sys, "platform", "darwin")
    assert paths.app_data_dir() == home / "Library" / "Application Support" / "listonda"


def test_app_data_dir_windows(home, monkeypatch):
    monkeypatch.setattr(sys, "platform", "win32")
    monkeypatch.setenv("APPDATA", str(home / "AppData" / "Roaming"))
    assert paths.app_data_dir() == home / "AppData" / "Roaming" / "listonda"


def test_app_data_dir_linux(home, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert paths.app_data_dir() == home / ".config" / "listonda"
    assert paths.app_data_dir().is_dir()


# ── UI: se construye sin pantalla (QT_QPA_PLATFORM=offscreen) ────────────────

@pytest.mark.usefixtures("limpiar_ventanas")
def test_ventana_principal_se_construye(app, tmp_path):
    from PySide6.QtCore import QSettings
    from PySide6.QtGui import QIcon

    from listonda import gui

    gui.aplicar_tema(app, "dark")
    w = gui.MainWindow(gui.Ajustes(QSettings(str(tmp_path / "ajustes.ini"), QSettings.IniFormat)))
    assert not QIcon(str(gui.ICON_PATH)).isNull()
    w.url.setText("https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M")
    assert w.btn_convertir.isEnabled()
    w.close()


@pytest.mark.usefixtures("limpiar_ventanas")
def test_dialogo_ajustes_se_construye(tmp_path):
    from PySide6.QtCore import QSettings

    from listonda import gui

    ajustes = gui.Ajustes(QSettings(str(tmp_path / "ajustes.ini"), QSettings.IniFormat))
    d = gui.DialogoAjustes(ajustes)
    assert d.carpeta.text() == gui.DEFAULTS["out_dir"]
    d.close()


# ── Rutas del proyecto y migración de ajustes ────────────────────────────────

def test_icono_existe():
    from listonda.gui.constantes import ICON_PATH

    assert ICON_PATH.is_file()


def test_carpeta_proyecto():
    assert (paths.CARPETA_PROYECTO / "pyproject.toml").is_file()
    assert paths.CARPETA_ENLACES == paths.CARPETA_PROYECTO / "enlaces"


def test_cache_path(home, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    assert paths.cache_path() == home / ".config" / "listonda" / "search_cache.json"


def test_migracion_out_dir(tmp_path):
    pytest.importorskip("PySide6")
    from PySide6.QtCore import QSettings

    from listonda.gui.ajustes import DEFAULTS, Ajustes

    a = Ajustes(QSettings(str(tmp_path / "ajustes.ini"), QSettings.IniFormat))
    assert DEFAULTS["out_dir"] == str(paths.CARPETA_ENLACES)
    assert a["out_dir"] == DEFAULTS["out_dir"]                  # sin valor guardado
    a["out_dir"] = str(paths.CARPETA_PROYECTO)                   # default antiguo
    assert a["out_dir"] == DEFAULTS["out_dir"]
    a["out_dir"] = str(paths.CARPETA_PROYECTO / "sub" / "..")    # misma carpeta escrita de otra forma
    assert a["out_dir"] == DEFAULTS["out_dir"]
    a["out_dir"] = str(tmp_path)                                 # elegida por el usuario: se respeta
    assert a["out_dir"] == str(tmp_path)


# ── Versión portable ─────────────────────────────────────────────────────────

def test_enlaces_en_documentos_en_la_portable():
    pytest.importorskip("PySide6")
    from listonda.gui.ajustes import carpeta_enlaces

    assert paths.PORTABLE is False and carpeta_enlaces() == str(paths.CARPETA_ENLACES)
    portable = Path(carpeta_enlaces(portable=True))
    assert portable.name == "Listonda" and paths.CARPETA_PROYECTO not in portable.parents


def test_navegador_del_sistema_si_falta_chromium():
    from playwright.sync_api import Error

    from listonda.spotify import SpotifyError, _abrir_navegador

    class Playwright:
        def __init__(self, fallos):
            self.chromium, self.fallos, self.canales = self, fallos, []

        def launch(self, headless, channel):
            self.canales.append(channel)
            if channel in self.fallos:
                raise Error(self.fallos[channel])
            return "navegador"

    falta = {None: "Executable doesn't exist at C:/x.exe", "msedge": "Chromium distribution 'msedge' is not found at C:/e.exe",
             "chrome": "Chromium distribution 'chrome' is not found at C:/c.exe"}
    for fallos, canales in (({}, [None]), ({None: falta[None]}, [None, "msedge"])):
        p = Playwright(fallos)
        assert _abrir_navegador(p, True) == "navegador" and p.canales == canales
    with pytest.raises(SpotifyError, match="Microsoft Edge"):
        _abrir_navegador(Playwright(falta), True)
    p = Playwright({None: "Target closed"})   # otro fallo: no se prueba con más navegadores
    with pytest.raises(Error, match="Target closed"):
        _abrir_navegador(p, True)
    assert p.canales == [None]


# ── Integración con red (Spotify real). Solo si LISTONDA_NETWORK=1 ───────────

@pytest.mark.skipif(os.environ.get("LISTONDA_NETWORK") != "1", reason="requiere red: LISTONDA_NETWORK=1")
def test_extraccion_real_de_album():
    from listonda.spotify import fetch_tracks

    tracks = fetch_tracks("https://open.spotify.com/album/4aawyAB9vmqN3uQ7FjRGTy")
    assert len(tracks) == 18
    assert all(t.title and t.artists and t.duration_s for t in tracks)


def test_music_dir_usa_musica(home):
    (home / "Music").mkdir()
    (home / "Desktop").mkdir()
    assert paths.music_dir() == home / "Music"


def test_music_dir_sin_musica_usa_escritorio(home):
    (home / "Desktop").mkdir()
    assert paths.music_dir() == home / "Desktop"
    (home / "Desktop").rmdir()
    assert paths.music_dir() == home
