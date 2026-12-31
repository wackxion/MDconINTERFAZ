"""Datos de la versión. Para publicar una nueva, subí VERSION y volvé a crear el instalador."""

import os
import sys
from pathlib import Path

NOMBRE = "MDconINTERFAZ"
TITULO = "Convertir a Markdown"
VERSION = "1.3.0"
# Se muestra en el aviso de actualización.
NOVEDADES = "Las fotos y los escaneos ahora también se leen en portugués, francés, italiano y alemán. El idioma se reconoce solo."
REPOSITORIO = "wackxion/MDconINTERFAZ"  # en GitHub; ahí se publican las versiones

CARPETA_DATOS = Path(os.environ["LOCALAPPDATA"], NOMBRE)  # registro de errores y datos de la ventana
INSTALADA = getattr(sys, "frozen", False)  # True en la versión con instalador


def nombre_instalador(version):
    return f"Instalador-{NOMBRE}-{version}.exe"
