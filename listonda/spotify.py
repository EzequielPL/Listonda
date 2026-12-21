"""
Extracción de canciones desde open.spotify.com (playlists y álbumes públicos)
o desde una lista de texto pegada por el usuario.

La extracción usa Playwright sync: debe ejecutarse en un hilo sin event loop
de asyncio (el hilo principal de la CLI o un QThread de la UI).
"""


import re
import threading
from dataclasses import dataclass
from typing import Callable

from .models import SourceError, Track, parse_duration

# Selectores a probar en orden de prioridad
SELECTORES_FILA = [
    '[data-testid="tracklist-row"]',
    'div[role="row"][aria-rowindex]',
]

USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/124.0.0.0 Safari/537.36"
)

_RE_SOURCE = re.compile(r"(playlist|album)[/:]([A-Za-z0-9]+)")
_RE_VINETA = re.compile(r"^\s*(?:[•*\-]|\d+[.)])\s+")   # "1. ", "- ", "• " al inicio


class SpotifyError(SourceError):
    """Error al extraer canciones de Spotify, con mensaje apto para el usuario."""


@dataclass
class ScrapeConfig:
    headless: bool = True
    scroll_step: int = 300
    scroll_pause: float = 0.7
    end_rounds: int = 8          # vueltas sin canciones nuevas antes de parar
    end_rounds_bottom: int = 3   # ídem, pero ya al final del scroll
    timeout_ms: int = 40_000
    exigir_total: bool = False


@dataclass
class Source:
    provider = "Spotify"
    kind: str   # "playlist" | "album"
    id: str

    @property
    def url(self) -> str:
        return f"https://open.spotify.com/{self.kind}/{self.id}"


def parse_source(text: str) -> Source | None:
    """
    Reconoce enlaces y URIs de Spotify:
    https://open.spotify.com/intl-es/playlist/ID?si=..., spotify:album:ID, etc.
    """
    match = _RE_SOURCE.search(text.strip())
    return Source(match.group(1), match.group(2)) if match else None


def parse_text_list(text: str) -> list[Track]:
    """
    Una canción por línea, con formato "Artista - Título".
    Las líneas sin " - " se toman como título sin artista.
    """
    tracks = []
    for line in text.splitlines():
        line = _RE_VINETA.sub("", line).strip()
        if not line:
            continue
        if " - " in line:
            artist, title = line.split(" - ", 1)
            tracks.append(Track(title=title.strip(), artists=[artist.strip()]))
        else:
            tracks.append(Track(title=line))
    return tracks


_JS_TOTAL = r"""
(sel) => {
    const grid = document.querySelector(sel)?.closest('[aria-rowcount]');
    const total = Number(grid?.getAttribute('aria-rowcount'));
    if (!Number.isInteger(total) || total <= 0) return null;
    // ARIA cuenta también la fila de encabezados.
    return total - (grid.querySelector('[role="columnheader"]') ? 1 : 0);
}
"""

_JS_LEER_FILAS = r"""
(sel) => {
    const scope = document.querySelector(sel)?.closest('[aria-rowcount]') || document;
    return [...scope.querySelectorAll(sel)].filter(row => !row.querySelector('[role="columnheader"]')).map(row => {
    const wrap = row.closest('[aria-rowindex]');
    const idx = wrap ? parseInt(wrap.getAttribute('aria-rowindex'), 10) || 0 : 0;

    const trackA  = row.querySelector('a[href*="/track/"]');
    const titleEl = row.querySelector('[data-testid="internal-track-link"]') || trackA;
    const albumA  = row.querySelector('a[href*="/album/"]');
    let artists = [...new Set(
        [...row.querySelectorAll('a[href*="/artist/"]')]
            .map(a => a.innerText.trim()).filter(Boolean)
    )];

    const cells = [...row.querySelectorAll('[aria-colindex]')].map(c => c.innerText.trim());
    const duration = [...cells].reverse()
        .find(t => /^\d{1,2}:\d{2}(:\d{2})?$/.test(t)) || '';

    let title = titleEl ? titleEl.innerText.trim() : '';
    // Fallback: textos con dir="auto" (título, artista)
    if (!title || !artists.length) {
        const spans = [...row.querySelectorAll('span[dir="auto"], div[dir="auto"]')]
            .map(e => e.innerText.trim()).filter(t => t && !/^[\d:]+$/.test(t));
        if (!title) title = spans[0] || '';
        if (!artists.length && spans[1]) artists = spans[1].split(/,\s*/);
    }

    const m = trackA && trackA.getAttribute('href').match(/track\/([A-Za-z0-9]+)/);
    return {
        idx, title, artists, duration,
        album: albumA ? albumA.innerText.trim() : '',
        id: m ? m[1] : '',
    };
    });
}
"""

_JS_NOMBRE = r"""
() => {
    const meta = document.querySelector('meta[property="og:title"]');
    const h1 = document.querySelector('[data-testid="entityTitle"] h1')
            || document.querySelector('main h1');
    const nombre = (meta && meta.getAttribute('content')) || (h1 && h1.innerText) || '';
    return nombre.trim();
}
"""

_JS_CONTENEDOR_SCROLL = r"""
(sel) => {
    const fila = document.querySelector(sel);
    let el = fila ? fila.parentElement : null;
    while (el && el !== document.body) {
        const oy = getComputedStyle(el).overflowY;
        if ((oy === 'auto' || oy === 'scroll') && el.scrollHeight > el.clientHeight + 50) {
            return el;
        }
        el = el.parentElement;
    }
    return document.scrollingElement || document.documentElement;
}
"""

_JS_SCROLL = r"""
([el, paso]) => {
    const antes = el.scrollTop;
    const alFinal = antes + el.clientHeight >= el.scrollHeight - 4;
    el.scrollBy(0, paso);
    return [alFinal, el.scrollTop > antes];
}
"""


def _problema_lista(orden: dict[str, int], total: int | None, al_final: bool) -> str:
    if not orden:
        return "No se pudieron leer las canciones."
    if total is not None and len(orden) != total:
        return f"Spotify indicó {total} canciones y se leyeron {len(orden)}."
    indices = [pos for clave, pos in orden.items() if clave.startswith("#")]
    if indices and (len(indices) != len(orden) or min(indices) > 2
                    or max(indices) - min(indices) + 1 != len(indices)):
        return "Hay posiciones sin leer en la lista de Spotify."
    if not al_final and total is None:
        return "La carga se detuvo antes de llegar al final de la lista."
    return ""


def _abrir_navegador(p, headless: bool):
    """Chromium de Playwright o, si no se ha descargado (versión portable), Edge o Chrome."""
    from playwright.sync_api import Error as PWError

    for canal in (None, "msedge", "chrome"):
        try:
            return p.chromium.launch(headless=headless, channel=canal)
        except PWError as exc:
            # Cualquier otro fallo no se arregla cambiando de navegador
            if "Executable doesn't exist" not in str(exc) and "is not found at" not in str(exc):
                raise
    raise SpotifyError("No se encontró ningún navegador para leer Spotify. Instala Microsoft Edge o Google Chrome.")


def fetch_tracks(
    url: str,
    cfg: ScrapeConfig | None = None,
    on_track: Callable[[Track], None] | None = None,
    on_log: Callable[[str], None] | None = None,
    on_name: Callable[[str], None] | None = None,
    cancel: threading.Event | None = None,
    on_verified: Callable[[int], None] | None = None,
) -> list[Track]:
    """
    Abre la playlist/álbum, hace scroll progresivo (la lista está virtualizada)
    y devuelve las canciones en orden. on_track se llama con cada canción nueva;
    on_name, con el nombre de la playlist/álbum si se puede leer de la página.
    Lanza SpotifyError si se detectan filas sin leer tras un segundo recorrido.
    on_verified recibe el total solo si coincide con el indicado por Spotify.
    """
    from playwright.sync_api import Error as PWError, TimeoutError as PWTimeout, sync_playwright

    cfg = cfg or ScrapeConfig()
    cancel = cancel or threading.Event()
    log = on_log or (lambda _msg: None)

    source = parse_source(url)
    if not source:
        raise SpotifyError("El enlace no es una playlist ni un álbum de Spotify.")

    vistos: dict[str, Track] = {}
    orden: dict[str, int] = {}
    emitidas: set[str] = set()

    log(f"Abriendo {source.url}")
    with sync_playwright() as p:
        browser = _abrir_navegador(p, cfg.headless)
        try:
            ctx = browser.new_context(
                user_agent=USER_AGENT,
                locale="es-ES",
                viewport={"width": 1280, "height": 800},
            )
            page = ctx.new_page()
            for intento in range(2):
                try:
                    page.goto(source.url, wait_until="domcontentloaded", timeout=cfg.timeout_ms)
                    break
                except PWError as exc:
                    if cancel.is_set():
                        return []
                    if intento or not (isinstance(exc, PWTimeout) or "net::ERR_" in str(exc)):
                        raise SpotifyError("No se pudo abrir Spotify. Comprueba tu conexión y vuelve a intentarlo.") from exc
                    log("No se pudo conectar con Spotify. Reintentando…")
                    if cancel.wait(1):
                        return []

            selector = None
            for sel in SELECTORES_FILA:
                try:
                    page.wait_for_selector(sel, timeout=15_000)
                    selector = sel
                    break
                except PWTimeout:
                    if cancel.is_set():
                        return []
            if not selector:
                raise SpotifyError(
                    "No se encontraron canciones. ¿La playlist es pública? "
                    "Prueba con el navegador visible (Ajustes) o pega la lista como texto."
                )
            log(f"Selector activo: {selector}")

            # Nombre de la playlist/álbum (opcional: nunca rompe la extracción)
            try:
                nombre = (page.evaluate(_JS_NOMBRE) or "").strip()
            except Exception:
                nombre = ""
            if nombre:
                log(f"Nombre: {nombre}")
                if on_name:
                    on_name(nombre)

            # Rechazar cookies no esenciales si aparece el banner (no bloquea el scroll)
            try:
                page.click("#onetrust-reject-all-handler", timeout=1_500)
            except Exception:
                pass

            contenedor = page.evaluate_handle(_JS_CONTENEDOR_SCROLL, selector)
            total = page.evaluate(_JS_TOTAL, selector)
            reintento = False

            sin_nuevas = 0
            vuelta = 0
            while not cancel.is_set():
                nuevas = 0
                for fila in page.evaluate(_JS_LEER_FILAS, selector):
                    if not fila["title"]:
                        continue
                    # aria-rowindex identifica la posición: conserva canciones repetidas
                    clave = f"#{fila['idx']}" if fila["idx"] else f"{fila['id']}|{fila['title']}"
                    if clave in vistos:
                        anterior = vistos[clave]
                        if anterior.spotify_id and fila["id"] and anterior.spotify_id != fila["id"]:
                            raise SpotifyError("La lista cambió durante la lectura. Vuelve a intentarlo.")
                        if anterior.title == fila["title"]:
                            anterior.spotify_id = anterior.spotify_id or fila["id"]
                            anterior.artists = anterior.artists or fila["artists"]
                        continue
                    track = Track(
                        title=fila["title"],
                        artists=fila["artists"],
                        duration_s=parse_duration(fila["duration"]),
                        # En los álbumes las filas no enlazan al álbum: se usa el nombre de la página
                        album=fila["album"] or (nombre if source.kind == "album" else ""),
                        spotify_id=fila["id"],
                    )
                    vistos[clave] = track
                    orden[clave] = fila["idx"] or (10_000_000 + len(orden))
                    nuevas += 1
                    if on_track and clave not in emitidas:
                        emitidas.add(clave)
                        on_track(track)

                vuelta += 1
                sin_nuevas = 0 if nuevas else sin_nuevas + 1
                log(f"Vuelta {vuelta:>3} │ únicas: {len(vistos):>4} │ nuevas: {nuevas:>3}")

                al_final, avanzo = page.evaluate(_JS_SCROLL, [contenedor, cfg.scroll_step])
                if cancel.is_set():
                    break
                # Una ventana virtualizada puede conservar las mismas filas varios pasos.
                # El último desplazamiento aún no se ha leído, incluso si llegó al fondo.
                # Limitar la espera también si la página sigue añadiendo recomendaciones.
                en_movimiento = avanzo and total is not None and len(vistos) < total
                limite = cfg.end_rounds * 2 if en_movimiento else cfg.end_rounds
                if sin_nuevas >= limite or (al_final and sin_nuevas >= cfg.end_rounds_bottom):
                    actual = page.evaluate(_JS_TOTAL, selector)
                    if actual is not None and total is not None and actual != total:
                        raise SpotifyError("El número de canciones cambió durante la lectura. Vuelve a intentarlo.")
                    if actual is not None:
                        total = actual
                    problema = _problema_lista(orden, total, al_final)
                    if problema and not reintento:
                        log(f"{problema} Volviendo a recorrer la lista…")
                        reintento = True
                        sin_nuevas = 0
                        # Reiniciar la lectura para no mezclar posiciones de dos recorridos.
                        vistos.clear()
                        orden.clear()
                        page.evaluate("(el) => { el.scrollTop = 0; window.scrollTo(0, 0); }", contenedor)
                        cancel.wait(cfg.scroll_pause)
                        continue
                    if problema:
                        raise SpotifyError(f"{problema} No se completó la extracción. Vuelve a intentarlo.")
                    sin_id = sum(not t.spotify_id for t in vistos.values())
                    if sin_id:
                        aviso = f"Canciones sin identificador de Spotify: {sin_id}."
                        if cfg.exigir_total:
                            raise SpotifyError(f"{aviso} Repite sin mover canciones a «Quitadas».")
                        log(aviso)
                    if total is None:
                        if cfg.exigir_total:
                            raise SpotifyError("Spotify no indicó el total. Repite sin mover canciones a «Quitadas».")
                        log("Spotify no indicó el total. No se pudo verificar la lista completa.")
                    elif on_verified:
                        on_verified(total)
                    break
                cancel.wait(cfg.scroll_pause)
        finally:
            browser.close()

    return [vistos[k] for k in sorted(vistos, key=orden.__getitem__)]
