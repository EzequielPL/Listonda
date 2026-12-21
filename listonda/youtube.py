"""
Búsqueda en YouTube con yt-dlp y elección del mejor candidato.

Cada canción pide varios resultados (extract_flat, sin descargar nada) y los
puntúa por coincidencia de título/artista, diferencia de duración con Spotify,
canal oficial y versión (remix, en vivo, cover…): no vale una versión que no se
pidió ni la original cuando se pidió otra.

La caché (JSON) guarda por canción el enlace elegido, su puntuación, los
candidatos ("cands") y, si el usuario eligió otro vídeo a mano, "manual": True.
"""


import json
import os
import re
import threading
import time
import unicodedata
from dataclasses import asdict, dataclass
from pathlib import Path

from .models import Status, Track

UMBRAL_OK = 0.6

# Puntuación máxima de un candidato con otra versión u otro título: nunca «encontrada»
TOPE_DUDOSA = UMBRAL_OK - 0.05
PENALIZACION_VERSION = 0.5

# Versiones de una canción y las palabras que las delatan en un título
VERSIONES = {
    "cover": ["cover", "歌ってみた", "кавер"],
    "live": ["live", "en vivo", "en directo", "ao vivo", "ライブ", "unplugged"],
    "karaoke": ["karaoke", "カラオケ", "караоке"],
    "remix": ["remix", "rmx"],
    "acoustic": ["acoustic", "acustico", "acustica", "unplugged"],
    **{p: [p] for p in (
        "instrumental", "sped up", "slowed", "reverb", "8d", "nightcore", "piano",
        "orchestral", "demo", "tutorial", "reaction",
    )},
    "1 hour": ["1 hour", "1 hora"],
}
# Suelen ser la canción correcta, pero se prefiere el audio oficial
PALABRAS_LEVES = ["lyrics", "lyric", "letra", "visualizer"]

# Enlace de un vídeo: youtube.com/watch?v=…, youtube.com/shorts/… o youtu.be/…
RE_YOUTUBE = re.compile(r"(?:youtube\.com/(?:watch\?(?:.*&)?v=|shorts/)|youtu\.be/)([\w-]{11})")


def youtube_id(texto: str) -> str | None:
    """Id (11 caracteres) del vídeo de YouTube que contiene `texto`, o None si no es un enlace de YouTube."""
    m = RE_YOUTUBE.search(texto or "")
    return m.group(1) if m else None


def url_youtube(video_id: str) -> str:
    """Forma canónica del enlace de un vídeo: https://www.youtube.com/watch?v=<id>."""
    return f"https://www.youtube.com/watch?v={video_id}"


@dataclass
class Candidate:
    id: str
    title: str
    channel: str
    duration_s: int | None
    score: float = 0.0

    @property
    def url(self) -> str:
        return url_youtube(self.id)


# Letras latinas que NFKD no descompone (Mø, Łona, Straße…)
_LATINAS = str.maketrans({"ø": "o", "ł": "l", "đ": "d", "ð": "d", "ı": "i", "ß": "ss", "æ": "ae", "œ": "oe", "þ": "th"})
# Escrituras que no separan las palabras con espacios (tailandés, japonés, chino)
_RE_SIN_ESPACIOS = re.compile("[\u0e00-\u0eff\u3040-\u30ff\u3400-\u9fff\uf900-\ufaff]")


def normalizar(texto: str) -> str:
    """
    Minúsculas, sin acentos ni signos: 'Beyoncé – Déjà Vu!' -> 'beyonce deja vu'.
    Conserva las letras de cualquier alfabeto ('夜に駆ける', 'группа крови').
    """
    texto = unicodedata.normalize("NFKD", texto.lower())
    # Solo los diacríticos occidentales: quitar el dakuten japonés (が -> か) cambia la palabra
    texto = re.sub("[\u0300-\u036f]", "", texto).translate(_LATINAS)
    texto = unicodedata.normalize("NFC", texto)
    return " ".join("".join(c if unicodedata.category(c)[0] in "LNM" else " " for c in texto).split())


def _normalizar_antigua(texto: str) -> str:
    """La de antes de conservar otros alfabetos: solo para encontrar entradas antiguas de la caché."""
    texto = unicodedata.normalize("NFKD", texto.lower())
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return re.sub(r"[^a-z0-9]+", " ", texto).strip()


def clave_texto(texto: str) -> str:
    """normalizar(), o el texto tal cual si solo tiene signos ('!!!', '÷'): una clave nunca queda vacía."""
    return normalizar(texto) or texto.strip().lower()


def _contiene(norm: str, palabra: str) -> bool:
    """¿Está `palabra` en el texto ya normalizado? Como palabra completa, salvo en escrituras sin espacios."""
    if _RE_SIN_ESPACIOS.search(palabra):
        return palabra.replace(" ", "") in norm.replace(" ", "")
    return f" {palabra} " in f" {norm} "


def _cobertura(buscado: str, en: str) -> float:
    """Fracción de palabras de `buscado` presentes en `en`."""
    tb, norm = set(normalizar(buscado).split()), normalizar(en)
    if not tb:   # solo signos ('!!!', '÷')
        return float(bool(buscado.strip()) and buscado.strip().lower() in en.lower())
    return sum(_contiene(norm, p) for p in tb) / len(tb)


def _titulo_base(titulo: str) -> str:
    """Quita '(feat. X)', '- Remastered 2011', etc. del título de la lista."""
    titulo = re.sub(r"\s*[\(\[][^)\]]*[\)\]]", "", titulo)
    return re.split(r"\s+-\s+", titulo)[0].strip() or titulo


def _versiones(texto: str) -> set[str]:
    norm = normalizar(texto)
    return {v for v, palabras in VERSIONES.items() if any(_contiene(norm, normalizar(p)) for p in palabras)}


def _version_pedida(titulo: str) -> dict[str, str]:
    """
    Versiones que pide el título, con el fragmento que las nombra:
    'Levels - Skrillex Remix' -> {'remix': 'Skrillex Remix'}. Solo mira los
    paréntesis y lo que va tras ' - ': 'Live Forever' no pide una versión en vivo.
    """
    trozos = re.findall(r"[\(\[]([^)\]]*)[\)\]]", titulo)
    trozos += re.split(r"\s+-\s+", re.sub(r"\s*[\(\[][^)\]]*[\)\]]", "", titulo))[1:]
    return {v: trozo for trozo in trozos for v in _versiones(trozo)}


def titulo_pide_version(texto: str) -> bool:
    """¿Nombra `texto` una versión concreta (en vivo, remix, acústica…)?"""
    return bool(_versiones(texto))


def _ajuste_version(track: Track, titulo_yt: str, canal: str = "") -> tuple[float, bool]:
    """(penalización, ¿es otra versión?) de un vídeo respecto a la canción pedida."""
    pedidas = _version_pedida(track.title)
    # Un canal de karaoke no siempre lo dice en el título del vídeo
    tiene = _versiones(titulo_yt) | (_versiones(canal) & {"karaoke"})
    # Lo que ya está en el título, el álbum o el artista (grupo «Live») no delata otra versión
    admitidas = _versiones(track.title) | _versiones(track.album) | _versiones(track.artist)
    if "live" in admitidas & tiene:
        admitidas.add("acoustic")   # un «unplugged» también es en vivo
    # «Live Acoustic» vale si el vídeo dice solo «Live» o «Unplugged»
    falta = bool(pedidas) and not pedidas.keys() & tiene
    ajuste = -PENALIZACION_VERSION * (len(tiene - admitidas) + falta)
    otra = ajuste < 0
    if "remix" in pedidas and "remix" in tiene:
        # El remix de otro no es el que se pidió
        autor = " ".join(p for p in normalizar(pedidas["remix"]).split() if p not in VERSIONES["remix"])
        if autor and _cobertura(autor, titulo_yt) < 0.5:
            ajuste, otra = ajuste - 0.2, True
    return ajuste, otra


def cache_key(track: Track) -> str:
    """Clave de la canción en la caché de búsquedas."""
    return f"{clave_texto(track.artist)}|{clave_texto(track.title)}|{track.duration_s or ''}"


def _clave_en_cache(datos: dict[str, dict], track: Track) -> str | None:
    """
    Clave con la que está guardada la canción, o None. Las entradas antiguas
    perdían las letras no latinas, así que canciones distintas compartían clave:
    solo valen si la clave identifica la canción o el vídeo guardado es el suyo.
    """
    key = cache_key(track)
    if key in datos:
        return key
    artista, titulo = _normalizar_antigua(track.artist), _normalizar_antigua(track.title)
    antigua = f"{artista}|{titulo}|{track.duration_s or ''}"
    if antigua not in datos:
        return None
    completa = all(len(a.replace(" ", "")) * 2 >= len(clave_texto(t).replace(" ", ""))
                   for a, t in ((artista, track.artist), (titulo, track.title)) if t)
    suyo = _cobertura(_titulo_base(track.title), datos[antigua].get("title") or "") >= 0.5
    return antigua if completa or suyo else None


def _cands_a_json(cands: list[Candidate], n: int | None = None) -> list[dict]:
    return [asdict(c) for c in cands[:n]]


def _cands_de_json(datos) -> list[Candidate]:
    """Reconstruye los candidatos guardados en la caché (ignora entradas rotas)."""
    cands = []
    for d in datos or []:
        try:
            cands.append(Candidate(
                id=d["id"], title=d.get("title") or "", channel=d.get("channel") or "",
                duration_s=d.get("duration_s"), score=d.get("score") or 0.0,
            ))
        except (KeyError, TypeError):
            continue
    return cands


def _leer_cache(cache_path: Path | None) -> dict[str, dict]:
    if not cache_path or not cache_path.exists():
        return {}
    try:
        datos = json.loads(cache_path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return datos if isinstance(datos, dict) else {}


class CacheIlegible(Exception):
    """La caché existe pero no se pudo leer (p. ej. otro proceso la está reemplazando)."""


def _leer_cache_para_escribir(cache_path: Path) -> dict[str, dict]:
    """
    Como _leer_cache, pero para leer-modificar-escribir: nunca hay que escribir
    encima de una caché que existe y no se pudo leer, porque se perderían todas
    sus entradas. Reintenta (en Windows la lectura falla mientras otro proceso
    hace el replace); si sigue sin poder leerla lanza CacheIlegible. Un JSON
    corrupto de verdad se aparta como «.corrupta» y se empieza de cero.
    """
    if not cache_path.exists():
        return {}
    corrupta = False
    for espera in (0, 0.05, 0.2, 0.5):
        if espera:
            time.sleep(espera)
        try:
            datos = json.loads(cache_path.read_text(encoding="utf-8"))
            return datos if isinstance(datos, dict) else {}
        except FileNotFoundError:
            return {}
        except ValueError:
            corrupta = True    # puede ser una lectura a medias: reintentar
        except OSError:
            corrupta = False
    if corrupta:
        try:
            cache_path.replace(cache_path.with_name(f"{cache_path.name}.corrupta-{int(time.time())}"))
        except OSError:
            raise CacheIlegible(str(cache_path))
        return {}
    raise CacheIlegible(str(cache_path))


def _escribir_cache(cache_path: Path, datos: dict) -> None:
    """Escritura atómica: un cierre a medias no deja el JSON corrupto."""
    try:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        # Temporal propio de cada proceso/hilo: dos escrituras a la vez no se pisan
        tmp = cache_path.with_name(f"{cache_path.name}.{os.getpid()}-{threading.get_ident()}.tmp")
        tmp.write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")
        for espera in (0, 0.05, 0.2, 0.5):
            if espera:
                time.sleep(espera)
            try:
                tmp.replace(cache_path)
                return
            except PermissionError:   # Windows: otro proceso la tiene abierta
                continue
        tmp.unlink(missing_ok=True)
    except OSError:
        pass


def recordar_eleccion(cache_path: Path, track: Track) -> None:
    """
    Guarda en la caché el enlace elegido a mano para `track` ("manual": True),
    de modo que las búsquedas siguientes lo respeten (Status.MANUAL).
    Si track.youtube_url está vacío, quita la marca manual. No usa yt-dlp.
    """
    try:
        datos = _leer_cache_para_escribir(cache_path)
    except CacheIlegible:
        return   # mejor no recordar esta elección que borrar toda la caché
    key = cache_key(track)
    guardada = _clave_en_cache(datos, track)
    entrada = dict(datos.get(guardada) or {})
    if track.youtube_url:
        entrada.update({
            "url": track.youtube_url,
            "title": track.youtube_title,
            "score": track.score,
            "manual": True,
            "t": time.time(),   # para no pisarla con una búsqueda más antigua
        })
        if not entrada.get("cands") and track.candidates:
            entrada["cands"] = _cands_a_json(track.candidates)
    else:
        if not entrada.get("manual"):
            return
        entrada.pop("manual", None)
        entrada["t"] = time.time()
    if guardada not in (None, key):
        del datos[guardada]   # pasa a la clave nueva
    datos[key] = entrada
    _escribir_cache(cache_path, datos)


def puntuar(track: Track, cand: Candidate) -> float:
    titulo_yt, norm_yt = cand.title, normalizar(cand.title)
    contexto = f"{cand.title} {cand.channel}"
    cob_titulo = _cobertura(_titulo_base(track.title), titulo_yt)
    score = 0.45 * cob_titulo
    if track.artists:
        score += 0.25 * _cobertura(track.artists[0], contexto)
    else:
        score += 0.1

    canal, artista = cand.channel.lower(), normalizar(track.artists[0]) if track.artists else ""
    oficial = canal.endswith(" - topic") or "vevo" in canal or bool(artista and artista in normalizar(canal))
    if oficial:
        score += 0.1

    if track.duration_s and cand.duration_s:
        diff = abs(track.duration_s - cand.duration_s)
        if diff > 40 and oficial and cand.duration_s > track.duration_s:
            score -= 0.25   # videoclip oficial con introducción o escenas
        else:
            score += 0.3 if diff <= 3 else 0.2 if diff <= 7 else 0.05 if diff <= 15 else -0.15 if diff <= 40 else -0.4
    else:
        score += 0.1
    if "official" in norm_yt or "oficial" in norm_yt:
        score += 0.05

    original = normalizar(f"{track.title} {track.album}")
    if any(_contiene(norm_yt, p) and not _contiene(original, p) for p in PALABRAS_LEVES):
        score -= 0.05
    ajuste, otra_version = _ajuste_version(track, titulo_yt, cand.channel)
    score += ajuste
    if otra_version or cob_titulo < 0.5:
        score = min(score, TOPE_DUDOSA)
    return round(score, 3)


class YouTubeMatcher:
    """
    Reutiliza una única instancia de YoutubeDL. No es thread-safe:
    úsalo desde un solo hilo de trabajo.
    """

    def __init__(
        self,
        n_results: int = 6,
        query_template: str = "{artist} - {title}",
        cache_path: Path | None = None,
    ):
        from yt_dlp import YoutubeDL

        self.n_results = n_results
        self.query_template = query_template
        self.cache_path = cache_path
        self._cache: dict[str, dict] = _leer_cache(cache_path)
        self._cambios: dict[str, float] = {}   # clave -> momento en que se buscó
        self._ydl = YoutubeDL({
            "quiet": True,
            "no_warnings": True,
            "extract_flat": True,
            "noplaylist": True,
        })

    def _query(self, track: Track) -> str:
        return self.query_template.format(
            artist=track.artists[0] if track.artists else "",
            title=track.title,
            album=track.album,
        ).strip(" -")

    def _cache_key(self, track: Track) -> str:
        return cache_key(track)

    def candidates(self, track: Track, cancel: threading.Event | None = None) -> list[Candidate]:
        """Busca en YouTube y devuelve candidatos ordenados de mejor a peor."""
        cands = self._buscar(self._query(track), cancel)
        if not cands:
            # Segunda oportunidad con una consulta más simple
            cands = self._buscar(f"{track.title} {track.artist}", cancel)
        for c in cands:
            c.score = puntuar(track, c)
        return sorted(cands, key=lambda c: c.score, reverse=True)

    def _buscar(self, texto: str, cancel: threading.Event | None) -> list[Candidate]:
        from yt_dlp.utils import DownloadError

        query = f"ytsearch{self.n_results}:{texto}"
        for intento, espera in enumerate((0, 5, 15, 45)):
            if espera:
                if cancel and cancel.wait(espera):
                    return []
                if not cancel:
                    time.sleep(espera)
            try:
                result = self._ydl.extract_info(query, download=False)
                break
            except DownloadError as e:
                # 429 / "confirm you're not a bot": reintentar con espera creciente
                if intento == 3 or not re.search(r"429|too many|not a bot", str(e), re.I):
                    raise
        entries = [e for e in (result or {}).get("entries") or [] if e and e.get("id")]
        return [
            Candidate(
                id=e["id"],
                title=e.get("title") or "",
                channel=e.get("channel") or e.get("uploader") or "",
                duration_s=int(e["duration"]) if e.get("duration") else None,
            )
            for e in entries
        ]

    @staticmethod
    def _repuntuar(track: Track, hit: dict) -> dict | None:
        """
        Entrada automática puntuada de nuevo: las guardadas con reglas anteriores
        pueden tener elegido el vídeo equivocado. None si hay que volver a buscar.
        """
        cands = _cands_de_json(hit.get("cands"))
        if not cands:   # entradas antiguas: solo se conoce el título del vídeo
            titulo = hit.get("title") or ""
            mal = _ajuste_version(track, titulo)[1] or _cobertura(_titulo_base(track.title), titulo) < 0.5
            return None if mal and hit["score"] >= UMBRAL_OK else hit
        for c in cands:
            c.score = puntuar(track, c)
        cands.sort(key=lambda c: c.score, reverse=True)
        return {"url": cands[0].url, "title": cands[0].title, "score": cands[0].score, "cands": _cands_a_json(cands)}

    def match(self, track: Track, cancel: threading.Event | None = None, use_cache: bool = True) -> Track:
        """
        Rellena youtube_url/youtube_title/score/status/candidates del track y lo
        devuelve. Con use_cache, una elección manual guardada gana (Status.MANUAL).
        """
        key = self._cache_key(track)
        hit = self._cache.get(_clave_en_cache(self._cache, track)) if use_cache else None
        # Una entrada sin puntuación solo vale si es manual
        if hit and hit.get("url") and (hit.get("manual") or hit.get("score") is not None):
            hit = hit if hit.get("manual") else self._repuntuar(track, hit)
        else:
            hit = None
        if hit:
            track.youtube_url, track.youtube_title = hit["url"], hit.get("title") or ""
            track.score = hit.get("score")
            track.candidates = _cands_de_json(hit.get("cands"))
            if hit.get("manual"):
                track.status = Status.MANUAL
                return track
        else:
            cands = self.candidates(track, cancel)
            track.candidates = cands
            if not cands:
                track.youtube_url, track.youtube_title, track.score = "", "", None
                track.status = Status.FAILED
                return track
            best = cands[0]
            track.youtube_url, track.youtube_title, track.score = best.url, best.title, best.score
            self._cache[key] = {
                "url": best.url, "title": best.title, "score": best.score,
                "cands": _cands_a_json(cands, self.n_results),
            }
            self._cambios[key] = time.time()
        track.status = Status.OK if track.score >= UMBRAL_OK else Status.DOUBTFUL
        return track

    def save_cache(self) -> None:
        """
        Guarda solo lo buscado por esta instancia sobre lo que haya en disco: así
        no se pierden las elecciones manuales (recordar_eleccion) hechas mientras
        tanto, salvo que esta instancia haya vuelto a buscar la canción después.
        """
        if not self.cache_path or not self._cambios:
            return
        try:
            datos = _leer_cache_para_escribir(self.cache_path)
        except CacheIlegible:
            return   # se conservan los cambios: se guardarán en el próximo save_cache
        for key, cuando in self._cambios.items():
            en_disco = datos.get(key) or {}
            if en_disco.get("manual") and (en_disco.get("t") or 0) > cuando:
                continue
            datos[key] = self._cache[key]
        _escribir_cache(self.cache_path, datos)
        self._cache.update(datos)
        self._cambios.clear()
