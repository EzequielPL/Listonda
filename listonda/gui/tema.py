"""Tema claro/oscuro: paletas y hoja de estilos (hoja: no importa otros módulos de gui)."""

import re
import sys
from pathlib import Path
from string import Template

from PySide6.QtWidgets import QApplication, QWidget

from ..models import Status


# ── Tema ─────────────────────────────────────────────────────────────────────

# Tinta ciruela y naranja de carátula de casete. El naranja se reserva para la
# acción principal y lo que está en curso; lo ya encontrado va en neutro para que
# solo destaque lo que hay que revisar (dudosas y sin enlace).
PALETAS = {
    "dark": dict(bg="#15121a", card="#1d1923", alt="#211c28", input="#110e15", border="#3a3244",
                 text="#f4f0f7", muted="#b0a6ba", btn="#2b2533", btn_hover="#393143",
                 sel="#462d2a", accent="#ff8f4a", accent_hover="#ffa76f", danger="#ff7b93",
                 on_accent="#2a1206", handle="#7b6f87", campo="#73677f",
                 # Estados (contraste ≥ 4.5:1 sobre card/alt/input)
                 st_pending="#b0a6ba", st_searching="#ff9d60", st_ok="#ddd3e6",
                 st_doubtful="#f5d060", st_failed="#ff7b93", st_manual="#c4a5ff"),
    "light": dict(bg="#f3f1f5", card="#ffffff", alt="#faf8fb", input="#f8f6f9", border="#d5ceda",
                  text="#211a29", muted="#655b70", btn="#e9e5ed", btn_hover="#ddd7e3",
                  sel="#ffe5d4", accent="#b8430a", accent_hover="#983607", danger="#b91540",
                  on_accent="#ffffff", handle="#867b91", campo="#8f849a",
                  st_pending="#655b70", st_searching="#b8430a", st_ok="#4a4054",
                  st_doubtful="#7a5800", st_failed="#b91540", st_manual="#7526c9"),
}

_CLAVE_ESTADO = {
    Status.PENDING: "st_pending", Status.SEARCHING: "st_searching", Status.OK: "st_ok",
    Status.DOUBTFUL: "st_doubtful", Status.FAILED: "st_failed", Status.MANUAL: "st_manual",
}


def colores_estado(tema: str) -> dict[Status, str]:
    """Color de cada estado en el tema dado (tema desconocido → oscuro)."""
    paleta = PALETAS.get(tema, PALETAS["dark"])
    return {estado: paleta[clave] for estado, clave in _CLAVE_ESTADO.items()}


# Escala: texto 13 · entrada 15 · títulos 20. Radios: 8 en controles, 12 en superficies.
# Espacios en múltiplos de 4 contando el borde (los botones llevan 2 px transparentes para el foco).
# La profundidad va por tono de superficie; los bordes, solo en campos y menús.
QSS = Template("""
* { font-family: $font; font-size: 13px; }
QMainWindow, QDialog, QWidget#root { background: $bg; }
QWidget { color: $text; }
QToolTip { background: $btn; color: $text; border: 1px solid $border; padding: 6px; }
QFrame#card, QFrame#emptyPanel { background: $card; border: 2px solid $card; border-radius: 12px; }
QFrame#card[drop="true"], QFrame#emptyPanel[drop="true"] { background: $sel; border: 2px dashed $accent; }
QFrame#aviso { background: $alt; border: 1px solid $st_doubtful; border-radius: 8px; }   /* yt-dlp antiguo */
QLabel#title { font-family: $font_titulo; font-size: 20px; font-weight: 700; }
QLabel#muted { color: $muted; }
QLabel#muted[invalido="true"] { color: $danger; font-weight: 600; }
QLabel#separador { color: $handle; font-size: 20px; padding: 0 8px; }
QLabel#fase { font-size: 14px; font-weight: 600; }
QLabel#heading { font-family: $font_titulo; font-size: 16px; font-weight: 600; }
QLabel#emptyTitle { font-family: $font_titulo; font-size: 20px; font-weight: 600; }
QLabel#empty { color: $muted; font-size: 14px; }
QLabel#seccion { color: $muted; font-weight: 600; }
QLabel#nombreReciente { font-weight: 600; }
QLabel#origenReciente {
    color: $muted; font-size: 12px; font-weight: 600; min-width: 84px;   /* ancho fijo: los nombres quedan en columna */
}
QFrame#reciente { border: none; border-top: 1px solid $border; }
QFrame#reciente:hover { background: $btn; }

QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background: $input; border: 1px solid $campo; border-radius: 8px; padding: 7px 11px;
    selection-background-color: $accent; selection-color: $on_accent; placeholder-text-color: $muted;
}
QLineEdit#sourceUrl { padding: 0 15px; font-size: 15px; }
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border-color: $accent; }
QLineEdit:disabled, QPlainTextEdit:disabled, QComboBox:disabled, QAbstractSpinBox:disabled { color: $muted; }
QAbstractSpinBox QLineEdit { background: transparent; border: none; padding: 0; }
QTableView QLineEdit { border-radius: 0; padding: 0 6px; }   /* editor de la celda del enlace */
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {
    subcontrol-origin: border; width: 28px; border: none; background: transparent;
}
QAbstractSpinBox::up-button { subcontrol-position: top right; border-top-right-radius: 7px; }
QAbstractSpinBox::down-button { subcontrol-position: bottom right; border-bottom-right-radius: 7px; }
QAbstractSpinBox::up-button:hover, QAbstractSpinBox::down-button:hover { background: $btn_hover; }
QAbstractSpinBox::up-arrow { image: url("$arriba"); width: 12px; height: 12px; }
QAbstractSpinBox::down-arrow { image: url("$flecha"); width: 12px; height: 12px; }
QLineEdit[state="invalid"] { border-color: $danger; }
QLineEdit[state="valid"] { border-color: $accent; }
QPlainTextEdit#log { background: $card; border-color: $card; color: $muted; }
QComboBox::drop-down { border: none; width: 26px; }
QComboBox::down-arrow { image: url("$flecha"); width: 12px; height: 12px; }
QComboBox QAbstractItemView { background: $card; border: 1px solid $border; selection-background-color: $sel; selection-color: $text; }

QPushButton, QToolButton {
    background: $btn; border: 2px solid transparent; border-radius: 8px; padding: 6px 14px;
}
QPushButton:hover, QToolButton:hover { background: $btn_hover; }
QPushButton:pressed, QToolButton:pressed { background: $sel; }
QPushButton:disabled, QToolButton:disabled { color: $muted; background: $alt; }
QToolButton { padding-right: 26px; }   /* todos abren un menú */
QToolButton::menu-indicator {
    image: url("$flecha"); width: 12px; height: 12px;
    subcontrol-origin: padding; subcontrol-position: center right; right: 10px;
}
QPushButton#primary { background: $accent; color: $on_accent; font-weight: 600; padding: 6px 18px; }
QPushButton#primary[grande="true"] { font-size: 15px; padding: 0 22px; }
QPushButton#primary:hover { background: $accent_hover; }
QPushButton#primary:pressed { background: $accent; }
QPushButton#primary:disabled { background: $btn; color: $muted; }
QPushButton#ghost, QToolButton#ghost { background: transparent; }
QPushButton#cancelar { background: transparent; color: $danger; padding: 2px 10px; }
QPushButton#ghost:hover, QToolButton#ghost:hover, QPushButton#ghost:checked, QPushButton#cancelar:hover {
    background: $btn_hover;
}
/* Los contadores filtran la tabla; el activo queda marcado. En los estados :checked no se
   cambia el grosor de la letra: Qt mide el botón con el normal y el texto saldría cortado */
QPushButton#chip { background: transparent; padding: 4px 6px; }
QPushButton#chip:hover { background: $btn_hover; }
QPushButton#chip:checked { background: $sel; border-color: $sel; }
QPushButton#filtroActivo { background: $sel; color: $text; padding: 2px 10px; }
QPushButton#filtroActivo:hover { border-color: $accent; }
QPushButton#segment { background: transparent; color: $muted; padding: 4px 10px; font-weight: 600; }
QPushButton#segment:hover { background: $btn_hover; }
QPushButton#segment:checked { background: $btn; color: $text; }
QPushButton:focus, QToolButton:focus, QPushButton#ghost:focus, QToolButton#ghost:focus,
QPushButton#segment:focus, QPushButton#chip:focus, QCheckBox:focus::indicator { border-color: $accent; }
QPushButton#primary:focus { border-color: $text; }

QTableView {
    background: $card; border: 2px solid $card; border-radius: 12px;
    gridline-color: transparent; selection-background-color: $sel; selection-color: $text; outline: 0;
}
QTableView::item { padding: 4px 8px; border: none; }
QTableView[drop="true"] { border: 2px dashed $accent; }
QHeaderView { background: transparent; }
QHeaderView::section {
    background: $card; color: $muted; border: none; border-bottom: 1px solid $border;
    padding: 12px 12px 8px 12px; font-size: 12px;
}
QHeaderView::up-arrow, QHeaderView::down-arrow { width: 10px; height: 10px; subcontrol-origin: padding; subcontrol-position: top center; }
QHeaderView::up-arrow { image: url("$arriba"); }
QHeaderView::down-arrow { image: url("$flecha"); }
QTableCornerButton::section { background: $card; border: none; }
QScrollBar:vertical { background: transparent; width: 12px; margin: 3px; }
QScrollBar::handle:vertical { background: $handle; border-radius: 3px; min-height: 30px; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 3px; }
QScrollBar::handle:horizontal { background: $handle; border-radius: 3px; min-width: 30px; }
QScrollBar::handle:hover { background: $muted; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QAbstractScrollArea::corner { background: transparent; }   /* hueco entre las dos barras */
QGroupBox { background: $card; border: none; border-radius: 12px; margin-top: 28px; padding: 12px; font-weight: 600; }
QGroupBox::title { subcontrol-origin: margin; left: 2px; top: 6px; color: $text; }

QProgressBar { background: $btn; border: none; border-radius: 2px; max-height: 4px; }
QProgressBar::chunk { background: $accent; border-radius: 2px; }
QCheckBox { spacing: 8px; min-height: 24px; }   /* zona pulsable mínima */
QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px; border: 1px solid $handle; background: $input; }
QCheckBox::indicator:checked { background: $accent; border-color: $accent; image: url("$marca"); }
QScrollArea, QWidget#paginaAjustes { background: $bg; border: none; }
QMenu { background: $card; border: 1px solid $border; border-radius: 8px; padding: 4px; }
QMenu::item { padding: 8px 16px; border-radius: 6px; }
QMenu::item:selected { background: $sel; }
QMenu::item:disabled { color: $muted; }
QMenu::separator { height: 1px; background: $border; margin: 4px 8px; }
""")


# Fuente del sistema en cada plataforma (tamaños en px para que se vean igual en Windows y macOS)
if sys.platform == "win32":
    FUENTE = '"Segoe UI Variable Text", "Segoe UI", sans-serif'
    FUENTE_TITULO = '"Segoe UI Variable Display", "Segoe UI", sans-serif'
elif sys.platform == "darwin":
    FUENTE = FUENTE_TITULO = '".AppleSystemUIFont", "Helvetica Neue", sans-serif'
else:
    FUENTE = FUENTE_TITULO = "sans-serif"

ASSETS = Path(__file__).resolve().parent.parent / "assets"
_activo = "dark"   # último tema aplicado: lo usan los iconos y la onda, que se pintan a mano

# Tamaño de los textos, en %. Con él crecen también los controles, los iconos y las filas
TAMANOS = (100, 115, 130, 150, 175, 200)
ANCHO_MINIMO, ALTO_MINIMO = 820, 620   # de la ventana, al 100 % (con el registro abierto aún se ven filas)
_tamano = 100


def tamanos_posibles(ancho_pantalla: int) -> list[int]:
    """Tamaños con los que la ventana aún cabe a lo ancho en la pantalla (el normal, siempre)."""
    return [t for t in TAMANOS if t == 100 or ANCHO_MINIMO * t / 100 <= ancho_pantalla]


def tamano_valido(tamano: int, ancho_pantalla: int) -> int:
    """El tamaño disponible más cercano a `tamano` sin pasarse."""
    return max((t for t in tamanos_posibles(ancho_pantalla) if t <= tamano), default=100)


def px(n: int) -> int:
    """`n` píxeles al tamaño de texto elegido."""
    return round(n * _tamano / 100)


def _escalar_qss(qss: str) -> str:
    # Los bordes y detalles de 1 y 2 px se quedan finos
    return re.sub(r"\b(\d+)px", lambda m: f"{px(int(m[1])) if int(m[1]) > 2 else m[1]}px", qss)


def paleta() -> dict[str, str]:
    """Paleta del tema aplicado."""
    return PALETAS[_activo]


def aplicar_tema(app: QApplication, tema: str, tamano: int | None = None):
    """Aplica el tema y, si se indica, el tamaño de los textos (en %)."""
    global _activo, _tamano
    _tamano = tamano or _tamano
    _activo = tema if tema in PALETAS else "dark"
    app.setStyleSheet(Template(_escalar_qss(QSS.template)).substitute(
        paleta(), font=FUENTE, font_titulo=FUENTE_TITULO,
        flecha=(ASSETS / "flecha.svg").as_posix(), arriba=(ASSETS / "flecha-arriba.svg").as_posix(),
        marca=(ASSETS / f"marca-{_activo}.svg").as_posix()))


def repolish(w: QWidget):
    w.style().unpolish(w)
    w.style().polish(w)
