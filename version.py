"""Datos de la versión. Para publicar una nueva, subí VERSION y volvé a crear el instalador."""

import os
import sys
from pathlib import Path

NOMBRE = "MDconINTERFAZ"
TITULO = "Convertir a Markdown"
VERSION = "1.3.1"
# Se muestra en el aviso de actualización.
NOVEDADES = "Más segura: se actualizaron componentes y se sumaron protecciones. Y si te ahorra tiempo, ahora podés invitarme un cafecito."
REPOSITORIO = "wackxion/MDconINTERFAZ"  # en GitHub; ahí se publican las versiones

CARPETA_DATOS = Path(os.environ["LOCALAPPDATA"], NOMBRE)  # registro de errores y datos de la ventana
INSTALADA = getattr(sys, "frozen", False)  # True en la versión con instalador


def nombre_instalador(version):
    return f"Instalador-{NOMBRE}-{version}.exe"
