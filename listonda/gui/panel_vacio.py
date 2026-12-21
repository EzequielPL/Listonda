"""Panel de la tabla vacía: dónde soltar una lista y las últimas listas usadas."""

from pathlib import Path

from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy, QVBoxLayout, QWidget

from .iconos import poner_icono
from .onda import OndaVacia
from .tema import px

MAX_FILAS, ALTO_FILA = 5, 44
ALTO_FIJO = 190   # título, ayuda, botón y encabezado: lo que queda es para las filas


class FilaReciente(QFrame):
    """Una lista reciente: nombre, fecha y qué se puede hacer con ella."""

    def __init__(self, r: dict, fecha: str, convertir, actualizar):
        super().__init__(objectName="reciente")
        self.setFixedHeight(px(ALTO_FILA))
        nombre = r["nombre"] or r["url"]
        titulo = QLabel(objectName="nombreReciente", textFormat=Qt.PlainText)
        titulo.setText(nombre)
        titulo.setToolTip(f"{nombre}\n{r['url']}")
        # Ignored: un nombre largo se recorta en vez de ensanchar la ventana
        titulo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        h = QHBoxLayout(self)
        h.setContentsMargins(12, 0, 4, 0)
        h.setSpacing(4)
        h.addWidget(titulo, 1)
        h.addWidget(QLabel(fecha, objectName="muted"))
        h.addSpacing(8)
        b = self.btn_actualizar = QPushButton("Actualizar descarga", objectName="ghost")
        poner_icono(b, "actualizar", "muted")
        # Sin carpeta descargada se oculta, pero guarda su hueco: así las fechas quedan en columna
        hueco = b.sizePolicy()
        hueco.setRetainSizeWhenHidden(True)
        b.setSizePolicy(hueco)
        h.addWidget(b)
        if r["carpeta"]:
            b.setToolTip(f"Trae lo nuevo de la lista a {r['carpeta']}")
            b.setAccessibleName(f"Actualizar la descarga de {nombre}")
            b.clicked.connect(lambda: actualizar(Path(r["carpeta"])))
        else:
            b.hide()
        self.btn_convertir = QPushButton("Convertir de nuevo", objectName="ghost")
        self.btn_convertir.setAccessibleName(f"Convertir de nuevo {nombre}")
        self.btn_convertir.clicked.connect(lambda: convertir(r))
        h.addWidget(self.btn_convertir)
        for b in (self.btn_actualizar, self.btn_convertir):
            b.setFocusPolicy(Qt.TabFocus)


class PanelVacio(QFrame):
    abrir_csv = Signal()

    def __init__(self, convertir, actualizar, parent=None):
        super().__init__(parent, objectName="emptyPanel")
        self._convertir, self._actualizar = convertir, actualizar
        self._recientes: list[dict] = []
        self.filas: list[FilaReciente] = []

        self.onda = OndaVacia()
        self.titulo = QLabel(objectName="emptyTitle", alignment=Qt.AlignCenter)
        self.guia = QLabel(objectName="empty", alignment=Qt.AlignCenter)
        self.btn_importar = QPushButton("Abrir archivo CSV")
        poner_icono(self.btn_importar, "archivo")
        self.btn_importar.clicked.connect(self.abrir_csv)

        self.zona_recientes = QWidget()
        z = QVBoxLayout(self.zona_recientes)
        z.setContentsMargins(0, 0, 0, 0)
        z.setSpacing(0)
        z.addWidget(QLabel("Listas recientes", objectName="seccion"))
        z.addSpacing(4)
        self._caja = QVBoxLayout()
        self._caja.setSpacing(0)
        z.addLayout(self._caja)
        self.zona_recientes.setVisible(False)

        v = QVBoxLayout(self)
        v.setContentsMargins(24, 12, 24, 12)
        v.setSpacing(10)
        v.addStretch(1)
        v.addWidget(self.onda, 2)
        v.addWidget(self.titulo)
        v.addWidget(self.guia)
        v.addWidget(self.btn_importar, 0, Qt.AlignHCenter)
        centro = QHBoxLayout()
        centro.addStretch(1)
        centro.addWidget(self.zona_recientes, 100)
        centro.addStretch(1)
        v.addSpacing(8)
        v.addLayout(centro)
        v.addStretch(1)
        self.ajustar_tamano()

    def ajustar_tamano(self):
        """Al cambiar el tamaño de los textos."""
        self.zona_recientes.setMaximumWidth(px(760))
        for f in self.filas:
            f.setFixedHeight(px(ALTO_FILA))
        self._ajustar()

    def set_recientes(self, recientes: list[dict], fecha):
        """`fecha(r)` da el texto de la fecha. Solo se rehacen las filas si la lista cambió."""
        recientes = recientes[:MAX_FILAS]
        if recientes != self._recientes:
            self._recientes = recientes
            for f in self.filas:
                self._caja.removeWidget(f)
                f.hide()
                f.deleteLater()
            self.filas = [FilaReciente(r, fecha(r), self._convertir, self._actualizar) for r in recientes]
            for f in self.filas:
                self._caja.addWidget(f)
        self._ajustar()

    def _ajustar(self):
        """Muestra las filas que caben; en una ventana baja, menos filas en vez de aplastarlo todo."""
        caben = max(0, (self.height() - px(ALTO_FIJO)) // px(ALTO_FILA))
        for i, f in enumerate(self.filas):
            f.setVisible(i < caben)
        self.zona_recientes.setVisible(bool(self.filas) and caben > 0)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._ajustar()
