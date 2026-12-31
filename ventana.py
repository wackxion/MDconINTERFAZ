"""La ventana propia de la aplicación. Muestra la página con WebView2, que ya trae Windows."""

import ctypes
import winreg
from pathlib import Path

import tema
from version import CARPETA_DATOS, TITULO

ICONO = Path(__file__).resolve().parent / "static" / "icono.ico"
user32 = ctypes.windll.user32

_principal = None
_tutorial = None
_ultima_carpeta = ""


def disponible():
    """WebView2 viene con Windows 11 y con Edge. En algún Windows 10 puede faltar."""
    cliente = r"Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}"
    lugares = (
        (winreg.HKEY_LOCAL_MACHINE, r"SOFTWARE\WOW6432Node"),
        (winreg.HKEY_LOCAL_MACHINE, "SOFTWARE"),
        (winreg.HKEY_CURRENT_USER, "Software"),
    )
    for raiz, base in lugares:
        try:
            with winreg.OpenKey(raiz, rf"{base}\{cliente}") as clave:
                if winreg.QueryValueEx(clave, "pv")[0] not in ("", "0.0.0.0"):
                    return True
        except OSError:
            pass
    return False


def abierta():
    return _principal is not None


def abrir(direccion, hay_conversion, al_cerrar, puerto_de_prueba=None):
    """Muestra la ventana y no vuelve hasta que se cierra."""
    global _principal
    import webview

    # Para que la barra de tareas use el ícono de la aplicación y no el de Python.
    ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(TITULO.replace(" ", ""))
    webview.settings["REMOTE_DEBUGGING_PORT"] = puerto_de_prueba
    webview.settings["ALLOW_FILE_URLS"] = False
    _usar_tema_en_la_barra()

    ventana = webview.create_window(
        TITULO,
        direccion,
        width=1240,
        height=820,
        min_size=(640, 520),
        text_select=True,
        zoomable=True,
        background_color=_fondo(),
    )

    def antes_de_cerrar():
        if not hay_conversion():
            return True
        si_no = 0x04 | 0x30 | 0x100  # Sí/No, ícono de atención, "No" por defecto
        texto = "Hay una conversión en curso. ¿Cerrar igual?\n\nLo que ya se convirtió queda guardado."
        return user32.MessageBoxW(_identificador(ventana), texto, TITULO, si_no) == 6

    ventana.events.closing += antes_de_cerrar
    ventana.events.closed += al_cerrar
    _principal = ventana
    webview.start(
        gui="edgechromium",
        icon=str(ICONO),
        private_mode=False,
        storage_path=str(CARPETA_DATOS / "ventana"),
        localization={"windows.fileFilter.allFiles": "Todos los archivos"},
    )


def _usar_tema_en_la_barra():
    """pywebview pinta la barra del título según Windows. Acá manda el tema de la aplicación."""
    from webview.platforms.winforms import BrowserView

    BrowserView.BrowserForm.is_dark_theme = lambda _: tema.oscuro()


def actualizar_tema():
    for ventana in filter(None, (_principal, _tutorial)):
        ventana.native.update_title_bar_theme()
    if _tutorial is not None:
        _tutorial.run_js(tema.codigo())


def traer_al_frente(ventana=None):
    identificador = _identificador(ventana or _principal)
    if user32.IsIconic(identificador):
        user32.ShowWindow(identificador, 9)  # SW_RESTORE
    user32.SetForegroundWindow(identificador)


def elegir_carpeta():
    """Muestra el selector de Windows. Devuelve la carpeta, o None si se cancela."""
    global _ultima_carpeta
    import webview

    carpeta = _preguntar(webview.FileDialog.FOLDER, _ultima_carpeta)
    if carpeta:
        _ultima_carpeta = str(carpeta.parent)
    return carpeta


def elegir_destino(nombre, tipo):
    """Muestra "Guardar como". Devuelve la ruta, o None si se cancela."""
    import webview

    return _preguntar(webview.FileDialog.SAVE, save_filename=nombre, file_types=(tipo,))


def _preguntar(*datos, **opciones):
    from System import Func, Type

    elegidas = []

    def mostrar():
        elegidas.extend(_principal.create_file_dialog(*datos, **opciones) or ())

    _principal.native.Invoke(Func[Type](mostrar))  # los selectores van en el hilo de la ventana
    return Path(elegidas[0]) if elegidas else None


def abrir_tutorial(direccion):
    global _tutorial
    import webview

    if _tutorial is not None:
        _tutorial.load_url(direccion)
        traer_al_frente(_tutorial)
        return

    def olvidar():
        global _tutorial
        _tutorial = None

    _tutorial = webview.create_window(
        "Tutorial", direccion, width=900, height=820, text_select=True, zoomable=True, background_color=_fondo()
    )
    _tutorial.events.closed += olvidar


def _identificador(ventana):
    return ventana.native.Handle.ToInt32()


def _fondo():
    """Mismo fondo que la página, para que no parpadee al abrir."""
    return "#111715" if tema.oscuro() else "#eef1f0"
