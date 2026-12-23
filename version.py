"""Datos de la versión. Para publicar una nueva, subí VERSION y volvé a crear el instalador."""

import os
import sys
from pathlib import Path

NOMBRE = "MDconINTERFAZ"
TITULO = "Convertir a Markdown"
VERSION = "1.1.0"
NOVEDADES = "La aplicación tiene su propia ventana y un ícono nuevo."  # se muestra en el aviso de actualización
REPOSITORIO = "wackxion/MDconINTERFAZ"  # en GitHub; ahí se publican las versiones

CARPETA_DATOS = Path(os.environ["LOCALAPPDATA"], NOMBRE)  # registro de errores y datos de la ventana
INSTALADA = getattr(sys, "frozen", False)  # True en la versión con instalador


def nombre_instalador(version):
    return f"Instalador-{NOMBRE}-{version}.exe"
