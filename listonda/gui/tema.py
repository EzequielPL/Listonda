"""Tema claro/oscuro: paletas y hoja de estilos (hoja: no importa otros módulos de gui)."""

import sys
from string import Template

from PySide6.QtWidgets import QApplication, QWidget

from ..models import Status


# ── Tema ─────────────────────────────────────────────────────────────────────

PALETAS = {
    "dark": dict(bg="#0d131a", card="#151d26", alt="#19232e", input="#101821", border="#303e4c",
                 text="#f1f6fb", muted="#a3b4c6", btn="#202d3a", btn_hover="#293949",
                 sel="#173f39", accent="#40e5ae", accent_hover="#6aefc2", danger="#ff8598",
                 on_accent="#082b23", handle="#526579",
                 # Estados (contraste ≥ 4.5:1 sobre card/alt/input)
                 st_pending="#a3b4c6", st_searching="#83bbff", st_ok="#40e5ae",
                 st_doubtful="#ffbf63", st_failed="#ff8598", st_manual="#ceadff"),
    "light": dict(bg="#f2f6f8", card="#ffffff", alt="#f6f9fb", input="#f8fafc", border="#d2dce4",
                  text="#122335", muted="#526678", btn="#ffffff", btn_hover="#e8eff4",
                  sel="#d6f5e9", accent="#007558", accent_hover="#00634a", danger="#be123c",
                  on_accent="#ffffff", handle="#8799aa",
                  st_pending="#526678", st_searching="#1d4ed8", st_ok="#007558",
                  st_doubtful="#a84c08", st_failed="#be123c", st_manual="#7e22ce"),
}

_CLAVE_ESTADO = {
    Status.PENDING: "st_pending", Status.SEARCHING: "st_searching", Status.OK: "st_ok",
    Status.DOUBTFUL: "st_doubtful", Status.FAILED: "st_failed", Status.MANUAL: "st_manual",
}


def colores_estado(tema: str) -> dict[Status, str]:
    """Color de cada estado en el tema dado (tema desconocido → oscuro)."""
    paleta = PALETAS.get(tema, PALETAS["dark"])
    return {estado: paleta[clave] for estado, clave in _CLAVE_ESTADO.items()}


QSS = Template("""
* { font-family: $font; font-size: 13px; }
QMainWindow, QDialog, QWidget#root { background: $bg; }
QWidget { color: $text; }
QToolTip { background: $card; color: $text; border: 1px solid $border; padding: 6px; }
QFrame#card, QFrame#emptyPanel { background: $card; border: 1px solid $border; border-radius: 14px; }
QFrame#card[drop="true"], QFrame#emptyPanel[drop="true"] { background: $sel; border: 2px dashed $accent; }
QFrame#aviso { background: $alt; border: 1px solid $st_doubtful; border-radius: 8px; }   /* yt-dlp antiguo */
QLabel#title { font-size: 24px; font-weight: 700; }
QLabel#subtitle, QLabel#muted { color: $muted; }
QLabel#emptyTitle { font-size: 20px; font-weight: 600; }
QLabel#empty { color: $muted; font-size: 14px; }
QLabel#chip { background: $input; border-radius: 11px; padding: 3px 11px; }
QLabel#chip:hover { background: $btn_hover; }   /* los chips filtran la tabla al pulsarlos */
QLabel#chip[activo="true"] { background: $sel; border: 1px solid $accent; padding: 2px 10px; }

QLineEdit, QPlainTextEdit, QComboBox, QSpinBox, QDoubleSpinBox {
    background: $input; border: 1px solid $border; border-radius: 8px; padding: 6px 10px;
    selection-background-color: $accent; selection-color: $on_accent; placeholder-text-color: $muted;
}
QLineEdit#sourceUrl, QPushButton#paste { padding: 9px 14px; font-size: 14px; }
QLineEdit:focus, QPlainTextEdit:focus, QComboBox:focus, QSpinBox:focus, QDoubleSpinBox:focus { border-color: $accent; }
QAbstractSpinBox QLineEdit { background: transparent; border: none; padding: 0 0 0 10px; }
QAbstractSpinBox::up-button, QAbstractSpinBox::down-button {
    subcontrol-origin: border; width: 0px; border: none;   /* sin flechas: rueda o teclado */
}
QLineEdit[state="invalid"] { border-color: $danger; }
QLineEdit[state="valid"] { border-color: $accent; }
QComboBox::drop-down { border: none; width: 22px; }
QComboBox QAbstractItemView { background: $card; border: 1px solid $border; selection-background-color: $sel; selection-color: $text; }

QPushButton, QToolButton {
    background: $btn; border: 1px solid $border; border-radius: 8px; padding: 7px 14px;
}
QPushButton:hover, QToolButton:hover { background: $btn_hover; }
QPushButton:disabled, QToolButton:disabled { color: $muted; background: $alt; }
QToolButton::menu-indicator { image: none; }
QPushButton#primary {
    background: $accent; color: $on_accent; border: 1px solid transparent;
    font-size: 14px; font-weight: 600; padding: 9px 24px;
}
QPushButton#primary:hover { background: $accent_hover; }
QPushButton#primary:disabled { background: $alt; color: $muted; border-color: $border; }
QPushButton#ghost, QToolButton#ghost { background: transparent; border: 1px solid transparent; padding: 6px 10px; }
QPushButton#cancelar { color: $danger; padding: 4px 12px; }
QPushButton#ghost:hover, QToolButton#ghost:hover, QPushButton#ghost:checked { background: $btn_hover; }
QPushButton#segment { border-radius: 0; padding: 6px 16px; background: $input; }
QPushButton#segment[pos="left"] { border-top-left-radius: 8px; border-bottom-left-radius: 8px; }
QPushButton#segment[pos="right"] { border-top-right-radius: 8px; border-bottom-right-radius: 8px; border-left: none; }
QPushButton#segment:hover { background: $btn_hover; }
QPushButton#segment:checked { background: $sel; color: $st_ok; font-weight: 600; }
QPushButton:focus, QToolButton:focus, QPushButton#ghost:focus, QToolButton#ghost:focus,
QPushButton#segment:focus, QCheckBox:focus::indicator { border-color: $accent; }
QPushButton#primary:focus { border-color: $on_accent; }

QTableView {
    background: $card; alternate-background-color: $alt; border: 1px solid $border; border-radius: 12px;
    gridline-color: transparent; selection-background-color: $sel; selection-color: $text; outline: 0;
}
QTableView::item { padding: 4px 8px; border: none; }
QHeaderView::section {
    background: $alt; color: $muted; border: none; border-bottom: 1px solid $border;
    padding: 8px; font-weight: 600;
}
QTableCornerButton::section { background: $card; border: none; }
QScrollBar:vertical { background: transparent; width: 12px; margin: 3px; }
QScrollBar::handle:vertical { background: $handle; border-radius: 3px; min-height: 30px; }
QScrollBar:horizontal { background: transparent; height: 12px; margin: 3px; }
QScrollBar::handle:horizontal { background: $handle; border-radius: 3px; min-width: 30px; }
QScrollBar::handle:hover { background: $muted; }
QScrollBar::add-line, QScrollBar::sub-line { height: 0; width: 0; }
QScrollBar::add-page, QScrollBar::sub-page { background: transparent; }
QGroupBox { border: 1px solid $border; border-radius: 10px; margin-top: 14px; padding: 12px 10px 8px 10px; }
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 4px; color: $muted; }

QProgressBar { background: $input; border: none; border-radius: 4px; max-height: 8px; }
QProgressBar::chunk { background: $accent; border-radius: 4px; }
QCheckBox { spacing: 8px; }
QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px; border: 1px solid $border; background: $input; }
QCheckBox::indicator:checked { background: $accent; border-color: $accent; }
QMenu { background: $card; border: 1px solid $border; border-radius: 8px; padding: 4px; }
QMenu::item { padding: 6px 18px; border-radius: 6px; }
QMenu::item:selected { background: $sel; }
QMenu::item:disabled { color: $muted; }
QMenu::separator { height: 1px; background: $border; margin: 4px 8px; }
""")


# Fuente del sistema en cada plataforma (tamaños en px para que se vean igual en Windows y macOS)
if sys.platform == "win32":
    FUENTE = '"Segoe UI Variable Text", "Segoe UI", sans-serif'
elif sys.platform == "darwin":
    FUENTE = '".AppleSystemUIFont", "Helvetica Neue", sans-serif'
else:
    FUENTE = "sans-serif"


def aplicar_tema(app: QApplication, tema: str):
    app.setStyleSheet(QSS.substitute(PALETAS.get(tema, PALETAS["dark"]), font=FUENTE))


def repolish(w: QWidget):
    w.style().unpolish(w)
    w.style().polish(w)
