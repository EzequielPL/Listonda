"""
Alias del nombre anterior del paquete: `spotyurl.X` es el mismo módulo que
`listonda.X`. Lo usa el backend de la versión web. En código nuevo, importa listonda.
"""

import importlib
import importlib.abc
import importlib.util
import sys
from pathlib import Path

try:
    import listonda
except ModuleNotFoundError as e:   # instalado en modo editable antes del cambio de nombre
    if e.name != "listonda":
        raise
    sys.path.append(str(Path(__file__).resolve().parent.parent))
    import listonda

__version__ = listonda.__version__


class _Alias(importlib.abc.MetaPathFinder, importlib.abc.Loader):
    def find_spec(self, nombre, path=None, target=None):
        return importlib.util.spec_from_loader(nombre, self) if nombre.startswith(f"{__name__}.") else None

    def create_module(self, spec):
        modulo = importlib.import_module("listonda" + spec.name[len(__name__):])
        spec.loader_state = modulo.__spec__
        return modulo

    def exec_module(self, modulo):
        # El import le ha puesto el spec del alias: se devuelve el suyo
        modulo.__spec__ = modulo.__spec__.loader_state


sys.meta_path.insert(0, _Alias())
