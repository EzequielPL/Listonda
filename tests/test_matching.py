"""Elección del vídeo: versiones, alfabetos no latinos y claves de caché. Sin red."""

import json

import pytest

from listonda import manifiesto
from listonda.models import Status, Track
from listonda.youtube import (
    UMBRAL_OK, Candidate, YouTubeMatcher, cache_key, normalizar, puntuar, recordar_eleccion,
)


def _cand(titulo, canal, duracion, vid="a"):
    return Candidate(vid * 11, titulo, canal, duracion)


@pytest.mark.parametrize("track, bueno, malo", [
    (Track("Levels - Skrillex Remix", ["Avicii"], 281),
     ("Avicii - Levels (Skrillex Remix)", "Skrillex", 283), ("Avicii - Levels", "AviciiOfficialVEVO", 280)),
    (Track("Levels - Skrillex Remix", ["Avicii"], 281),
     ("Avicii - Levels (Skrillex Remix)", "Skrillex", 283), ("Avicii - Levels (Cazzette Remix)", "Avicii", 281)),
    (Track("Creep - Live", ["Radiohead"], 240),
     ("Radiohead - Creep (Live)", "Radiohead", 242), ("Radiohead - Creep", "Radiohead", 239)),
    (Track("About a Girl (Live Acoustic)", ["Nirvana"], 218),
     ("Nirvana - About A Girl (MTV Unplugged)", "Nirvana", 218), ("Nirvana - About A Girl", "Nirvana", 218)),
    (Track("夜に駆ける", ["YOASOBI"], 261),
     ("YOASOBI「夜に駆ける」 Official Music Video", "Ayase / YOASOBI", 263),
     ("YOASOBI「アイドル」 Official Music Video", "Ayase / YOASOBI", 262)),
    (Track("Группа крови", ["Кино"], 285),
     ("Кино - Группа крови", "Кино", 286), ("Другая песня", "Другой канал", 286)),
    (Track("Lemon", ["米津玄師"], 256),
     ("米津玄師 - Lemon", "米津玄師", 257), ("Lemon - 米津玄師", "J-KARAOKE", 256)),
])
def test_gana_la_version_pedida(track, bueno, malo):
    assert puntuar(track, _cand(*bueno)) >= UMBRAL_OK
    assert puntuar(track, _cand(*malo)) < UMBRAL_OK


def test_videoclip_oficial_largo_gana_a_una_version_ajena():
    t = Track("Hello", ["Adele"], 295)
    oficial = puntuar(t, _cand("Adele - Hello", "AdeleVEVO", 367))
    ajena = puntuar(t, _cand("Adele - Hello (slowed to perfection)", "fan", 296))
    assert oficial > ajena and ajena < UMBRAL_OK


@pytest.mark.parametrize("track, titulo", [
    (Track("Live Forever", ["Oasis"], 276), "Oasis - Live Forever"),         # no pide versión en vivo
    (Track("Lightning Crashes", ["Live"], 325), "Live - Lightning Crashes"),  # el grupo se llama así
    (Track("Alive", ["Pearl Jam"], 341), "Pearl Jam - Alive"),
    (Track("Come as You Are", ["Nirvana"], 253, album="MTV Unplugged in New York"),
     "Nirvana - Come As You Are (MTV Unplugged)"),
])
def test_palabras_de_version_en_el_nombre_no_penalizan(track, titulo):
    assert puntuar(track, _cand(titulo, track.artist, track.duration_s)) >= UMBRAL_OK


def test_normalizar_conserva_otros_alfabetos():
    assert normalizar("Beyoncé – Déjà Vu!") == "beyonce deja vu"
    assert normalizar("MØ") == "mo"
    assert normalizar("夜に駆ける") == "夜に駆ける"
    assert normalizar("ガ") != normalizar("カ")


def test_canciones_distintas_no_comparten_clave():
    a, b = Track("夜に駆ける", ["YOASOBI"], 261), Track("アイドル", ["YOASOBI"], 261)
    assert cache_key(a) != cache_key(b)
    assert manifiesto.clave_track(a) != manifiesto.clave_track(b)
    assert cache_key(Track("÷", ["!!!"], 100)) != cache_key(Track("?", ["!!!"], 100))
    assert cache_key(Track("Déjà Vu", ["Beyoncé"], 240)) == "beyonce|deja vu|240"   # sin cambios


# ── Cachés guardadas con las reglas anteriores ───────────────────────────────

def _matcher(tmp_path, datos, resultados=()):
    ruta = tmp_path / "c.json"
    ruta.write_text(json.dumps(datos), encoding="utf-8")
    m = YouTubeMatcher(cache_path=ruta)
    m.buscadas = []
    m._buscar = lambda texto, cancel: m.buscadas.append(texto) or list(resultados)
    return m, ruta


def test_entrada_antigua_de_otra_cancion_no_se_usa(tmp_path):
    bueno = _cand("米津玄師 - 感電", "米津玄師", 176)
    m, _ = _matcher(tmp_path, {"||176": {"url": "u", "title": "怪癖总裁开局", "score": 0.9}}, [bueno])
    t = m.match(Track("感電", ["米津玄師"], 176))
    assert t.youtube_url == bueno.url and m.buscadas


def test_eleccion_manual_antigua_se_conserva(tmp_path):
    datos = {"m|final song|235": {"url": "manual", "title": "", "score": None, "manual": True}}
    m, ruta = _matcher(tmp_path, datos)
    t = m.match(Track("Final Song", ["MØ"], 235))
    assert (t.youtube_url, t.status) == ("manual", Status.MANUAL) and not m.buscadas
    recordar_eleccion(ruta, t)
    assert list(json.loads(ruta.read_text(encoding="utf-8"))) == ["mo|final song|235"]


def test_entrada_antigua_se_vuelve_a_puntuar(tmp_path):
    remix = dict(id="r" * 11, title="Avicii - Levels (Skrillex Remix)", channel="Skrillex", duration_s=283, score=1.0)
    original = dict(id="o" * 11, title="Avicii - Levels", channel="AviciiOfficialVEVO", duration_s=280, score=1.1)
    t = Track("Levels - Skrillex Remix", ["Avicii"], 281)
    m, _ = _matcher(tmp_path, {cache_key(t): {"url": "o", "title": original["title"], "score": 1.1,
                                              "cands": [original, remix]}})
    assert m.match(t).youtube_title == remix["title"] and not m.buscadas


def test_entrada_sin_candidatos_de_otra_version_se_busca(tmp_path):
    t = Track("Creep - Live", ["Radiohead"], 240)
    bueno = _cand("Radiohead - Creep (Live)", "Radiohead", 242)
    m, _ = _matcher(tmp_path, {cache_key(t): {"url": "u", "title": "Radiohead - Creep", "score": 1.1}}, [bueno])
    assert m.match(t).youtube_url == bueno.url and m.buscadas


def test_manifiesto_antiguo_reconoce_canciones_no_latinas(tmp_path):
    canciones = {
        "tx:yoasobi|": {"archivo": "01 - a.mp3", "titulo": "夜に駆ける", "artista": "YOASOBI"},
        "tx:yoasobi|#2": {"archivo": "02 - b.mp3", "titulo": "アイドル", "artista": "YOASOBI"},
        "tx:queen|one#2": {"archivo": "03 - c.mp3", "titulo": "One", "artista": "Queen"},
        "sp:id1": {"archivo": "04 - d.mp3", "titulo": "X", "artista": "Y"},
    }
    (tmp_path / manifiesto.ARCHIVO_MANIFIESTO).write_text(json.dumps({"canciones": canciones}), encoding="utf-8")
    claves = list(manifiesto.leer_manifiesto(tmp_path)["canciones"])
    tracks = [Track("夜に駆ける", ["YOASOBI"]), Track("アイドル", ["YOASOBI"])]
    assert claves == manifiesto.claves_unicas(tracks) + ["tx:queen|one#2", "sp:id1"]
