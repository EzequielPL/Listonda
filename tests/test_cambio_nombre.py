"""De «Spotify to You-rl» (paquete spotyurl) a Listonda: nadie pierde sus datos."""

import json
import subprocess
import sys

import pytest

from listonda import manifiesto, paths


@pytest.fixture
def base(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "platform", "linux")
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path))
    return tmp_path


def test_copia_los_datos_antiguos_una_sola_vez(base):
    vieja = base / "spotyurl"
    vieja.mkdir()
    (vieja / "search_cache.json").write_text('{"a": 1}', encoding="utf-8")
    assert paths.app_data_dir() == base / "listonda"
    assert paths.cache_path().read_text(encoding="utf-8") == '{"a": 1}'
    assert (vieja / "search_cache.json").exists()             # la versión anterior sigue funcionando
    paths.cache_path().write_text('{"b": 2}', encoding="utf-8")
    assert paths.app_data_dir() and paths.cache_path().read_text(encoding="utf-8") == '{"b": 2}'
    assert sorted(p.name for p in base.iterdir()) == ["listonda", "spotyurl"]


def test_si_falla_la_copia_la_app_arranca_igual(base, monkeypatch):
    (base / "spotyurl").mkdir()

    def falla(*a, **k):
        raise PermissionError("en uso")
    monkeypatch.setattr(paths.shutil, "copytree", falla)
    assert paths.app_data_dir().is_dir() and not list(paths.app_data_dir().iterdir())


def test_reconoce_las_carpetas_ya_descargadas(tmp_path):
    datos = {"origen": "u", "nombre": "L", "canciones": {"sp:1": {"archivo": "01 - a.mp3"}}}
    antiguo = tmp_path / ".spotyurl.json"
    antiguo.write_text(json.dumps(datos), encoding="utf-8")
    leido = manifiesto.leer_manifiesto(tmp_path)
    assert leido["origen"] == "u" and "sp:1" in leido["canciones"]
    manifiesto.guardar_manifiesto(tmp_path, leido)
    assert not antiguo.exists() and (tmp_path / ".listonda.json").exists()
    assert "sp:1" in manifiesto.leer_manifiesto(tmp_path)["canciones"]


def test_trae_los_ajustes_una_sola_vez(app, tmp_path):
    from PySide6.QtCore import QByteArray, QSettings

    from listonda.gui.ajustes import Ajustes, traer_ajustes

    def ini(nombre):
        return QSettings(str(tmp_path / nombre), QSettings.IniFormat)
    viejos = Ajustes(ini("viejos.ini"))
    viejos["theme"], viejos["n_results"] = "light", 9
    viejos.set_bytes("ui/geometry", QByteArray(b"xyz"))
    viejos.agregar_reciente("https://x", "Lista", "C:/Música/Lista")
    nuevos = ini("nuevos.ini")
    traer_ajustes(nuevos, viejos._s)
    a = Ajustes(nuevos)
    assert (a["theme"], a["n_results"]) == ("light", 9) and a.recientes() == viejos.recientes()
    assert a.get_bytes("ui/geometry") == QByteArray(b"xyz")
    a["theme"] = "dark"
    traer_ajustes(nuevos, viejos._s)
    assert a["theme"] == "dark"


def test_el_paquete_antiguo_es_un_alias():
    pytest.importorskip("PySide6")
    codigo = """
import spotyurl, spotyurl.paths, listonda.paths, listonda.youtube
from spotyurl import youtube, download
from spotyurl.gui import ajustes
import listonda.gui.ajustes as real
assert spotyurl.paths is listonda.paths and youtube is listonda.youtube and ajustes is real
assert listonda.paths.__spec__.name == listonda.paths.__name__ == "listonda.paths"
assert spotyurl.__version__ == listonda.__version__
try:
    import spotyurl.no_existe
except ModuleNotFoundError:
    pass
else:
    raise SystemExit(3)
"""
    assert subprocess.run([sys.executable, "-c", codigo], cwd=paths.CARPETA_PROYECTO).returncode == 0


def test_los_ajustes_por_defecto_de_las_pruebas_no_son_los_reales(app):
    """QSettings(org, app) ignora setDefaultFormat() y escribiría en el registro del usuario."""
    import os

    from listonda.gui.ajustes import almacen

    for nombre in (("Listonda", "Listonda"), ("spotyurl", "Spotify to You-rl")):
        archivo = os.path.normcase(os.path.abspath(almacen(*nombre).fileName()))
        assert archivo.startswith(os.path.normcase(os.path.abspath(os.environ["APPDATA"])))
