"""La onda de Listonda: la lista vista como una onda de sonido, una barra por canción."""

import math

from PySide6.QtCore import QEvent, QRectF, QSize, Qt, Signal
from PySide6.QtGui import QColor, QLinearGradient, QPainter, QPen
from PySide6.QtWidgets import QSizePolicy, QToolTip, QWidget

from ..download import ESTADO_COLA, ESTADO_ERROR, ESTADO_EXISTE, ESTADO_OK
from ..models import Status
from .constantes import ETIQUETA_ESTADO
from .modelo import TrackTableModel
from .tema import paleta

PASO_MIN = 5.0   # px por barra: si no caben todas, cada barra agrupa varias canciones
GROSOR_MIN, GROSOR_MAX, PUNTO = 2.5, 12.0, 6.0

# Colores posibles de una barra; al agrupar canciones manda la que más atención pide
CLAVES = ("st_failed", "st_doubtful", "accent", "handle", "st_manual", "st_ok")
_CLAVE_ESTADO = {
    Status.FAILED: "st_failed", Status.DOUBTFUL: "st_doubtful", Status.SEARCHING: "accent",
    Status.PENDING: "handle", Status.MANUAL: "st_manual", Status.OK: "st_ok",
}
_CLAVE_AUDIO = {ESTADO_COLA: "handle", ESTADO_ERROR: "st_failed", ESTADO_OK: "st_ok", ESTADO_EXISTE: "st_ok"}


def alturas(duraciones: list[int | None]) -> list[float]:
    """Altura (0–1) de cada canción según su duración dentro de la lista; sin duración, media."""
    conocidas = [d for d in duraciones if d]
    if not conocidas or min(conocidas) == max(conocidas):
        return [0.6] * len(duraciones)
    menor, mayor = min(conocidas), max(conocidas)
    return [0.3 + 0.7 * (d - menor) / (mayor - menor) if d else 0.6 for d in duraciones]


class Onda(QWidget):
    """
    Resumen de la lista: la altura es la duración y el color, el estado. Para no depender
    solo del color, las dudosas van huecas y las que no tienen enlace dejan un hueco con un
    punto en la onda. Pulsar una barra va a la canción (con el teclado, desde la tabla).
    """

    fila_pulsada = Signal(int)

    def __init__(self, modelo: TrackTableModel, parent=None):
        super().__init__(parent)
        self.modelo = modelo
        self.setFixedHeight(36)
        self.setCursor(Qt.PointingHandCursor)
        self.setAccessibleName("Resumen de la lista en forma de onda")
        for sig in (modelo.dataChanged, modelo.rowsInserted, modelo.rowsRemoved, modelo.modelReset):
            sig.connect(self._repintar)

    def _repintar(self, *_):
        self.update()

    def _reparto(self) -> tuple[int, float]:
        """(número de barras, px por barra): siempre ocupan todo el ancho."""
        n = len(self.modelo.tracks)
        if not n:
            return 0, 0.0
        barras = min(n, max(1, int(self.width() / PASO_MIN)))
        return barras, self.width() / barras

    def _tramo(self, barra: int, barras: int) -> range:
        """Filas que resume una barra."""
        n = len(self.modelo.tracks)
        return range(barra * n // barras, (barra + 1) * n // barras)

    def clave(self, fila: int) -> str:
        """Color (clave de la paleta) de una canción; durante la descarga, según su audio."""
        if fila in self.modelo.audio:
            return _CLAVE_AUDIO.get(self.modelo.audio[fila][0], "accent")
        return _CLAVE_ESTADO[self.modelo.tracks[fila].status]

    def _principal(self, tramo: range) -> int:
        """La fila que da color a la barra: la que más atención pide."""
        return min(tramo, key=lambda i: CLAVES.index(self.clave(i)))

    def fila_en(self, x: float) -> int | None:
        barras, paso = self._reparto()
        if not barras or not 0 <= x < barras * paso:
            return None
        return self._principal(self._tramo(min(int(x / paso), barras - 1), barras))

    def paintEvent(self, _event):
        barras, paso = self._reparto()
        if not barras:
            return
        colores = {c: QColor(paleta()[c]) for c in CLAVES}
        altos = alturas([t.duration_s for t in self.modelo.tracks])
        ancho, medio = min(GROSOR_MAX, max(GROSOR_MIN, paso * 0.5)), self.height() / 2
        salto = (self.width() - ancho) / max(1, barras - 1)   # la última barra acaba justo en el borde
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        for b in range(barras):
            tramo = self._tramo(b, barras)
            alto = max(ancho, sum(altos[i] for i in tramo) / len(tramo) * self.height())
            clave = self.clave(self._principal(tramo))
            if clave == "st_failed":
                alto = min(ancho, PUNTO)
            grosor = min(ancho, alto)
            barra = QRectF(b * salto + (ancho - grosor) / 2, medio - alto / 2, grosor, alto)
            if clave == "st_doubtful" and ancho >= 5:   # más fina no cabe el hueco: queda el color
                p.setPen(QPen(colores[clave], 1.5))
                p.setBrush(Qt.NoBrush)
                barra.adjust(0.75, 0.75, -0.75, -0.75)
            else:
                p.setPen(Qt.NoPen)
                p.setBrush(colores[clave])
            p.drawRoundedRect(barra, barra.width() / 2, barra.width() / 2)

    def event(self, e):
        if e.type() == QEvent.ToolTip:
            i = self.fila_en(e.pos().x())
            if i is None:
                QToolTip.hideText()
            else:
                t = self.modelo.tracks[i]
                QToolTip.showText(e.globalPos(), f"{i + 1} · {t.label} · {ETIQUETA_ESTADO[t.status]}", self)
            return True
        return super().event(e)

    def mouseReleaseEvent(self, event):
        fila = self.fila_en(event.position().x())
        if event.button() == Qt.LeftButton and fila is not None:
            self.fila_pulsada.emit(fila)
        super().mouseReleaseEvent(event)


class OndaVacia(QWidget):
    """Dibujo de la pantalla vacía: las filas de una lista que se convierten en onda, como el logo."""

    ALTO, BARRAS = 88, 26

    def __init__(self, parent=None):
        super().__init__(parent)
        self.activa = False   # hay algo arrastrándose encima
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Ignored)
        self.setMaximumHeight(self.ALTO)

    def sizeHint(self):
        return QSize(420, self.ALTO)

    def activar(self, si: bool):
        self.activa = si
        self.update()

    def paintEvent(self, _event):
        alto = self.height()
        if alto < 28:   # con el registro abierto en una ventana pequeña no cabe: mejor nada
            return
        colores = paleta()
        fuerte = QColor(colores["accent"])
        tenue = fuerte if self.activa else QColor(colores["handle"])
        e = alto / self.ALTO
        ancho, paso, lista = 6 * e, 11 * e, 58 * e
        x = (self.width() - lista - 8 * e - self.BARRAS * paso) / 2
        medio = alto / 2
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(fuerte)
        for y in (-20, 0, 20):
            p.drawRoundedRect(QRectF(x, medio + y * e - ancho / 2, lista, ancho), ancho / 2, ancho / 2)
        x += lista + 8 * e
        tinta = QLinearGradient(x, 0, x + paso * self.BARRAS, 0)
        tinta.setColorAt(0, fuerte)
        tinta.setColorAt(0.18, fuerte)
        tinta.setColorAt(0.76, tenue)
        tenue.setAlphaF(0.48)
        tinta.setColorAt(1, tenue)
        p.setBrush(tinta)
        for b in range(self.BARRAS):
            # La onda nace fuerte junto a la lista y se apaga hacia la derecha
            h = (0.1 + 0.9 * abs(math.sin(b * 0.62 + 0.7)) * (1 - b / self.BARRAS) ** 0.7) * alto
            p.drawRoundedRect(QRectF(x + b * paso, medio - h / 2, ancho, h), ancho / 2, ancho / 2)
