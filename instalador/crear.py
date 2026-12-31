"""Crea el instalador de Windows y el version.json que usan las actualizaciones.

Se ejecuta con "Crear instalador.bat". El resultado queda en instalador/salida.
"""

import hashlib
import importlib.metadata
import json
import shutil
import subprocess
import sys
import urllib.request
from pathlib import Path

AQUI = Path(__file__).resolve().parent
sys.path.insert(0, str(AQUI.parent))
from version import NOMBRE, NOVEDADES, TITULO, VERSION, nombre_instalador

# Inno Setup, de su publicación oficial. La huella es la que publica winget.
INNO = "https://github.com/jrsoftware/issrc/releases/download/is-6_7_3/innosetup-6.7.3.exe"
INNO_SHA256 = "9c73c3bae7ed48d44112a0f48e66742c00090bdb5bef71d9d3c056c66e97b732"
HERRAMIENTAS = AQUI / "herramientas"
BUILD = AQUI / "build"
SALIDA = AQUI / "salida"
NO_SE_REPARTEN = {"pillow_heif", "pip", "pyinstaller", "pyinstaller-hooks-contrib", "altgraph", "pefile", "setuptools"}


def huella(ruta):
    with ruta.open("rb") as archivo:
        return hashlib.file_digest(archivo, "sha256").hexdigest()


def preparar_inno():
    compilador = HERRAMIENTAS / "InnoSetup" / "ISCC.exe"
    if not compilador.exists():
        print("Descargando Inno Setup...")
        HERRAMIENTAS.mkdir(exist_ok=True)
        descarga = HERRAMIENTAS / "innosetup.exe"
        urllib.request.urlretrieve(INNO, descarga)
        if huella(descarga) != INNO_SHA256:
            descarga.unlink()
            raise SystemExit("Inno Setup no coincide con la huella oficial. No se usa.")
        # Modo portátil: solo copia los archivos en esa carpeta, no instala nada en Windows.
        opciones = ["/PORTABLE=1", "/CURRENTUSER", "/VERYSILENT", "/SUPPRESSMSGBOXES", "/NORESTART"]
        subprocess.run([descarga, *opciones, f"/DIR={compilador.parent}"], check=True)
        descarga.unlink()
    return compilador


def juntar_licencias():
    """Las licencias de las bibliotecas piden que su texto acompañe al programa."""
    destino = BUILD / "licencias"
    shutil.rmtree(destino, ignore_errors=True)
    destino.mkdir(parents=True)
    for paquete in importlib.metadata.distributions():
        if paquete.name.lower() in NO_SE_REPARTEN:
            continue
        textos = [
            f for f in paquete.files or []
            if ".dist-info" in str(f) and any(p in f.name.upper() for p in ("LICEN", "NOTICE", "COPYING"))
        ]
        for n, archivo in enumerate(textos):
            origen = Path(archivo.locate())
            if origen.is_file():
                shutil.copyfile(origen, destino / f"{paquete.name}-{n + 1}.txt")
        if not textos:
            datos = paquete.metadata
            licencia = datos.get("License-Expression") or datos.get("License") or "ver la página del proyecto"
            (destino / f"{paquete.name}.txt").write_text(f"{paquete.name}: {licencia}\n", encoding="utf-8")
    python = Path(sys.base_prefix) / "LICENSE.txt"
    if python.exists():
        shutil.copyfile(python, destino / "Python.txt")


def main():
    compilador = preparar_inno()
    juntar_licencias()

    print("Empaquetando la aplicación...")
    orden = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--log-level=WARN"]
    rutas = [f"--distpath={BUILD / 'dist'}", f"--workpath={BUILD / 'trabajo'}"]
    subprocess.run([*orden, *rutas, AQUI / "programa.spec"], check=True)

    print("Creando el instalador...")
    archivo = SALIDA / nombre_instalador(VERSION)
    definiciones = {"Nombre": NOMBRE, "Titulo": TITULO, "Version": VERSION, "Archivo": archivo.stem}
    subprocess.run(
        [compilador, "/Qp", *(f"/D{k}={v}" for k, v in definiciones.items()), AQUI / "instalador.iss"], check=True
    )
    datos = {"version": VERSION, "sha256": huella(archivo), "novedades": NOVEDADES}
    texto = json.dumps(datos, ensure_ascii=False, indent=2)
    (SALIDA / "version.json").write_text(texto, encoding="utf-8")
    # Copia sin número: el botón de la página web apunta siempre a este nombre.
    shutil.copyfile(archivo, SALIDA / f"Instalador-{NOMBRE}.exe")
    print(f"\nListo: {archivo} ({archivo.stat().st_size / 1e6:.0f} MB)")


if __name__ == "__main__":
    main()
