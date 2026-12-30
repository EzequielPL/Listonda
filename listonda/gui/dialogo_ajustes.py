"""Diálogo de ajustes."""

from PySide6.QtCore import QEvent, QObject, Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QMessageBox, QPushButton, QScrollArea, QSpinBox, QVBoxLayout, QWidget,
)

from .. import actualizar
from ..download import MAX_SIMULTANEAS
from .ajustes import DEFAULTS, Ajustes
from .constantes import CACHE_PATH, atajo
from .dialogo_actualizar import abrir_actualizar, texto_version
from .tema import px, repolish, tamano_valido, tamanos_posibles

VARIABLES = "Variables: {artist}, {title} y {album}"


def plantilla_valida(texto: str) -> bool:
    """¿Se puede buscar con esta plantilla? Vacía vale: se usa la normal."""
    try:
        return not texto.strip() or texto.format(artist="a", title="b", album="c") != texto
    except (KeyError, IndexError, ValueError, AttributeError):
        return False


class SinRueda(QObject):
    """La rueda desplaza el diálogo; sin esto cambiaría el campo que pase bajo el ratón."""

    def eventFilter(self, objeto, event):
        if event.type() == QEvent.Wheel:
            event.ignore()
            return True
        return super().eventFilter(objeto, event)


# ── Diálogo de ajustes ───────────────────────────────────────────────────────

class DialogoAjustes(QDialog):
    def __init__(self, ajustes: Ajustes, parent=None):
        super().__init__(parent)
        self.ajustes = ajustes
        self.setWindowTitle("Ajustes")
        self.setMinimumWidth(px(560))
        self.grupos: list[QGroupBox] = []

        self.tamano = QComboBox()
        self.tamano.setToolTip(f"También con {atajo('Ctrl++')}, {atajo('Ctrl+-')} y {atajo('Ctrl+0')} (normal)")
        ancho = self.screen().availableGeometry().width()
        for t in tamanos_posibles(ancho):
            self.tamano.addItem(f"{t} %" + (" (normal)" if t == 100 else ""), t)
        self.tamano.setCurrentIndex(self.tamano.findData(tamano_valido(ajustes["text_size"], ancho)))
        self.mostrar_nav = QCheckBox("Mostrar el navegador al leer la lista")
        self.mostrar_nav.setChecked(not ajustes["headless"])
        self.n_results = QSpinBox(minimum=1, maximum=10, value=ajustes["n_results"])
        self.plantilla = QLineEdit(ajustes["query_template"])
        self.lbl_plantilla = QLabel(VARIABLES, objectName="muted")
        self.plantilla.textChanged.connect(self._validar_plantilla)
        self.scroll_pausa = QDoubleSpinBox(minimum=0.2, maximum=5, singleStep=0.1, value=ajustes["scroll_pause"], suffix=" s")
        self.fin_vueltas = QSpinBox(minimum=2, maximum=40, value=ajustes["end_rounds"])
        self.usar_cache = QCheckBox("Recordar búsquedas anteriores (más rápido)")
        self.usar_cache.setChecked(ajustes["use_cache"])
        self.auto_guardar = QCheckBox("Guardar los enlaces en un .txt al terminar")
        self.auto_guardar.setChecked(ajustes["auto_save"])
        self.carpeta = QLineEdit(ajustes["out_dir"])
        self.carpeta_audio = QLineEdit(ajustes["audio_dir"])
        self.carpeta_audio.setToolTip("Cada lista se descarga en una subcarpeta con su nombre")
        self.clip = QCheckBox("Copiar cada enlace al portapapeles")
        self.clip.setToolTip("Útil con MediaHuman u otros gestores que detectan enlaces del portapapeles.\n"
                             "Solo se copian las encontradas y las manuales, no las dudosas.")
        self.clip.setChecked(ajustes["clipboard"])
        self.pausa = QDoubleSpinBox(minimum=0, maximum=10, singleStep=0.5, value=ajustes["pause"], suffix=" s")
        self.pausa.setToolTip("Espera entre una copia y la siguiente para que el gestor las detecte todas")
        self.auto_descargar = QCheckBox("Descargar al terminar de convertir")
        self.auto_descargar.setToolTip("Las dudosas no se descargan solas: revísalas y pulsa «Descargar audio»")
        self.auto_descargar.setChecked(ajustes["auto_download"])
        self.simultaneas = QSpinBox(minimum=1, maximum=MAX_SIMULTANEAS, value=ajustes["simultaneas"])
        self.simultaneas.setSuffix(f"  (de 1 a {MAX_SIMULTANEAS})")
        self.simultaneas.setToolTip("Más descargas a la vez tardan menos, pero YouTube puede empezar a rechazarlas.\n"
                                    "Si ves errores 403 o 429, baja este número.")
        for numero in (self.simultaneas, self.n_results, self.scroll_pausa, self.fin_vueltas, self.pausa):
            numero.lineEdit().setTextMargins(8, 0, 0, 0)   # Qt no aplica la hoja de estilos a este campo
        sin_rueda = SinRueda(self)
        for campo in (self.tamano, self.simultaneas, self.n_results, self.scroll_pausa, self.fin_vueltas, self.pausa):
            campo.installEventFilter(sin_rueda)
        for campo in (self.scroll_pausa, self.fin_vueltas):
            campo.setToolTip("Súbelo si faltan canciones al final de una lista larga")
        self.clip.toggled.connect(self.pausa.setEnabled)
        self.pausa.setEnabled(self.clip.isChecked())
        vaciar = self.btn_vaciar = QPushButton("Borrar búsquedas guardadas…")
        vaciar.clicked.connect(self._vaciar_cache)

        apariencia = self._grupo("Apariencia")
        apariencia.addRow("Tamaño de los textos", self.tamano)
        carpetas = self._grupo("Carpetas")
        carpetas.addRow("Carpeta de enlaces", self._fila_carpeta(self.carpeta, "Carpeta de enlaces"))
        carpetas.addRow("", self.auto_guardar)
        carpetas.addRow("Carpeta de audio", self._fila_carpeta(self.carpeta_audio, "Carpeta de audio"))
        descargas = self._grupo("Descargas")
        descargas.addRow("Descargas simultáneas", self.simultaneas)
        descargas.addRow("", self.auto_descargar)
        portapapeles = self._grupo("Portapapeles (MediaHuman)")
        portapapeles.addRow("", self.clip)
        portapapeles.addRow("Pausa entre enlaces", self.pausa)
        busqueda = self._grupo("Búsqueda")
        busqueda.addRow("Búsqueda en YouTube", self.plantilla)
        busqueda.addRow("", self.lbl_plantilla)
        busqueda.addRow("Candidatos por canción", self.n_results)
        busqueda.addRow("", self.usar_cache)
        fila_vaciar = QHBoxLayout()
        fila_vaciar.addWidget(vaciar)
        fila_vaciar.addStretch(1)
        busqueda.addRow("", fila_vaciar)
        avanzado = self._grupo("Avanzado")
        avanzado.addRow("Pausa al bajar por la lista", self.scroll_pausa)
        avanzado.addRow("Intentos al final de la lista", self.fin_vueltas)
        avanzado.addRow("", self.mostrar_nav)
        # yt-dlp: los errores 403 / «nsig» / «not a bot» suelen arreglarse actualizándolo
        self.lbl_ytdlp = QLabel(texto_version(actualizar.version_ytdlp()), objectName="muted")
        self.btn_actualizar = QPushButton("Actualizar yt-dlp…")
        self.btn_actualizar.setToolTip("Descarga la última versión de yt-dlp (arregla la mayoría de errores 403)")
        self.btn_actualizar.clicked.connect(self._actualizar_ytdlp)
        fila_ytdlp = QHBoxLayout()
        fila_ytdlp.addWidget(self.lbl_ytdlp, 1)
        fila_ytdlp.addWidget(self.btn_actualizar)
        mantenimiento = self._grupo("Mantenimiento")
        mantenimiento.addRow(fila_ytdlp)

        botones = QDialogButtonBox(QDialogButtonBox.Save | QDialogButtonBox.Cancel)
        botones.button(QDialogButtonBox.Save).setText("Guardar")
        botones.button(QDialogButtonBox.Save).setObjectName("primary")
        botones.button(QDialogButtonBox.Cancel).setText("Cancelar")
        botones.accepted.connect(self.accept)
        botones.rejected.connect(self.reject)
        # Los grupos se desplazan si no caben en la pantalla; Guardar y Cancelar quedan siempre a la vista
        pagina = QWidget(objectName="paginaAjustes")
        grupos = QVBoxLayout(pagina)
        grupos.setContentsMargins(20, 0, 20, 8)
        grupos.setSpacing(4)
        for grupo in self.grupos:
            grupos.addWidget(grupo)
        grupos.addStretch(1)
        zona = self.zona = QScrollArea(widgetResizable=True)
        zona.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        zona.setWidget(pagina)
        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(0)
        lay.addWidget(zona, 1)
        botones.setContentsMargins(20, 12, 20, 16)
        lay.addWidget(botones)
        self.ensurePolished()
        for w in pagina.findChildren(QWidget):   # medir con la letra de la hoja de estilos
            w.ensurePolished()
        self._alinear_etiquetas()
        for grupo in self.grupos:   # las etiquetas han crecido: que los formularios vuelvan a medirse
            grupo.layout().invalidate()
        grupos.invalidate()
        alto = pagina.sizeHint().height() + botones.sizeHint().height() + 12
        ancho = pagina.minimumSizeHint().width() + zona.verticalScrollBar().sizeHint().width() + 4
        self.resize(max(px(580), ancho), min(alto, self.screen().availableGeometry().height() - 80, px(760)))

    def _alinear_etiquetas(self):
        """Cada formulario mide sus etiquetas por separado: con un ancho común, los campos quedan en columna."""
        etiquetas = [g.layout().labelForField(g.layout().itemAt(i, QFormLayout.FieldRole).widget()
                                              or g.layout().itemAt(i, QFormLayout.FieldRole).layout())
                     for g in self.grupos for i in range(g.layout().rowCount())
                     if g.layout().itemAt(i, QFormLayout.FieldRole) is not None]
        etiquetas = [e for e in etiquetas if isinstance(e, QLabel)]
        ancho = max(e.sizeHint().width() for e in etiquetas)
        for e in etiquetas:
            e.setMinimumWidth(ancho)

    def _grupo(self, titulo: str) -> QFormLayout:
        """Crea un QGroupBox (se añade al diálogo en orden) y devuelve su formulario."""
        grupo = QGroupBox(titulo)
        form = QFormLayout(grupo)
        form.setVerticalSpacing(10)
        form.setHorizontalSpacing(12)
        form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.grupos.append(grupo)
        return form

    def _fila_carpeta(self, campo: QLineEdit, titulo: str) -> QHBoxLayout:
        examinar = QPushButton("Examinar…")
        campo.setAccessibleName(titulo)
        examinar.setAccessibleName(f"Examinar: {titulo}")
        examinar.clicked.connect(lambda: self._elegir_carpeta(campo, titulo))
        fila = QHBoxLayout()
        fila.setSpacing(8)
        fila.addWidget(campo, 1)
        fila.addWidget(examinar)
        return fila

    def _elegir_carpeta(self, campo: QLineEdit, titulo: str):
        d = QFileDialog.getExistingDirectory(self, titulo, campo.text())
        if d:
            campo.setText(d)

    def _vaciar_cache(self):
        caja = QMessageBox(QMessageBox.Warning, "Borrar búsquedas guardadas",
                           "¿Borrar las búsquedas guardadas?\n\nTambién se olvidan las versiones que elegiste a mano. "
                           "Las listas se volverán a buscar en YouTube. No se puede deshacer.",
                           QMessageBox.NoButton, self)
        borrar = caja.addButton("Borrar", QMessageBox.DestructiveRole)
        cancelar = caja.addButton("Cancelar", QMessageBox.RejectRole)
        caja.setDefaultButton(cancelar)
        caja.exec()
        if caja.clickedButton() is not borrar:
            return
        CACHE_PATH.unlink(missing_ok=True)
        self.btn_vaciar.setText("Búsquedas borradas")
        self.btn_vaciar.setEnabled(False)

    def _validar_plantilla(self):
        ok = plantilla_valida(self.plantilla.text())
        self.plantilla.setProperty("state", "" if ok else "invalid")
        self.lbl_plantilla.setText(VARIABLES if ok else "Usa al menos una de estas: {artist}, {title}, {album}")
        self.lbl_plantilla.setProperty("invalido", not ok)
        repolish(self.plantilla)
        repolish(self.lbl_plantilla)

    def _actualizar_ytdlp(self):
        abrir_actualizar(self)

    def accept(self):
        if not plantilla_valida(self.plantilla.text()):
            self._validar_plantilla()
            self.plantilla.setFocus()
            self.zona.ensureWidgetVisible(self.plantilla)
            return
        a = self.ajustes
        a["text_size"] = self.tamano.currentData()
        a["headless"] = not self.mostrar_nav.isChecked()
        a["n_results"] = self.n_results.value()
        a["query_template"] = self.plantilla.text().strip() or DEFAULTS["query_template"]
        a["scroll_pause"] = self.scroll_pausa.value()
        a["end_rounds"] = self.fin_vueltas.value()
        a["simultaneas"] = self.simultaneas.value()
        a["auto_download"] = self.auto_descargar.isChecked()
        a["use_cache"] = self.usar_cache.isChecked()
        a["clipboard"] = self.clip.isChecked()
        a["pause"] = self.pausa.value()
        a["auto_save"] = self.auto_guardar.isChecked()
        a["out_dir"] = self.carpeta.text().strip() or DEFAULTS["out_dir"]
        a["audio_dir"] = self.carpeta_audio.text().strip() or DEFAULTS["audio_dir"]
        super().accept()
