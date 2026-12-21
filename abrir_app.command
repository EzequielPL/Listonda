#!/bin/bash
# Abre la interfaz gráfica en macOS (doble clic en Finder).
# Usa el entorno virtual del proyecto (lo crea instalar.command).
cd "$(dirname "$0")" || exit 1

for PY in ".venv/bin/python" "Spoty_to_you-rl/bin/python"; do   # el segundo, de instalaciones anteriores
    if [ -x "$PY" ]; then
        exec "$PY" -m listonda.gui
    fi
done

echo "No se encontró el entorno virtual \".venv\"."
echo "Primero ejecuta instalar.command (doble clic; la primera vez, clic derecho → Abrir) y vuelve a abrir la app."
read -r -p "Pulsa Enter para cerrar…"
exit 1
