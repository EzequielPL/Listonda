"""
Manifiesto de una carpeta de descargas (.listonda.json, oculto).

Recuerda qué archivo corresponde a cada canción de la playlist, con qué enlace
de YouTube se descargó y de qué lista viene. Gracias a él, al volver a
descargar (sincronizar) una playlist que ha cambiado de orden, ha perdido o ha
ganado canciones, solo se descargan las nuevas, las demás se renumeran y las
quitadas se detectan.

    {"version": 1, "origen": "<url de origen o ''>", "nombre": "<lista>",
     "formato": "mp3", "actualizado": "<iso>", "total": <canciones de la lista>,
     "canciones": {"<clave>": {"archivo": "01 - A - B.mp3", "youtube_url": "...",
                              "youtube_titulo": "...", "titulo": "B",
                              "artista": "A", "manual": false}}}

La clave de cada canción es "sp:<id de Spotify>", "am:<id de Apple Music>",
"yt:<id del vídeo>" (playlists de YouTube) o, si no lo tiene (listas de
texto), "tx:<artista|título normalizados>".
"""

import json
import sys
from datetime import datetime
from pathlib import Path

from .models import Status, Track
from .youtube import clave_texto

ARCHIVO_MANIFIESTO = ".listonda.json"
MANIFIESTO_ANTIGUO = ".spotyurl.json"   # descargas hechas antes de llamarse Listonda
VERSION_MANIFIESTO = 1
_FILE_ATTRIBUTE_HIDDEN = 0x2


def clave_track(track: Track) -> str:
    """Identificador del proveedor o artista|título normalizados."""
    if track.spotify_id:
        return f"sp:{track.spotify_id}"
    if track.apple_music_id:
        return f"am:{track.apple_music_id}"
    if track.youtube_id:
        return f"yt:{track.youtube_id}"
    return f"tx:{clave_texto(track.artist)}|{clave_texto(track.title)}"


def claves_unicas(tracks: list[Track]) -> list[str]:
    """
    Clave de cada canción de la lista. Si una canción se repite en la playlist,
    la segunda aparición lleva "#2", la tercera "#3"… (cada una tiene su archivo).
    """
    vistas: dict[str, int] = {}
    claves = []
    for t in tracks:
        base = clave_track(t)
        vistas[base] = vistas.get(base, 0) + 1
        claves.append(base if vistas[base] == 1 else f"{base}#{vistas[base]}")
    return claves


def nuevo_manifiesto(origen: str = "", nombre: str = "", formato: str = "mp3") -> dict:
    return {"version": VERSION_MANIFIESTO, "origen": origen, "nombre": nombre,
            "formato": formato, "actualizado": "", "total": 0, "canciones": {}}


def ruta_manifiesto(folder: Path) -> Path:
    return Path(folder) / ARCHIVO_MANIFIESTO


def _claves_al_dia(canciones: dict[str, dict]) -> dict[str, dict]:
    """
    Rehace las claves "tx:" a partir del artista y el título guardados: las
    antiguas perdían las letras no latinas y mezclaban canciones distintas.
    """
    nuevas, vistas = {}, {}
    for clave, e in canciones.items():
        if clave.startswith("tx:") and isinstance(e.get("titulo"), str) and isinstance(e.get("artista"), str):
            base = f"tx:{clave_texto(e['artista'])}|{clave_texto(e['titulo'])}"
            if clave.split("#")[0] != base:
                vistas[base] = vistas.get(base, 0) + 1
                clave = base if vistas[base] == 1 else f"{base}#{vistas[base]}"
        nuevas[clave] = e
    return nuevas


def leer_manifiesto(folder: Path) -> dict | None:
    """Manifiesto de la carpeta, o None si no existe o está corrupto."""
    ruta = ruta_manifiesto(folder)
    if not ruta.exists():
        ruta = ruta.with_name(MANIFIESTO_ANTIGUO)
    try:
        datos = json.loads(ruta.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(datos, dict):
        return None
    manifiesto = nuevo_manifiesto()
    manifiesto.update(datos)
    canciones = manifiesto.get("canciones")
    # Se descartan las entradas rotas (sin archivo)
    manifiesto["canciones"] = _claves_al_dia({
        str(k): v for k, v in (canciones.items() if isinstance(canciones, dict) else ())
        if isinstance(v, dict) and isinstance(v.get("archivo"), str) and v["archivo"]
    })
    for campo in ("origen", "nombre", "formato"):
        if not isinstance(manifiesto.get(campo), str):
            manifiesto[campo] = nuevo_manifiesto()[campo]
    return manifiesto


def contar_quitadas(folder: Path, tracks: list[Track]) -> int:
    """Canciones del manifiesto de `folder` (con su archivo aún ahí) que ya no están en `tracks`."""
    manifiesto = leer_manifiesto(folder)
    if not manifiesto:
        return 0
    en_lista = set(claves_unicas(tracks))
    return sum(1 for clave, e in manifiesto["canciones"].items()
               if clave not in en_lista and (Path(folder) / e["archivo"]).exists())


def _ocultar(ruta: Path) -> None:
    """En Windows marca el archivo como oculto (en macOS/Linux ya lo es por empezar por '.')."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        ctypes.windll.kernel32.SetFileAttributesW(str(ruta), _FILE_ATTRIBUTE_HIDDEN)
    except Exception:
        pass


def guardar_manifiesto(folder: Path, data: dict) -> None:
    """Escritura atómica (.tmp + replace): un cierre a medias no deja el JSON corrupto."""
    ruta = ruta_manifiesto(folder)
    data["version"] = VERSION_MANIFIESTO
    data["actualizado"] = datetime.now().isoformat(timespec="seconds")
    tmp = ruta.with_name(ruta.name + ".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(ruta)
    _ocultar(ruta)   # replace quita el atributo oculto en Windows
    try:
        ruta.with_name(MANIFIESTO_ANTIGUO).unlink(missing_ok=True)   # ya está en el nuevo
    except OSError:
        pass


def aplicar_manifiesto(tracks: list[Track], manifiesto: dict) -> int:
    """
    Rellena el enlace de YouTube de las canciones que ya están en el manifiesto
    (las descargadas antes), para que solo haya que buscar las nuevas. Queda
    como MANUAL si se eligió a mano y como OK si no. No toca las que ya son
    MANUAL (la elección del usuario manda). Devuelve cuántas se rellenaron.
    """
    canciones = (manifiesto or {}).get("canciones") or {}
    n = 0
    for track, clave in zip(tracks, claves_unicas(tracks)):
        entrada = canciones.get(clave) or canciones.get(clave.split("#")[0])
        if not isinstance(entrada, dict) or not entrada.get("youtube_url"):
            continue
        if track.status == Status.MANUAL and track.youtube_url:
            continue
        track.youtube_url = entrada["youtube_url"]
        if entrada.get("youtube_titulo"):
            track.youtube_title = entrada["youtube_titulo"]
        track.status = Status.MANUAL if entrada.get("manual") else Status.OK
        n += 1
    return n
