"""Pruebas de la interfaz gráfica sin pantalla (QT_QPA_PLATFORM=offscreen)."""

import dataclasses
import os
import threading

import pytest

pytest.importorskip("PySide6")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMimeData, QPointF, QSettings, Qt, QUrl  # noqa: E402
from PySide6.QtGui import QColor, QDropEvent  # noqa: E402
from PySide6.QtWidgets import QApplication, QMessageBox  # noqa: E402

from listonda.models import Status, Track  # noqa: E402

ENLACE = "https://open.spotify.com/playlist/37i9dQZF1DXcBWIGoYBM5M"


pytestmark = pytest.mark.usefixtures("limpiar_ventanas")


@pytest.fixture
def ajustes(tmp_path):
    from listonda.gui import Ajustes

    return Ajustes(QSettings(str(tmp_path / "ajustes.ini"), QSettings.IniFormat))


@pytest.fixture
def ventana(app, ajustes):
    from listonda.gui import MainWindow

    w = MainWindow(ajustes)
    yield w
    w.worker = None
    w.close()


# ── Textos ───────────────────────────────────────────────────────────────────

def test_plural():
    from listonda.gui.constantes import plural

    assert plural(1, "canción", "canciones") == "1 canción"
    assert plural(0, "canción", "canciones") == "0 canciones"
    assert plural(2, "dudosa") == "2 dudosas"


def test_chips_y_estado_sin_enlace(ventana):
    assert not any(c.isVisibleTo(ventana) for c in ventana.chips.values())   # tabla vacía: sin chips
    ventana.model.set_tracks([Track(title="A", status=Status.FAILED), Track(title="B", status=Status.OK,
                                                                             youtube_url="https://youtu.be/x")])
    assert all(c.isVisibleTo(ventana) for c in ventana.chips.values())
    assert "1 sin enlace" in ventana.chips[Status.FAILED].text()
    assert "1 encontrada" in ventana.chips[Status.OK].text() and "encontradas" not in ventana.chips[Status.OK].text()
    m = ventana.model
    assert m.data(m.index(0, m.COL_ESTADO)) == "●  sin enlace"


def test_ayuda_lista_de_texto_singular(ventana):
    ventana._cambiar_modo(1)
    ventana.texto.setPlainText("Rosalía - Despechá")
    assert ventana.lbl_ayuda.text() == "1 canción"


# ── Colores por tema ─────────────────────────────────────────────────────────

def _contraste(a: str, b: str) -> float:
    def lum(h):
        c = [int(h[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        c = [x / 12.92 if x <= 0.03928 else ((x + 0.055) / 1.055) ** 2.4 for x in c]
        return 0.2126 * c[0] + 0.7152 * c[1] + 0.0722 * c[2]
    x, y = sorted((lum(a), lum(b)))
    return (y + 0.05) / (x + 0.05)


@pytest.mark.parametrize("tema", ["light", "dark"])
def test_colores_estado_legibles(tema):
    from listonda.gui.tema import PALETAS, colores_estado

    colores = colores_estado(tema)
    assert set(colores) == set(Status)
    for fondo in ("card", "alt", "input"):
        for estado, color in colores.items():
            assert _contraste(color, PALETAS[tema][fondo]) >= 4.5, (tema, estado, fondo)


def test_modelo_cambia_color_con_el_tema(ventana):
    from listonda.gui.tema import PALETAS, colores_estado

    m = ventana.model
    m.set_tracks([Track(title="A", status=Status.OK)])
    cambios = []
    m.dataChanged.connect(lambda *a: cambios.append(a))
    tema_antes = ventana.ajustes["theme"]
    ventana._cambiar_tema()
    tema = ventana.ajustes["theme"]
    assert tema != tema_antes and cambios
    assert m.data(m.index(0, m.COL_ESTADO), Qt.ForegroundRole) == QColor(PALETAS[tema]["muted"])   # lo normal, en gris
    m.tracks[0].status = Status.DOUBTFUL
    assert m.data(m.index(0, m.COL_ESTADO), Qt.ForegroundRole) == QColor(colores_estado(tema)[Status.DOUBTFUL])
    assert colores_estado(tema)[Status.OK] == ventana.chips[Status.OK].color


# ── Arrastrar y soltar ───────────────────────────────────────────────────────

def _soltar(w, mime):
    ev = QDropEvent(QPointF(10, 10), Qt.CopyAction, mime, Qt.LeftButton, Qt.NoModifier)
    w.dropEvent(ev)
    return ev


def test_soltar_enlace_rellena_y_convierte(ventana):
    llamadas = []
    ventana._convertir = lambda: llamadas.append(ventana.url.text())   # sin lanzar Playwright
    ventana._cambiar_modo(1)
    mime = QMimeData()
    mime.setText(f"Escucha esto: {ENLACE}?si=abc")
    _soltar(ventana, mime)
    assert ventana.modo == 0
    assert ventana.url.text() == ENLACE
    assert llamadas == [ENLACE]
    assert ventana.tarjeta_entrada.property("drop") is False


def test_soltar_txt_pasa_a_lista_de_texto(ventana, tmp_path):
    archivo = tmp_path / "lista.txt"
    archivo.write_bytes("Bruno Mars - Locked Out of Heaven\nRosalía - Despechá\n".encode("utf-8") + b"\xff\n")
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(archivo))])
    _soltar(ventana, mime)
    assert ventana.modo == 1
    assert "Rosalía - Despechá" in ventana.texto.toPlainText()
    assert ventana.lbl_ayuda.text() == "2 canciones"


def test_soltar_otra_cosa_no_hace_nada(ventana):
    mime = QMimeData()
    mime.setText("hola")
    _soltar(ventana, mime)
    assert ventana.url.text() == ""


# ── B4: nombre del .txt auto-guardado ────────────────────────────────────────

def test_autoguardado_sobrescribe_misma_lista(tmp_path):
    from listonda.gui.ventana import ruta_autoguardado

    primera = ruta_autoguardado(tmp_path, "Mi lista: 2024")
    primera.write_text("x")
    assert ruta_autoguardado(tmp_path, "Mi lista: 2024") == primera
    sin_nombre = ruta_autoguardado(tmp_path, "")
    assert sin_nombre.name.startswith("youtube_links_") and not sin_nombre.exists()


# ── B3: al portapapeles solo las seguras ─────────────────────────────────────

def test_portapapeles_no_copia_dudosas(monkeypatch):
    from listonda import youtube
    from listonda.gui import DEFAULTS, Worker

    class Falso:
        def __init__(self, **kw):
            pass

        def match(self, t, cancel, use_cache=True):
            t.youtube_url = f"https://www.youtube.com/watch?v={t.title:_<11}"
            t.status = Status.DOUBTFUL if t.title == "dudosa" else Status.OK

        def save_cache(self):
            pass

    monkeypatch.setattr(youtube, "YouTubeMatcher", Falso)
    opts = dict(DEFAULTS, clipboard=True, pause=0, use_cache=False)
    w = Worker(opts, items=[(0, Track(title="buena")), (1, Track(title="dudosa"))])
    copiados = []
    w.copy_request.connect(copiados.append)
    w._buscar()
    assert len(copiados) == 1 and "buena" in copiados[0]


# ── Cierre y estado persistente ──────────────────────────────────────────────

def test_cerrar_sin_trabajo_guarda_estado(app, ajustes):
    from listonda.gui import MainWindow

    w = MainWindow(ajustes)
    w._cambiar_modo(1)
    w.btn_log.setChecked(True)
    assert w.close()
    assert ajustes.get_bytes("ui/geometry") is not None
    assert ajustes.get_bytes("ui/header") is not None
    w2 = MainWindow(ajustes)
    assert w2.modo == 1 and w2.seg_texto.isChecked()
    assert not w2.btn_log.isChecked()   # el registro siempre arranca cerrado
    w2.close()


class _WorkerFalso:
    errores = 0

    def __init__(self):
        self.cancel = threading.Event()
        self.corriendo = True

    def isRunning(self):
        return self.corriendo

    def deleteLater(self):
        pass


def test_cerrar_con_trabajo_pregunta_y_espera(app, ajustes, monkeypatch):
    from listonda.gui import MainWindow

    w = MainWindow(ajustes)
    w.show()
    falso = _WorkerFalso()
    w.worker = falso
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.No)
    assert not w.close()
    assert not falso.cancel.is_set()

    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.Yes)
    assert not w.close()                 # no se cierra con el hilo en marcha
    assert falso.cancel.is_set() and w._cerrar_al_terminar and w.isVisible()

    falso.corriendo = False              # el hilo termina
    w._on_fin(falso, guardar=False)
    app.processEvents()
    assert not w.isVisible()


def test_ocupado_desactiva_acciones(ventana):
    ventana.model.set_tracks([Track(title="A", status=Status.OK, youtube_url="https://youtu.be/x")])
    ventana.worker = _WorkerFalso()
    ventana._set_ocupado(True)
    assert not ventana.btn_copiar.isEnabled() and not ventana.btn_exportar.isEnabled()
    assert not ventana.btn_descargar.isEnabled()
    m = ventana.model
    assert not m.flags(m.index(0, m.COL_ENLACE)) & Qt.ItemIsEditable
    ventana.worker = None
    ventana._set_ocupado(False)
    assert ventana.btn_copiar.isEnabled() and m.flags(m.index(0, m.COL_ENLACE)) & Qt.ItemIsEditable


def test_enlace_no_youtube_avisa(ventana):
    ventana.model.set_tracks([Track(title="A")])
    m = ventana.model
    assert not m.setData(m.index(0, m.COL_ENLACE), "https://example.com/x")
    assert "no es un enlace de YouTube" in ventana.lbl_fase.texto_completo()


# ── Ajustes ──────────────────────────────────────────────────────────────────

def test_dialogo_ajustes_portapapeles(app, ajustes):
    from listonda.gui import DEFAULTS, DialogoAjustes

    assert DEFAULTS["clipboard"] is False
    d = DialogoAjustes(ajustes)
    assert [g.title() for g in d.grupos] == ["Apariencia", "Carpetas", "Descargas", "Portapapeles (MediaHuman)", "Búsqueda", "Avanzado",
                                         "Mantenimiento"]
    assert not d.clip.isChecked() and not d.pausa.isEnabled()
    d.clip.setChecked(True)
    d.pausa.setValue(2.5)
    d.accept()
    assert ajustes["clipboard"] is True and ajustes["pause"] == 2.5


# ── F2 / B2: elegir otra versión y correcciones persistentes ─────────────────

def _cands():
    from listonda.youtube import Candidate

    return [Candidate("aaaaaaaaaaa", "Canción (Official)", "Artista - Topic", 200, 0.9),
            Candidate("bbbbbbbbbbb", "Canción (Live)", "Otro", 215, 0.3)]


@pytest.fixture
def recordadas(monkeypatch):
    from listonda import youtube

    llamadas = []
    monkeypatch.setattr(youtube, "recordar_eleccion",
                        lambda ruta, t: llamadas.append((t.youtube_url, t.status)))
    return llamadas


def _dudosa(titulo="T", **kw):
    c = _cands()
    datos = dict(title=titulo, artists=["A"], duration_s=200, status=Status.DOUBTFUL,
                 youtube_url=c[1].url, youtube_title=c[1].title, score=c[1].score, candidates=c)
    datos.update(kw)
    return Track(**datos)


def test_usar_candidato_actualiza_fila_y_recuerda(ventana, recordadas):
    ventana.model.set_tracks([_dudosa()])
    c = _cands()
    ventana._usar_candidato(0, c[0])
    t = ventana.model.tracks[0]
    assert (t.youtube_url, t.youtube_title, t.score, t.status) == (c[0].url, c[0].title, 0.9, Status.MANUAL)
    assert len(t.candidates) == 2
    assert recordadas == [(c[0].url, Status.MANUAL)]


def test_sin_cache_no_recuerda(ventana, recordadas):
    ventana.ajustes["use_cache"] = False
    ventana.model.set_tracks([_dudosa()])
    ventana._usar_candidato(0, _cands()[0])
    assert recordadas == []


def test_enlace_pegado_o_borrado_se_recuerda(ventana, recordadas):
    ventana.model.set_tracks([_dudosa()])
    m = ventana.model
    assert m.setData(m.index(0, m.COL_ENLACE), "https://youtu.be/aaaaaaaaaaa")
    assert m.tracks[0].youtube_title == "Canción (Official)"   # era un candidato conocido
    assert m.setData(m.index(0, m.COL_ENLACE), "")
    assert recordadas == [("https://www.youtube.com/watch?v=aaaaaaaaaaa", Status.MANUAL), ("", Status.FAILED)]


def test_elegir_version_con_filtro_dudosas_selecciona_la_siguiente(ventana, recordadas, monkeypatch):
    from listonda.gui import ventana as mod

    class DialogoFalso:
        SALTAR = 2

        def __init__(self, track, opts, tema, revision=False, parent=None):
            self.elegido, self.candidatos = track.candidates[0], track.candidates

        def exec(self):
            return mod.QDialog.Accepted

    monkeypatch.setattr(mod, "DialogoCandidatos", DialogoFalso)
    ventana.model.set_tracks([_dudosa("uno"), Track(title="ok", status=Status.OK), _dudosa("dos"), _dudosa("tres")])
    ventana.filtro_estado.setCurrentIndex(mod.FILTRO_DUDOSAS)
    ventana._seleccionar_fila_proxy(0)
    assert ventana._fila_actual() == 0
    ventana.accion_elegir.trigger()   # Ctrl+E
    assert ventana.model.tracks[0].status == Status.MANUAL
    assert ventana._fila_actual() == 2   # la siguiente dudosa queda seleccionada
    assert len(recordadas) == 1


def test_revisar_dudosas_recorre_y_salta(ventana, recordadas, monkeypatch):
    from listonda.gui import ventana as mod

    respuestas = iter([2, mod.QDialog.Accepted, mod.QDialog.Rejected])
    vistas = []

    class DialogoFalso:
        SALTAR = 2

        def __init__(self, track, opts, tema, revision=False, parent=None):
            assert revision
            vistas.append(track.title)
            self.elegido, self.candidatos = track.candidates[0], track.candidates

        def exec(self):
            return next(respuestas)

    monkeypatch.setattr(mod, "DialogoCandidatos", DialogoFalso)
    ventana.model.set_tracks([_dudosa("uno"), _dudosa("dos"), _dudosa("tres")])
    ventana._revisar_dudosas()
    assert vistas == ["uno", "dos", "tres"]   # salta «uno», usa «dos», cierra en «tres»
    assert [t.status for t in ventana.model.tracks] == [Status.DOUBTFUL, Status.MANUAL, Status.DOUBTFUL]


def test_dialogo_candidatos_muestra_diferencia_y_actual(app):
    from listonda.gui import DialogoCandidatos
    from listonda.gui.dialogo_candidatos import diferencia_duracion

    assert diferencia_duracion(205, 200) == "+0:05"
    assert diferencia_duracion(188, 200) == "−0:12"
    assert diferencia_duracion(None, 200) == ""
    d = DialogoCandidatos(_dudosa(), {"n_results": 6, "query_template": "{artist} - {title}"})
    assert d.tabla.rowCount() == 2 and d.worker is None
    assert d.tabla.item(1, 0).text().startswith("●")          # el actual (el segundo) resaltado
    assert "(+0:15)" in d.tabla.item(1, 2).text()
    assert d.tabla.selectionModel().selectedRows()[0].row() == 1
    d.tabla.selectRow(0)
    d._usar()
    assert d.result() == DialogoCandidatos.Accepted and d.elegido.id == "aaaaaaaaaaa"


def test_dialogo_candidatos_busca_en_un_hilo(app, monkeypatch):
    from listonda import youtube
    from listonda.gui import DialogoCandidatos

    class Falso:
        def __init__(self, **kw):
            pass

        def candidates(self, track, cancel=None):
            return _cands()

    monkeypatch.setattr(youtube, "YouTubeMatcher", Falso)
    d = DialogoCandidatos(Track(title="T", artists=["A"], duration_s=200), {"n_results": 6, "query_template": "x"})
    assert "Buscando" in d.lbl_estado.text() and not d.btn_usar.isEnabled()
    assert d.worker.wait(5000)
    app.processEvents()
    assert d.tabla.rowCount() == 2 and len(d.candidatos) == 2 and d.btn_usar.isEnabled()


def test_worker_propaga_candidatos(monkeypatch):
    from listonda import youtube
    from listonda.gui import DEFAULTS, Worker

    class Falso:
        def __init__(self, **kw):
            pass

        def match(self, t, cancel, use_cache=True):
            t.candidates = _cands()
            t.youtube_url, t.status = t.candidates[0].url, Status.OK

        def save_cache(self):
            pass

    monkeypatch.setattr(youtube, "YouTubeMatcher", Falso)
    w = Worker(dict(DEFAULTS, use_cache=False), items=[(0, Track(title="T"))])
    emitidas = []
    w.track_updated.connect(lambda row, t: emitidas.append(t))
    w._buscar()
    assert emitidas[0].status == Status.SEARCHING and len(emitidas[-1].candidates) == 2


# ── U5: ordenar, marcar, descargar seleccionadas, chips ──────────────────────

def _orden_visible(ventana, col, rol=Qt.DisplayRole):
    p = ventana.proxy
    return [p.data(p.index(i, col), rol) for i in range(p.rowCount())]


def test_orden_numerico_de_numero_y_duracion(ventana):
    from listonda.gui import TrackTableModel as M

    dur = [600, 59, 125] + [100] * 9
    ventana.model.set_tracks([Track(title=f"t{i}", duration_s=d) for i, d in enumerate(dur)])
    ventana.tabla.sortByColumn(M.COL_NUM, Qt.DescendingOrder)
    assert _orden_visible(ventana, M.COL_NUM)[:3] == [12, 11, 10]
    ventana.tabla.sortByColumn(M.COL_DURACION, Qt.AscendingOrder)
    assert _orden_visible(ventana, M.COL_DURACION)[0] == "0:59"
    assert _orden_visible(ventana, M.COL_DURACION)[-1] == "10:00"   # como texto quedaría antes que 2:05


def test_orden_por_estado_y_filas_mapeadas(ventana):
    from listonda.gui import TrackTableModel as M

    ventana.model.set_tracks([Track(title="ok", status=Status.OK), Track(title="sin", status=Status.FAILED),
                              _dudosa("dudosa")])
    ventana.tabla.sortByColumn(M.COL_ESTADO, Qt.AscendingOrder)
    assert _orden_visible(ventana, M.COL_TITULO) == ["dudosa", "sin", "ok"]
    ventana._seleccionar_fila_proxy(0)
    assert ventana._filas_seleccionadas() == [2]   # fila del modelo, no de la vista


def test_marcar_como_correcta(ventana, recordadas):
    ventana.model.set_tracks([_dudosa(), Track(title="sin", status=Status.FAILED),
                              Track(title="ok", status=Status.OK, youtube_url="https://youtu.be/x")])
    assert [ventana._se_puede_marcar(r) for r in range(3)] == [True, False, False]
    ventana._marcar_correctas([0, 1, 2])
    assert [t.status for t in ventana.model.tracks] == [Status.MANUAL, Status.FAILED, Status.OK]
    assert len(recordadas) == 1


def test_descargar_seleccionadas_vacia_las_demas(ventana, monkeypatch, tmp_path):
    from listonda.gui import ventana as mod

    class DialogoFalso:
        def __init__(self, n, salida, nombre, formato, con_ffmpeg, parent=None, tracks=None):
            self.n, self.salida = n, tmp_path

        def exec(self):
            return True

        def formato_elegido(self):
            return "mp3"

        def carpeta(self):
            return "Mi lista"

        def mover_quitadas(self):
            return True

    monkeypatch.setattr(mod, "DialogoDescarga", DialogoFalso)
    lanzados = []
    monkeypatch.setattr(ventana, "_lanzar", lambda w, guardar=True: lanzados.append(w))
    ventana.nombre_lista, ventana.origen_lista = "Mi lista", ENLACE
    ventana.model.set_tracks([Track(title=str(i), spotify_id=str(i), status=Status.OK, youtube_url=f"https://youtu.be/{i}")
                              for i in range(4)])
    ventana.total_verificado = len(ventana.model.tracks)
    ventana.model.set_audio(0, "ok", 100.0)
    ventana._descargar([1, 3])
    w = lanzados[0]
    assert [t.youtube_url for t in w.tracks] == ["", "https://youtu.be/1", "", "https://youtu.be/3"]
    assert w.album == "Mi lista" and w.folder == tmp_path / "Mi lista"
    assert w.origen == ENLACE and w.mover_quitadas is True
    assert ventana.model.audio == {}                       # se limpia el estado de la anterior
    assert ventana.model.tracks[0].youtube_url             # el modelo no se toca


def test_chip_clicable_cambia_el_filtro(ventana):
    from PySide6.QtTest import QTest

    from listonda.gui import ventana as mod

    ventana.model.set_tracks([_dudosa(), Track(title="ok", status=Status.OK)])
    chip = ventana.chips[Status.DOUBTFUL]
    QTest.mouseClick(chip, Qt.LeftButton)
    assert ventana.filtro_estado.currentIndex() == mod.FILTRO_DUDOSAS
    assert ventana.proxy.rowCount() == 1 and chip.isChecked()
    QTest.mouseClick(chip, Qt.LeftButton)
    assert ventana.filtro_estado.currentIndex() == mod.FILTRO_TODAS and ventana.proxy.rowCount() == 2


def test_cabecera_de_otra_version_no_se_restaura(app, ajustes):
    from PySide6.QtGui import QStandardItemModel
    from PySide6.QtWidgets import QTableView

    from listonda.gui import MainWindow
    from listonda.gui.ventana import ANCHOS_COLUMNAS

    vieja = QTableView()
    vieja.setModel(QStandardItemModel(0, 6))
    vieja.setColumnWidth(1, 777)
    ajustes.set_bytes("ui/header", vieja.horizontalHeader().saveState())   # versión anterior: 6 columnas
    w = MainWindow(ajustes)
    assert w.tabla.columnWidth(1) == ANCHOS_COLUMNAS[1]
    w.tabla.setColumnWidth(1, 333)
    w.close()
    assert ajustes["header_cols"] == w.model.columnCount()
    w2 = MainWindow(ajustes)
    assert w2.tabla.columnWidth(1) == 333   # la guardada con las columnas actuales sí se restaura
    w2.close()


# ── U3: progreso de la descarga ──────────────────────────────────────────────

def test_columna_audio_estados_y_motivo(ventana):
    m = ventana.model
    M = type(m)
    m.set_tracks([Track(title=str(i)) for i in range(3)])
    assert ventana.tabla.isColumnHidden(M.COL_AUDIO)
    textos = {}
    for estado, pct in [("cola", 0), ("descargando", 45.4), ("convirtiendo", 100), ("etiquetando", 100),
                        ("ok", 100), ("existe", 100), ("error", 0)]:
        m.set_audio(1, estado, pct)
        textos[estado] = m.data(m.index(1, M.COL_AUDIO))
    assert textos == {"cola": "en cola", "descargando": "45 %", "convirtiendo": "convirtiendo…",
                      "etiquetando": "etiquetando…", "ok": "✓", "existe": "ya existía", "error": "✗"}
    assert not ventana.tabla.isColumnHidden(M.COL_AUDIO)
    m.set_motivo_audio(1, "HTTP Error 403: Forbidden")
    assert "403" in m.data(m.index(1, M.COL_AUDIO), Qt.ToolTipRole)
    m.remove_rows([0])                              # las filas siguientes suben
    assert m.audio == {0: ("error", 0)} and "403" in m.data(m.index(0, M.COL_AUDIO), Qt.ToolTipRole)
    m.set_tracks([Track(title="nueva")])            # otra lista: se limpia
    assert m.audio == {} and m.motivos_audio == {}
    assert ventana.tabla.isColumnHidden(M.COL_AUDIO)


def test_fin_descarga_pone_el_motivo_en_la_fila(ventana, monkeypatch, tmp_path):
    from listonda.download import DownloadResult
    from listonda.gui import DEFAULTS, DownloadWorker

    monkeypatch.setattr(QMessageBox, "exec", lambda self: 0)
    ventana.model.set_tracks([Track(title="a", youtube_url="https://youtu.be/a"),
                              Track(title="b", youtube_url="https://youtu.be/b")])
    copias = [Track(title="a"), Track(title="b")]
    w = DownloadWorker(dict(DEFAULTS), copias, tmp_path)
    w.result = DownloadResult(failed=[(copias[1], "Video unavailable")])
    ventana.model.set_audio(1, "error")
    ventana._fin_descarga(w, False)
    m = ventana.model
    assert "Video unavailable" in m.data(m.index(1, m.COL_AUDIO), Qt.ToolTipRole)


def test_download_worker_emite_estados_y_album(monkeypatch, tmp_path):
    from listonda import download
    from listonda.gui import DEFAULTS, DownloadWorker

    recibido = {}

    def falso(tracks, folder, on_progress=None, on_log=None, cancel=None, formato="mp3", album="", on_track=None,
              origen="", mover_quitadas=False, lista_m3u=True, simultaneas=1):
        recibido.update(album=album, origen=origen, mover_quitadas=mover_quitadas, formato=formato,
                        simultaneas=simultaneas)
        on_track(1, "descargando", 50.0)
        on_track(1, "ok", 100.0)
        return download.DownloadResult(ok=[tracks[1]])

    monkeypatch.setattr(download, "download_tracks", falso)
    w = DownloadWorker(dict(DEFAULTS, audio_format="m4a", simultaneas=4), [Track(title="a"), Track(title="b", youtube_url="u")],
                       tmp_path, album="Lista", origen=ENLACE, mover_quitadas=True)
    estados = []
    w.audio_estado.connect(lambda i, e, p: estados.append((i, e, p)))
    w.run()
    assert recibido == {"album": "Lista", "origen": ENLACE, "mover_quitadas": True, "formato": "m4a", "simultaneas": 4}
    assert estados == [(1, "descargando", 50.0), (1, "ok", 100.0)]


def test_texto_restante():
    from listonda.gui.ventana import texto_restante

    assert texto_restante(10) == "queda menos de 1 min"
    assert texto_restante(70) == "queda ~1 min"
    assert texto_restante(130) == "quedan ~2 min"
    assert texto_restante(3720) == "quedan ~1 h 02 min"


def test_linea_de_progreso_con_estimacion(ventana):
    ventana.model.set_tracks([Track(title=f"T{i}", artists=["A"], youtube_url="u") for i in range(3)])
    ventana._on_fase("Descargando audio…", 3)
    ventana._on_audio(0, "descargando", 0.0)
    assert ventana.lbl_fase.texto_completo() == "Descargando 1/3 · A – T0"   # sin estimación aún
    ventana._descargando[0] -= 60                       # la primera tardó un minuto
    ventana._on_audio(0, "ok", 100.0)
    ventana._on_progreso(1)
    ventana._on_audio(1, "descargando", 0.0)
    assert ventana.lbl_fase.texto_completo() == "Descargando 2/3 · A – T1 · quedan ~2 min"
    ventana._on_fase("Buscando en YouTube…", 3)
    ventana._on_track_actualizado(0, Track(title="X", artists=["B"], status=Status.SEARCHING))
    assert ventana.lbl_fase.texto_completo() == "Buscando 1/3 · B – X"


def test_boton_cancelar_junto_a_la_barra(ventana):
    falso = _WorkerFalso()
    ventana.worker = falso
    ventana._set_ocupado(True)
    assert ventana.btn_cancelar.isVisibleTo(ventana) and not ventana.btn_convertir.isEnabled()
    assert not ventana.accion_elegir.isEnabled()
    ventana.btn_cancelar.click()
    assert falso.cancel.is_set() and ventana.lbl_fase.texto_completo() == "Cancelando…"
    ventana.worker = None
    ventana._set_ocupado(False)
    assert not ventana.btn_cancelar.isVisibleTo(ventana)


# ── F4: actualizar yt-dlp ────────────────────────────────────────────────────

def _esperar(cond, ms=30000):
    import time

    limite = time.monotonic() + ms / 1000
    while not cond():
        assert time.monotonic() < limite, "tiempo agotado"
        QApplication.processEvents()
        time.sleep(0.01)


def test_dialogo_actualizar_termina_y_habilita_cerrar(app):
    import sys

    from listonda.gui import DialogoActualizar

    d = DialogoActualizar(comando=[sys.executable, "-c", "print('todo ok')"],
                          comando_version=[sys.executable, "-c", "print('2099.01.01')"])
    assert not d.btn_cerrar.isEnabled() and not d.btn_reiniciar.isVisibleTo(d)
    _esperar(lambda: d.codigo is not None)
    assert d.ok and d.btn_cerrar.isEnabled()
    assert "todo ok" in d.salida.toPlainText()
    assert d.version_despues == "2099.01.01"
    assert "actualizado a 2099.01.01" in d.lbl_estado.text() and "Reinicia" in d.lbl_estado.text()
    assert d.btn_reiniciar.isVisibleTo(d)
    assert d.barra.maximum() == 1     # ya no es indeterminada
    d.close()


def test_dialogo_actualizar_fallo_muestra_codigo(app):
    import sys

    from listonda.gui import DialogoActualizar

    d = DialogoActualizar(comando=[sys.executable, "-c", "import sys; print('boom'); sys.exit(3)"],
                          comando_version=[sys.executable, "-c", "raise SystemExit(1)"])
    _esperar(lambda: d.codigo is not None)
    assert not d.ok and d.codigo == 3 and d.btn_cerrar.isEnabled()
    assert "código de salida 3" in d.lbl_estado.text() and "instalar" in d.lbl_estado.text()
    assert "boom" in d.salida.toPlainText()
    assert not d.btn_reiniciar.isVisibleTo(d)
    d.close()


def test_dialogo_actualizar_misma_version_no_pide_reiniciar(app, monkeypatch):
    import sys

    from listonda import actualizar
    from listonda.gui import DialogoActualizar

    monkeypatch.setattr(actualizar, "version_ytdlp", lambda: "2026.08.19")
    d = DialogoActualizar(comando=[sys.executable, "-c", "pass"],
                          comando_version=[sys.executable, "-c", "print('2026.08.19')"])
    _esperar(lambda: d.codigo is not None)
    assert d.ok and "ya está en la última versión" in d.lbl_estado.text()
    assert not d.btn_reiniciar.isVisibleTo(d)
    d.close()


def test_reiniciar_cierra_la_ventana_y_relanza(app, ajustes, monkeypatch):
    import sys

    from PySide6.QtCore import QProcess

    from listonda.gui import DialogoActualizar, MainWindow
    from listonda.paths import CARPETA_PROYECTO

    lanzados = []
    monkeypatch.setattr(QProcess, "startDetached", lambda *a: lanzados.append(a) or True)
    w = MainWindow(ajustes)
    w.show()
    d = DialogoActualizar(w, iniciar=False)
    d._reiniciar()
    assert not w.isVisible()
    assert lanzados == [(sys.executable, ["-m", "listonda.gui"], str(CARPETA_PROYECTO))]


def test_reiniciar_no_relanza_si_la_ventana_no_se_cierra(app, ajustes, monkeypatch):
    from PySide6.QtCore import QProcess

    from listonda.gui import DialogoActualizar, MainWindow

    lanzados = []
    monkeypatch.setattr(QProcess, "startDetached", lambda *a: lanzados.append(a) or True)
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.No)
    w = MainWindow(ajustes)
    w.show()
    w.worker = _WorkerFalso()
    DialogoActualizar(w, iniciar=False)._reiniciar()
    assert w.isVisible() and not lanzados
    w.worker = None
    w.close()


def test_no_se_actualiza_con_trabajo_en_curso(ventana, monkeypatch):
    from listonda.gui import DialogoAjustes, dialogo_actualizar

    avisos, abiertos = [], []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: avisos.append(a))
    monkeypatch.setattr(dialogo_actualizar.DialogoActualizar, "exec", lambda self: abiertos.append(self) or 0)
    ventana.worker = _WorkerFalso()
    ventana._actualizar_ytdlp()
    assert "Espera" in ventana.lbl_fase.texto_completo() and not abiertos
    # Desde Ajustes (hijo de la ventana) también se bloquea
    DialogoAjustes(ventana.ajustes, ventana).btn_actualizar.click()
    assert avisos and not abiertos
    ventana.worker = None


def test_dialogo_ajustes_muestra_version_y_abre_actualizar(app, ajustes, monkeypatch):
    from listonda import actualizar
    from listonda.gui import DialogoAjustes, dialogo_actualizar

    monkeypatch.setattr(actualizar, "version_ytdlp", lambda: "2026.08.19")
    abiertos = []
    monkeypatch.setattr(dialogo_actualizar.DialogoActualizar, "iniciar", lambda self: None)
    monkeypatch.setattr(dialogo_actualizar.DialogoActualizar, "exec", lambda self: abiertos.append(self) or 0)
    d = DialogoAjustes(ajustes)
    assert d.lbl_ytdlp.text().startswith("yt-dlp versión 2026.08.19 (hace ")
    d.btn_actualizar.click()
    assert len(abiertos) == 1


def test_texto_version():
    from datetime import date

    from listonda.gui.dialogo_actualizar import texto_version

    hoy = date(2026, 10, 22)
    assert texto_version("2026.08.19", hoy) == "yt-dlp versión 2026.08.19 (hace 64 días)"
    assert texto_version("2026.10.21", hoy) == "yt-dlp versión 2026.10.21 (de ayer)"
    assert texto_version("rara", hoy) == "yt-dlp versión rara"
    assert texto_version("", hoy) == "yt-dlp no está instalado"


def _fallo_total(ventana, tmp_path, motivo, monkeypatch, pulsar=None):
    from listonda.download import DownloadResult
    from listonda.gui import DEFAULTS, DownloadWorker

    cajas, actualizados = [], []

    def exec_falso(caja):
        cajas.append([b.text() for b in caja.buttons()])
        if pulsar:
            next(b for b in caja.buttons() if b.text() == pulsar).click()
        return 0

    monkeypatch.setattr(QMessageBox, "exec", exec_falso)
    monkeypatch.setattr(ventana, "_actualizar_ytdlp", lambda: actualizados.append(True))
    copias = [Track(title="a")]
    ventana.model.set_tracks([Track(title="a", youtube_url="https://youtu.be/a")])
    w = DownloadWorker(dict(DEFAULTS), copias, tmp_path)
    w.result = DownloadResult(failed=[(copias[0], motivo)])
    ventana._fin_descarga(w, False)
    assert len(cajas) == 1
    return cajas[0], actualizados


def test_aviso_fallo_ofrece_actualizar_solo_con_pista_de_ytdlp(ventana, monkeypatch, tmp_path):
    botones, actualizados = _fallo_total(ventana, tmp_path, "HTTP Error 403: Forbidden", monkeypatch)
    assert "Actualizar yt-dlp ahora" in botones and not actualizados
    botones, _ = _fallo_total(ventana, tmp_path, "algo raro sin consejo", monkeypatch)
    assert "Actualizar yt-dlp ahora" not in botones


def test_aviso_fallo_boton_abre_actualizar(ventana, monkeypatch, tmp_path):
    _, actualizados = _fallo_total(ventana, tmp_path, "Sign in to confirm you are not a bot", monkeypatch,
                                   pulsar="Actualizar yt-dlp ahora")
    assert actualizados == [True]


def test_franja_version_antigua(app, ajustes, monkeypatch):
    from datetime import date, timedelta

    from listonda import actualizar
    from listonda.gui import MainWindow

    reciente = (date.today() - timedelta(days=10)).strftime("%Y.%m.%d")
    monkeypatch.setattr(actualizar, "version_ytdlp", lambda: reciente)
    w = MainWindow(ajustes)
    assert not w.aviso_ytdlp.isVisibleTo(w)
    w.close()

    monkeypatch.setattr(actualizar, "version_ytdlp", lambda: "2020.01.01")
    w = MainWindow(ajustes)
    assert w.aviso_ytdlp.isVisibleTo(w)
    assert "2020.01.01" in w.lbl_aviso_ytdlp.text()
    w.btn_cerrar_aviso.click()
    assert not w.aviso_ytdlp.isVisibleTo(w)
    w.close()

    monkeypatch.setattr(actualizar, "version_ytdlp", lambda: "")   # sin yt-dlp: sin franja
    w = MainWindow(ajustes)
    assert not w.aviso_ytdlp.isVisibleTo(w)
    w.close()


def test_franja_limite_de_dias(ventana, monkeypatch):
    from datetime import date

    from listonda import actualizar

    monkeypatch.setattr(actualizar, "version_ytdlp", lambda: "2026.08.23")
    ventana.aviso_ytdlp.setVisible(False)
    ventana._comprobar_ytdlp(hoy=date(2026, 10, 22))    # 60 días: aún no
    assert not ventana.aviso_ytdlp.isVisibleTo(ventana)
    ventana._comprobar_ytdlp(hoy=date(2026, 10, 23))    # 61 días
    assert ventana.aviso_ytdlp.isVisibleTo(ventana)


# ── Sincronización, Recientes y abrir .csv ───────────────────────────────────

def _carpeta_descargada(carpeta, origen=ENLACE, formato="m4a", claves=("A",)):
    """Carpeta con manifiesto (vía guardar_manifiesto) y un archivo por canción."""
    from listonda.manifiesto import guardar_manifiesto, nuevo_manifiesto

    carpeta.mkdir(parents=True, exist_ok=True)
    m = nuevo_manifiesto(origen, "Mi lista", formato)
    for i, c in enumerate(claves, 1):
        archivo = f"{i:02d} - X - {c}.{formato}"
        (carpeta / archivo).write_bytes(b"x")
        m["canciones"][f"sp:{c}"] = {"archivo": archivo, "youtube_url": f"https://www.youtube.com/watch?v={c:_<11}",
                                     "youtube_titulo": f"X - {c}", "titulo": c, "artista": "X", "manual": False}
    guardar_manifiesto(carpeta, m)
    return carpeta


def test_resumen_descarga_con_renumeradas_y_quitadas(ventana, ajustes, tmp_path):
    from listonda.download import DownloadResult
    from listonda.gui import DEFAULTS, DownloadWorker

    copias = [Track(title="a", youtube_url="https://youtu.be/a"), Track(title="b", youtube_url="https://youtu.be/b")]
    ventana.model.set_tracks([dataclasses.replace(t) for t in copias])
    w = DownloadWorker(dict(DEFAULTS), copias, tmp_path, album="Mi lista", origen=ENLACE)
    w.result = DownloadResult(ok=[copias[0]], skipped=[copias[1]], renamed=[("02 - x.mp3", "01 - x.mp3")],
                              removed=["03 - y.mp3", "04 - z.mp3"])
    ventana._fin_descarga(w, False)
    assert ventana.lbl_fase.texto_completo() == \
        "Descargadas 1 · ya estaban 1 · renumeradas 1 · quitadas 2 · fallidas 0"
    assert ".m3u8" in ventana.btn_archivo.toolTip()
    r = ajustes.recientes()[0]   # la descarga queda en Recientes con su carpeta
    assert (r["url"], r["nombre"], r["carpeta"]) == (ENLACE, "Mi lista", str(tmp_path))


def test_actualizar_carpeta_sin_manifiesto_avisa(ventana, tmp_path, monkeypatch):
    avisos, lanzados = [], []
    monkeypatch.setattr(QMessageBox, "information", lambda *a, **k: avisos.append(a[2]))
    monkeypatch.setattr(ventana, "_lanzar", lambda w, guardar=True: lanzados.append(w))
    ventana._actualizar_descarga(tmp_path)                                   # sin manifiesto
    _carpeta_descargada(tmp_path / "sin_enlace", origen="")
    ventana._actualizar_descarga(tmp_path / "sin_enlace")                    # manifiesto sin enlace
    assert len(avisos) == 2 and not lanzados
    assert all("no se descargó con la app" in a and "Convierte la lista" in a for a in avisos)


def test_actualizar_descarga_busca_solo_nuevas_y_descarga_en_la_carpeta(ventana, ajustes, tmp_path, monkeypatch):
    from listonda import youtube
    from listonda.download import DownloadResult
    from listonda.gui import DownloadWorker, Worker
    from listonda.gui import workers as mod_workers

    carpeta = _carpeta_descargada(tmp_path / "Mi lista", formato="m4a", claves=("A",))
    ajustes["out_dir"] = str(tmp_path / "enlaces")
    lanzados = []
    monkeypatch.setattr(ventana, "_lanzar", lambda w, guardar=True: lanzados.append((w, guardar)))
    monkeypatch.setattr(ventana, "_confirmar_actualizacion", lambda c, m: True)   # mover quitadas
    ventana._actualizar_descarga(carpeta)
    w, guardar = lanzados[0]
    assert isinstance(w, Worker) and guardar and w.url == ENLACE
    assert w.sync_folder == carpeta and w.mover_quitadas and w.manifiesto["formato"] == "m4a"
    assert ventana.modo == 0 and ventana.url.text() == ENLACE

    # El hilo (ejecutado aquí, sin red): extrae, aplica el manifiesto y busca solo la nueva
    def extraer(url, cfg, on_name=None, **kw):
        on_name("Mi lista")
        kw["on_verified"](2)
        return [Track(title="A", artists=["X"], spotify_id="A"), Track(title="B", artists=["X"], spotify_id="B")]

    monkeypatch.setattr(mod_workers, "fetch_tracks", extraer)
    buscadas = []

    class Falso:
        def __init__(self, **kw):
            pass

        def match(self, t, cancel, use_cache=True):
            buscadas.append(t.title)
            t.youtube_url, t.status = "https://www.youtube.com/watch?v=BBBBBBBBBBB", Status.DOUBTFUL

        def save_cache(self):
            pass

    monkeypatch.setattr(youtube, "YouTubeMatcher", Falso)
    w.opts["clipboard"] = False
    w.tracks_reset.connect(ventana.model.set_tracks)
    w.track_updated.connect(ventana.model.update_track)
    w.name_found.connect(ventana._on_nombre)
    w.run()
    assert buscadas == ["B"] and w.reutilizadas == 1
    assert [t.status for t in ventana.model.tracks] == [Status.OK, Status.DOUBTFUL]

    # Al terminar, se guarda el .txt y se lanza la descarga en esa carpeta con su formato
    ventana._on_fin(w, True)
    d, guardar = lanzados[1]
    assert isinstance(d, DownloadWorker) and not guardar
    assert (d.folder, d.formato, d.album, d.origen, d.mover_quitadas) == (carpeta, "m4a", "Mi lista", ENLACE, True)
    assert [t.youtube_url for t in d.tracks] == ["https://www.youtube.com/watch?v=A__________",
                                                 "https://www.youtube.com/watch?v=BBBBBBBBBBB"]
    assert d.dudosas == 1
    assert (tmp_path / "enlaces" / "Mi lista.txt").exists()
    assert ajustes.recientes()[0]["carpeta"] == str(carpeta)

    # El resumen final recuerda las dudosas
    d.result = DownloadResult(ok=[d.tracks[1]], skipped=[d.tracks[0]])
    ventana._fin_descarga(d, False)
    assert ventana.lbl_fase.texto_completo().endswith("fallidas 0 · 1 dudosa para revisar")


def test_actualizar_descarga_cancelada_o_fallida_no_descarga(ventana, tmp_path, monkeypatch):
    from listonda.gui import DEFAULTS, Worker

    lanzados = []
    monkeypatch.setattr(ventana, "_lanzar", lambda w, guardar=True: lanzados.append(w))
    ventana.model.set_tracks([Track(title="A", youtube_url="https://youtu.be/a", status=Status.OK)])
    w = Worker(dict(DEFAULTS, auto_save=False), url=ENLACE, manifiesto={}, sync_folder=tmp_path)
    w.cancel.set()
    ventana._on_fin(w, True)
    w2 = Worker(dict(DEFAULTS, auto_save=False), url=ENLACE, manifiesto={}, sync_folder=tmp_path)
    w2.fallo = "Spotify no responde"
    ventana._on_fin(w2, True)
    assert lanzados == []


def test_actualizar_descarga_respeta_cancelar_confirmacion(ventana, tmp_path, monkeypatch):
    lanzados = []
    monkeypatch.setattr(ventana, "_lanzar", lambda w, guardar=True: lanzados.append(w))
    monkeypatch.setattr(ventana, "_confirmar_actualizacion", lambda c, m: None)
    ventana._actualizar_descarga(_carpeta_descargada(tmp_path / "L"))
    assert lanzados == []


def test_dialogo_descarga_casilla_quitadas(app, tmp_path):
    from listonda.gui.dialogo_descarga import DialogoDescarga

    _carpeta_descargada(tmp_path / "Mi lista", claves=("A", "Z"))
    tracks = [Track(title="A", spotify_id="A", youtube_url="u"), Track(title="B", spotify_id="B", youtube_url="u")]
    d = DialogoDescarga(2, tmp_path, "Mi lista", "mp3", True, tracks=tracks)
    assert d.quitadas.isVisibleTo(d) and "la canción que ya no está" in d.quitadas.text()
    assert d.lbl_existe.isVisibleTo(d)
    assert not d.mover_quitadas()
    d.quitadas.setChecked(True)
    assert d.mover_quitadas()
    d.bloquear_quitadas()
    assert not d.mover_quitadas() and not d.quitadas.isEnabled()
    d.nombre.setText("Otra lista")                    # carpeta nueva: sin casilla
    assert not d.quitadas.isVisibleTo(d) and not d.mover_quitadas()


def test_recientes_agregar_deduplicar_maximo_borrar(ajustes):
    from listonda.gui.ajustes import MAX_RECIENTES

    assert ajustes.recientes() == []
    ajustes.agregar_reciente(ENLACE, "Uno", fecha="2026-10-01T10:00")
    ajustes.agregar_reciente(ENLACE + "x", "Dos", "C:/musica/Dos")
    ajustes.agregar_reciente(ENLACE, "Uno bis", "C:/musica/Uno")
    assert [r["nombre"] for r in ajustes.recientes()] == ["Uno bis", "Dos"]   # sin duplicados, la última primero
    ajustes.agregar_reciente(ENLACE, "Uno bis")                               # conversión: conserva la carpeta
    assert ajustes.recientes()[0]["carpeta"] == "C:/musica/Uno"
    ajustes.agregar_reciente("https://open.spotify.com/album/otro", "Otro", "C:/musica/Dos")   # misma carpeta
    assert [r["nombre"] for r in ajustes.recientes()] == ["Otro", "Uno bis"]
    for i in range(15):
        ajustes.agregar_reciente(f"{ENLACE}{i}", f"L{i}")
    assert len(ajustes.recientes()) == MAX_RECIENTES and ajustes.recientes()[0]["nombre"] == "L14"
    ajustes.borrar_recientes()
    assert ajustes.recientes() == []
    ajustes._s.setValue("recientes", "{roto")
    assert ajustes.recientes() == []


def test_menu_recientes_se_construye(ventana, ajustes, tmp_path, monkeypatch):
    from listonda.gui.ventana import texto_reciente

    ventana._construir_menu_recientes()
    assert "(sin listas recientes)" in [a.text() for a in ventana.menu_recientes.actions()]
    ajustes.agregar_reciente(ENLACE, "Sin carpeta", fecha="2026-10-22T09:30")
    ajustes.agregar_reciente("https://open.spotify.com/album/abc", "Descargada", tmp_path, fecha="2026-10-21T08:00")
    ventana._construir_menu_recientes()
    acciones = ventana.menu_recientes.actions()
    assert acciones[0].text() == "Descargada — 21/10/2026" and acciones[0].menu() is not None
    assert [a.text() for a in acciones[0].menu().actions()] == ["Convertir de nuevo", "Actualizar descarga",
                                                                "Abrir carpeta"]
    assert acciones[1].text() == texto_reciente(ajustes.recientes()[1]) == "Sin carpeta — 22/10/2026"
    assert [a.text() for a in acciones[-2:]] == ["Actualizar una descarga…", "Borrar recientes"]

    convertidos, actualizadas = [], []
    monkeypatch.setattr(ventana, "_convertir", lambda: convertidos.append(ventana.url.text()))
    monkeypatch.setattr(ventana, "_actualizar_descarga", lambda c=None: actualizadas.append(c))
    ventana._cambiar_modo(1)
    acciones[1].trigger()
    assert ventana.modo == 0 and convertidos == [ENLACE]
    ventana._construir_menu_recientes()
    ventana.menu_recientes.actions()[0].menu().actions()[1].trigger()
    assert actualizadas == [tmp_path]
    ventana.menu_recientes.actions()[-1].trigger()   # Borrar recientes
    assert ajustes.recientes() == []

    ventana.worker = _WorkerFalso()                  # ocupado: deshabilitado
    ventana._set_ocupado(True)
    assert not ventana.btn_recientes.isEnabled()
    ventana.worker = None
    ventana._set_ocupado(False)
    assert ventana.btn_recientes.isEnabled()


def test_abrir_csv_propio_carga_la_tabla(ventana, tmp_path, monkeypatch):
    from listonda.export import to_csv

    lanzados = []
    monkeypatch.setattr(ventana, "_lanzar", lambda w, guardar=True: lanzados.append(w))
    ruta = tmp_path / "Mi lista.csv"
    to_csv([Track(title="A", artists=["X"], youtube_url="https://www.youtube.com/watch?v=aaaaaaaaaaa",
                  status=Status.OK),
            Track(title="B", artists=["Y"], status=Status.FAILED)], ruta)
    ventana.texto.setPlainText("algo")
    ventana._abrir_csv(ruta)
    m = ventana.model
    assert [(t.title, t.status) for t in m.tracks] == [("A", Status.OK), ("B", Status.FAILED)]
    assert ventana.nombre_lista == "Mi lista" and ventana.origen_lista == ""
    assert ventana.modo == 1 and ventana.texto.toPlainText() == ""
    assert not lanzados                                  # ya traen enlaces: no se busca solo
    assert "1 sin enlace" in ventana.lbl_fase.texto_completo()
    assert ventana.btn_reintentar.isEnabled()


def test_abrir_csv_exportify_busca_todas(ventana, tmp_path, monkeypatch):
    lanzados = []
    monkeypatch.setattr(ventana, "_lanzar", lambda w, guardar=True: lanzados.append((w, guardar)))
    ruta = tmp_path / "Exportify.csv"
    ruta.write_text("Track URI,Track Name,Artist Name(s),Album Name,Duration (ms)\n"
                    "spotify:track:4uLU6hMCjMI75M1A2tKUQC,Never Gonna,Rick Astley,Whenever,213000\n"
                    'spotify:track:1111111111111111111111,Otra,"A, B",Disco,180000\n', encoding="utf-8")
    ventana._abrir_csv(ruta)
    assert [t.title for t in ventana.model.tracks] == ["Never Gonna", "Otra"]
    assert ventana.model.tracks[1].artists == ["A", "B"]
    w, guardar = lanzados[0]
    assert [r for r, _ in w.items] == [0, 1] and guardar     # como una conversión (auto-guardado)
    assert ventana.nombre_lista == "Exportify"


def test_soltar_csv_lo_abre(ventana, tmp_path, monkeypatch):
    from listonda.gui.ventana import contenido_drop

    ruta = tmp_path / "lista.CSV"
    ruta.write_text("x", encoding="utf-8")
    abiertos = []
    monkeypatch.setattr(ventana, "_abrir_csv", lambda r=None: abiertos.append(r))
    mime = QMimeData()
    mime.setUrls([QUrl.fromLocalFile(str(ruta))])
    assert contenido_drop(mime)[0] == "csv"
    _soltar(ventana, mime)
    assert [p.name for p in abiertos] == ["lista.CSV"]


def test_abrir_csv_erroneo_avisa(ventana, tmp_path, monkeypatch):
    avisos = []
    monkeypatch.setattr(QMessageBox, "warning", lambda *a, **k: avisos.append(a[2]))
    ruta = tmp_path / "raro.csv"
    ruta.write_text("foo,bar\n1,2\n", encoding="utf-8")
    ventana.model.set_tracks([Track(title="sigue")])
    ventana._abrir_csv(ruta)
    ventana._abrir_csv(tmp_path / "no_existe.csv")
    assert len(avisos) == 2 and "No se reconocen las columnas" in avisos[0]
    assert [t.title for t in ventana.model.tracks] == ["sigue"]   # la tabla no se toca


def test_cierre_espera_hilos_de_candidatos(ventana, monkeypatch):
    from PySide6.QtGui import QCloseEvent
    from listonda.gui import dialogo_candidatos as candidatos

    class Busqueda:
        cancel = threading.Event()
        terminado = False

        def wait(self, ms):
            assert ms == 0
            return self.terminado

    hilo = Busqueda()
    monkeypatch.setattr(candidatos, "_HILOS_HUERFANOS", {hilo})
    evento = QCloseEvent()
    ventana.closeEvent(evento)
    assert not evento.isAccepted() and hilo.cancel.is_set()
    hilo.terminado = True
    evento = QCloseEvent()
    ventana.closeEvent(evento)
    assert evento.isAccepted() and not candidatos._HILOS_HUERFANOS


def test_enlace_apple_music(ventana):
    from listonda.gui.ventana import contenido_drop

    url = "https://music.apple.com/do/playlist/mi-lista/pl.u-ABC123"
    datos = QMimeData()
    datos.setUrls([QUrl(url + "?l=es")])
    assert contenido_drop(datos) == ("enlace", url)
    ventana.url.setText(url)
    assert ventana.btn_convertir.isEnabled() and "Apple Music" in ventana.lbl_ayuda.text()


def test_playlist_de_youtube_copia_los_enlaces(app, ajustes, monkeypatch):
    from listonda.gui import workers

    tracks = [Track(c, youtube_url=c, youtube_id=c, status=Status.OK) for c in "ab"]
    monkeypatch.setattr(workers, "fetch_tracks", lambda *a, **k: tracks)
    for activo, esperado in ((True, ["a", "b"]), (False, [])):
        w = workers.Worker({**ajustes.snapshot(), "clipboard": activo, "pause": 0},
                           url="https://www.youtube.com/playlist?list=PL" + "x" * 32)
        copiados = []
        w.copy_request.connect(copiados.append)
        w.run()
        assert copiados == esperado and not w.items and not w.fallo


# ── Onda, iconos y tema ──────────────────────────────────────────────────────

@pytest.mark.parametrize("tema", ["light", "dark"])
def test_textos_de_la_interfaz_legibles(tema):
    from listonda.gui.tema import PALETAS

    p = PALETAS[tema]
    for texto, fondo in (("text", "bg"), ("text", "sel"), ("text", "btn"), ("text", "btn_hover"), ("muted", "bg"),
                         ("muted", "card"), ("muted", "input"), ("muted", "btn"), ("on_accent", "accent"),
                         ("on_accent", "accent_hover"), ("danger", "bg")):
        assert _contraste(p[texto], p[fondo]) >= 4.5, (texto, fondo)


def test_onda_altura_segun_duracion():
    from listonda.gui.onda import alturas

    assert alturas([100, 200, 300, None]) == pytest.approx([0.3, 0.65, 1.0, 0.6])
    assert alturas([None, None]) == [0.6, 0.6] and alturas([180, 180]) == [0.6, 0.6] and alturas([]) == []


def test_onda_lleva_a_la_cancion_aunque_este_filtrada(ventana):
    from PySide6.QtTest import QTest

    ventana.model.set_tracks([Track(title=x, status=e) for x, e in
                              (("A", Status.OK), ("B", Status.DOUBTFUL), ("C", Status.OK))])
    ventana.onda.resize(400, 36)   # tres canciones ocupan todo el ancho
    assert [ventana.onda.fila_en(x) for x in (1, 200, 399, 401)] == [0, 1, 2, None]
    imagen = ventana.onda.grab().toImage()
    medio = imagen.height() // 2
    fondo = imagen.pixelColor(imagen.width() // 4, medio)
    assert imagen.pixelColor(3, medio) != fondo and imagen.pixelColor(imagen.width() - 4, medio) != fondo
    ventana.filtro_estado.setCurrentIndex(2)   # solo «Dudosas»: la C no se ve
    QTest.mouseClick(ventana.onda, Qt.LeftButton, pos=QPointF(ventana.onda.width() - 5, 18).toPoint())
    assert ventana._filas_seleccionadas() == [2] and ventana.filtro_estado.currentIndex() == 0


def test_contadores_con_teclado(ventana):
    from PySide6.QtTest import QTest

    ventana.model.set_tracks([Track(title="A", status=Status.OK), Track(title="B", status=Status.DOUBTFUL)])
    chip = ventana.chips[Status.DOUBTFUL]
    assert chip.focusPolicy() & Qt.TabFocus
    QTest.keyClick(chip, Qt.Key_Space)
    assert ventana.proxy.rowCount() == 1 and chip.isChecked()
    QTest.keyClick(chip, Qt.Key_Space)
    assert ventana.proxy.rowCount() == 2 and not chip.isChecked()


@pytest.mark.parametrize("tema", ["light", "dark"])
def test_barras_y_casillas_visibles(tema):
    """Lo que no es texto pero informa necesita 3:1 (barras pendientes, borde de las casillas)."""
    from listonda.gui.tema import PALETAS

    p = PALETAS[tema]
    assert all(_contraste(p["handle"], p[f]) >= 3 for f in ("bg", "card", "input"))


def test_onda_agrupa_y_destaca_lo_que_hay_que_revisar(ventana):
    ventana.model.set_tracks([Track(title=str(i), status=Status.FAILED if i == 7 else Status.OK) for i in range(1000)])
    ventana.onda.resize(500, 36)   # 100 barras de 10 canciones
    assert ventana.onda.fila_en(2) == 7 and ventana.onda.clave(7) == "st_failed"
    ventana.model.set_audio(7, "descargando", 10)
    assert ventana.onda.clave(7) == "accent"
    assert not ventana.onda.grab().isNull()


def test_iconos_cambian_con_el_tema(ventana):
    from listonda.gui.iconos import TRAZOS, icono

    for nombre in TRAZOS:
        imagen = icono(nombre).pixmap(18, 18).toImage()
        assert any(imagen.pixelColor(x, y).alpha() for x in range(18) for y in range(18)), nombre
    antes = ventana.btn_copiar.icon().cacheKey()
    ventana._cambiar_tema()
    assert ventana.btn_copiar.icon().cacheKey() != antes
    assert ventana.btn_tema.accessibleName() and not ventana.btn_tema.icon().isNull()
    ventana._cambiar_tema()


def test_enlace_corto_en_la_tabla_y_completo_al_editar(ventana):
    url = "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    m = ventana.model
    m.set_tracks([Track(title="A", status=Status.OK, youtube_url=url)])
    i = m.index(0, m.COL_ENLACE)
    assert m.data(i) == "youtu.be/dQw4w9WgXcQ" and m.data(i, Qt.EditRole) == url


def test_recursos_del_estilo_existen():
    from PySide6.QtSvg import QSvgRenderer

    from listonda.gui.tema import ASSETS

    for nombre in ("icon", "flecha", "flecha-arriba", "marca-dark", "marca-light"):
        assert QSvgRenderer(str(ASSETS / f"{nombre}.svg")).isValid(), nombre


# ── Pantalla inicial ─────────────────────────────────────────────────────────

def test_pantalla_inicial_muestra_las_recientes(app, ajustes, tmp_path, monkeypatch):
    from listonda.gui import MainWindow

    for i in range(7):
        ajustes.agregar_reciente(f"{ENLACE}{i}", f"Lista {i}", tmp_path / str(i) if i % 2 else "", "2026-12-20T10:00")
    w = MainWindow(ajustes)
    w.vacio.resize(1000, 700)
    w._refrescar()
    assert len(w.vacio.filas) == 5 and all(f.isVisibleTo(w.vacio) for f in w.vacio.filas)
    # La 6 es la más reciente y no se descargó; la 5 sí
    assert [f.btn_actualizar.isVisibleTo(f) for f in w.vacio.filas[:2]] == [False, True]
    convertidas = []
    monkeypatch.setattr(w, "_convertir", lambda: convertidas.append(w.url.text()))
    w.vacio.filas[0].btn_convertir.click()
    assert convertidas == [f"{ENLACE}6"]
    w._borrar_recientes()
    assert not w.vacio.filas and not w.vacio.zona_recientes.isVisibleTo(w.vacio)
    w.close()


def test_recientes_que_no_caben_se_ocultan(app, ajustes):
    from listonda.gui import MainWindow

    for i in range(5):
        ajustes.agregar_reciente(f"{ENLACE}{i}", f"Lista {i}")
    w = MainWindow(ajustes)
    for alto, visibles in ((160, 0), (300, 2), (600, 5)):
        w.vacio.resize(800, alto)
        w.vacio._ajustar()
        assert sum(f.isVisibleTo(w.vacio.zona_recientes) for f in w.vacio.filas) == visibles, alto
    w.close()


def test_pie_solo_si_sirve_de_algo(ventana):
    assert not ventana.pie.isVisibleTo(ventana)
    ventana._log("algo que contar")
    ventana._refrescar()
    assert ventana.pie.isVisibleTo(ventana)
    ventana.log_view.clear()
    ventana.model.set_tracks([Track(title="A", status=Status.OK)])
    assert ventana.pie.isVisibleTo(ventana)


def test_el_registro_se_abre_solo_si_hay_errores(ventana):
    for errores, abierto in ((0, False), (2, True)):
        w = _WorkerFalso()
        w.errores, w.url, w.sync_folder, w.fallo, w.opts = errores, "", None, False, {}
        ventana._on_fin(w, False)
        assert ventana.btn_log.isChecked() is abierto


def test_un_clic_no_deja_el_foco_en_el_boton(ventana):
    from PySide6.QtWidgets import QAbstractButton

    politicas = {b.focusPolicy() for b in ventana.findChildren(QAbstractButton)}
    assert politicas == {Qt.TabFocus}


def test_texto_de_las_pestanas_cabe_al_activarse(ventana):
    """Un estado :checked con otra negrita dejaba el texto cortado («Enlace de la lista»)."""
    from listonda.gui.tema import QSS

    for nombre in ("segment", "chip"):
        regla = QSS.template.split(f"QPushButton#{nombre}:checked {{")[1].split("}")[0]
        assert "font" not in regla


# ── Descarga automática y simultánea ─────────────────────────────────────────

@pytest.fixture
def lanzados(ventana, ajustes, tmp_path, monkeypatch):
    ajustes["audio_dir"], ajustes["out_dir"] = str(tmp_path / "musica"), str(tmp_path / "enlaces")
    lista = []
    monkeypatch.setattr(ventana, "_lanzar", lambda w, guardar=True: lista.append(w))
    ventana._nueva_lista([Track(title=x, status=e, youtube_url="https://youtu.be/" + x) for x, e in
                          (("A", Status.OK), ("B", Status.DOUBTFUL), ("C", Status.MANUAL))], "Mi lista", ENLACE)
    return lista


def _fin(ventana, guardar=True, **cambios):
    from listonda.gui import DEFAULTS, Worker

    w = Worker(dict(DEFAULTS, auto_save=False), url=ENLACE)
    for k, v in cambios.items():
        setattr(w, k, v)
    ventana._on_fin(w, guardar)


def test_descarga_automatica_sin_las_dudosas(ventana, ajustes, lanzados, tmp_path):
    from listonda.download import DownloadResult

    _fin(ventana)
    assert not lanzados                  # apagada por defecto
    ventana.chk_auto.setChecked(True)
    assert ajustes["auto_download"] is True
    _fin(ventana)
    d = lanzados[0]
    assert d.folder == tmp_path / "musica" / "Mi lista" and d.origen == ENLACE and not d.mover_quitadas
    assert [bool(t.youtube_url) for t in d.tracks] == [True, False, True]
    d.result = DownloadResult(ok=[d.tracks[0], d.tracks[2]])
    ventana._fin_descarga(d, False)
    assert ventana.lbl_fase.texto_completo().endswith("1 dudosa sin descargar")


def test_descarga_automatica_solo_tras_una_conversion_completa(ventana, lanzados):
    ventana.chk_auto.setChecked(True)
    _fin(ventana, fallo="error")
    _fin(ventana, guardar=False)         # «Reintentar fallidas»
    cancelado = threading.Event()
    cancelado.set()
    _fin(ventana, cancel=cancelado)
    assert not lanzados


def test_descarga_automatica_no_mezcla_listas_con_el_mismo_nombre(ventana, lanzados, tmp_path):
    from listonda.manifiesto import guardar_manifiesto, nuevo_manifiesto

    for nombre, origen in (("Mi lista", "https://open.spotify.com/playlist/otra"), ("Mi lista (2)", ENLACE)):
        (tmp_path / "musica" / nombre).mkdir(parents=True)
        guardar_manifiesto(tmp_path / "musica" / nombre, {**nuevo_manifiesto(), "origen": origen})
    assert ventana._carpeta_automatica().name == "Mi lista (2)"    # la suya: solo bajará lo nuevo
    ventana.origen_lista = ""                                      # lista de texto: no se sabe de quién es
    assert ventana._carpeta_automatica().name == "Mi lista (3)"


def test_linea_de_progreso_con_varias_a_la_vez(ventana):
    ventana.worker = _WorkerFalso()
    ventana.worker.simultaneas = 3
    ventana.model.set_tracks([Track(title=f"T{i}", youtube_url="u") for i in range(8)])
    ventana._on_fase("Descargando audio…", 8)
    for i in range(3):
        ventana._on_audio(i, "descargando", 0.0)
        ventana._descargando[i] -= 60
    for i in range(2):
        ventana._on_audio(i, "ok", 100.0)
        ventana._on_progreso(i + 1)
    assert ventana.lbl_fase.texto_completo() == "Descargando 3 a la vez · 2/8 · quedan ~2 min"
    ventana.worker = None


def test_ajustes_de_descarga(ventana, ajustes):
    from listonda.gui.dialogo_ajustes import DialogoAjustes

    d = DialogoAjustes(ajustes, ventana)
    assert d.simultaneas.value() == 3 and not d.auto_descargar.isChecked()
    d.simultaneas.setValue(9)            # el máximo es 5
    d.auto_descargar.setChecked(True)
    d.accept()
    assert ajustes["simultaneas"] == 5 and ajustes["auto_download"] is True


def test_mezcla_de_youtube_reconocida(ventana):
    ventana.url.setText("https://www.youtube.com/watch?v=K5KAc5CoCuk&list=RDK5KAc5CoCuk&start_radio=1")
    assert ventana.lbl_ayuda.text() == "YouTube · Mezcla" and ventana.btn_convertir.isEnabled()


# ── Tamaño de los textos ─────────────────────────────────────────────────────

@pytest.fixture
def pantalla_grande(app, ventana, monkeypatch):
    """La pantalla de las pruebas es pequeña: se finge una de 2560 × 1440. Al acabar, vuelve al 100 %."""
    from PySide6.QtCore import QRect

    from listonda.gui import tema

    class Pantalla:
        def availableGeometry(self):
            return QRect(0, 0, 2560, 1440)

    monkeypatch.setattr(type(ventana), "screen", lambda _self: Pantalla(), raising=False)
    hoja, activo = app.styleSheet(), tema._activo
    yield
    tema._tamano, tema._activo = 100, activo
    app.setStyleSheet(hoja)


def test_tamanos_que_caben_en_la_pantalla():
    from listonda.gui.tema import tamano_valido, tamanos_posibles

    assert tamanos_posibles(2560) == [100, 115, 130, 150, 175, 200]
    assert tamanos_posibles(1280) == [100, 115, 130, 150]
    assert tamanos_posibles(640) == [100]
    assert tamano_valido(200, 1280) == 150 and tamano_valido(140, 2560) == 130 and tamano_valido(-5, 2560) == 100


def test_agrandar_los_textos_al_momento(app, ventana, ajustes, pantalla_grande):
    tabla, ancho = ventana.tabla, ventana.tabla.columnWidth(1)
    icono = ventana.btn_descargar.iconSize().height()
    tabla.setColumnWidth(2, 300)
    ventana._cambiar_tamano(150)
    assert ajustes["text_size"] == 150
    assert "font-size: 20px" in app.styleSheet() and "border: 1px solid" in app.styleSheet()   # 13 → 20; bordes finos
    assert ventana.url.height() == 66 or ventana.url.minimumHeight() == 66
    assert tabla.verticalHeader().defaultSectionSize() == 60
    assert tabla.columnWidth(1) == ancho * 1.5 and tabla.columnWidth(2) == 450
    assert ventana.btn_descargar.iconSize().height() == icono * 1.5
    assert ventana.minimumWidth() == 1230
    ventana._cambiar_tema()                       # cambiar de tema no pierde el tamaño
    assert "font-size: 20px" in app.styleSheet()
    ventana._cambiar_tamano(100)
    assert tabla.columnWidth(1) == ancho and tabla.columnWidth(2) == 300 and ventana.minimumWidth() == 820


def test_atajos_de_tamano(ventana, ajustes, pantalla_grande):
    vistos = []
    for paso in (1, 1, -1, -1, -1):
        ventana._paso_tamano(paso)
        vistos.append(ajustes["text_size"])
    assert vistos == [115, 130, 115, 100, 100]
    for _ in range(9):
        ventana._paso_tamano(1)
    assert ajustes["text_size"] == 200


def test_ajuste_de_tamano(ajustes, app):
    from listonda.gui.dialogo_ajustes import DialogoAjustes

    d = DialogoAjustes(ajustes)
    assert d.tamano.currentData() == 100
    d.tamano.addItem("115 %", 115)                # la pantalla de las pruebas puede no ofrecerlo
    d.tamano.setCurrentIndex(d.tamano.count() - 1)
    d.accept()
    assert ajustes["text_size"] == 115


def test_busqueda_sin_coincidencias_y_restaurar(ventana):
    w = ventana
    w._nueva_lista([Track("Uno", status=Status.OK), Track("Dos", status=Status.FAILED)])
    w.filtro_texto.setText("Uno")
    assert w.btn_filtro.text() == "1 de 2"
    w.filtro_estado.setCurrentIndex(3)
    assert w.stack_tabla.currentWidget() is w.sin_resultados
    assert w.btn_filtro.text() == "0 de 2"
    w.btn_filtro.click()
    assert w.stack_tabla.currentWidget() is w.tabla and w.proxy.rowCount() == 2
    assert w.btn_filtro.isHidden()
    w.filtro_texto.setText("Uno")
    w._nueva_lista([Track("Tres")])
    assert not w.filtro_texto.text() and w.proxy.rowCount() == 1


def test_abrir_txt_desde_inicio(ventana, tmp_path, monkeypatch):
    from PySide6.QtWidgets import QFileDialog

    ruta = tmp_path / "temas.TXT"
    ruta.write_text("Rosalía - Despechá", encoding="utf-8-sig")
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a: (str(ruta), ""))
    ventana.vacio.btn_importar.click()
    assert ventana.modo == 1 and ventana.texto.toPlainText() == "Rosalía - Despechá"
    assert ventana.btn_convertir.isEnabled()


def test_origen_de_listas_recientes(ventana, ajustes):
    ajustes.agregar_reciente(ENLACE, "Favoritas")
    ajustes.agregar_reciente("https://music.apple.com/do/album/prueba/123", "Favoritas")
    ventana._refrescar()
    assert [f.origen.text() for f in ventana.vacio.filas] == ["Apple Music", "Spotify"]


def test_accion_de_entrada_segun_contenido(ventana):
    w = ventana
    assert w.btn_pegar.isVisibleTo(w) and w.btn_convertir.isHidden()
    w.url.setText("enlace incorrecto")
    assert w.btn_pegar.isHidden() and not w.btn_convertir.isEnabled()
    assert w.lbl_ayuda.property("invalido")
    w.url.setText(ENLACE)
    assert w.btn_convertir.isVisibleTo(w) and w.btn_convertir.isEnabled()
    assert not w.lbl_ayuda.property("invalido")
    w.seg_texto.click()
    assert w.btn_pegar.isHidden() and not w.btn_convertir.isEnabled()


def test_plegar_entrada_conserva_lista_y_filtros(ventana, monkeypatch):
    w = ventana
    w.url.setText(ENLACE)
    nombre = "Lista muy larga " * 20
    w._nueva_lista([Track("Uno"), Track("Dos")], nombre, ENLACE)
    assert w.tarjeta_entrada.isHidden() and w.btn_entrada.isVisibleTo(w)
    assert w.titulo_lista.texto_completo() == nombre
    w.filtro_texto.setText("Uno")
    convertir = []
    monkeypatch.setattr(w, "_convertir", lambda: convertir.append(True))
    w._atajo_convertir()
    assert not convertir
    w._foco_enlace()
    assert w.tarjeta_entrada.isVisibleTo(w) and w.url.selectedText() == ENLACE
    w.btn_entrada.click()
    assert w.tarjeta_entrada.isHidden() and w.proxy.rowCount() == 1
    assert len(w.model.tracks) == 2
    w._nueva_lista()
    assert w.tarjeta_entrada.isVisibleTo(w) and w.btn_entrada.isHidden()


def test_txt_reabre_la_entrada(ventana, tmp_path):
    ventana._nueva_lista([Track("Anterior")])
    ruta = tmp_path / "lista.txt"
    ruta.write_text("Artista - Canción", encoding="utf-8")
    ventana._abrir_txt(ruta)
    assert ventana.texto.isVisibleTo(ventana) and ventana.btn_convertir.isEnabled()
    assert ventana.model.tracks[0].title == "Anterior"


def test_campos_de_ajustes_alineados(app, ajustes):
    from PySide6.QtWidgets import QFormLayout, QScrollArea, QWidget

    from listonda.gui.dialogo_ajustes import DialogoAjustes

    d = DialogoAjustes(ajustes)
    d.show()
    app.processEvents()
    inicios = set()
    for g in d.grupos:
        f = g.layout()
        for i in range(f.rowCount()):
            etiqueta, campo = f.itemAt(i, QFormLayout.LabelRole), f.itemAt(i, QFormLayout.FieldRole)
            if etiqueta and etiqueta.widget() and etiqueta.widget().text() and campo:
                inicios.add(campo.geometry().x())
    pagina, zona = d.findChild(QWidget, "paginaAjustes"), d.findChild(QScrollArea)
    # Sin cortar nada por la derecha, salvo que el diálogo ya ocupe toda la pantalla
    cabe = (zona.viewport().width() >= pagina.minimumSizeHint().width()
            or d.frameGeometry().width() >= d.screen().availableGeometry().width())
    d.close()
    assert len(inicios) == 1 and cabe, (inicios, d.width())


def test_controles_con_zona_pulsable_suficiente(app, ventana):
    """Ningún botón ni casilla visible por debajo de 24 px de alto (WCAG 2.2, 2.5.8)."""
    from PySide6.QtWidgets import QAbstractButton

    ventana.show()
    ventana.model.set_tracks([Track(title="A", status=Status.OK, youtube_url="u"),
                              Track(title="B", status=Status.DOUBTFUL, youtube_url="u")])
    ventana.filtro_estado.setCurrentIndex(2)
    app.processEvents()
    bajos = [(b.text() or b.accessibleName(), b.height()) for b in ventana.findChildren(QAbstractButton)
             if b.isVisible() and b.height() < 24]
    assert not bajos


def test_al_ocultar_la_entrada_el_foco_pasa_a_la_tabla(app, ventana):
    ventana.show()
    ventana.url.setFocus()
    app.processEvents()
    assert ventana.focusWidget() is ventana.url
    ventana.model.set_tracks([Track(title="A", status=Status.OK, youtube_url="u")])
    app.processEvents()
    assert ventana.tarjeta_entrada.isHidden() and ventana.focusWidget() is ventana.tabla


# ── Deshacer, ajustes a prueba de despistes y accesibilidad ──────────────────

def test_deshacer_quitar_deja_todo_como_estaba(app, ventana):
    from listonda.download import ESTADO_ERROR, ESTADO_OK

    m = ventana.model
    m.set_tracks([Track(title=x, status=Status.OK, youtube_url="u") for x in "ABCDE"])
    m.set_audio(1, ESTADO_ERROR)
    m.set_motivo_audio(1, "403")
    m.set_audio(4, ESTADO_OK)
    antes = [id(t) for t in m.tracks], dict(m.audio), dict(m.motivos_audio)
    ventana.tabla.selectRow(1)
    ventana.tabla.selectionModel().select(ventana.proxy.index(3, 0), ventana.tabla.selectionModel().SelectionFlag.Select
                                          | ventana.tabla.selectionModel().SelectionFlag.Rows)
    ventana._quitar_seleccion()
    assert [t.title for t in m.tracks] == ["A", "C", "E"]
    assert ventana.btn_deshacer.isVisibleTo(ventana) and "2 canciones" in ventana.lbl_fase.texto_completo()
    ventana.tabla.selectRow(0)
    ventana._quitar_seleccion()                       # se deshace de la última a la primera
    ventana.btn_deshacer.click()
    assert [t.title for t in m.tracks] == ["A", "C", "E"] and not ventana.btn_deshacer.isVisibleTo(ventana)
    ventana._deshacer_quitar()
    assert ([id(t) for t in m.tracks], m.audio, m.motivos_audio) == antes
    ventana._deshacer_quitar()                        # nada más que deshacer
    assert len(m.tracks) == 5


def test_deshacer_tras_vaciar_la_lista_y_no_en_otra(ventana):
    ventana.model.set_tracks([Track(title="A", status=Status.OK, youtube_url="u")])
    ventana.tabla.selectRow(0)
    ventana._quitar_seleccion()
    assert ventana.btn_deshacer.isVisibleTo(ventana)   # también con la lista vacía
    ventana._nueva_lista([Track(title="Z")])
    ventana._deshacer_quitar()
    assert [t.title for t in ventana.model.tracks] == ["Z"]


def test_la_rueda_no_cambia_los_ajustes(app, ajustes):
    from PySide6.QtCore import QPoint
    from PySide6.QtGui import QWheelEvent

    from listonda.gui.dialogo_ajustes import DialogoAjustes

    d = DialogoAjustes(ajustes)
    d.show()
    app.processEvents()
    for campo in (d.simultaneas, d.n_results, d.scroll_pausa, d.fin_vueltas):
        antes, p = campo.value(), QPointF(campo.rect().center())
        for destino in (campo, campo.lineEdit()):
            app.sendEvent(destino, QWheelEvent(p, p, QPoint(), QPoint(0, -120), Qt.NoButton, Qt.NoModifier,
                                               Qt.NoScrollPhase, False))
        assert campo.value() == antes
    d.close()


def test_plantilla_de_busqueda_se_valida(app, ajustes):
    from listonda.gui.dialogo_ajustes import DialogoAjustes, plantilla_valida

    assert plantilla_valida("{artist} - {title}") and plantilla_valida("") and plantilla_valida("{title} lyrics")
    assert not any(plantilla_valida(x) for x in ("{artista}", "{title", "{}", "sin variables", "{title.x}"))
    d = DialogoAjustes(ajustes)
    d.plantilla.setText("{artista} - {title}")
    d.accept()
    assert d.result() != d.DialogCode.Accepted and ajustes["query_template"] == "{artist} - {title}"
    assert d.lbl_plantilla.property("invalido")
    d.plantilla.setText("{title}")
    d.accept()
    assert d.result() == d.DialogCode.Accepted and ajustes["query_template"] == "{title}"


def test_borrar_busquedas_pide_confirmacion(app, ajustes, tmp_path, monkeypatch):
    from listonda.gui import dialogo_ajustes

    cache = tmp_path / "cache.json"
    cache.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(dialogo_ajustes, "CACHE_PATH", cache)
    elegir = "Cancelar"
    monkeypatch.setattr(QMessageBox, "exec", lambda caja: None)
    monkeypatch.setattr(QMessageBox, "clickedButton",
                        lambda caja: next(b for b in caja.buttons() if b.text() == elegir))
    d = dialogo_ajustes.DialogoAjustes(ajustes)
    d.btn_vaciar.click()
    assert cache.exists() and d.btn_vaciar.isEnabled()
    elegir = "Borrar"
    d.btn_vaciar.click()
    assert not cache.exists() and not d.btn_vaciar.isEnabled()


def test_botones_de_qt_en_espanol(app):
    from PySide6.QtCore import QTranslator

    from listonda.gui.app import traducir_qt

    assert traducir_qt(app)
    caja = QMessageBox(QMessageBox.Question, "", "", QMessageBox.Yes | QMessageBox.No | QMessageBox.Cancel)
    textos = {b.text().replace("&", "") for b in caja.buttons()}
    for t in app.findChildren(QTranslator):
        app.removeTranslator(t)
    assert textos == {"Sí", "No", "Cancelar"}


@pytest.mark.parametrize("tema", ["light", "dark"])
def test_borde_de_los_campos_visible(tema):
    from listonda.gui.tema import PALETAS

    p = PALETAS[tema]
    assert all(_contraste(p["campo"], p[f]) >= 3 for f in ("bg", "card", "input"))


def test_avisos_para_lectores_de_pantalla(ventana, monkeypatch):
    from listonda.gui import ventana as modulo

    dichos = []

    class Accesible:
        isActive = staticmethod(lambda: True)
        updateAccessibility = staticmethod(lambda e: dichos.append(e.message()))

    monkeypatch.setattr(modulo, "QAccessible", Accesible)
    ventana.lbl_fase.setText("3 enlaces copiados al portapapeles")
    monkeypatch.setattr(type(ventana), "ocupado", property(lambda self: True))
    ventana.lbl_fase.setText("Buscando 3/40 · A – B")
    monkeypatch.undo()
    assert dichos == ["3 enlaces copiados al portapapeles"]


def test_parecido_en_porcentaje():
    from listonda.gui.constantes import parecido

    assert [parecido(x) for x in (0.87, 1.15, -0.2)] == ["87 %", "100 %", "0 %"]
