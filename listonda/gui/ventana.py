"""Ventana principal."""

import dataclasses
import time
from datetime import datetime
from pathlib import Path

from PySide6.QtCore import QEvent, QItemSelectionModel, QMimeData, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import (
    QAccessible, QAccessibleAnnouncementEvent, QAction, QColor, QDesktopServices, QGuiApplication, QIcon, QKeySequence,
)
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractItemView, QApplication, QButtonGroup, QCheckBox, QComboBox, QDialog, QFileDialog, QFrame,
    QHBoxLayout, QHeaderView, QLabel, QLineEdit, QMainWindow, QMenu, QMessageBox, QPlainTextEdit, QProgressBar,
    QPushButton, QSizePolicy, QStackedWidget, QStyle, QStyledItemDelegate, QTableView, QToolButton, QVBoxLayout,
    QWidget,
)

from .. import actualizar, youtube
from ..download import calcular_eta, texto_restante  # noqa: F401  (texto_restante: reexportado)
from ..export import FORMATOS, IMPORTABLES, default_name, export, from_csv, ruta_autoguardado, to_txt  # noqa: F401
from ..manifiesto import ARCHIVO_MANIFIESTO, leer_manifiesto
from ..models import Status
from ..paths import safe_filename
from ..sources import parse_source
from ..spotify import parse_text_list
from .ajustes import Ajustes
from .constantes import CACHE_PATH, ICON_PATH, atajo, plural
from .dialogo_actualizar import abrir_actualizar, texto_version
from .dialogo_ajustes import DialogoAjustes
from .dialogo_candidatos import DialogoCandidatos, esperar_busquedas
from .dialogo_descarga import DialogoDescarga
from .iconos import poner_icono, punto, renovar_iconos
from .modelo import FiltroTracks, TrackTableModel
from .onda import Onda
from .panel_vacio import EtiquetaElidida, PanelVacio
from .tema import (
    ALTO_MINIMO, ANCHO_MINIMO, aplicar_tema, colores_estado, paleta, px, repolish, tamano_valido,
    tamanos_posibles,
)
from .workers import DownloadWorker, Worker


# ── Ventana principal ────────────────────────────────────────────────────────

FILTROS_ESTADO = [
    ("Todas", None),
    ("Encontradas", {Status.OK, Status.MANUAL}),
    ("Dudosas", {Status.DOUBTFUL}),
    ("Sin enlace", {Status.FAILED}),
    ("Pendientes", {Status.PENDING, Status.SEARCHING}),
]
FILTRO_TODAS, FILTRO_ENCONTRADAS, FILTRO_DUDOSAS, FILTRO_SIN_ENLACE = 0, 1, 2, 3
# Filtro que pone cada chip de estado al pulsarlo
FILTRO_CHIP = {Status.OK: FILTRO_ENCONTRADAS, Status.DOUBTFUL: FILTRO_DUDOSAS, Status.FAILED: FILTRO_SIN_ENLACE}
NOMBRE_TIPO = {"playlist": "Playlist", "mezcla": "Mezcla"}
# Ancho inicial de cada columna (la última, el enlace, ocupa el resto)
ANCHOS_COLUMNAS = (48, 240, 180, 84, 116, 100, 240)


def card() -> QFrame:
    f = QFrame()
    f.setObjectName("card")
    return f


def nombre_corto(t) -> str:
    """'Artista – Título' para la línea de progreso."""
    return f"{t.artist} – {t.title}" if t.artists else t.title


def contenido_drop(mime: QMimeData) -> tuple[str, str] | None:
    """
    ("enlace", url de origen), ("archivo", ruta de un .txt) o ("csv", ruta de
    un .csv) de lo arrastrado; None si no sirve.
    """
    for u in mime.urls():
        if u.isLocalFile() and u.toLocalFile().lower().endswith(".txt"):
            return "archivo", u.toLocalFile()
        if u.isLocalFile() and u.toLocalFile().lower().endswith(".csv"):
            return "csv", u.toLocalFile()
        src = parse_source(u.toString())
        if src:
            return "enlace", src.url
    if mime.hasText():
        texto = mime.text().strip()
        src = parse_source(texto)
        if src:
            return "enlace", src.url
    return None


def fecha_reciente(r: dict) -> str:
    try:
        return datetime.fromisoformat(r["fecha"]).strftime("%d/%m/%Y")
    except ValueError:
        return ""


def texto_reciente(r: dict) -> str:
    """«Nombre — 22/10/2026» para el menú Recientes."""
    nombre = r["nombre"] or r["url"]
    if len(nombre) > 50:
        nombre = nombre[:49] + "…"
    fecha = fecha_reciente(r)
    return f"{nombre} — {fecha}" if fecha else nombre


class FilaResaltada(QStyledItemDelegate):
    """Resalta la fila entera bajo el ratón (QSS solo sabe resaltar la celda)."""

    def __init__(self, tabla: QTableView):
        super().__init__(tabla)
        self.tabla, self.fila = tabla, -1
        tabla.setMouseTracking(True)
        tabla.entered.connect(lambda i: self._poner(i.row()))
        tabla.viewportEntered.connect(lambda: self._poner(-1))
        tabla.viewport().installEventFilter(self)

    def _poner(self, fila: int):
        if fila != self.fila:
            self.fila = fila
            self.tabla.viewport().update()

    def eventFilter(self, objeto, event):
        if event.type() == QEvent.Leave:
            self._poner(-1)
        return super().eventFilter(objeto, event)

    def paint(self, painter, option, index):
        if index.row() == self.fila and not option.state & QStyle.State_Selected:
            painter.fillRect(option.rect, QColor(paleta()["btn"]))
        super().paint(painter, option, index)


class Chip(QPushButton):
    """Contador de un estado; al pulsarlo (ratón o teclado) filtra la tabla por ese estado."""

    def __init__(self):
        super().__init__(objectName="chip", checkable=True)
        self.setCursor(Qt.PointingHandCursor)
        self.color = ""

    def set_color(self, color: str):
        if color != self.color:
            self.color = color
            self.setIcon(punto(color))


class MainWindow(QMainWindow):
    def __init__(self, ajustes: Ajustes | None = None):
        super().__init__()
        # `ajustes` permite usar otro almacén (p. ej. un .ini en los tests)
        self.ajustes = ajustes if ajustes is not None else Ajustes()
        self.worker: Worker | None = None
        self.ultima_carpeta: Path | None = None   # la que abre «Abrir carpeta»
        self.nombre_lista = ""   # nombre de la playlist/álbum ("" en «Lista de texto»)
        self.origen_lista = ""   # enlace de origen de la lista de la tabla ("" en texto/.csv)
        self.total_verificado = None
        self._cerrar_al_terminar = False          # se pidió salir con trabajo en curso
        self._ultimo_autopegado = ""
        self._quitadas: list[list[tuple]] = []    # lo que devuelve «Deshacer», de lo más antiguo a lo último
        self._texto_quitadas = ""                 # aviso junto al que se ofrece «Deshacer»
        # Línea de progreso: fase, total, hechas y canción en curso
        self._fase, self._total, self._hechas = "", 0, 0
        self._en_curso = ""             # «Artista – Título» de la canción en curso
        self._verbo = ""                # «Buscando» / «Descargando»
        self._descargando: dict[int, float] = {}   # fila que se está descargando -> cuándo empezó
        self.carpeta_auto = ""          # subcarpeta de la última descarga automática de esta lista
        self._duraciones: list[float] = []   # segundos de cada canción descargada (estimación)
        self.setWindowTitle("Listonda")
        self.resize(1120, 760)
        self.setAcceptDrops(True)

        self.model = TrackTableModel(self.ajustes["theme"])
        self.model.enlace_rechazado.connect(self._on_enlace_rechazado)
        self.model.enlace_editado.connect(self._recordar)
        self.model.modelReset.connect(self._quitadas.clear)   # otra lista: ya no hay dónde reponerlas
        self.proxy = FiltroTracks()
        self.proxy.setSourceModel(self.model)

        root = QWidget(objectName="root")
        self.setCentralWidget(root)
        lay = QVBoxLayout(root)
        lay.setContentsMargins(24, 16, 24, 16)
        lay.setSpacing(12)
        lay.addLayout(self._cabecera())
        lay.addWidget(self._entrada())
        lay.addWidget(self._aviso_ytdlp())
        lay.addWidget(self._estado())
        lay.addLayout(self._filtros())
        lay.addWidget(self._tabla(), 1)
        lay.addWidget(self._pie())
        self.log_view = QPlainTextEdit(objectName="log", readOnly=True, maximumBlockCount=2000)
        self.log_view.setAccessibleName("Registro")
        self.log_view.setPlaceholderText("Aquí aparece el detalle de cada conversión y descarga.")
        self.log_view.setVisible(False)
        lay.addWidget(self.log_view)
        self._atajos()
        # Al hacer clic en un botón el foco se queda donde estaba: su borde solo sale al navegar con Tab
        for boton in self.findChildren(QAbstractButton):
            boton.setFocusPolicy(Qt.TabFocus)

        for sig in (self.model.dataChanged, self.model.rowsInserted, self.model.rowsRemoved, self.model.modelReset):
            sig.connect(self._refrescar)
        self._ajustar_tamanos()
        self._restaurar_estado_ui()
        (self.url if self.modo == 0 else self.texto).setFocus()
        self._validar_entrada()
        self._refrescar()
        self._comprobar_ytdlp()
        # Autopegado al volver a la app con un enlace compatible en el portapapeles
        app = QGuiApplication.instance()
        if app is not None:
            app.applicationStateChanged.connect(self._on_estado_app)

    # Construcción ────────────────────────────────────────────────────────────

    def _cabecera(self):
        titulo = QLabel("Listonda", objectName="title")
        self.separador_lista = QLabel("/", objectName="separador")
        self.titulo_lista = EtiquetaElidida(objectName="heading")
        self.btn_entrada = QPushButton("Nueva lista", checkable=True)
        self.btn_entrada.toggled.connect(self._mostrar_entrada)
        self.btn_entrada.setToolTip(f"Mostrar u ocultar la entrada de listas ({atajo('Ctrl+L')})")
        poner_icono(self.btn_entrada, "nueva", "accent")

        self.btn_tema = QPushButton(objectName="ghost")
        self.btn_tema.clicked.connect(self._cambiar_tema)
        self._texto_tema()
        btn_ajustes = QPushButton("Ajustes", objectName="ghost")
        poner_icono(btn_ajustes, "ajustes", "muted")
        btn_ajustes.clicked.connect(self._abrir_ajustes)
        # Cmd+, en macOS (en Windows no hay atajo estándar y no hace nada)
        preferencias = QAction(self, shortcut=QKeySequence(QKeySequence.Preferences))
        preferencias.triggered.connect(self._abrir_ajustes)
        self.addAction(preferencias)

        logo = self.logo = QLabel()

        self.btn_recientes = QToolButton(text="Recientes", objectName="ghost", popupMode=QToolButton.InstantPopup,
                                         toolButtonStyle=Qt.ToolButtonTextBesideIcon)
        poner_icono(self.btn_recientes, "recientes", "muted")
        self.btn_recientes.setToolTip("Volver a convertir o actualizar una lista reciente")
        self.menu_recientes = QMenu(self.btn_recientes)
        self.menu_recientes.aboutToShow.connect(self._construir_menu_recientes)
        self.btn_recientes.setMenu(self.menu_recientes)

        h = QHBoxLayout()
        h.setSpacing(4)
        h.addWidget(logo)
        h.addSpacing(6)
        h.addWidget(titulo)
        h.addWidget(self.separador_lista)
        h.addWidget(self.titulo_lista, 1)
        h.addWidget(self.btn_entrada)
        h.addWidget(self.btn_recientes)
        h.addWidget(self.btn_tema)
        h.addWidget(btn_ajustes)
        return h

    def _entrada(self):
        c = self.tarjeta_entrada = card()
        v = QVBoxLayout(c)
        v.setContentsMargins(14, 12, 14, 14)
        v.setSpacing(10)

        self.seg_enlace = QPushButton("Enlace de la lista", objectName="segment", checkable=True, checked=True)
        self.seg_texto = QPushButton("Lista de texto", objectName="segment", checkable=True)
        grupo = QButtonGroup(self)
        grupo.setExclusive(True)
        for i, b in enumerate((self.seg_enlace, self.seg_texto)):
            grupo.addButton(b, i)
        grupo.idClicked.connect(self._cambiar_modo)
        grupo.idClicked.connect(lambda idx: (self.url if idx == 0 else self.texto).setFocus())
        segs = QHBoxLayout()
        segs.setSpacing(4)
        segs.addWidget(self.seg_enlace)
        segs.addWidget(self.seg_texto)
        segs.addStretch(1)
        self.lbl_ayuda = QLabel(objectName="muted")
        segs.addWidget(self.lbl_ayuda)
        segs.addSpacing(12)
        self.chk_auto = QCheckBox("Descargar al terminar")
        self.chk_auto.setToolTip("Al acabar de convertir, descarga el audio sin preguntar en tu carpeta de audio.\n"
                                 "Las dudosas no se descargan solas: revísalas y pulsa «Descargar audio».")
        self.chk_auto.setChecked(self.ajustes["auto_download"])
        self.chk_auto.toggled.connect(lambda si: self.ajustes.__setitem__("auto_download", si))
        segs.addWidget(self.chk_auto)
        v.addLayout(segs)

        self.url = QLineEdit(objectName="sourceUrl", placeholderText="Pega un enlace de Spotify, Apple Music o YouTube")
        self.url.setClearButtonEnabled(True)
        self.url.setAccessibleName("Enlace de la lista")
        self.url.setToolTip(f"Enlace de una playlist o un álbum público ({atajo('Ctrl+L')})")
        self.url.setAcceptDrops(False)   # lo arrastrado lo gestiona la ventana (rellena y convierte)
        self.url.textChanged.connect(self._validar_entrada)
        self.url.returnPressed.connect(self._convertir)
        pegar = self.btn_pegar = QPushButton("Pegar y convertir", objectName="primary")
        pegar.setProperty("grande", True)
        poner_icono(pegar, "pegar", "on_accent")
        pegar.setToolTip("Pega el enlace del portapapeles y, si es válido, convierte")
        pegar.clicked.connect(self._pegar)
        self.texto = QPlainTextEdit(placeholderText="Una canción por línea:\nBruno Mars - Locked Out of Heaven\nRosalía - Despechá")
        self.texto.setTabChangesFocus(True)   # Tab sale del campo en vez de escribir un tabulador
        self.texto.setAccessibleName("Lista de texto, una canción por línea")
        self.texto.setAcceptDrops(False)
        self.texto.textChanged.connect(self._validar_entrada)

        self.paginas_entrada = [self.url, self.texto]
        self.modo = 0

        self.btn_convertir = QPushButton("Convertir", objectName="primary")
        poner_icono(self.btn_convertir, "flecha", "on_accent")
        self.btn_convertir.setProperty("grande", True)
        self.btn_convertir.setCursor(Qt.PointingHandCursor)
        self.btn_convertir.clicked.connect(self._convertir)
        h = QHBoxLayout()
        col = QVBoxLayout()
        col.setContentsMargins(0, 0, 0, 0)
        for pagina in self.paginas_entrada:
            col.addWidget(pagina)
        h.addLayout(col, 1)
        h.addWidget(pegar, 0, Qt.AlignTop)
        h.addWidget(self.btn_convertir, 0, Qt.AlignTop)
        v.addLayout(h)
        c.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
        self._cambiar_modo(0)
        return c

    def _aviso_ytdlp(self):
        """Franja discreta (oculta salvo que yt-dlp sea antiguo) con «Actualizar» y «×»."""
        f = self.aviso_ytdlp = QFrame(objectName="aviso")
        self.lbl_aviso_ytdlp = QLabel()
        self.lbl_aviso_ytdlp.setWordWrap(True)
        btn = QPushButton("Actualizar")
        btn.clicked.connect(self._actualizar_ytdlp)
        cerrar = self.btn_cerrar_aviso = QPushButton(objectName="ghost")
        poner_icono(cerrar, "cerrar", "muted")
        cerrar.setToolTip("Ocultar el aviso")
        cerrar.setAccessibleName("Ocultar el aviso")
        cerrar.clicked.connect(lambda: f.setVisible(False))
        h = QHBoxLayout(f)
        h.setContentsMargins(12, 6, 6, 6)
        h.addWidget(self.lbl_aviso_ytdlp, 1)
        h.addWidget(btn)
        h.addWidget(cerrar)
        f.setVisible(False)
        return f

    def _estado(self):
        """Qué está pasando, los contadores y la onda de la lista con el avance debajo."""
        self.lbl_fase = EtiquetaElidida("Listo", objectName="fase")
        self.btn_archivo = QPushButton("Abrir carpeta", objectName="ghost")
        poner_icono(self.btn_archivo, "carpeta", "muted")
        self.btn_archivo.setVisible(False)
        self.btn_archivo.clicked.connect(self._abrir_carpeta)
        self.btn_deshacer = QPushButton("Deshacer")
        self.btn_deshacer.setToolTip(f"Devolver a la lista lo que acabas de quitar ({atajo('Ctrl+Z')})")
        self.btn_deshacer.setVisible(False)
        self.btn_deshacer.clicked.connect(self._deshacer_quitar)
        self.barra = QProgressBar(textVisible=False)
        self.barra.setAccessibleName("Progreso")
        self.barra.setVisible(False)
        self.btn_cancelar = QPushButton("Cancelar", objectName="cancelar")
        self.btn_cancelar.setToolTip("Cancelar (Esc)")
        self.btn_cancelar.setVisible(False)
        self.btn_cancelar.clicked.connect(self._cancelar)
        self.chips = {Status.OK: Chip(), Status.DOUBTFUL: Chip(), Status.FAILED: Chip()}
        h = QHBoxLayout()
        h.setSpacing(8)
        h.addWidget(self.lbl_fase, 1)
        h.addWidget(self.btn_deshacer)
        h.addWidget(self.btn_archivo)
        h.addWidget(self.btn_cancelar)
        for estado, chip in self.chips.items():
            chip.clicked.connect(lambda _marcado, e=estado: self._on_chip(e))
            h.addWidget(chip)
        self.onda = Onda(self.model)
        self.onda.fila_pulsada.connect(self._ir_a_fila)
        self.zona_estado = QWidget()
        self.zona_estado.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        v = QVBoxLayout(self.zona_estado)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(6)
        v.addLayout(h)
        v.addWidget(self.onda)
        v.addWidget(self.barra)
        self.lbl_fase.cambiada.connect(self._mostrar_estado)
        self.lbl_fase.cambiada.connect(self._anunciar)
        return self.zona_estado

    def _mostrar_estado(self):
        """Sin lista ni nada que contar, el panel vacío ya explica qué hacer: sobra la línea «Listo»."""
        self.zona_estado.setVisible(
            bool(self.model.tracks) or self.ocupado or self.lbl_fase.texto_completo() != "Listo")
        self.btn_deshacer.setVisible(
            bool(self._quitadas) and not self.ocupado and self.lbl_fase.texto_completo() == self._texto_quitadas)

    def _anunciar(self):
        """Los lectores de pantalla no leen solos una etiqueta que cambia. El avance canción a canción no se anuncia."""
        texto = self.lbl_fase.texto_completo()
        if texto and not self.ocupado and QAccessible.isActive():
            QAccessible.updateAccessibility(QAccessibleAnnouncementEvent(self.lbl_fase, texto))

    def _filtros(self):
        self.filtro_texto = QLineEdit(placeholderText="Filtrar por título, artista o álbum…")
        self.filtro_texto.setClearButtonEnabled(True)
        self.filtro_texto.setToolTip(f"Filtrar ({atajo('Ctrl+F')})")
        self.filtro_texto.setAccessibleName("Filtrar por título, artista o álbum")
        self.filtro_estado = QComboBox()
        self.filtro_estado.setAccessibleName("Filtrar por estado")
        for nombre, _ in FILTROS_ESTADO:
            self.filtro_estado.addItem(nombre)
        self.filtro_texto.textChanged.connect(self._aplicar_filtro)
        self.filtro_estado.currentIndexChanged.connect(self._aplicar_filtro)
        self.btn_filtro = QPushButton(objectName="filtroActivo")
        poner_icono(self.btn_filtro, "cerrar", "muted")
        self.btn_filtro.setToolTip("Quitar todos los filtros")
        self.btn_filtro.clicked.connect(self._limpiar_filtros)
        self.btn_revisar = QPushButton("Revisar dudosas")
        poner_icono(self.btn_revisar, "revisar")
        self.btn_revisar.setToolTip("Recorre las dudosas una a una para elegir la versión correcta")
        self.btn_revisar.clicked.connect(self._revisar_dudosas)
        h = QHBoxLayout()
        h.addWidget(self.filtro_texto, 1)
        h.addWidget(self.filtro_estado)
        h.addWidget(self.btn_filtro)
        h.addWidget(self.btn_revisar)
        return h

    def _tabla(self):
        self.tabla = QTableView()
        self.tabla.setModel(self.proxy)
        self.tabla.setAccessibleName("Canciones de la lista")
        self.tabla.setTabKeyNavigation(False)   # Tab pasa al siguiente control; por la tabla se va con las flechas
        self.tabla.setItemDelegate(FilaResaltada(self.tabla))
        self.tabla.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.tabla.setEditTriggers(QAbstractItemView.DoubleClicked | QAbstractItemView.EditKeyPressed)
        self.tabla.setShowGrid(False)
        self.tabla.setWordWrap(False)
        self.tabla.verticalHeader().setVisible(False)
        hh = self.tabla.horizontalHeader()
        hh.setHighlightSections(False)
        hh.setSectionResizeMode(QHeaderView.Interactive)
        for col, ancho in enumerate(ANCHOS_COLUMNAS):
            self.tabla.setColumnWidth(col, px(ancho))
        hh.setStretchLastSection(True)
        # Ordenar por columnas (# y Duración como números, ver FiltroTracks); por defecto, el orden de la lista
        hh.setSortIndicator(TrackTableModel.COL_NUM, Qt.AscendingOrder)
        self.tabla.setSortingEnabled(True)
        self.tabla.setColumnHidden(TrackTableModel.COL_AUDIO, True)   # se muestra al descargar
        self.tabla.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tabla.customContextMenuRequested.connect(self._menu_contextual)
        self.tabla.doubleClicked.connect(self._doble_clic)

        copiar = QAction(self.tabla, shortcut=QKeySequence(QKeySequence.Copy), shortcutContext=Qt.WidgetShortcut)
        copiar.triggered.connect(self._copiar_seleccion)
        borrar = QAction(self.tabla, shortcutContext=Qt.WidgetShortcut)
        # En el teclado de Mac la tecla "delete" es Backspace
        borrar.setShortcuts([QKeySequence(QKeySequence.Delete), QKeySequence(Qt.Key_Backspace)])
        borrar.triggered.connect(self._quitar_seleccion)
        self.tabla.addActions([copiar, borrar])
        # Ctrl+E: elegir otra versión de la canción seleccionada (Cmd+E en macOS)
        self.accion_elegir = QAction("Elegir otra versión…", self, shortcut=QKeySequence("Ctrl+E"))
        self.accion_elegir.triggered.connect(self._elegir_version)
        self.addAction(self.accion_elegir)

        self.vacio = PanelVacio(self._abrir_reciente, self._actualizar_descarga)
        self.vacio.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Ignored)
        self.vacio.abrir_lista.connect(self._abrir_lista)
        self.vacio.btn_importar.setToolTip(f"Abrir lista ({atajo('Ctrl+O')})")
        self.stack_tabla = QStackedWidget()
        self.stack_tabla.addWidget(self.vacio)
        self.stack_tabla.addWidget(self.tabla)
        self.sin_resultados = card()
        v = QVBoxLayout(self.sin_resultados)
        v.addStretch()
        v.addWidget(QLabel("Sin coincidencias", objectName="heading", alignment=Qt.AlignCenter))
        v.addWidget(QLabel("Prueba con otro texto o cambia el estado.", objectName="muted",
                           alignment=Qt.AlignCenter))
        mostrar = QPushButton("Mostrar todas las canciones")
        mostrar.clicked.connect(self._limpiar_filtros)
        v.addWidget(mostrar, 0, Qt.AlignHCenter)
        v.addStretch()
        self.stack_tabla.addWidget(self.sin_resultados)
        return self.stack_tabla

    def _pie(self):
        self.btn_reintentar = QPushButton("Reintentar fallidas")
        poner_icono(self.btn_reintentar, "actualizar")
        self.btn_reintentar.clicked.connect(self._reintentar_fallidas)
        self.btn_copiar = QPushButton("Copiar todo")
        poner_icono(self.btn_copiar, "copiar")
        self.btn_copiar.setToolTip(f"Copiar todos los enlaces ({atajo('Ctrl+Shift+C')})")
        self.btn_copiar.clicked.connect(self._copiar_todo)
        # «Archivo»: abrir un .csv, exportar y actualizar una descarga
        self.btn_exportar = QToolButton(text="Archivo", objectName="ghost", popupMode=QToolButton.InstantPopup,
                                        toolButtonStyle=Qt.ToolButtonTextBesideIcon)
        poner_icono(self.btn_exportar, "archivo", "muted")
        self.btn_exportar.setToolTip("Abrir TXT o CSV, exportar la lista o actualizar una descarga")
        menu = QMenu(self.btn_exportar)
        menu.addAction("Abrir TXT o CSV…", self._abrir_lista).setToolTip(
            "Carga una lista de texto o un CSV de Listonda o Exportify")
        menu.addSeparator()
        self.acciones_exportar = [menu.addAction(f"Exportar · {desc}", lambda e=ext: self._exportar(e))
                                  for ext, desc in FORMATOS.items()]
        menu.addSeparator()
        menu.addAction("Actualizar descarga…", lambda: self._actualizar_descarga()).setToolTip(
            "Trae lo nuevo de la lista de una carpeta ya descargada")
        menu.setToolTipsVisible(True)
        self.btn_exportar.setMenu(menu)
        self.btn_descargar = QPushButton("Descargar audio", objectName="primary")
        poner_icono(self.btn_descargar, "descargar", "on_accent")
        self.btn_descargar.setToolTip("Descarga el audio de las canciones con enlace a una carpeta")
        self.btn_descargar.clicked.connect(lambda: self._descargar())
        self.btn_log = QPushButton("Registro", objectName="ghost", checkable=True)
        poner_icono(self.btn_log, "registro", "muted")
        self.btn_log.toggled.connect(self._on_log)

        self.pie = QWidget()
        h = QHBoxLayout(self.pie)
        h.setContentsMargins(0, 0, 0, 0)
        h.addWidget(self.btn_log)
        h.addWidget(self.btn_exportar)
        h.addStretch(1)
        h.addWidget(self.btn_reintentar)
        h.addWidget(self.btn_copiar)
        h.addWidget(self.btn_descargar)
        return self.pie

    def _atajos(self):
        def accion(teclas, slot, contexto=Qt.WindowShortcut) -> QAction:
            a = QAction(self, shortcutContext=contexto)
            a.setShortcuts([QKeySequence(t) for t in teclas])
            a.triggered.connect(slot)
            self.addAction(a)
            return a

        # Return del teclado principal y Enter del numérico; funciona también en «Lista de texto»
        accion(["Ctrl+Return", "Ctrl+Enter"], self._atajo_convertir)
        # Solo activa con trabajo en curso: así no roba Esc a editores ni menús
        self.accion_cancelar = accion(["Esc"], self._cancelar)
        self.accion_cancelar.setEnabled(False)
        accion(["Ctrl++", "Ctrl+="], lambda: self._paso_tamano(1))
        accion(["Ctrl+-"], lambda: self._paso_tamano(-1))
        accion(["Ctrl+0"], lambda: self._cambiar_tamano(100))
        accion(["Ctrl+F"], self._foco_filtro)
        accion(["Ctrl+Z"], self._deshacer_quitar)   # en un campo de texto manda el suyo
        accion(["Ctrl+O"], self._abrir_lista)
        accion(["Ctrl+L"], self._foco_enlace)
        accion(["Ctrl+Shift+C"], lambda: self.btn_copiar.isEnabled() and self._copiar_todo())
        self.btn_convertir.setToolTip(f"Convertir ({atajo('Ctrl+Return')})")
        self.accion_elegir.setToolTip(f"Elegir otra versión ({atajo('Ctrl+E')})")

    # Estado de la UI ─────────────────────────────────────────────────────────

    @property
    def ocupado(self) -> bool:
        return self.worker is not None and self.worker.isRunning()

    def _cambiar_modo(self, idx: int):
        self.modo = idx
        (self.seg_enlace, self.seg_texto)[idx].setChecked(True)
        for i, pagina in enumerate(self.paginas_entrada):
            pagina.setVisible(i == idx)
        self._validar_entrada()

    def _mostrar_entrada(self, abierta: bool):
        self.tarjeta_entrada.setVisible(abierta or not self.model.tracks)
        self.btn_entrada.setText("Ocultar entrada" if abierta else "Nueva lista")
        poner_icono(self.btn_entrada, "cerrar" if abierta else "nueva", "muted" if abierta else "accent")
        if abierta:
            campo = self.url if self.modo == 0 else self.texto
            campo.setFocus(Qt.ShortcutFocusReason)
            campo.selectAll()
        elif self.model.tracks:
            self.tabla.setFocus(Qt.ShortcutFocusReason)

    def _validar_entrada(self):
        vacio = self.modo == 0 and not self.url.text().strip()
        self.btn_pegar.setVisible(vacio)
        self.btn_convertir.setVisible(not vacio)
        if self.modo == 0:
            txt = self.url.text().strip()
            src = parse_source(txt) if txt else None
            self.url.setProperty("state", "" if not txt else "valid" if src else "invalid")
            repolish(self.url)
            self.lbl_ayuda.setText(
                "" if not txt else f"{src.provider} · {NOMBRE_TIPO.get(src.kind, 'Álbum')}" if src
                else "Revisa el enlace"
            )
            ok = src is not None
        else:
            n = len(parse_text_list(self.texto.toPlainText()))
            self.lbl_ayuda.setText(plural(n, "canción", "canciones") if n else "")
            ok = n > 0
        self.lbl_ayuda.setProperty("invalido", self.modo == 0 and not vacio and not ok)
        repolish(self.lbl_ayuda)
        if not self.ocupado:
            self.btn_convertir.setEnabled(ok)

    def _refrescar(self):
        c = self.model.counts()
        color = colores_estado(self.ajustes["theme"])
        textos = {
            Status.OK: plural(c[Status.OK] + c[Status.MANUAL], "encontrada", "encontradas"),
            Status.DOUBTFUL: plural(c[Status.DOUBTFUL], "dudosa", "dudosas"),
            Status.FAILED: f"{c[Status.FAILED]} sin enlace",
        }
        hay = bool(self.model.tracks)
        if not hay:
            self.btn_entrada.setChecked(False)
        self.separador_lista.setVisible(hay)
        nombre = (self.nombre_lista or "Lista de canciones") if hay else ""
        if self.titulo_lista.texto_completo() != nombre:
            self.titulo_lista.setText(nombre)
        self.btn_entrada.setVisible(hay and not self.ocupado)
        entrada = not hay or self.btn_entrada.isChecked()
        if not entrada and self.tarjeta_entrada.isAncestorOf(self.focusWidget()):
            # Si no, Qt pasa el foco al siguiente control (un contador) y parece seleccionado
            self.tabla.setFocus(Qt.OtherFocusReason)
        self.tarjeta_entrada.setVisible(entrada)
        filtro = self.filtro_estado.currentIndex()
        for estado, chip in self.chips.items():
            chip.setText(textos[estado])
            chip.set_color(color[estado])
            chip.setVisible(hay)
            activo = filtro == FILTRO_CHIP[estado]
            chip.setChecked(activo)
            chip.setToolTip("Mostrar todas" if activo else f"Mostrar solo: {FILTROS_ESTADO[FILTRO_CHIP[estado]][0].lower()}")
        visibles = self.proxy.rowCount()
        filtrada = hay and (filtro != FILTRO_TODAS or bool(self.filtro_texto.text().strip()))
        self.btn_filtro.setVisible(filtrada)
        if filtrada:
            cuenta = f"{visibles} de {len(self.model.tracks)}"
            self.btn_filtro.setText(cuenta)
            self.btn_filtro.setAccessibleName(f"{cuenta} canciones visibles. Quitar filtros")
        pagina = self.tabla if visibles else self.sin_resultados
        self.stack_tabla.setCurrentWidget(pagina if hay else self.vacio)
        # La columna Audio solo aparece cuando hay una descarga (en curso o terminada)
        sin_audio = not self.model.audio
        if self.tabla.isColumnHidden(TrackTableModel.COL_AUDIO) != sin_audio:
            self.tabla.setColumnHidden(TrackTableModel.COL_AUDIO, sin_audio)
        con_enlace = any(t.youtube_url for t in self.model.tracks)
        libre = not self.ocupado
        self._mostrar_estado()
        for control in (self.onda, self.filtro_texto, self.filtro_estado, self.btn_copiar, self.btn_descargar):
            control.setVisible(hay)
        reintentables = c[Status.FAILED] + c[Status.PENDING] > 0 and c[Status.PENDING] != len(self.model.tracks)
        self.btn_reintentar.setVisible(libre and reintentables)
        # Sin lista ni registro que consultar, el pie solo tendría botones que no hacen nada
        self.pie.setVisible(hay or not libre or self.btn_log.isChecked() or not self.log_view.document().isEmpty())
        self.vacio.btn_importar.setVisible(libre)
        if not hay:
            self.vacio.titulo.setText("Arrastra tu lista aquí" if libre else "Preparando tu lista…")
            self.vacio.guia.setText("Usa un enlace público o un archivo TXT o CSV." if libre
                                    else "Las canciones aparecerán aquí a medida que se carguen.")
            self.vacio.set_recientes(self.ajustes.recientes() if libre else [], fecha_reciente)
        self.btn_copiar.setEnabled(con_enlace and libre)
        self.btn_exportar.setEnabled(libre)
        for a in self.acciones_exportar:
            a.setEnabled(hay)
        self.btn_recientes.setEnabled(libre)
        self.btn_descargar.setEnabled(con_enlace and libre)
        self.btn_reintentar.setEnabled(libre and reintentables)
        self.btn_revisar.setVisible(c[Status.DOUBTFUL] > 0)
        self.btn_revisar.setText(f"Revisar {plural(c[Status.DOUBTFUL], 'dudosa', 'dudosas')}")   # el siguiente paso, con cuántas
        self.btn_revisar.setEnabled(libre)
        self.accion_elegir.setEnabled(libre and hay)

    def _set_ocupado(self, ocupado: bool):
        # Mientras hay trabajo, Convertir se desactiva y se cancela con el botón junto a la barra (o Esc)
        if ocupado:
            self.centralWidget().setFocus()   # si no, al desactivar el campo el foco salta a un botón cualquiera
        self.btn_convertir.setEnabled(not ocupado)
        for w in (self.seg_enlace, self.seg_texto, self.url, self.texto, self.btn_pegar):
            w.setEnabled(not ocupado)
        self.barra.setVisible(ocupado)
        self.btn_cancelar.setVisible(ocupado)
        self.btn_cancelar.setEnabled(ocupado)
        self.accion_cancelar.setEnabled(ocupado)
        # El hilo reemplaza las filas: una edición a mano se perdería (setData la rechaza)
        self.model.editable = not ocupado
        if not ocupado:
            self._validar_entrada()
        self._refrescar()

    def _limpiar_filtros(self):
        self.filtro_texto.clear()
        self.filtro_estado.setCurrentIndex(FILTRO_TODAS)
        self._foco_filtro()

    def _aplicar_filtro(self):
        self.proxy.set_filtro(self.filtro_texto.text(), FILTROS_ESTADO[self.filtro_estado.currentIndex()][1])
        self._refrescar()   # resalta el chip del filtro activo

    def _on_chip(self, estado: Status):
        """Pulsar un chip filtra por su estado; pulsarlo otra vez vuelve a «Todas»."""
        filtro = FILTRO_CHIP[estado]
        self.filtro_estado.setCurrentIndex(FILTRO_TODAS if self.filtro_estado.currentIndex() == filtro else filtro)

    def _log(self, msg: str):
        self.log_view.appendPlainText(msg.rstrip())

    def _set_errores_log(self, n: int):
        self.btn_log.setText(f"Registro ({n})" if n else "Registro")
        self.btn_log.setToolTip(f"{plural(n, 'error', 'errores')} en la última operación" if n else "")

    def _on_log(self, visible: bool):
        self.log_view.setVisible(visible)
        self._refrescar()

    # Estado persistente de la ventana ────────────────────────────────────────

    def _restaurar_estado_ui(self):
        geometria = self.ajustes.get_bytes("ui/geometry")
        if geometria is not None:
            self.restoreGeometry(geometria)
        cabecera = self.ajustes.get_bytes("ui/header")
        # Una cabecera guardada con otras columnas (versión anterior) descolocaría los anchos
        if cabecera is not None and self.ajustes["header_cols"] == self.model.columnCount():
            self.tabla.horizontalHeader().restoreState(cabecera)
        self._cambiar_modo(1 if self.ajustes["input_mode"] == 1 else 0)

    def _guardar_estado_ui(self):
        self.ajustes.set_bytes("ui/geometry", self.saveGeometry())
        self.ajustes.set_bytes("ui/header", self.tabla.horizontalHeader().saveState())
        self.ajustes["header_cols"] = self.model.columnCount()
        self.ajustes["input_mode"] = self.modo

    # Arrastrar y soltar / portapapeles ───────────────────────────────────────

    def _resaltar_entrada(self, si: bool):
        for panel in (self.tarjeta_entrada, self.vacio, self.tabla, self.sin_resultados):
            panel.setProperty("drop", si)
            repolish(panel)
        self.vacio.onda.activar(si)

    def dragEnterEvent(self, event):
        if not self.ocupado and contenido_drop(event.mimeData()):
            event.acceptProposedAction()
            self._resaltar_entrada(True)
        else:
            event.ignore()

    def dragMoveEvent(self, event):
        event.acceptProposedAction()

    def dragLeaveEvent(self, event):
        self._resaltar_entrada(False)

    def dropEvent(self, event):
        self._resaltar_entrada(False)
        contenido = None if self.ocupado else contenido_drop(event.mimeData())
        if not contenido:
            event.ignore()
            return
        event.acceptProposedAction()
        tipo, valor = contenido
        if tipo == "enlace":
            self._cambiar_modo(0)
            self.url.setText(valor)
            self._convertir()
            return
        if tipo == "csv":
            self._abrir_csv(Path(valor))
            return
        self._abrir_txt(Path(valor))

    def _abrir_lista(self):
        if self.ocupado:
            return
        elegido, _ = QFileDialog.getOpenFileName(
            self, "Abrir lista", self.ajustes["out_dir"],
            f"Listas (*.txt *.csv);;Texto (*.txt);;{IMPORTABLES['csv']}")
        if elegido:
            ruta = Path(elegido)
            if ruta.suffix.lower() == ".txt":
                self._abrir_txt(ruta)
            else:
                self._abrir_csv(ruta)

    def _abrir_txt(self, ruta: Path):
        try:
            texto = ruta.read_text(encoding="utf-8-sig", errors="ignore")
        except OSError as e:
            self.lbl_fase.setText(f"No se pudo leer {ruta.name}: {e}")
            return
        self._cambiar_modo(1)
        if self.model.tracks:
            self.btn_entrada.setChecked(True)
        self.texto.setPlainText(texto)
        self.lbl_fase.setText(f"Lista cargada de {ruta.name}: pulsa Convertir")

    def _pegar(self):
        self._cambiar_modo(0)
        texto = QGuiApplication.clipboard().text().strip()
        if not texto:
            self.lbl_ayuda.setText("Portapapeles vacío")
            self.url.setFocus()
            return
        self.url.setText(texto)
        if self.btn_convertir.isEnabled() and not self.ocupado:
            self._convertir()
        else:
            self.url.setFocus()
            self.url.selectAll()

    def _on_estado_app(self, estado):
        if estado == Qt.ApplicationActive:
            self._autopegar()

    def _autopegar(self):
        if self.ocupado or self.tarjeta_entrada.isHidden() or self.modo != 0 or self.url.text().strip():
            return
        texto = QGuiApplication.clipboard().text().strip()
        if len(texto) > 2000:
            return
        src = parse_source(texto)
        if not src or src.url == self._ultimo_autopegado:
            return
        self._ultimo_autopegado = src.url
        self.url.setText(src.url)
        self.lbl_ayuda.setText("Enlace pegado desde el portapapeles")

    # Atajos ──────────────────────────────────────────────────────────────────

    def _atajo_convertir(self):
        if not self.ocupado and not self.tarjeta_entrada.isHidden():
            self._convertir()

    def _cancelar(self):
        if self.ocupado:
            self.worker.cancel.set()
            self.btn_cancelar.setEnabled(False)
            self.lbl_fase.setText("Cancelando…")

    def _foco_filtro(self):
        self.filtro_texto.setFocus(Qt.ShortcutFocusReason)
        self.filtro_texto.selectAll()

    def _foco_enlace(self):
        if self.ocupado:
            return
        self._cambiar_modo(0)
        if self.model.tracks:
            self.btn_entrada.setChecked(True)
        self.url.setFocus(Qt.ShortcutFocusReason)
        self.url.selectAll()

    # Acciones ────────────────────────────────────────────────────────────────

    def _convertir(self):
        if self.ocupado or not self.btn_convertir.isEnabled():
            return
        if self.modo == 0:
            # Forma canónica del enlace (sin ?si=…): es la que se recuerda en Recientes y en la carpeta
            url = parse_source(self.url.text().strip()).url
            self._nueva_lista(origen=url)
            self._lanzar(Worker(self.ajustes.snapshot(), url=url))
        else:
            tracks = parse_text_list(self.texto.toPlainText())
            self._nueva_lista(tracks)
            self._lanzar(Worker(self.ajustes.snapshot(), items=[(i, dataclasses.replace(t)) for i, t in enumerate(tracks)]))

    def _nueva_lista(self, tracks: list | None = None, nombre: str = "", origen: str = ""):
        """Cambia de lista: pone `tracks` en la tabla (vacía si no hay) y su nombre y enlace."""
        self.btn_archivo.setVisible(False)
        self.nombre_lista, self.origen_lista = nombre, origen
        self.lbl_fase.setText("Listo")
        self.btn_entrada.setChecked(False)
        self.total_verificado, self.carpeta_auto = None, ""
        self.filtro_texto.clear()
        self.filtro_estado.setCurrentIndex(FILTRO_TODAS)
        self.model.set_tracks(tracks or [])

    def _buscar_filas(self, rows: list[int], use_cache: bool, guardar: bool = False):
        if self.ocupado or not rows:
            return
        items = [(r, dataclasses.replace(self.model.tracks[r])) for r in sorted(rows)]
        self._lanzar(Worker(self.ajustes.snapshot(), items=items, use_cache=use_cache), guardar=guardar)

    def _lanzar(self, w: Worker, guardar: bool = True):
        self.worker = w
        self._set_errores_log(0)
        w.tracks_reset.connect(self.model.set_tracks)
        w.track_added.connect(self.model.add_track)
        w.track_updated.connect(self._on_track_actualizado)
        if isinstance(w, DownloadWorker):
            w.audio_estado.connect(self._on_audio)
        w.phase.connect(self._on_fase)
        w.progress.connect(self._on_progreso)
        w.log.connect(self._log)
        w.copy_request.connect(lambda url: QGuiApplication.clipboard().setText(url))
        w.failed.connect(self._on_error)
        w.name_found.connect(self._on_nombre)
        w.finished.connect(lambda: self._on_fin(w, guardar))
        w.start()
        self._set_ocupado(True)

    def _on_fase(self, texto: str, total: int):
        self._fase, self._total, self._hechas = texto, total, 0
        self._en_curso, self._verbo = "", ""
        self._descargando, self._duraciones = {}, []
        self.barra.setRange(0, total)
        self.barra.setValue(0)
        self._texto_progreso()
        self._log(f"── {texto}")

    def _on_progreso(self, k: int):
        self._hechas = k
        self.barra.setValue(k)
        self._texto_progreso()

    def _texto_progreso(self):
        """«Descargando 3/40 · Artista – Título · quedan ~2 min» (o «Buscando 12/40 · …»)."""
        if self.worker is not None and self.worker.cancel.is_set():
            return   # «Cancelando…» se queda hasta que el hilo termine
        if not self._total:
            self.lbl_fase.setText(self._fase)
            return
        if not self._en_curso:
            self.lbl_fase.setText(f"{self._fase} {self._hechas}/{self._total}")
            return
        n = min(self._hechas + 1, self._total)
        texto = f"{self._verbo} {n}/{self._total} · {self._en_curso}"
        if self._verbo == "Descargando":
            a_la_vez = min(getattr(self.worker, "simultaneas", 1), self._total - self._hechas)
            if a_la_vez > 1:
                texto = f"Descargando {a_la_vez} a la vez · {self._hechas}/{self._total}"
            en_curso = time.monotonic() - min(self._descargando.values()) if self._descargando else None
            restante = calcular_eta(self._duraciones, self._total, self._hechas, en_curso, a_la_vez)
            if restante is not None:
                texto += f" · {texto_restante(restante)}"
        self.lbl_fase.setText(texto)

    def _on_track_actualizado(self, row: int, t):
        self.model.update_track(row, t)
        if t.status == Status.SEARCHING:
            self._verbo, self._en_curso = "Buscando", nombre_corto(t)
            self._texto_progreso()

    def _on_audio(self, row: int, estado: str, pct: float):
        from ..download import ESTADO_COLA, ESTADO_DESCARGANDO, ESTADO_ERROR, ESTADO_OK

        self.model.set_audio(row, estado, pct)
        ahora = time.monotonic()
        if estado == ESTADO_DESCARGANDO and row not in self._descargando:
            self._descargando[row] = ahora
            if 0 <= row < len(self.model.tracks):
                self._verbo, self._en_curso = "Descargando", nombre_corto(self.model.tracks[row])
        elif estado in (ESTADO_OK, ESTADO_ERROR) and row in self._descargando:
            self._duraciones.append(ahora - self._descargando.pop(row))
        elif estado == ESTADO_COLA:
            self._descargando.pop(row, None)   # cancelada
        self._texto_progreso()

    def _on_nombre(self, nombre: str):
        self.nombre_lista = nombre.strip()
        if self.nombre_lista:
            if self.model.tracks:
                self.titulo_lista.setText(self.nombre_lista)
            self._log(f"Lista: {self.nombre_lista}")

    def _on_error(self, msg: str):
        self._log(msg)
        if not self._cerrar_al_terminar:
            QMessageBox.warning(self, "No se pudo completar", msg)

    def _on_enlace_rechazado(self, texto: str):
        corto = texto if len(texto) <= 60 else texto[:57] + "…"
        self.lbl_fase.setText(f"«{corto}» no es un enlace de YouTube: no se ha cambiado")

    def _on_fin(self, w: Worker, guardar: bool):
        cancelado = w.cancel.is_set()
        self.worker = None
        w.deleteLater()
        self._set_ocupado(False)
        self._set_errores_log(w.errores)
        if self._cerrar_al_terminar:
            # Se pidió salir con el trabajo en curso: el hilo ya terminó, ahora sí
            QTimer.singleShot(0, self.close)
            return
        if w.errores and not cancelado:
            self.btn_log.setChecked(True)   # el registro solo se abre solo cuando hay algo que contar
        if not self.isActiveWindow():
            QApplication.alert(self)   # parpadea en la barra de tareas / rebota en el Dock
        if isinstance(w, DownloadWorker):
            # Ni mensaje de conversión ni auto-guardado del .txt tras una descarga
            self._fin_descarga(w, cancelado)
            return
        tracks = self.model.tracks
        n_links = sum(bool(t.youtube_url) for t in tracks)
        if w.url:
            self.total_verificado = None if cancelado or w.fallo else w.total_verificado
        if w.sync_folder is not None and w.mover_quitadas and not cancelado and not w.fallo:
            if w.total_verificado != len(tracks) or not all(t.source_id for t in tracks):
                mensaje = "No se pudo verificar la lista. Repite sin mover canciones a «Quitadas»."
                self.lbl_fase.setText(mensaje)
                self._on_error(mensaje)
                return
        estado = "Cancelado" if cancelado else "Error" if w.fallo else "Listo"
        self.lbl_fase.setText(f"{estado} · {n_links} de {plural(len(tracks), 'canción', 'canciones')} con enlace")
        if w.url and tracks and not w.fallo and not cancelado:
            self.ajustes.agregar_reciente(w.url, self.nombre_lista, w.sync_folder or "")
        if guardar and n_links and w.opts["auto_save"] and not cancelado and not w.fallo:
            carpeta = Path(self.ajustes["out_dir"])
            try:
                carpeta.mkdir(parents=True, exist_ok=True)
                archivo = ruta_autoguardado(carpeta, self.nombre_lista)
                to_txt(tracks, archivo)
                self._log(f"Guardado: {archivo}")
                self.lbl_fase.setText(self.lbl_fase.texto_completo() + f"  ·  {archivo.name}")
                self.ultima_carpeta = carpeta
                self.btn_archivo.setVisible(True)
            except OSError as e:
                self._log(f"No se pudo guardar el .txt: {e}")
        if cancelado or w.fallo or not tracks:
            return
        if w.sync_folder is not None:
            self._descargar_sincronizacion(w)
        elif guardar and self.ajustes["auto_download"]:   # `guardar`: una conversión entera, no un reintento suelto
            self._descargar_automatico()

    def _fin_descarga(self, w: DownloadWorker, cancelado: bool):
        r = w.result
        if r is None:   # el error ya se avisó con la señal failed
            self.lbl_fase.setText("La descarga no se pudo completar")
            self.btn_log.setChecked(True)
            return
        fila = {id(t): i for i, t in enumerate(w.tracks)}
        for t, motivo in r.failed:
            self._log(f"No se pudo descargar «{t.label}»: {motivo}")
            if id(t) in fila:
                self.model.set_motivo_audio(fila[id(t)], motivo)   # tooltip de la columna Audio
        resumen = (f"Descargadas {len(r.ok)} · ya estaban {len(r.skipped)} · renumeradas {len(r.renamed)}"
                   f" · quitadas {len(r.removed)} · fallidas {len(r.failed)}")
        if w.dudosas:
            resumen += f" · {plural(w.dudosas, 'dudosa', 'dudosas')} {'sin descargar' if w.sin_dudosas else 'para revisar'}"
        self.lbl_fase.setText(f"Cancelado: {resumen}" if cancelado else resumen)
        self._log(resumen)
        if r.removed and not w.mover_quitadas:
            self._log("Las quitadas siguen en la carpeta; para moverlas a «Quitadas», "
                      "actualiza la descarga marcando esa opción.")
        if w.folder.is_dir():
            self.ultima_carpeta = w.folder
            self.btn_archivo.setVisible(True)
            self.btn_archivo.setToolTip(f"Abrir {w.folder} (incluye la lista {w.album or w.folder.name}.m3u8)")
            if w.origen:
                self.ajustes.agregar_reciente(w.origen, w.album or w.folder.name, w.folder)
        if r.failed and not r.ok and not cancelado:
            # Si no se descargó nada, avisar en grande y abrir el log: ahí está el detalle
            from ..download import pista_error

            self.btn_log.setChecked(True)
            t, motivo = r.failed[0]
            pista = pista_error(motivo)
            ofrecer = "yt-dlp" in pista   # 403 / nsig / «not a bot»: se arregla actualizando yt-dlp
            caja = self._caja_fallo_descarga(
                f"No se pudo descargar ninguna canción ({len(r.failed)} fallidas).\n\n"
                f"Primer error («{t.label}»):\n{motivo}" + (f"\n\n{pista}" if pista else ""),
                ofrecer,
            )
            caja.exec()
            if ofrecer and caja.clickedButton() is self.btn_actualizar_aviso:
                self._actualizar_ytdlp()

    def _caja_fallo_descarga(self, texto: str, ofrecer_actualizar: bool) -> QMessageBox:
        caja = QMessageBox(QMessageBox.Warning, "Descargar audio", texto, QMessageBox.Ok, self)
        self.btn_actualizar_aviso = None
        if ofrecer_actualizar:
            self.btn_actualizar_aviso = caja.addButton("Actualizar yt-dlp ahora", QMessageBox.AcceptRole)
        return caja

    # yt-dlp ──────────────────────────────────────────────────────────────────

    def _comprobar_ytdlp(self, hoy=None):
        """Al arrancar: si yt-dlp tiene más de DIAS_AVISO días, mostrar la franja (nunca un diálogo)."""
        v = actualizar.version_ytdlp()
        dias = actualizar.dias_desde_version(v, hoy)
        if dias is not None and dias > actualizar.DIAS_AVISO:
            self.lbl_aviso_ytdlp.setText(f"{texto_version(v, hoy)}. Si las descargas fallan "
                                         "(403, «not a bot»), actualízalo.")
            self.aviso_ytdlp.setVisible(True)

    def _actualizar_ytdlp(self):
        if self.ocupado:
            self.lbl_fase.setText("Espera a que termine la conversión o descarga para actualizar yt-dlp")
            return
        d = abrir_actualizar(self)
        if d is not None and d.ok:
            self.aviso_ytdlp.setVisible(False)

    def _filas_seleccionadas(self) -> list[int]:
        return sorted({self.proxy.mapToSource(i).row() for i in self.tabla.selectionModel().selectedRows()})

    def _menu_contextual(self, pos):
        rows = self._filas_seleccionadas()
        if not rows:
            return
        t = self.model.tracks[rows[0]]
        menu = QMenu(self)
        a_abrir = menu.addAction("Abrir en YouTube", lambda: self._abrir(rows))
        a_abrir.setEnabled(any(self.model.tracks[r].youtube_url for r in rows))
        menu.addAction("Copiar enlace", self._copiar_seleccion).setEnabled(a_abrir.isEnabled())
        menu.addAction("Buscar a mano en YouTube…", lambda: self._buscar_a_mano(t))
        menu.addSeparator()
        libre = not self.ocupado
        if len(rows) == 1:
            menu.addAction(self.accion_elegir)   # Ctrl+E
            self.accion_elegir.setEnabled(libre)
        menu.addAction("Marcar como correcta", lambda: self._marcar_correctas(rows)).setEnabled(
            libre and any(self._se_puede_marcar(r) for r in rows))
        menu.addAction("Reintentar búsqueda", lambda: self._buscar_filas(rows, use_cache=False)).setEnabled(libre)
        menu.addAction("Pegar otro enlace…", lambda: self.tabla.edit(
            self.proxy.mapFromSource(self.model.index(rows[0], TrackTableModel.COL_ENLACE)))).setEnabled(libre)
        menu.addSeparator()
        menu.addAction("Descargar seleccionadas…", lambda: self._descargar(rows)).setEnabled(
            libre and any(self.model.tracks[r].youtube_url for r in rows))
        menu.addAction("Quitar de la lista", self._quitar_seleccion).setEnabled(libre)
        menu.exec(self.tabla.viewport().mapToGlobal(pos))

    # Correcciones manuales ───────────────────────────────────────────────────

    def _recordar(self, row: int):
        """Guarda en la caché la elección manual de la fila (o la olvida si no tiene enlace)."""
        if self.ajustes["use_cache"] and 0 <= row < len(self.model.tracks):
            youtube.recordar_eleccion(CACHE_PATH, self.model.tracks[row])

    def _fila_actual(self) -> int | None:
        """Fila (del modelo) seleccionada si hay exactamente una."""
        rows = self._filas_seleccionadas()
        return rows[0] if len(rows) == 1 else None

    def _seleccionar_fila_proxy(self, fila_proxy: int) -> bool:
        """Selecciona la fila visible `fila_proxy` (acotada al final). False si no hay filas."""
        n = self.proxy.rowCount()
        if not n:
            return False
        idx = self.proxy.index(min(fila_proxy, n - 1), 0)
        self.tabla.selectionModel().setCurrentIndex(
            idx, QItemSelectionModel.ClearAndSelect | QItemSelectionModel.Rows)
        self.tabla.scrollTo(idx)
        return True

    def _fila_proxy(self, row: int) -> int:
        return self.proxy.mapFromSource(self.model.index(row, 0)).row()

    def _ir_a_fila(self, row: int):
        """Lleva a la canción pulsada en la onda (quita el filtro si la esconde)."""
        if self._fila_proxy(row) < 0:
            self.filtro_texto.clear()
            self.filtro_estado.setCurrentIndex(FILTRO_TODAS)
        self._seleccionar_fila_proxy(self._fila_proxy(row))

    def _tras_corregir(self, fila_proxy: int):
        """Con el filtro «Dudosas», la corregida desaparece: se selecciona la siguiente."""
        if self.filtro_estado.currentIndex() == FILTRO_DUDOSAS and fila_proxy >= 0:
            if self._seleccionar_fila_proxy(fila_proxy):
                self.lbl_fase.setText(f"Siguiente dudosa seleccionada: {atajo('Ctrl+E')} para elegir su versión")

    def _se_puede_marcar(self, row: int) -> bool:
        t = self.model.tracks[row]
        return bool(t.youtube_url) and t.status in (Status.DOUBTFUL, Status.FAILED)

    def _marcar_correctas(self, rows: list[int]):
        if self.ocupado:
            return
        primera = min((self._fila_proxy(r) for r in rows), default=-1)
        marcadas = [r for r in rows if self.model.marcar_correcta(r)]
        for r in marcadas:
            self._recordar(r)
        if marcadas:
            n = len(marcadas)
            self.lbl_fase.setText("Marcada como correcta" if n == 1 else f"{n} canciones marcadas como correctas")
            self._tras_corregir(primera)

    def _elegir_version(self, revision: bool = False) -> int:
        """Abre «Elegir otra versión» para la fila seleccionada. Devuelve el resultado del diálogo."""
        row = self._fila_actual()
        if self.ocupado:
            return 0
        if row is None:
            self.lbl_fase.setText("Selecciona una canción para elegir otra versión")
            return 0
        t = self.model.tracks[row]
        dlg = DialogoCandidatos(dataclasses.replace(t), self.ajustes.snapshot(), self.ajustes["theme"],
                                revision=revision, parent=self)
        r = dlg.exec()
        if self.ocupado or row >= len(self.model.tracks) or self.model.tracks[row] is not t:
            return 0   # la fila cambió mientras el diálogo estaba abierto
        if r == QDialog.Accepted and dlg.elegido is not None:
            self._usar_candidato(row, dlg.elegido, dlg.candidatos)
        elif dlg.candidatos and not t.candidates:
            t.candidates = list(dlg.candidatos)   # la próxima vez no hay que buscarlos
        return r

    def _usar_candidato(self, row: int, cand, candidatos: list | None = None):
        fila_proxy = self._fila_proxy(row)
        self.model.usar_candidato(row, cand, candidatos)
        self._recordar(row)
        self.lbl_fase.setText(f"Versión elegida para «{self.model.tracks[row].label}»: {cand.title}")
        self._tras_corregir(fila_proxy)

    def _revisar_dudosas(self):
        """Recorre las dudosas con el diálogo de candidatos hasta terminar o cerrar."""
        if self.ocupado:
            return
        self.filtro_texto.clear()
        self.filtro_estado.setCurrentIndex(FILTRO_DUDOSAS)
        pos = 0
        while pos < self.proxy.rowCount() and self._seleccionar_fila_proxy(pos):
            r = self._elegir_version(revision=True)
            if r == DialogoCandidatos.SALTAR:
                pos += 1          # sigue dudosa: la siguiente está una fila más abajo
            elif r != QDialog.Accepted:
                return            # «Terminar revisión»
        self.lbl_fase.setText("No quedan canciones dudosas" if not self.proxy.rowCount()
                              else "Revisión terminada: las saltadas siguen como dudosas")

    def _doble_clic(self, index):
        if index.column() == TrackTableModel.COL_ENLACE and self.model.editable:
            return   # la celda de enlace se edita
        t = self.model.tracks[self.proxy.mapToSource(index).row()]
        if t.youtube_url:
            QDesktopServices.openUrl(QUrl(t.youtube_url))
        elif t.status not in (Status.PENDING, Status.SEARCHING):
            self._buscar_a_mano(t)

    def _buscar_a_mano(self, t):
        consulta = QUrl.toPercentEncoding(t.label).data().decode()
        QDesktopServices.openUrl(QUrl(f"https://www.youtube.com/results?search_query={consulta}"))

    def _abrir(self, rows):
        for r in rows[:10]:
            if self.model.tracks[r].youtube_url:
                QDesktopServices.openUrl(QUrl(self.model.tracks[r].youtube_url))

    def _copiar_seleccion(self):
        urls = [self.model.tracks[r].youtube_url for r in self._filas_seleccionadas() if self.model.tracks[r].youtube_url]
        if urls:
            QGuiApplication.clipboard().setText("\n".join(urls))

    def _quitar_seleccion(self):
        if self.ocupado:
            self.lbl_fase.setText("No se pueden quitar canciones mientras hay trabajo en curso")
            return
        filas = self._filas_seleccionadas()
        if not filas:
            return
        self._quitadas.append(self.model.quitar(filas))
        t = self._quitadas[-1][0][1]
        self._texto_quitadas = f"Quitada «{t.label}»" if len(filas) == 1 else f"Quitadas {len(filas)} canciones"
        self.lbl_fase.setText(self._texto_quitadas)
        self._mostrar_estado()   # por si el texto es el mismo de antes

    def _deshacer_quitar(self):
        if self.ocupado or not self._quitadas:
            return
        quitadas = self._quitadas.pop()
        self.model.reponer(quitadas)
        n = len(quitadas)
        self.lbl_fase.setText("Canción devuelta a la lista" if n == 1 else f"{n} canciones devueltas a la lista")
        fila = self._fila_proxy(quitadas[0][0])
        if fila >= 0:   # -1 si el filtro la esconde
            self._seleccionar_fila_proxy(fila)
        self.tabla.setFocus(Qt.OtherFocusReason)

    def _reintentar_fallidas(self):
        rows = [i for i, t in enumerate(self.model.tracks) if t.status in (Status.FAILED, Status.PENDING)]
        self._buscar_filas(rows, use_cache=False)

    def _copiar_todo(self):
        urls = [t.youtube_url for t in self.model.tracks if t.youtube_url]
        QGuiApplication.clipboard().setText("\n".join(urls))
        self.lbl_fase.setText(f"{plural(len(urls), 'enlace copiado', 'enlaces copiados')} al portapapeles")

    def _descargar(self, filas: list[int] | None = None):
        """Descarga todas las canciones con enlace o, con `filas`, solo esas."""
        from ..download import ffmpeg_disponible

        # Copias de toda la lista (la numeración 01, 02… sigue la posición en la
        # playlist y la fila del modelo = índice en la lista del hilo); el hilo de
        # descarga no comparte objetos con el modelo. Las no elegidas van sin enlace.
        elegidas = None if filas is None else set(filas)
        tracks = [dataclasses.replace(t) if elegidas is None or i in elegidas
                  else dataclasses.replace(t, youtube_url="")
                  for i, t in enumerate(self.model.tracks)]
        n = sum(bool(t.youtube_url) for t in tracks)
        if self.ocupado or not n:
            return
        dlg = DialogoDescarga(n, Path(self.ajustes["audio_dir"]),
                              self.carpeta_auto or self.nombre_lista or "Lista de canciones",
                              self.ajustes["audio_format"], ffmpeg_disponible(), self, tracks=tracks)
        if self.origen_lista and (self.total_verificado != len(tracks) or not all(t.source_id for t in tracks)):
            dlg.bloquear_quitadas()
        if not dlg.exec():
            return
        self.ajustes["audio_format"] = dlg.formato_elegido()
        self.ajustes["audio_dir"] = str(dlg.salida)   # «Cambiar…» en el diálogo la recuerda
        self.btn_archivo.setVisible(False)
        self.model.limpiar_audio()
        self._lanzar(DownloadWorker(self.ajustes.snapshot(), tracks, dlg.salida / dlg.carpeta(),
                                    album=self.nombre_lista, origen=self.origen_lista,
                                    mover_quitadas=dlg.mover_quitadas()), guardar=False)

    def _carpeta_automatica(self) -> Path:
        """
        Subcarpeta para una descarga sin preguntar: la de esta misma lista si ya se descargó
        o una nueva. Nunca la de otra lista que se llame igual (se mezclarían).
        """
        base = Path(self.ajustes["audio_dir"])
        nombre = safe_filename(self.nombre_lista) or "Lista de canciones"
        k = 1
        while True:
            carpeta = base / (nombre if k == 1 else f"{nombre} ({k})")
            manifiesto = leer_manifiesto(carpeta) if carpeta.is_dir() else None
            if not carpeta.exists() or (self.origen_lista and (manifiesto or {}).get("origen") == self.origen_lista):
                return carpeta
            k += 1

    def _descargar_automatico(self):
        """«Descargar al terminar»: sin diálogo y sin las dudosas (podrían ser otra canción)."""
        dudosas = sum(t.status == Status.DOUBTFUL for t in self.model.tracks)
        tracks = [dataclasses.replace(t, youtube_url="") if t.status == Status.DOUBTFUL else dataclasses.replace(t)
                  for t in self.model.tracks]
        if not any(t.youtube_url for t in tracks):
            return
        carpeta = self._carpeta_automatica()
        self.carpeta_auto = carpeta.name   # «Descargar audio» propondrá la misma para las que falten
        self._log(f"Descarga automática en {carpeta}")
        if dudosas:
            self._log(f"{plural(dudosas, 'dudosa', 'dudosas')} sin descargar: revísalas y pulsa «Descargar audio».")
        self.model.limpiar_audio()
        d = DownloadWorker(self.ajustes.snapshot(), tracks, carpeta, album=self.nombre_lista, origen=self.origen_lista)
        d.dudosas, d.sin_dudosas = dudosas, True
        self._lanzar(d, guardar=False)

    # Actualizar una descarga (sincronizar) ───────────────────────────────────

    def _actualizar_descarga(self, carpeta: Path | None = None):
        """
        Vuelve a extraer la playlist de una carpeta ya descargada (su enlace está
        en el manifiesto), busca solo las canciones nuevas y descarga en esa
        carpeta con su formato: lo ya descargado se renumera, no se repite.
        """
        if self.ocupado:
            return
        if carpeta is None:
            elegida = QFileDialog.getExistingDirectory(self, "Actualizar descarga", self.ajustes["audio_dir"])
            if not elegida:
                return
            carpeta = Path(elegida)
        if not carpeta.is_dir():
            self.lbl_fase.setText(f"La carpeta «{carpeta}» ya no existe")
            return
        manifiesto = leer_manifiesto(carpeta)
        origen = (manifiesto or {}).get("origen", "")
        src = parse_source(origen) if origen else None
        if src is None:
            QMessageBox.information(
                self, "Actualizar descarga",
                f"«{carpeta.name}» no se descargó con la app o no tiene enlace de origen "
                f"(no hay {ARCHIVO_MANIFIESTO} o no guarda el enlace de la lista).\n\n"
                "Convierte la lista y pulsa «Descargar audio» para descargarla.")
            return
        mover = self._confirmar_actualizacion(carpeta, manifiesto)
        if mover is None:
            return
        self._cambiar_modo(0)
        self.url.setText(src.url)
        self._nueva_lista(origen=src.url)
        self._lanzar(Worker(self.ajustes.snapshot(), url=src.url, manifiesto=manifiesto,
                            sync_folder=carpeta, mover_quitadas=mover))

    def _confirmar_actualizacion(self, carpeta: Path, manifiesto: dict) -> bool | None:
        """Pregunta antes de actualizar. None = cancelar; si no, si mover las quitadas a «Quitadas»."""
        from ..download import CARPETA_QUITADAS

        nombre = manifiesto.get("nombre") or carpeta.name
        caja = QMessageBox(QMessageBox.Question, "Actualizar descarga",
                           f"Actualizar «{nombre}» en\n{carpeta}\n\n"
                           "Se vuelve a leer la lista original, se buscan en YouTube solo las "
                           "canciones nuevas y se descargan; las que ya están se renumeran si han "
                           "cambiado de posición.",
                           QMessageBox.Cancel, self)
        aceptar = caja.addButton("Actualizar", QMessageBox.AcceptRole)
        caja.setDefaultButton(aceptar)
        casilla = QCheckBox(f"Mover a «{CARPETA_QUITADAS}» las canciones que ya no están en la lista")
        caja.setCheckBox(casilla)
        caja.exec()
        if caja.clickedButton() is not aceptar:
            return None
        return casilla.isChecked()

    def _descargar_sincronizacion(self, w: Worker):
        """Tras la conversión de «Actualizar descarga»: descarga en su carpeta sin pasar por el diálogo."""
        from ..download import FORMATOS_AUDIO

        formato = (w.manifiesto or {}).get("formato")
        if formato not in FORMATOS_AUDIO:
            formato = self.ajustes["audio_format"]
        nombre = self.nombre_lista or (w.manifiesto or {}).get("nombre") or w.sync_folder.name
        # Como con el botón: se descargan las que tienen enlace (también las dudosas)
        tracks = [dataclasses.replace(t) for t in self.model.tracks]
        self.model.limpiar_audio()
        d = DownloadWorker(self.ajustes.snapshot(), tracks, w.sync_folder, album=nombre, origen=w.url,
                           mover_quitadas=w.mover_quitadas, formato=formato)
        d.dudosas = sum(t.status == Status.DOUBTFUL for t in tracks)
        self._lanzar(d, guardar=False)

    # Recientes ───────────────────────────────────────────────────────────────

    def _construir_menu_recientes(self):
        menu = self.menu_recientes
        menu.clear()
        for sub in menu.findChildren(QMenu):   # clear() no borra los submenús de la vez anterior
            sub.deleteLater()
        recientes = self.ajustes.recientes()
        libre = not self.ocupado
        if not recientes:
            menu.addAction("(sin listas recientes)").setEnabled(False)
        for r in recientes:
            texto = texto_reciente(r)
            if r["carpeta"]:
                sub = menu.addMenu(texto)
                sub.setToolTip(r["url"])
                sub.addAction("Convertir de nuevo", lambda r=r: self._abrir_reciente(r)).setEnabled(libre)
                sub.addAction("Actualizar descarga", lambda r=r: self._actualizar_descarga(Path(r["carpeta"]))
                              ).setEnabled(libre)
                sub.addAction("Abrir carpeta", lambda r=r: self._abrir_carpeta_reciente(r))
            else:
                a = menu.addAction(texto, lambda r=r: self._abrir_reciente(r))
                a.setToolTip(r["url"])
                a.setEnabled(libre)
        menu.addSeparator()
        menu.addAction("Actualizar una descarga…", lambda: self._actualizar_descarga()).setEnabled(libre)
        menu.addAction("Borrar recientes", self._borrar_recientes).setEnabled(bool(recientes))
        menu.setToolTipsVisible(True)

    def _abrir_reciente(self, r: dict):
        if self.ocupado:
            return
        self._cambiar_modo(0)
        self.url.setText(r["url"])
        self._convertir()

    def _abrir_carpeta_reciente(self, r: dict):
        carpeta = Path(r["carpeta"])
        if carpeta.is_dir():
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(carpeta)))
        else:
            self.lbl_fase.setText(f"La carpeta «{carpeta}» ya no existe")

    def _borrar_recientes(self):
        self.ajustes.borrar_recientes()
        self._refrescar()
        self.lbl_fase.setText("Lista de recientes borrada")

    # Abrir un .csv ───────────────────────────────────────────────────────────

    def _abrir_csv(self, ruta: Path | None = None):
        """
        Carga un .csv (de esta app o de Exportify) en la tabla. Las canciones que
        traen enlace lo conservan; si ninguna lo trae (Exportify), se buscan todas.
        """
        if self.ocupado:
            return
        if ruta is None:
            elegido, _ = QFileDialog.getOpenFileName(self, "Abrir .csv", self.ajustes["out_dir"], IMPORTABLES["csv"])
            if not elegido:
                return
            ruta = Path(elegido)
        try:
            nombre, tracks = from_csv(ruta)
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Abrir .csv", f"No se pudo abrir «{ruta.name}».\n\n{e}")
            return
        if not tracks:
            QMessageBox.warning(self, "Abrir .csv", f"«{ruta.name}» no contiene canciones.")
            return
        self._cambiar_modo(1)
        self.texto.clear()
        self._nueva_lista(tracks, nombre=nombre)
        self._log(f"Lista: {nombre} ({plural(len(tracks), 'canción', 'canciones')} de {ruta.name})")
        faltan = [i for i, t in enumerate(tracks) if t.status in (Status.PENDING, Status.FAILED)]
        if faltan and not any(t.youtube_url for t in tracks):
            self._buscar_filas(faltan, use_cache=True, guardar=True)   # Exportify: como una conversión
            return
        texto = f"Cargadas {plural(len(tracks), 'canción', 'canciones')} de {ruta.name}"
        if faltan:
            texto += f" · {len(faltan)} sin enlace: pulsa «Reintentar fallidas» para buscarlas"
        self.lbl_fase.setText(texto)

    def _exportar(self, ext: str):
        if self.ocupado:
            return
        carpeta = Path(self.ajustes["out_dir"])
        try:
            carpeta.mkdir(parents=True, exist_ok=True)   # el diálogo abre ahí (p. ej. enlaces/ aún sin crear)
        except OSError:
            pass
        inicial = str(carpeta / default_name(ext, self.nombre_lista))
        ruta, _ = QFileDialog.getSaveFileName(self, "Exportar", inicial, FORMATOS[ext])
        if not ruta:
            return
        try:
            n = export(self.model.tracks, Path(ruta))
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, "Exportar", str(e))
            return
        self.ultima_carpeta = Path(ruta).parent
        self.ajustes["out_dir"] = str(Path(ruta).parent)
        self.lbl_fase.setText(f"{'Exportada' if n == 1 else 'Exportadas'} {plural(n, 'fila', 'filas')} a {Path(ruta).name}")
        self.btn_archivo.setVisible(True)

    def _abrir_carpeta(self):
        if self.ultima_carpeta:
            QDesktopServices.openUrl(QUrl.fromLocalFile(str(self.ultima_carpeta)))

    def _abrir_ajustes(self):
        DialogoAjustes(self.ajustes, self).exec()
        self.chk_auto.setChecked(self.ajustes["auto_download"])
        self._cambiar_tamano(self.ajustes["text_size"])

    def _ajustar_tamanos(self):
        """Medidas que no salen de la hoja de estilos, al tamaño de texto elegido."""
        pantalla = self.screen().availableGeometry()
        self.setMinimumSize(min(px(ANCHO_MINIMO), pantalla.width()), min(px(ALTO_MINIMO), pantalla.height() - 40))
        self.logo.setPixmap(QIcon(str(ICON_PATH)).pixmap(px(32), px(32)))
        for control in (self.url, self.btn_pegar, self.btn_convertir):
            control.setFixedHeight(px(44))
        self.btn_convertir.setMinimumWidth(self.btn_pegar.sizeHint().width())
        self.texto.setFixedHeight(px(110))
        self.log_view.setFixedHeight(px(88))
        self.tabla.verticalHeader().setDefaultSectionSize(px(40))
        for chip in self.chips.values():
            chip.setIconSize(QSize(px(16), px(16)))
        self.vacio.ajustar_tamano()

    def _cambiar_tamano(self, tamano: int):
        """Cambia el tamaño de los textos al momento y lo recuerda."""
        tamano = tamano_valido(tamano, self.screen().availableGeometry().width())
        self.ajustes["text_size"] = tamano
        antes = px(1000)
        if tamano * 10 == antes:
            return
        aplicar_tema(QApplication.instance(), self.ajustes["theme"], tamano)
        self._ajustar_tamanos()
        for col, ancho in enumerate(ANCHOS_COLUMNAS):   # conserva las proporciones que haya elegido el usuario
            actual = self.tabla.columnWidth(col)        # 0 si está oculta
            self.tabla.setColumnWidth(col, round(actual * px(1000) / antes) if actual else px(ancho))
        renovar_iconos(self.findChildren(QAbstractButton))

    def _paso_tamano(self, paso: int):
        posibles = tamanos_posibles(self.screen().availableGeometry().width())
        i = posibles.index(tamano_valido(self.ajustes["text_size"], self.screen().availableGeometry().width()))
        self._cambiar_tamano(posibles[max(0, min(len(posibles) - 1, i + paso))])

    def _texto_tema(self):
        oscuro = self.ajustes["theme"] == "dark"
        texto = f"Cambiar al tema {'claro' if oscuro else 'oscuro'}"
        self.btn_tema.setToolTip(texto)
        self.btn_tema.setAccessibleName(texto)
        poner_icono(self.btn_tema, "sol" if oscuro else "luna", "muted")

    def _cambiar_tema(self):
        self.ajustes["theme"] = "light" if self.ajustes["theme"] == "dark" else "dark"
        aplicar_tema(QApplication.instance(), self.ajustes["theme"])
        self.model.set_tema(self.ajustes["theme"])
        self._texto_tema()
        renovar_iconos(self.findChildren(QAbstractButton))
        self._refrescar()   # los chips llevan el color en su punto

    def closeEvent(self, event):
        if self.ocupado:
            # Nunca destruir un QThread en marcha: se cancela y se cierra en _on_fin
            if not self._cerrar_al_terminar:
                r = QMessageBox.question(self, "Salir", "Hay una conversión o descarga en curso. ¿Quieres cancelarla y salir?")
                if r != QMessageBox.Yes:
                    event.ignore()
                    return
                self._cerrar_al_terminar = True
                self.worker.cancel.set()
                self.btn_cancelar.setEnabled(False)
                self.lbl_fase.setText("Cancelando para salir…")
            event.ignore()
            return
        if not esperar_busquedas():
            self._cerrar_al_terminar = True
            self.lbl_fase.setText("Esperando a que termine la búsqueda para salir…")
            self.setEnabled(False)
            event.ignore()
            QTimer.singleShot(100, self.close)
            return
        self._guardar_estado_ui()
        super().closeEvent(event)
