"""Simula recorridos de una lista virtualizada sin navegador ni red."""

from contextlib import nullcontext
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from playwright import sync_api

from spotyurl import spotify


def simular(monkeypatch, recorridos, total, fondo=True):
    class Pagina:
        pasada = 0

        def goto(self, *args, **kwargs):
            pass

        wait_for_selector = click = evaluate_handle = close = goto

        def evaluate(self, js, *args):
            if js == spotify._JS_NOMBRE:
                return "Prueba"
            if js == spotify._JS_TOTAL:
                return total
            if js == spotify._JS_SCROLL:
                return fondo, False
            if js == spotify._JS_LEER_FILAS:
                return [dict(idx=i, title="Repetida", artists=["A"], duration="3:00",
                             id="tema", album="") for i in recorridos[self.pasada]]
            assert "scrollTop" in js
            self.pasada += 1

    pagina = Pagina()
    pagina.new_context = lambda **kw: pagina
    pagina.new_page = lambda: pagina
    chromium = SimpleNamespace(launch=lambda **kw: pagina)
    monkeypatch.setattr(sync_api, "sync_playwright", lambda: nullcontext(SimpleNamespace(chromium=chromium)))
    return pagina


def extraer(estricto=False, **kw):
    cfg = spotify.ScrapeConfig(scroll_pause=0, end_rounds=2, end_rounds_bottom=1, exigir_total=estricto)
    return spotify.fetch_tracks("https://open.spotify.com/playlist/abc", cfg, **kw)


def test_segundo_recorrido_recupera_hueco_sin_duplicar_notificaciones(monkeypatch):
    pagina = simular(monkeypatch, [[2, 4], [2, 3, 4]], 3)
    recibidas, totales = [], []
    tracks = extraer(True, on_track=recibidas.append, on_verified=totales.append)
    assert pagina.pasada == 1 and totales == [3]
    assert len(tracks) == len(recibidas) == 3


@pytest.mark.parametrize("indices,total,fondo,mensaje", [
    ([2, 3], 500, True, "500"),
    ([2, 4], None, True, "posiciones"),
    ([2, 3], None, False, "antes de llegar"),
    ([], None, True, "leer las canciones"),
])
def test_extraccion_incompleta(monkeypatch, indices, total, fondo, mensaje):
    pagina = simular(monkeypatch, [indices, indices], total, fondo)
    with pytest.raises(spotify.SpotifyError, match=mensaje):
        extraer()
    assert pagina.pasada == 1


def test_sin_total_permite_convertir_pero_no_mover(monkeypatch):
    simular(monkeypatch, [[2, 3]], None)
    assert len(extraer()) == 2
    with pytest.raises(spotify.SpotifyError, match="Quitadas"):
        extraer(True)


@pytest.mark.parametrize("tardio", [False, True])
def test_fila_sin_identificador(monkeypatch, tardio):
    pagina = simular(monkeypatch, [[2]], 1)
    evaluar = pagina.evaluate
    lecturas = 0

    def leer(js, *args):
        nonlocal lecturas
        resultado = evaluar(js, *args)
        if js == spotify._JS_LEER_FILAS:
            lecturas += 1
            if lecturas == 1 or not tardio:
                resultado[0].update(id="", artists=[])
        return resultado

    pagina.evaluate = leer
    if tardio:
        tema, = extraer(True)
        assert tema.spotify_id == "tema" and tema.artists == ["A"]
    else:
        assert len(extraer()) == 1
        with pytest.raises(spotify.SpotifyError, match="sin identificador"):
            extraer(True)


def test_playlist_grande_con_repetidas(monkeypatch):
    # Spotify conserva ventanas solapadas y a veces tarda en cambiar las filas.
    pagina = simular(monkeypatch, [[]], 1000)
    evaluar = pagina.evaluate
    desplazamiento = 0

    def ventana(js, *args):
        nonlocal desplazamiento
        if js == spotify._JS_SCROLL:
            fin = desplazamiento >= 196
            if not fin:
                desplazamiento += 1
            return fin, not fin
        if js == spotify._JS_LEER_FILAS:
            inicio = 2 + (desplazamiento // 4) * 20
            return [dict(idx=i, title="Repetida", artists=["A"], duration="3:00",
                         id="tema", album="") for i in range(inicio, min(inicio + 25, 1002))]
        return evaluar(js, *args)

    pagina.evaluate = ventana
    recibidas = []
    assert len(extraer(True, on_track=recibidas.append)) == len(recibidas) == 1000
    assert pagina.pasada == 0


def test_cambio_de_cancion_en_misma_posicion_bloquea_verificacion(monkeypatch):
    pagina = simular(monkeypatch, [[2]], 1)
    evaluar = pagina.evaluate
    ids = iter(["original", "otra"])

    def cambiar(js, *args):
        datos = evaluar(js, *args)
        if js == spotify._JS_LEER_FILAS:
            datos[0]["id"] = next(ids)
        return datos

    pagina.evaluate = cambiar
    totales = []
    with pytest.raises(spotify.SpotifyError, match="cambió"):
        extraer(True, on_verified=totales.append)
    assert totales == []


def test_reintento_de_conexion(monkeypatch):
    pagina = simular(monkeypatch, [[2]], 1)
    pagina.goto = Mock(side_effect=[sync_api.TimeoutError("timeout"), None])
    cancel = Mock()
    cancel.wait.return_value = cancel.is_set.return_value = False
    assert len(extraer(cancel=cancel)) == 1
    assert pagina.goto.call_count == 2


def test_cancelar_durante_reintento(monkeypatch):
    from threading import Event

    pagina = simular(monkeypatch, [[2]], 3)
    cancel = Event()
    pagina.goto = Mock(side_effect=sync_api.TimeoutError("timeout"))
    assert extraer(cancel=cancel, on_log=lambda msg: cancel.set() if "Reintentando" in msg else None) == []
    assert pagina.goto.call_count == 1
