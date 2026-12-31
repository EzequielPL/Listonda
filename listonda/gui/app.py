"""Punto de entrada de la interfaz gráfica."""

import sys

from PySide6.QtCore import QLibraryInfo, QTranslator
from PySide6.QtGui import QIcon
from PySide6.QtWidgets import QApplication

from .. import __version__
from .ajustes import Ajustes
from .constantes import ICON_PATH
from .tema import aplicar_tema, tamano_valido
from .ventana import MainWindow


def traducir_qt(app: QApplication) -> bool:
    """Textos propios de Qt en español (Sí/No, Aceptar, el menú de copiar y pegar), sea cual sea el idioma del sistema."""
    traductor = QTranslator(app)
    return (traductor.load("qtbase_es", QLibraryInfo.path(QLibraryInfo.TranslationsPath))
            and app.installTranslator(traductor))


def main() -> int:
    if sys.platform == "win32":
        # Sin esto, Windows agrupa la ventana bajo python.exe y muestra su icono en la barra de tareas
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("Listonda.Listonda")
    app = QApplication(sys.argv)
    app.setApplicationName("Listonda")
    app.setApplicationVersion(__version__)
    app.setWindowIcon(QIcon(str(ICON_PATH)))
    app.setStyle("Fusion")
    traducir_qt(app)
    ajustes = Ajustes()
    ancho = app.primaryScreen().availableGeometry().width()
    aplicar_tema(app, ajustes["theme"], tamano_valido(ajustes["text_size"], ancho))
    win = MainWindow()
    win.show()
    return app.exec()
