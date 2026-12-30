"""Constantes de la interfaz gráfica (hoja: no importa otros módulos de gui)."""

from pathlib import Path

from PySide6.QtGui import QKeySequence

from ..models import Status
from ..paths import cache_path
from ..youtube import RE_YOUTUBE  # noqa: F401  (reexportado: vive en el núcleo)

CACHE_PATH = cache_path()
ICON_PATH = Path(__file__).resolve().parent.parent / "assets" / "icon.svg"

# Texto del estado en la interfaz (Status.FAILED vale "sin match" en el núcleo)
ETIQUETA_ESTADO = {s: s.value for s in Status} | {Status.FAILED: "sin enlace"}


def atajo(secuencia) -> str:
    """Texto del atajo para los tooltips (en macOS sale ⌘ en vez de Ctrl)."""
    return QKeySequence(secuencia).toString(QKeySequence.NativeText)


def parecido(puntuacion: float) -> str:
    """0.87 → «87 %» (la puntuación interna puede salirse de 0–1)."""
    return f"{round(100 * min(1, max(0, puntuacion)))} %"


def plural(n: int, singular: str, plural_: str | None = None) -> str:
    """plural(1, "canción", "canciones") → "1 canción"; plural(3, …) → "3 canciones"."""
    return f"{n} {singular if n == 1 else plural_ or singular + 's'}"
