"""
Crea la versión portable para Windows: python herramientas/crear_portable.py

Deja dist/Listonda-<versión>-windows-portable.zip. Lleva su propio Python, así que no hay
que instalar nada y «Actualizar yt-dlp» funciona igual que en la versión instalada. No
incluye Chromium: para leer Spotify usa Microsoft Edge, que ya viene con Windows.

Solo funciona en Windows de 64 bits (usa el compilador de C# que trae el sistema).
"""

import argparse
import hashlib
import os
import re
import shutil
import struct
import subprocess
import sys
import urllib.request
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parent.parent
PYTHON = "3.14.11"
URL_PYTHON = f"https://www.python.org/ftp/python/{PYTHON}/python-{PYTHON}-embed-amd64.zip"
SHA256_PYTHON = "52b9775fe08eb7344068fb2ea161482cd78fdccbbe921603271cd60aaaec5964"
CSC = Path(os.environ.get("WINDIR", "C:/Windows")) / "Microsoft.NET/Framework64/v4.0.30319/csc.exe"

# De Qt solo se usan estos módulos; el resto (QML, Designer, traducciones…) son más de 100 MB
QT_MODULOS = ("Core", "Gui", "Widgets", "Svg")
QT_PLUGINS = {"iconengines": None, "imageformats": {"qsvg.dll", "qico.dll", "qjpeg.dll"}, "styles": None,
              "platforms": {"qwindows.dll", "qoffscreen.dll"}}

LEEME = """Listonda {version} (portable para Windows de 64 bits)

1. Descomprime el ZIP completo donde quieras.
2. Abre Listonda.exe. No hay que instalar nada.

Si Windows muestra «Windows protegió su PC», pulsa «Más información» y «Ejecutar de todas
formas»: sale porque el programa no lleva una firma digital de pago.

- No saques Listonda.exe de su carpeta. Para tenerlo en el Escritorio, crea un acceso directo.
- El audio se guarda en tu carpeta Música y los enlaces en Documentos\\Listonda. Se cambia en Ajustes.
- Tus ajustes se guardan en tu usuario de Windows: para actualizar, borra esta carpeta y
  descomprime la versión nueva.
- Si las descargas dejan de funcionar: Ajustes > Mantenimiento > Actualizar yt-dlp.

Código, ayuda y versiones nuevas: https://github.com/EzequielPL/Listonda
"""
LICENCIAS = """Listonda se distribuye con la licencia MIT (LICENSE.txt). Esta carpeta incluye además:

Python         PSF License       https://www.python.org           app\\python\\LICENSE.txt
Qt y PySide6   LGPL v3           https://code.qt.io                Bibliotecas sin modificar, sustituibles en su carpeta
FFmpeg         GPL v3            https://ffmpeg.org                Programa aparte, sin modificar; código en su web
mutagen        GPL v2 o post.    https://github.com/quodlibet/mutagen
yt-dlp         Unlicense         https://github.com/yt-dlp/yt-dlp
Playwright     Apache 2.0        https://github.com/microsoft/playwright-python

Las licencias de todos los paquetes están en app\\python\\Lib\\site-packages\\*.dist-info.
"""


def ejecutar(*cmd, **kw):
    subprocess.run([str(c) for c in cmd], check=True, **kw)


def bajar_python(cache: Path) -> Path:
    cache.mkdir(parents=True, exist_ok=True)
    archivo = cache / URL_PYTHON.rsplit("/", 1)[1]
    if not archivo.is_file():
        urllib.request.urlretrieve(URL_PYTHON, archivo)
    if hashlib.sha256(archivo.read_bytes()).hexdigest() != SHA256_PYTHON:
        archivo.unlink()
        raise SystemExit("El Python descargado no coincide con el esperado (SHA-256).")
    return archivo


def poner_python(python: Path, cache: Path) -> Path:
    """Python con las dependencias de requirements.txt. Devuelve su python.exe."""
    with zipfile.ZipFile(bajar_python(cache)) as z:
        z.extractall(python)
    pth = next(python.glob("python*._pth"))
    pth.write_text(f"{pth.stem}.zip\n.\nLib\\site-packages\n..\nimport site\n", encoding="utf-8")   # «..» es app/
    exe = python / "python.exe"
    # Este Python viene sin pip: su paquete es un zip que basta con descomprimir
    ejecutar(sys.executable, "-m", "pip", "download", "-q", "--no-deps", "-d", cache, "pip")
    pip = max(cache.glob("pip-*.whl"), key=lambda p: p.stat().st_mtime)
    with zipfile.ZipFile(pip) as z:
        z.extractall(python / "Lib/site-packages")
    ejecutar(exe, "-B", "-m", "pip", "install", "-q", "--no-compile", "--no-warn-script-location", "--cache-dir", cache / "pip",
             "-r", REPO / "requirements.txt")
    shutil.rmtree(python / "Scripts", ignore_errors=True)   # guardan la ruta de este equipo
    return exe


def recortar_qt(qt: Path):
    dll = {f"Qt6{m}.dll".lower() for m in QT_MODULOS}
    pyd = {f"Qt{m}.pyd".lower() for m in QT_MODULOS}
    for p in list(qt.iterdir()):
        nombre = p.name.lower()
        if p.is_dir():
            sobra = nombre not in ("plugins", "translations")
        elif nombre.startswith("qt6"):
            sobra = nombre not in dll
        elif nombre.endswith(".pyd"):
            sobra = nombre not in pyd
        else:
            sobra = nombre.endswith((".exe", ".pyi", ".lib")) or nombre in ("opengl32sw.dll", "pyside6qml.abi3.dll")
        if sobra:
            shutil.rmtree(p) if p.is_dir() else p.unlink()
    for p in list((qt / "translations").iterdir()):
        if p.name != "qtbase_es.qm":   # Sí/No, Aceptar, copiar y pegar…
            p.unlink()
    for carpeta in list((qt / "plugins").iterdir()):
        quedan = QT_PLUGINS.get(carpeta.name, set())
        for p in list(carpeta.iterdir()):
            if quedan is not None and p.name not in quedan:
                p.unlink()
        if not any(carpeta.iterdir()):
            carpeta.rmdir()


CODIGO_ICONO = """
import sys
from PySide6.QtCore import QBuffer, QIODevice
from PySide6.QtGui import QGuiApplication, QIcon
app = QGuiApplication([])
for lado in map(int, sys.argv[3:]):
    assert QIcon(sys.argv[1]).pixmap(lado, lado).save(f"{sys.argv[2]}/{lado}.png")
"""


def crear_icono(exe: Path, tmp: Path) -> Path:
    """icon.svg → .ico con los tamaños que usa Windows."""
    lados = (16, 24, 32, 48, 64, 256)
    ejecutar(exe, "-B", "-c", CODIGO_ICONO, REPO / "listonda/assets/icon.svg", tmp, *lados,
             env={**os.environ, "QT_QPA_PLATFORM": "offscreen"})
    pngs = [(tmp / f"{n}.png").read_bytes() for n in lados]
    cabecera, pos = struct.pack("<HHH", 0, 1, len(lados)), 6 + 16 * len(lados)
    for n, png in zip(lados, pngs):
        cabecera += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(png), pos)
        pos += len(png)
    ico = tmp / "listonda.ico"
    ico.write_bytes(cabecera + b"".join(pngs))
    return ico


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--salida", type=Path, default=REPO / "dist", help="Carpeta del .zip (dist/)")
    salida = ap.parse_args().salida.resolve()
    version = re.search(r'__version__ = "([^"]+)"', (REPO / "listonda/__init__.py").read_text(encoding="utf-8"))[1]
    tmp = salida / "trabajo"
    shutil.rmtree(tmp, ignore_errors=True)
    raiz = tmp / "Listonda"
    app = raiz / "app"
    app.mkdir(parents=True)

    print("Python y dependencias…", flush=True)
    exe = poner_python(app / "python", salida / "cache")
    paquetes = app / "python/Lib/site-packages"
    # Playwright (greenlet) necesita esta biblioteca de Visual C++, que no está en todos los equipos
    shutil.copy2(paquetes / "PySide6/msvcp140.dll", app / "python")
    recortar_qt(paquetes / "PySide6")

    print("App…", flush=True)
    shutil.copytree(REPO / "listonda", app / "listonda", ignore=shutil.ignore_patterns("__pycache__"))
    (app / "portable.txt").write_text("Este archivo indica a Listonda que es la version portable.\n", encoding="utf-8")
    shutil.copy2(REPO / "LICENSE", raiz / "LICENSE.txt")
    (raiz / "LEEME.txt").write_text(LEEME.format(version=version), encoding="utf-8-sig", newline="\r\n")
    (raiz / "LICENCIAS.txt").write_text(LICENCIAS, encoding="utf-8-sig", newline="\r\n")
    fuente = tmp / "lanzador.cs"
    fuente.write_text((REPO / "herramientas/lanzador.cs").read_text(encoding="utf-8").replace("@VERSION@", version),
                      encoding="utf-8-sig")
    ejecutar(CSC, "/nologo", "/target:winexe", "/optimize", f"/win32icon:{crear_icono(exe, tmp)}",
             "/reference:System.Windows.Forms.dll", f"/out:{raiz / 'Listonda.exe'}", fuente)
    # Compilado de antemano (arranca antes) y sin las rutas de este equipo
    ejecutar(exe, "-B", "-m", "compileall", "-q", "-f", "-j", "0", "--invalidation-mode", "unchecked-hash",
             "-s", raiz, app / "listonda", paquetes)

    print("Comprobando…", flush=True)
    ejecutar(exe, "-B", "-c", "import listonda.gui.app, listonda.cli, yt_dlp, mutagen, playwright.sync_api, imageio_ffmpeg, pip;"
                        "from PySide6 import QtSvg; imageio_ffmpeg.get_ffmpeg_exe()", cwd=app)
    personales = [str(Path.home()).encode(), Path.home().as_posix().encode()]
    con_ruta = [p for p in raiz.rglob("*") if p.is_file() and any(r in p.read_bytes() for r in personales)]
    if con_ruta:
        raise SystemExit("Estos archivos llevan la ruta de tu usuario:\n" + "\n".join(map(str, con_ruta[:10])))
    destino = salida / f"Listonda-{version}-windows-portable.zip"
    print("Comprimiendo…", flush=True)
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for p in sorted(raiz.rglob("*")):
            if p.is_file():
                z.write(p, p.relative_to(tmp))
    shutil.rmtree(tmp)
    print(f"{destino}  ({destino.stat().st_size / 1e6:.0f} MB)\n"
          f"SHA-256: {hashlib.sha256(destino.read_bytes()).hexdigest()}")


if __name__ == "__main__":
    main()
