"""Verifica si hay una versión nueva publicada en GitHub y la instala si el usuario acepta.

Solo pide el archivo version.json de la última publicación: no envía datos del
usuario ni de sus archivos.
"""

import hashlib
import json
import os
import re
import shutil
import subprocess
import tempfile
import threading
import time
from pathlib import Path
from urllib.request import Request, urlopen

from version import NOMBRE, REPOSITORIO, VERSION, nombre_instalador

PUBLICACIONES = f"https://github.com/{REPOSITORIO}/releases"
CARPETA_DESCARGA = Path(tempfile.gettempdir()) / f"{NOMBRE}-actualizacion"
ESPERA = 6  # segundos


def _numeros(version):
    return tuple(int(n) for n in version.split("."))


def _pedir(direccion, espera):
    return urlopen(Request(direccion, headers={"User-Agent": f"{NOMBRE}/{VERSION}"}), timeout=espera)


class Actualizador:
    def __init__(self, cerrar_aplicacion):
        self.cerrar_aplicacion = cerrar_aplicacion
        self.candado = threading.Lock()
        self.ultima_busqueda = 0
        self.sha256 = None
        # estado: al_dia, disponible, sin_datos, descargando, instalando o error
        self.datos = {"estado": "sin_datos", "pagina": PUBLICACIONES}

    def buscar(self):
        with self.candado:
            reciente = self.ultima_busqueda and time.monotonic() - self.ultima_busqueda < 60
            if reciente or self.datos["estado"] in ("descargando", "instalando"):
                return self.datos
            self.ultima_busqueda = time.monotonic()
            try:
                with _pedir(f"{PUBLICACIONES}/latest/download/version.json", ESPERA) as respuesta:
                    nueva = json.loads(respuesta.read(100_000))
                version, self.sha256 = nueva["version"], nueva["sha256"].lower()
                if not re.fullmatch(r"\d+\.\d+\.\d+", version) or not re.fullmatch(r"[0-9a-f]{64}", self.sha256):
                    raise ValueError("version.json no es válido")
            except (OSError, ValueError, KeyError, TypeError, AttributeError):
                # Sin internet, respondió otra cosa o todavía no se publicó ninguna versión.
                self.datos["estado"] = "sin_datos"
            else:
                hay = _numeros(version) > _numeros(VERSION)
                self.datos.update(
                    estado="disponible" if hay else "al_dia",
                    version=version,
                    novedades=str(nueva.get("novedades", ""))[:500],
                )
            return self.datos

    def instalar(self):
        """Descarga en segundo plano; la página consulta el avance."""
        with self.candado:
            if self.datos["estado"] in ("disponible", "error"):
                self.datos.update(estado="descargando", progreso=0, mensaje="")
                threading.Thread(target=self._instalar, daemon=True).start()
            return self.datos

    def _instalar(self):
        try:
            instalador = self._descargar(self.datos["version"])
        except Exception as error:
            mensaje = str(error) if isinstance(error, ValueError) else "Se cortó la descarga. Probá de nuevo."
            self.datos.update(estado="error", mensaje=mensaje)
            return
        self.datos["estado"] = "instalando"
        time.sleep(2.5)  # para que la página llegue a mostrarlo
        ejecutar_instalador(instalador)
        self.cerrar_aplicacion()

    def _descargar(self, version):
        limpiar_descargas()
        CARPETA_DESCARGA.mkdir(parents=True, exist_ok=True)
        nombre = nombre_instalador(version)
        destino, huella, bajado = CARPETA_DESCARGA / nombre, hashlib.sha256(), 0
        with _pedir(f"{PUBLICACIONES}/download/v{version}/{nombre}", 30) as respuesta, destino.open("wb") as archivo:
            total = int(respuesta.headers.get("Content-Length") or 0)
            while bloque := respuesta.read(256 * 1024):
                archivo.write(bloque)
                huella.update(bloque)
                bajado += len(bloque)
                self.datos["progreso"] = bajado / total if total else 0
        if huella.hexdigest() != self.sha256:
            destino.unlink()
            raise ValueError("La descarga llegó dañada y se descartó. Probá de nuevo.")
        return destino


def ejecutar_instalador(ruta):
    """Instala encima de la versión actual mostrando solo el avance, y reabre la aplicación."""
    if os.name == "nt":
        import ctypes

        # El programa empaquetado cambia dónde se buscan las DLL; el instalador no debe heredarlo.
        ctypes.windll.kernel32.SetDllDirectoryW(None)
    entorno = {k: v for k, v in os.environ.items() if not k.startswith("_PYI")}
    subprocess.Popen([str(ruta), "/SILENT", "/SUPPRESSMSGBOXES", "/NORESTART"], env=entorno)


def limpiar_descargas():
    shutil.rmtree(CARPETA_DESCARGA, ignore_errors=True)
