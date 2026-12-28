"""Modo claro u oscuro. Mientras no se elija uno, la aplicación usa el de Windows."""

import logging
import winreg

from version import CARPETA_DATOS

ARCHIVO = CARPETA_DATOS / "tema.txt"


def guardar(tema):
    ARCHIVO.write_text(tema, encoding="utf-8")


def _elegido():
    try:
        return ARCHIVO.read_text(encoding="utf-8")
    except OSError:
        return None  # todavía no se eligió


def codigo():
    """Lo que ejecuta la página para usar el tema elegido. Sin elección, nada: ya sigue a Windows."""
    media = {"oscuro": "all", "claro": "not all"}.get(_elegido())
    return f'document.getElementById("oscuro").media = "{media}";' if media else ""


def oscuro():
    elegido = _elegido()
    if elegido:
        return elegido == "oscuro"
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
        ) as clave:
            return not winreg.QueryValueEx(clave, "AppsUseLightTheme")[0]
    except OSError:
        logging.info("No se pudo leer el tema de Windows")
        return False
