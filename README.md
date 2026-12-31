# Listonda

**Tus listas de Spotify, Apple Music y YouTube, en enlaces y audio.**

Aplicación de escritorio (y CLI) que importa las canciones de una playlist o álbum público de Spotify, Apple Music o YouTube, busca cada una en YouTube y te da los enlaces: en una tabla revisable, copiados uno a uno al portapapeles (ideal para MediaHuman) y exportables a `.txt`, `.csv` o `.m3u`.

> No requiere claves de API. Usa Playwright para Spotify, los metadatos públicos para Apple Music y yt-dlp para YouTube.

![Una lista convertida: cada canción con su vídeo de YouTube, su duración y su estado](docs/lista.png)

![Pantalla de inicio en tema claro, con las listas recientes](docs/inicio.png)

### Apple Music

En Apple Music, abre un álbum o una playlist pública, selecciona **Compartir → Copiar enlace** y pégalo en **Enlace de la lista**. También puedes arrastrarlo a la ventana o usar la consola.

```bash
python -m listonda "https://music.apple.com/us/playlist/todays-hits/pl.f4d106fed2bd41149aaacabb233eb5eb" --no-clipboard
```

La app lee la página pública sin iniciar sesión. Si Apple muestra menos canciones de las que anuncia, la importación se detiene antes de sincronizar. Los enlaces a canciones individuales, las bibliotecas privadas y las listas que requieren iniciar sesión quedan fuera de esta función. El audio descargado procede de YouTube.

### Playlists de YouTube

Pega el enlace de una playlist pública o no listada, o de un álbum de YouTube Music (`youtube.com/playlist?list=…`, `music.youtube.com/playlist?list=…` o un vídeo abierto dentro de una playlist, `watch?v=…&list=…`).

```bash
python -m listonda "https://www.youtube.com/playlist?list=PLMC9KNkIncKtPzgY-5rmhvj7fax8fdxoj" --download
```

Las canciones ya traen su vídeo, así que no se buscan. El artista y el título se deducen del título del vídeo y del canal; si el vídeo no sigue el formato habitual, pueden quedar mal separados. Los vídeos privados o eliminados se omiten. Las listas personales («Ver más tarde», «Me gusta») no se pueden importar.

Las **mezclas** automáticas (*Mix*, enlaces `watch?v=…&list=RD…`) son una radio sin fin que YouTube genera al momento: se importan las primeras 50 canciones, sin repetidas. Cada vez que las conviertas pueden salir otras, así que al actualizar una descarga nunca se mueven canciones a `Quitadas/`.

---

## Windows: versión portable (lo más fácil)

1. En [Releases](https://github.com/EzequielPL/Listonda/releases/latest), descarga **`Listonda-…-windows-portable.zip`**.
2. Descomprímelo entero donde quieras y abre **`Listonda.exe`**. No hay que instalar nada, tampoco Python.

Windows puede mostrar «Windows protegió su PC», porque el programa no está firmado: pulsa **Más información → Ejecutar de todas formas**. Necesita Windows 10 u 11 de 64 bits y Microsoft Edge (o Google Chrome), que usa para leer las listas de Spotify.

Los enlaces se guardan en `Documentos\Listonda` y el audio en tu carpeta Música. Tus ajustes se quedan en tu usuario de Windows: para actualizar, cambia la carpeta por la de la versión nueva.

---

## Inicio rápido (sin programar)

1. **Descarga el proyecto**: en GitHub, botón verde **Code → Download ZIP**. Descomprime el `.zip` donde quieras (por ejemplo, en el Escritorio).
2. **Instala** con doble clic (solo la primera vez; si lo repites, actualiza las dependencias):
   - **Windows:** `instalar.bat`
   - **macOS:** `instalar.command`. La primera vez macOS puede bloquearlo por venir de internet: haz **clic derecho → Abrir → Abrir**.

   El instalador comprueba que tengas Python 3.10+ (si no, te dice cómo instalarlo), crea el entorno virtual `.venv/`, instala las dependencias (incluido ffmpeg, para convertir a `.mp3`) y el navegador Chromium que usa Playwright. Vuelve a ejecutarlo de vez en cuando: actualiza yt-dlp, que YouTube obliga a renovar a menudo.
3. **Abre la app** con doble clic en `abrir_app.bat` (Windows) o `abrir_app.command` (macOS).
4. Pega el enlace de la playlist y pulsa *Convertir*. Los enlaces (`.txt`, `.csv`, `.m3u`) quedan en la carpeta **`enlaces/`** del proyecto y el audio descargado en tu carpeta **Música**.

> **No muevas los lanzadores** (`instalar.*`, `abrir_app.*`) fuera de la carpeta del proyecto: buscan el entorno virtual a su lado. Si quieres abrir la app desde el Escritorio, crea un **acceso directo** (Windows: clic derecho → *Crear acceso directo*) o un **alias** (macOS: clic derecho → *Crear alias*) y mueve ese.

---


## ¿Cómo funciona?

```
Spotify, Apple Music o YouTube   ─┐
Lista de texto "Artista - Título" ─┤
                                 ▼
        Lectura de los metadatos públicos de la lista
        capturando título, artistas, álbum y duración
                                 │
                                 ▼
        yt-dlp pide varios candidatos por canción y elige
        el mejor (duración, canal oficial, sin covers/live…)
                                 │
         ┌───────────────┬───────┴─────────┬──────────────────┬──────────────────┐
         ▼               ▼                 ▼                  ▼                  ▼
   Tabla revisable   Portapapeles   <Nombre de la lista>.txt  Exportar       Descargar audio
   (editar, reintentar) (MediaHuman)                     .csv / .m3u    (yt-dlp → .mp3)
```

---

## Instalación manual

Si prefieres no usar `instalar.bat` / `instalar.command`, puedes hacer lo mismo a mano.

Requiere Python **3.10+**. Funciona en **Windows** (probado con 3.14) y **macOS** (Intel y Apple Silicon).

### Windows

```bat
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m playwright install chromium
```

(O, sin entorno virtual: `pip install -r requirements.txt` y `python -m playwright install chromium`.)

### macOS

macOS no trae un Python actualizado: instálalo desde [python.org](https://www.python.org/downloads/macos/) o con Homebrew (`brew install python`). Después, en la carpeta del proyecto:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
```

#### Instalación como paquete (extras)

`requirements.txt` instala todo (es lo que usan los instaladores). Si prefieres instalar el paquete con `pip`, el núcleo (Spotify, búsqueda, descarga, exportar) va sin interfaz y la interfaz y el portapapeles son opcionales:

| Comando | Qué instala |
|---|---|
| `pip install .` | Solo el núcleo: yt-dlp, imageio-ffmpeg, mutagen, playwright (lo que usa la versión web) |
| `pip install ".[gui]"` | + PySide6, para `listonda-gui` |
| `pip install ".[cli]"` | + pyperclip, para que `listonda` copie cada enlace (sin él, la CLI avisa y sigue) |
| `pip install ".[all]"` | Todo lo anterior |

Después, igual: `python -m playwright install chromium`.

> **Linux:** para el portapapeles de la CLI necesitas `xclip` o `xsel` (`sudo apt install xclip`).

**ffmpeg:** no hay que instalarlo aparte. Viene con el paquete `imageio-ffmpeg` (en `requirements.txt`) y es el que convierte a `.mp3`/`.m4a`. Si tienes ffmpeg instalado en el sistema (`winget install ffmpeg` / `brew install ffmpeg`), se usa ese.

---

## Interfaz gráfica

```bash
python -m listonda.gui
```

O con doble clic (usan el entorno virtual `.venv/`; si no existe, te piden ejecutar antes el instalador):
- **Windows:** `abrir_app.bat`
- **macOS:** `abrir_app.command`. La primera vez, macOS puede bloquearlo por venir de internet: haz **clic derecho → Abrir → Abrir**. Si dice que no tiene permisos, ejecuta una vez `chmod +x abrir_app.command instalar.command`.

En Mac, los atajos usan **Cmd** (Cmd+C copia los enlaces seleccionados, Cmd+E elige otra versión, Cmd+, abre los Ajustes, la tecla de borrar quita filas y Cmd+Z las devuelve).

- **Pegar y convertir** toma el enlace del portapapeles e inicia la conversión. Si lo pegas directamente en el campo, pulsa **Convertir** o Enter.
- **Nueva lista** vuelve a mostrar la entrada sin borrar los resultados. Usa **Ocultar entrada** para volver a la tabla o **Ctrl+L** para editar el enlace.
- **Enlace de la lista** (Spotify, Apple Music o YouTube). Para Spotify, pega una playlist o un álbum (`/playlist/…`, `/album/…`, `/intl-es/…`, `spotify:playlist:…`). El campo te indica si el enlace es válido.
- **Lista de texto**: pega canciones con formato `Artista - Título`, una por línea. Sirve para playlists privadas o cuando Spotify cambia su web.
- **Tabla**: las canciones aparecen en vivo mientras se extraen y cambian de estado:
  `pendiente → buscando → encontrada / dudosa / sin enlace / manual`.
  - La columna **Vídeo encontrado** muestra el título del vídeo elegido, para ver de un vistazo si es la canción correcta.
  - Haz clic en una cabecera para **ordenar** (por número, título, artista, duración, estado…).
  - Doble clic en el enlace para **pegar otro** a mano. Doble clic en el resto de la fila para abrir el vídeo.
  - **Elegir otra versión…** (clic derecho o `Ctrl+E`): lista los vídeos candidatos con su canal, su duración comparada con la original (p. ej. «+0:05») y cuánto se parece; el actual va marcado con ●. *Escuchar* lo abre en el navegador y *Usar esta versión* (o doble clic) lo elige. Si no hay candidatos guardados, los busca sin bloquear la ventana.
  - Clic derecho: abrir, copiar, buscar a mano en YouTube, **marcar como correcta** (una dudosa que en realidad está bien), reintentar la búsqueda, **descargar solo las seleccionadas** o quitar la fila. Si quitas una sin querer, pulsa **Deshacer** o `Ctrl+Z`.
  - Tus correcciones (enlace pegado, versión elegida o «marcar como correcta») se **recuerdan**: si vuelves a convertir la misma lista, esas canciones salen como *manual* con tu elección (requiere la caché de búsquedas activada en *Ajustes*).
  - Filtra por texto o por estado. Los contadores de arriba (*encontradas*, *dudosas*, *sin enlace*) también filtran al pulsarlos; otra pulsación vuelve a *Todas*.
  - **Revisar dudosas** recorre las dudosas una a una con el diálogo de versiones (*Saltar* la deja como está, *Terminar revisión* para). Con el filtro *Dudosas* puesto, al corregir una se selecciona la siguiente.
- **Onda de la lista**: encima de la tabla, una barra por canción (en listas muy largas, cada barra agrupa varias). La altura es la duración y el color, el estado: las dudosas van en amarillo y huecas; las que no tienen enlace son un punto rojo. Pasa el ratón para ver cuál es y pulsa para ir a ella. Al descargar muestra el avance del audio.
- **Filtros**. Al buscar por texto o estado, el contador indica cuántas canciones quedan visibles. Púlsalo para quitar ambos filtros.
- **Reintentar fallidas**, **Copiar todo** y el menú **Archivo**: *Abrir TXT o CSV…*, *Exportar* (`.txt`, `.csv`, `.m3u`) y *Actualizar descarga…*.
- **Abrir TXT o CSV…** (`Ctrl+O` o `Cmd+O`) permite cargar una lista de texto para revisarla antes de convertirla.
- **Importar CSV** (menú *Archivo* o arrastrando el `.csv` a la ventana): carga el `.csv` que exporta esta app o el de [Exportify](https://exportify.net) (ver [Importar un .csv](#importar-un-csv-exportify)). Las canciones que ya traen enlace lo conservan; si no trae ninguno (Exportify), se buscan todas en YouTube automáticamente, como en una conversión. Si solo faltan algunas, pulsa **Reintentar fallidas** para buscarlas. El nombre de la lista es el del archivo.
- **Recientes** (arriba a la derecha): las últimas 10 listas convertidas desde un enlace o descargadas, con su fecha. Pulsar una vuelve a convertirla; las descargadas tienen además *Actualizar descarga* y *Abrir carpeta*. *Borrar recientes* vacía la lista. Las 5 últimas salen también en la pantalla inicial. El **Registro** se abre solo si algo falla.
- **Actualizar descarga** (menú *Archivo* o *Recientes*): elige una carpeta ya descargada con la app y la [sincroniza](#sincronizar-una-carpeta-de-descargas) con su playlist sin más pasos: vuelve a leer la lista original (el enlace está guardado en la carpeta), busca en YouTube **solo las canciones nuevas** y las descarga en esa carpeta con su formato; las que ya estaban se renumeran si han cambiado de posición. Antes pregunta si quieres mover a `Quitadas/` las canciones que ya no están en la lista. Como con el botón *Descargar audio*, las dudosas también se descargan; el resumen final dice cuántas hay para revisar. Si la carpeta no se descargó con la app (o no guarda el enlace), usa *Convertir* + *Descargar audio*.
- El `.txt` de enlaces se guarda en la carpeta **`enlaces/`** del proyecto (se cambia en *Ajustes*) con el **nombre de la playlist o álbum** (p. ej. `Mi playlist.txt`; si ya existe, `Mi playlist (2).txt`). Con *Lista de texto* se usa un nombre con la fecha.
- **Descargar audio**: descarga las canciones con enlace en `<carpeta de audio>/<Nombre de la playlist>/01 - Artista - Título.mp3`. La carpeta de audio es, por defecto, **Música** (`C:\Users\<tú>\Music` en Windows, `~/Music` en macOS) y se cambia en *Ajustes*. Antes te deja cambiar el nombre de la carpeta y elegir el **formato**: `.mp3` (por defecto, compatible con todo) o `.m4a` (AAC, sin recomprimir). Se recuerda el último elegido. Las canciones que ya están en la carpeta en ese formato no se vuelven a descargar, aunque la playlist haya cambiado de orden (ver [Sincronizar una carpeta](#sincronizar-una-carpeta-de-descargas)). Si la carpeta ya tiene canciones que no están en la lista actual, el diálogo ofrece **moverlas a `Quitadas/`**. Al terminar se resume: «Descargadas X · ya estaban Y · renumeradas Z · quitadas W · fallidas V», y en la carpeta queda la lista de reproducción `<Nombre>.m3u8`.
  Cada archivo lleva sus **etiquetas**: título, artista(s), álbum, número de pista (posición en la playlist) y **carátula**. El álbum es el de Spotify; si la canción no lo trae, se usa el nombre de la playlist como álbum, con «Varios artistas» como artista del álbum (así la playlist aparece como un solo álbum en tu reproductor). La carátula es la de Spotify o, si no se puede obtener, la miniatura del vídeo de YouTube recortada a cuadrado.
  Durante la descarga aparece la columna **Audio** con el estado de cada canción (*en cola*, *45 %*, *convirtiendo…*, *etiquetando…*, *✓*, *ya existía* o *✗*; pasa el ratón por encima de ✗ para ver el motivo) y, bajo la entrada, la canción en curso y el tiempo estimado que queda («Descargando 3/40 · Artista – Título · quedan ~2 min»). La búsqueda en YouTube muestra igualmente la canción que se está buscando.
- **Descargar al terminar** (casilla junto al enlace): cuando acaba una conversión, descarga el audio sin preguntar, con el último formato elegido. Las *dudosas* no se descargan solas: revísalas y pulsa *Descargar audio*. Si ya hay una carpeta de otra lista con el mismo nombre, crea `Nombre (2)`.
- **Descargas simultáneas** (en *Ajustes*, de 1 a 5; por defecto 3). Con más van más rápido, pero YouTube puede empezar a rechazarlas: si ves errores 403 o 429, baja el número.
- Mientras hay trabajo en curso, el botón **Cancelar** (o `Esc`) está junto a la barra de progreso. Al terminar una conversión o descarga con la ventana en segundo plano, la app te avisa (parpadea en la barra de tareas / rebota en el Dock).
- **Copiar cada enlace al portapapeles**, con una pausa configurable entre copias, para MediaHuman.
- **Tamaño de los textos** (en *Ajustes*, del 100 al 200 %): para pantallas de alta resolución. Crecen también los botones, los iconos y las filas, y se aplica al momento, sin reiniciar. Con el teclado: `Ctrl` `+`, `Ctrl` `-` y `Ctrl` `0` (normal). Solo se ofrecen los tamaños con los que la ventana cabe en tu pantalla.
- **Ajustes**: carpeta de enlaces (`.txt`/`.csv`/`.m3u`; por defecto `enlaces/`), carpeta de audio (descargas), guardado automático del `.txt`, plantilla de búsqueda, número de candidatos, caché de búsquedas, parámetros de scroll y navegador visible (para depurar).
- Tema claro u oscuro.

La configuración se guarda automáticamente. La caché de búsquedas está en:
- Windows: `%APPDATA%\listonda\`
- macOS: `~/Library/Application Support/listonda/`

### Si usabas «Spotify to You-rl»

Listonda es la misma app con otro nombre. La primera vez que la abres copia tus ajustes, listas recientes, caché y elecciones manuales, y sigue reconociendo las carpetas que ya habías descargado. El comando `spotyurl` pasa a ser `listonda`.

---

## Línea de comandos

```bash
python -m listonda "https://open.spotify.com/playlist/ID"
```

En Windows usa `.venv\Scripts\python` y en macOS `.venv/bin/python` (o `python3`) en lugar de `python`, para usar el entorno virtual que crea el instalador.

| Opción | Descripción |
|---|---|
| `-o, --out CARPETA` | Dónde guardar el `.txt` (por defecto, `enlaces/` dentro del proyecto) |
| `--no-clipboard` | No copiar cada enlace al portapapeles |
| `--pause SEG` | Pausa entre copias al portapapeles (por defecto, 1) |
| `--show-browser` | Muestra el navegador durante la extracción (depuración) |
| `--no-cache` | Ignora la caché de búsquedas |
| `--download` | Además, descarga el audio en `<carpeta de audio>/<Nombre de la playlist>/` |
| `--format mp3\|m4a` | Formato del audio descargado (por defecto, `mp3`) |
| `--audio-dir CARPETA` | Dónde crear la carpeta de audio (por defecto, Música; si no existe, el Escritorio) |
| `--jobs N` | Canciones que se descargan a la vez, de 1 a 5 (por defecto, 1) |
| `--sync CARPETA` | Sincroniza una carpeta ya descargada con su playlist (usa el enlace y el formato guardados en ella): descarga solo las nuevas y renumera las demás. Implica `--download` |
| `--move-removed` | Mueve a la subcarpeta `Quitadas/` las canciones que ya no están en la lista |
| `--csv ARCHIVO` | Lee las canciones de un `.csv` (exportado por esta app o por [Exportify](https://exportify.net)) en vez de Spotify. Las que ya traen enlace no se buscan |

El `.txt` se nombra como la playlist o álbum. Si interrumpes con `Ctrl+C`, se guardan los enlaces obtenidos hasta ese momento.

Con `--download`, los `.mp3`/`.m4a` se guardan con título, artista, álbum (el de Spotify o, si falta, el nombre de la playlist), número de pista y carátula. Al terminar se resume cuántas son nuevas, ya existían, se renumeraron, se quitaron o fallaron.

```bash
# Descargar una playlist y, semanas después, traer solo lo nuevo
python -m listonda "https://open.spotify.com/playlist/ID" --download --no-clipboard
python -m listonda --sync ~/Music/"Mi playlist" --move-removed --no-clipboard

# Desde un .csv de Exportify (o de Archivo → Exportar · .csv de esta app)
python -m listonda --csv "Mi playlist.csv" --download
```

### Sincronizar una carpeta de descargas

Cada carpeta de descargas guarda un manifiesto oculto, **`.listonda.json`**, con el enlace de origen de la lista, el formato y, por cada canción (identificada por su ID de Spotify, Apple Music o YouTube), su archivo y el vídeo de YouTube con el que se descargó (y si lo elegiste a mano). Gracias a él, volver a descargar la misma playlist es una **sincronización**:

- **Solo se descarga lo nuevo.** Las canciones que ya están en la carpeta no se vuelven a descargar aunque la playlist haya cambiado de orden, se hayan quitado filas o se hayan añadido canciones. Tampoco se vuelven a buscar en YouTube: se reutiliza el enlace guardado.
- **Renumeración.** Si una canción cambia de posición, su archivo se renombra al número nuevo (`03 - …` pasa a `01 - …`) y se actualiza su número de pista. Los intercambios (la 01 pasa a 02 y la 02 a 01) se hacen sin pisar archivos.
- **Quitadas.** Por defecto, la app avisa y deja los archivos donde están. Con `--move-removed` los mueve a **`Quitadas/`**. Si Spotify no indica el total o hay canciones sin identificador, desactiva esta opción para continuar sin mover archivos.
- **Lectura incompleta.** Si faltan posiciones o el total de Spotify no coincide, la app vuelve a recorrer la lista. Si el problema persiste, detiene la sincronización antes de modificar la carpeta.
- **Carpetas antiguas** (descargadas antes de que existiera el manifiesto): los archivos `NN - Artista - Título` se reconocen por su nombre y se adoptan, renumerándolos si hace falta.
- Si cancelas, lo ya descargado queda registrado.

Además, en cada descarga se escribe **`<Nombre de la lista>.m3u8`** dentro de la carpeta: una lista de reproducción (UTF-8, rutas relativas) con las canciones descargadas en el orden de la playlist. Ábrela con VLC, foobar2000, Música/iTunes, etc.

### Importar un `.csv` (Exportify)

`--csv` (y *Archivo → Abrir TXT o CSV…* en la interfaz) acepta dos formatos (se detectan por las cabeceras; separador `,` o `;`, con o sin BOM):
- El `.csv` que exporta esta app: conserva enlaces, estados y puntuaciones, así que solo se buscan las que no tienen enlace.
- El de **[Exportify](https://exportify.net)** (columnas `Track Name`, `Artist Name(s)`, `Album Name`, `Duration (ms)`, `Track URI`): útil para playlists privadas o si la web de Spotify cambia. El nombre de la lista es el del archivo.

---

## Uso con MediaHuman YouTube Downloader

1. Abre MediaHuman y activa **«Detectar enlaces del portapapeles»**.
2. Deja activada la opción **Copiar cada enlace al portapapeles** y pulsa *Convertir*.
3. Cada enlace encontrado entra en la cola de descarga.

Si prefieres esperar a que termine todo, arrastra el `.txt` a la ventana de MediaHuman.

MediaHuman también existe para macOS, así que el flujo es el mismo.

---

## Estructura

```
instalar.bat          instalador para Windows (venv + dependencias + Chromium)
instalar.command      instalador para macOS
abrir_app.bat         lanzador de la interfaz para Windows
abrir_app.command     lanzador de la interfaz para macOS
herramientas/         crear_portable.py genera el .zip portable de Windows (en dist/)
requirements.txt      dependencias
pyproject.toml        metadatos del paquete y configuración de pytest
enlaces/              aquí se guardan los .txt / .csv / .m3u (no se suben a git)
.venv/                entorno virtual (lo crea el instalador; no se sube a git)
tests/                pytest (sin red, salvo LISTONDA_NETWORK=1)
spotyurl/             alias del nombre anterior del paquete (lo usa la versión web)
listonda/
  __main__.py   python -m listonda → CLI
  paths.py      rutas, nombres de archivo y carpeta enlaces/
  models.py     Track, Status, utilidades de duración
  spotify.py    extracción con Playwright + parseo de enlaces y listas de texto
  youtube.py    búsqueda con yt-dlp, puntuación de candidatos, caché (y elecciones manuales)
  export.py     .txt / .csv / .m3u e importación de .csv (propio y de Exportify)
  download.py   descarga de audio con yt-dlp (+ ffmpeg para .mp3/.m4a), etiquetas/carátula (mutagen),
                sincronización (renumerar, quitadas) y lista local .m3u8
  manifiesto.py manifiesto .listonda.json de cada carpeta de descargas
  cli.py        línea de comandos
  assets/
    icon.svg    icono de la app (flecha*.svg y marca-*.svg son de la hoja de estilos)
  gui/          interfaz PySide6 (python -m listonda.gui)
    __main__.py          python -m listonda.gui
    app.py               punto de entrada de la interfaz
    ventana.py           ventana principal
    dialogo_ajustes.py   diálogo de Ajustes
    dialogo_descarga.py  diálogo de Descargar audio (carpeta y formato)
    onda.py              la lista en forma de onda y el dibujo de la pantalla vacía
    panel_vacio.py       pantalla inicial: soltar una lista y listas recientes
    iconos.py            iconos de línea con los colores del tema
    workers.py           hilos de trabajo (extracción, búsqueda, descarga)
    modelo.py            modelo de la tabla de canciones y su filtro
    tema.py              tema claro / oscuro
    ajustes.py           ajustes persistentes (QSettings)
    constantes.py        constantes compartidas
```

Tests: `python -m pytest`. GitHub Actions los ejecuta en Windows y macOS en cada push (`.github/workflows/tests.yml`).

---

## Posibles errores

| Error | Causa | Solución |
|---|---|---|
| «No se encontraron canciones» | Playlist privada o Spotify cambió su web | Activa *Mostrar el navegador* en Ajustes, o pega la lista como texto |
| Faltan canciones al final | El scroll paró antes de tiempo | Sube *Pausa al bajar por la lista* o *Intentos al final de la lista* en Ajustes |
| Muchas «sin match» o errores de YouTube | yt-dlp desactualizado o límite de peticiones | `pip install -U yt-dlp` y reintenta las fallidas |
| `playwright._impl._errors.Error` | Chromium no instalado | `python -m playwright install chromium` |
| `pyperclip could not find a copy/paste mechanism` (CLI, Linux) | Falta `xclip` | `sudo apt install xclip` |

---

## Limitaciones

- Solo playlists y álbumes **públicos** de Spotify, Apple Music o YouTube. Para lo demás, usa la *Lista de texto*.
- La elección del vídeo es automática. Revisa las *dudosas* y corrige a mano si hace falta.
- Depende de las webs actuales de Spotify y Apple Music. Si cambian, `listonda/spotify.py` o `listonda/apple_music.py` pueden necesitar ajustes.

---

## Licencia

[MIT](LICENSE) © 2026 Ezequiel Polanco. Úsalo, modifícalo y compártelo libremente, conservando el aviso de copyright.
