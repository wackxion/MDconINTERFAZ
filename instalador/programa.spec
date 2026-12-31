# Receta de PyInstaller: junta Python, las bibliotecas y la aplicación en una carpeta.
import sys
from pathlib import Path

from PyInstaller.utils.hooks import collect_data_files, collect_dynamic_libs, collect_submodules
from PyInstaller.utils.win32.versioninfo import (
    FixedFileInfo, StringFileInfo, StringStruct, StringTable, VarFileInfo, VarStruct, VSVersionInfo,
)

RAIZ = Path(SPECPATH).parent
sys.path.insert(0, str(RAIZ))
from version import NOMBRE, TITULO, VERSION

numeros = (*map(int, VERSION.split(".")), 0)
datos_del_exe = VSVersionInfo(
    ffi=FixedFileInfo(filevers=numeros, prodvers=numeros),
    kids=[
        StringFileInfo([StringTable("0C0A04B0", [
            StringStruct("FileDescription", TITULO), StringStruct("ProductName", TITULO),
            StringStruct("FileVersion", VERSION), StringStruct("ProductVersion", VERSION),
            StringStruct("OriginalFilename", f"{NOMBRE}.exe"),
        ])]),
        VarFileInfo([VarStruct("Translation", [0x0C0A, 1200])]),
    ],
)

analisis = Analysis(
    [str(RAIZ / "iniciar.py")],
    pathex=[str(RAIZ)],
    datas=[
        (str(RAIZ / "static"), "static"),
        (str(RAIZ / "tessdata"), "tessdata"),
        (str(RAIZ / "instalador" / "build" / "licencias"), "licencias"),
        *collect_data_files("magika"),
    ],
    binaries=collect_dynamic_libs("winrt") + collect_dynamic_libs("tesserocr"),
    # Se cargan recién en los procesos de conversión, o desde código que PyInstaller no ve.
    hiddenimports=["app", "convertidor", "ocr", "webview.platforms.edgechromium", *collect_submodules("winrt")],
    # pillow_heif incluye x265, con licencia GPL: no se reparte.
    excludes=["pillow_heif", "tkinter", "pip", "setuptools", "PyInstaller", "IPython", "matplotlib", "pytest"],
)
exe = EXE(
    PYZ(analisis.pure),
    analisis.scripts,
    exclude_binaries=True,
    name=NOMBRE,
    icon=str(RAIZ / "static" / "icono.ico"),
    version=datos_del_exe,
    console=False,
    upx=False,
)
COLLECT(exe, analisis.binaries, analisis.datas, name=NOMBRE, upx=False)
