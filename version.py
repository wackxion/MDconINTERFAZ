"""Datos de la versión. Para publicar una nueva, subí VERSION y volvé a crear el instalador."""

import os
import sys
from pathlib import Path

NOMBRE = "MDconINTERFAZ"
TITULO = "Convertir a Markdown"
VERSION = "1.2.0"
# Se muestra en el aviso de actualización.
NOVEDADES = "Cargás todo lo que necesites y la conversión empieza con el botón Iniciar. También hay modo oscuro."
REPOSITORIO = "wackxion/MDconINTERFAZ"  # en GitHub; ahí se publican las versiones

CARPETA_DATOS = Path(os.environ["LOCALAPPDATA"], NOMBRE)  # registro de errores y datos de la ventana
INSTALADA = getattr(sys, "frozen", False)  # True en la versión con instalador


def nombre_instalador(version):
    return f"Instalador-{NOMBRE}-{version}.exe"
