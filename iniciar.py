"""Punto de entrada: lo usan Iniciar.bat y el programa instalado."""

import multiprocessing

if __name__ == "__main__":
    # En el programa instalado, los procesos que convierten arrancan por acá.
    multiprocessing.freeze_support()

import argparse
import ctypes
import json
import logging
import socket
import sys
import threading
import time
import urllib.request
import webbrowser
from pathlib import Path

from version import CARPETA_DATOS, NOMBRE, TITULO, VERSION

PUERTOS = range(8931, 8941)
MINUTOS_SIN_USO = 15


def main():
    opciones = argparse.ArgumentParser(description=TITULO)
    opciones.add_argument("--sin-ventana", action="store_true", help="solo el servidor, para pruebas")
    opciones.add_argument("--salida", type=Path, help="carpeta donde guardar los resultados")
    opciones.add_argument("--puerto-de-prueba", type=int, help="permite manejar la ventana desde una prueba")
    opciones = opciones.parse_args()

    if not _soy_la_unica():
        _mostrar_la_abierta()
        return
    _guardar_registro()

    from waitress import create_server

    import app
    import ventana
    from actualizaciones import limpiar_descargas

    limpiar_descargas()
    if opciones.salida:
        app.SALIDA = opciones.salida.resolve()

    puerto = next((p for p in PUERTOS if _puerto_libre(p)), None)
    if puerto is None:
        raise RuntimeError(f"No hay un puerto libre entre {PUERTOS[0]} y {PUERTOS[-1]}.")
    direccion = f"http://127.0.0.1:{puerto}"
    servidor = create_server(
        app.app,
        host="127.0.0.1",
        port=puerto,
        threads=app.PARALELOS + 6,
        max_request_body_size=2**40,
    )
    hilo = threading.Thread(target=servidor.run, daemon=True)
    hilo.start()
    app.motor.precalentar()
    logging.info("Resultados en %s", app.SALIDA)

    if opciones.sin_ventana:
        hilo.join()
    elif ventana.disponible():
        ventana.abrir(
            direccion,
            hay_conversion=lambda: app.motor.en_curso > 0,
            al_cerrar=app.cerrar_aplicacion,
            puerto_de_prueba=opciones.puerto_de_prueba,
        )
    else:
        # Sin WebView2 se usa el navegador, y se cierra sola cuando nadie la usa.
        logging.warning("Falta WebView2: se abre en el navegador")
        webbrowser.open(direccion)
        app.cerrar_sin_uso(MINUTOS_SIN_USO)


def _soy_la_unica():
    """Un 'mutex' de Windows existe mientras el programa está abierto."""
    global _mutex  # tiene que vivir tanto como el programa
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    _mutex = kernel.CreateMutexW(None, False, f"{NOMBRE}-abierta")
    return ctypes.get_last_error() != 183  # ERROR_ALREADY_EXISTS


def _mostrar_la_abierta():
    """Doble clic repetido: en vez de abrir otra, trae al frente la que ya está."""
    ctypes.windll.user32.AllowSetForegroundWindow(-1)  # deja que la otra pase al frente
    limite = time.monotonic() + 60  # quizá todavía está arrancando
    while time.monotonic() < limite:
        for puerto in PUERTOS:
            if _puerto_libre(puerto):
                continue
            pedido = urllib.request.Request(
                f"http://127.0.0.1:{puerto}/api/mostrar", method="POST", headers={"X-MDconINTERFAZ": "1"}
            )
            try:
                with urllib.request.urlopen(pedido, timeout=3) as respuesta:
                    if not json.load(respuesta)["ventana"]:
                        webbrowser.open(f"http://127.0.0.1:{puerto}")
                    return
            except Exception:  # ahí responde otro programa, o la ventana aún no está lista
                pass
        time.sleep(1)
    raise RuntimeError("La aplicación ya está abierta, pero no responde. Reiniciá la computadora.")


def _puerto_libre(puerto):
    with socket.socket() as prueba:
        return prueba.connect_ex(("127.0.0.1", puerto)) != 0


def _guardar_registro():
    """No hay una consola donde ver los errores: quedan en este archivo."""
    CARPETA_DATOS.mkdir(parents=True, exist_ok=True)
    logging.basicConfig(
        filename=CARPETA_DATOS / "registro.txt",
        filemode="w",
        encoding="utf-8",
        format="%(asctime)s %(levelname)s %(message)s",
        level=logging.INFO,
    )
    logging.info("%s %s", NOMBRE, VERSION)


if __name__ == "__main__":
    try:
        main()
    except Exception as error:
        logging.exception("No se pudo abrir")
        ctypes.windll.user32.MessageBoxW(None, f"No se pudo abrir la aplicación.\n\n{error}", TITULO, 0x10)
        sys.exit(1)
