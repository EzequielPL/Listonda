"""Ciclo de vida de Qt compartido por las pruebas gráficas."""

import os

import pytest


@pytest.fixture(scope="session")
def app():
    pytest.importorskip("PySide6")
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    from PySide6.QtWidgets import QApplication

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
