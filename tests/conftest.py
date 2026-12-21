"""Ciclo de vida de Qt compartido por las pruebas gráficas."""

import os
import tempfile

import pytest

# Antes de importar listonda (gui.constantes calcula la ruta de la caché al importarse):
# las pruebas no leen ni crean la carpeta de datos real del usuario
_DATOS = tempfile.TemporaryDirectory(prefix="listonda-tests-")
os.environ["APPDATA"] = os.environ["XDG_CONFIG_HOME"] = _DATOS.name


@pytest.fixture(scope="session")
def app():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtCore import QSettings
    from PySide6.QtWidgets import QApplication

    # Un Ajustes() sin argumentos tampoco toca los ajustes reales (registro de Windows, plist)
    QSettings.setDefaultFormat(QSettings.IniFormat)
    QSettings.setPath(QSettings.IniFormat, QSettings.UserScope, _DATOS.name)
    existente = QApplication.instance()
    aplicacion = existente or QApplication([])
    yield aplicacion
    if existente is None:
        aplicacion.shutdown()


@pytest.fixture
def limpiar_ventanas(app):
    """Sin app.exec(), Qt necesita que se procesen las eliminaciones pendientes."""
    from PySide6.QtCore import QEvent

    previas = set(app.topLevelWidgets())
    yield
    for widget in app.topLevelWidgets():
        if widget not in previas and widget.parent() is None:
            widget.deleteLater()
    app.sendPostedEvents(None, QEvent.DeferredDelete)
