"""Iconos de línea de la interfaz, dibujados con los colores del tema activo."""

from PySide6.QtCore import QByteArray, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPixmap
from PySide6.QtSvg import QSvgRenderer

from .tema import paleta, px

# Trazos en una retícula de 20 × 20
TRAZOS = {
    "flecha": '<path d="M3 10h14m-6-6 6 6-6 6"/>',
    "nueva": '<path d="M3 10h14M10 3v14"/>',
    "actualizar": '<path d="M16 7.5A6.5 6.5 0 0 0 4.6 6.2M4 12.5a6.5 6.5 0 0 0 11.4 1.3"/>'
                  '<path d="M4.2 3v3.6h3.6M15.8 17v-3.6h-3.6"/>',
    "ajustes": '<path d="M3 6h7M14 6h3M3 14h3M10 14h7"/><circle cx="12" cy="6" r="2"/><circle cx="8" cy="14" r="2"/>',
    "archivo": '<path d="M5 2.8h6l4 4v10.4H5zM11 2.8v4h4"/>',
    "buscar": '<circle cx="9" cy="9" r="5.2"/><path d="m13 13 4 4"/>',
    "carpeta": '<path d="M2.8 5h5l1.8 2h7.6v8.5H2.8z"/>',
    "cerrar": '<path d="m5.5 5.5 9 9M14.5 5.5l-9 9"/>',
    "copiar": '<rect x="7" y="7" width="10" height="10" rx="2"/><path d="M13 4.6V3H5a2 2 0 0 0-2 2v8h1.6"/>',
    "descargar": '<path d="M10 3v9M6.2 8.6 10 12.4l3.8-3.8M3.5 16.5h13"/>',
    "escuchar": '<path d="M7 4.5v11l8.5-5.5z"/>',
    "luna": '<path d="M16.5 11.8A7 7 0 0 1 8.2 3.5a7 7 0 1 0 8.3 8.3z"/>',
    "pegar": '<rect x="4" y="4.2" width="12" height="13" rx="2"/><path d="M7.5 2.8h5v3h-5z"/>',
    "recientes": '<circle cx="10" cy="10" r="7"/><path d="M10 6v4.2l2.8 1.8"/>',
    "registro": '<path d="M3 5h14M3 10h9M3 15h12"/>',
    "revisar": '<path d="m3 6 1.6 1.6L7.5 4.5M3 14l1.6 1.6 2.9-3.1M11 6h6M11 14h6"/>',
    "sol": '<circle cx="10" cy="10" r="3.2"/><path d="M10 2.5v1.8M10 15.7v1.8M2.5 10h1.8M15.7 10h1.8'
           'M4.7 4.7 6 6M14 14l1.3 1.3M4.7 15.3 6 14M14 6l1.3-1.3"/>',
}
LADO = 18
AIRE = 5   # separación extra entre el icono y el texto del botón


def _pixmap(nombre: str, color: str, escala: int, aire: int) -> QPixmap:
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 20 20" fill="none" stroke="{color}" '
           f'stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round">{TRAZOS[nombre]}</svg>')
    lado = px(LADO) * escala
    pm = QPixmap(lado + px(aire) * escala, lado)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    QSvgRenderer(QByteArray(svg.encode())).render(p, QRectF(0, 0, lado, lado))
    p.end()
    pm.setDevicePixelRatio(escala)
    return pm


def icono(nombre: str, color: str = "text", aire: int = 0) -> QIcon:
    """Icono `nombre` con el color `color` de la paleta activa (apagado si el control se desactiva)."""
    p = paleta()
    ico = QIcon()
    for escala in (1, 2, 3):   # nítido con la pantalla al 100, 200 y 300 %
        ico.addPixmap(_pixmap(nombre, p[color], escala, aire), QIcon.Normal)
        ico.addPixmap(_pixmap(nombre, p["handle"], escala, aire), QIcon.Disabled)
    return ico


def punto(color: str) -> QIcon:
    """Punto de color de los contadores de estado."""
    pm = QPixmap(48, 48)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing)
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawEllipse(QRectF(12, 12, 24, 24))
    p.end()
    return QIcon(pm)


def poner_icono(control, nombre: str, color: str = "text"):
    """Pone el icono y lo recuerda para poder redibujarlo si cambia el tema (ver `renovar_iconos`)."""
    control.setProperty("icono", f"{nombre}/{color}")
    aire = AIRE if control.text() else 0
    control.setIconSize(QSize(px(LADO) + px(aire), px(LADO)))
    control.setIcon(icono(nombre, color, aire))


def renovar_iconos(controles):
    for control in controles:
        if clave := control.property("icono"):
            poner_icono(control, *clave.split("/"))
