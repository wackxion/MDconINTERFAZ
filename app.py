"""Aplicación local para convertir archivos y carpetas completas a Markdown.

Se abre con iniciar.py. Escucha solo en esta computadora (127.0.0.1).
"""

import ctypes
import logging
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
import zipfile
from collections import Counter
from concurrent.futures import CancelledError, ProcessPoolExecutor, TimeoutError
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from flask import Flask, abort, jsonify, request, send_file

import tema
import ventana
from actualizaciones import Actualizador
from nombres import separar
from version import INSTALADA, NOMBRE, VERSION


def carpeta_descargas():
    """No se usa Documentos porque OneDrive suele subirla a la nube, y esto es privado."""
    identificador = uuid.UUID("374DE290-123F-4565-9164-39C4925E467B").bytes_le
    ruta = ctypes.c_wchar_p()
    ctypes.windll.shell32.SHGetKnownFolderPath(identificador, 0, None, ctypes.byref(ruta))
    return Path(ruta.value or Path.home())


if INSTALADA:
    SALIDA = carpeta_descargas() / "Convertidos a Markdown"
else:
    SALIDA = Path(__file__).resolve().parent / "Convertidos"
PARALELOS = max(1, min(4, (os.cpu_count() or 2) // 2))
LIMITE_SEGUNDOS = 15 * 60  # por archivo
IDIOMAS_OCR = {"auto", "spa", "por", "fra", "ita", "deu"}
ARCHIVOS_DEL_SISTEMA = {"thumbs.db", "desktop.ini", ".ds_store"}
NOMBRES_RESERVADOS = re.compile(r"(con|prn|aux|nul|com\d|lpt\d)(\..*)?", re.IGNORECASE)

app = Flask(__name__)
trabajos = {}
elegidas = {}  # archivos de cada carpeta elegida con el selector de Windows


# ---------- Rutas y nombres ----------


def ruta_larga(ruta):
    """En Windows, el prefijo \\\\?\\ permite rutas de más de 260 caracteres."""
    texto = str(ruta)
    if texto.startswith("\\\\"):  # carpeta de red
        return Path("\\\\?\\UNC\\" + texto[2:])
    return Path("\\\\?\\" + texto)


def recorrer(carpeta):
    """Lista lo que hay en una carpeta del disco, con rutas que empiezan con su nombre."""
    raiz = ruta_larga(carpeta)
    nombre = carpeta.name or "Disco " + re.sub(r"[:/\\]+", " ", carpeta.drive).strip()
    archivos, vacias, ilegibles = [], [], []
    for actual, subcarpetas, nombres in os.walk(raiz, onerror=lambda e: ilegibles.append(e.filename)):
        subcarpetas.sort(key=str.casefold)
        relativa = "/".join((nombre, *Path(actual).relative_to(raiz).parts))
        archivos += [(f"{relativa}/{n}", os.path.join(actual, n)) for n in sorted(nombres, key=str.casefold)]
        if not subcarpetas and not nombres:
            vacias.append(relativa)
    return archivos, vacias, [Path(i).name for i in ilegibles]


def limpiar(ruta):
    """Pasa una ruta relativa recibida del navegador a partes seguras para Windows."""
    partes = []
    for parte in re.split(r"[/\\]", ruta):
        parte = re.sub(r'[<>:"|?*\x00-\x1f]', "_", parte).rstrip(". ")
        if not parte:
            continue  # vacía, "." o ".."
        partes.append("_" + parte if NOMBRES_RESERVADOS.fullmatch(parte) else parte)
    return tuple(partes) or ("sin nombre",)


def elegir_destinos(rutas, carpetas):
    """informe.pdf pasa a informe.md. Si en la misma carpeta también está
    informe.docx, se usan informe.pdf.md e informe.docx.md para no pisar ninguno."""

    def clave(partes):
        return "/".join(partes).casefold()

    bases = [(*r[:-1], separar(r[-1])[0]) for r in rutas]
    repetidas = Counter(map(clave, bases))
    usados = {clave(c) for c in carpetas}
    destinos = [None] * len(rutas)
    # Los .md originales eligen primero, así conservan su nombre.
    for i in sorted(range(len(rutas)), key=lambda i: separar(rutas[i][-1])[1] != ".md"):
        *padre, nombre = rutas[i]
        base, extension = separar(nombre)
        if extension != ".md" and repetidas[clave(bases[i])] > 1:
            base = nombre
        candidato, n = (*padre, f"{base}.md"), 2
        while clave(candidato) in usados:
            candidato, n = (*padre, f"{base} ({n}).md"), n + 1
        usados.add(clave(candidato))
        destinos[i] = candidato
    return destinos


def crear_carpeta(nombre):
    """Crea Convertidos/<nombre>, o <nombre> (2), (3)... si ya existe."""
    candidato, n = nombre, 2
    while True:
        try:
            ruta_larga(SALIDA / candidato).mkdir(parents=True)
            return candidato
        except FileExistsError:
            candidato, n = f"{nombre} ({n})", n + 1


# ---------- Conversión en procesos aparte ----------


class Motor:
    def __init__(self):
        self.candado = threading.Lock()
        self.pool = None
        self.en_curso = 0

    def _pool(self):
        with self.candado:
            if self.pool is None:
                self.pool = ProcessPoolExecutor(PARALELOS)
            return self.pool

    def _descartar(self, pool):
        with self.candado:
            if self.pool is pool:
                self.pool = None
        for proceso in list((pool._processes or {}).values()):
            proceso.kill()
        pool.shutdown(wait=False, cancel_futures=True)

    def precalentar(self):
        pool = self._pool()
        for _ in range(PARALELOS):
            pool.submit(_preparar)

    def convertir(self, *datos):
        with self.candado:
            self.en_curso += 1
        try:
            return self._convertir(*datos)
        finally:
            with self.candado:
                self.en_curso -= 1

    def cerrar(self):
        if self.pool:
            self._descartar(self.pool)

    def _convertir(self, *datos):
        pool = self._pool()
        try:
            return pool.submit(convertir, *datos).result(LIMITE_SEGUNDOS)
        except TimeoutError:
            self._descartar(pool)
            return "error", "Tardó más de 15 minutos y se canceló."
        except (BrokenProcessPool, CancelledError, RuntimeError):
            self._descartar(pool)
        # Algún archivo tiró abajo los procesos. Se reintenta este solo, en un proceso
        # propio, para saber si era él o si cayó por culpa de otro.
        solo = ProcessPoolExecutor(1)
        try:
            return solo.submit(convertir, *datos).result(LIMITE_SEGUNDOS)
        except (TimeoutError, BrokenProcessPool):
            return "error", "El archivo hace fallar al conversor. Puede estar dañado."
        finally:
            self._descartar(solo)


# Estas dos corren en los procesos aparte. Importan ahí adentro para que la
# aplicación abra rápido: cargar MarkItDown tarda.


def convertir(*datos):
    import convertidor

    return convertidor.convertir(*datos)


def _preparar():
    import convertidor

    convertidor.preparar()


motor = Motor()


# ---------- Cierre ----------

ultimo_pedido = time.monotonic()


def cerrar_aplicacion():
    logging.info("Se cierra la aplicación")
    motor.cerrar()
    os._exit(0)


def cerrar_sin_uso(minutos):
    """La página avisa cada minuto que sigue abierta. Si deja de hacerlo, se termina."""
    global ultimo_pedido
    while True:
        antes = time.monotonic()
        time.sleep(30)
        if motor.en_curso or time.monotonic() - antes > 120:  # la computadora estuvo suspendida
            ultimo_pedido = time.monotonic()
        elif time.monotonic() - ultimo_pedido > minutos * 60:
            cerrar_aplicacion()


actualizador = Actualizador(cerrar_aplicacion)


# ---------- Trabajos ----------


@dataclass
class Archivo:
    origen: str
    destino: str
    estado: str = "pendiente"
    mensaje: str = ""


@dataclass
class Trabajo:
    id: str
    nombre: str
    archivos: list

    @property
    def carpeta(self):
        return SALIDA / self.nombre

    def ruta_de(self, archivo):
        return ruta_larga(self.carpeta / Path(*archivo.destino.split("/")))


def buscar(id_trabajo, i=None):
    trabajo = trabajos.get(id_trabajo) or abort(404)
    if i is None:
        return trabajo
    if i >= len(trabajo.archivos):
        abort(404)
    return trabajo, trabajo.archivos[i]


@app.before_request
def solo_desde_esta_pagina():
    """Evita que otra página abierta en el navegador use esta aplicación."""
    global ultimo_pedido
    ultimo_pedido = time.monotonic()
    if request.host.rsplit(":", 1)[0] not in ("127.0.0.1", "localhost"):
        abort(403)
    if request.method not in ("GET", "HEAD") and "X-MDconINTERFAZ" not in request.headers:
        abort(403)


@app.after_request
def solo_lo_propio(respuesta):
    """La página solo carga y se conecta con esta aplicación, y nadie la puede meter dentro de otra."""
    respuesta.headers["Content-Security-Policy"] = (
        "default-src 'none'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self'; "
        "connect-src 'self'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'"
    )
    respuesta.headers["X-Content-Type-Options"] = "nosniff"
    return respuesta


@app.get("/")
def inicio():
    return app.send_static_file("index.html")


@app.get("/tema.js")
def ver_tema():
    """Se carga antes de dibujar la página, para que no parpadee con los colores del otro tema."""
    return app.response_class(tema.codigo(), mimetype="text/javascript", headers={"Cache-Control": "no-store"})


@app.post("/api/tema/<any(claro, oscuro):elegido>")
def elegir_tema(elegido):
    tema.guardar(elegido)
    ventana.actualizar_tema()
    return jsonify(ok=True)


@app.get("/api/ping")
def ping():
    return jsonify(app=NOMBRE)


@app.get("/api/estado")
def ver_estado():
    return jsonify(version=VERSION, instalada=INSTALADA, ventana=ventana.abierta())


@app.post("/api/mostrar")
def mostrar():
    if ventana.abierta():
        ventana.traer_al_frente()
    return jsonify(ventana=ventana.abierta())


@app.post("/api/elegir-carpeta")
def elegir_carpeta():
    """Solo se pueden leer del disco las carpetas que la persona eligió en el selector."""
    carpeta = ventana.elegir_carpeta()
    if carpeta is None:
        return jsonify(id=None)
    archivos, vacias, ilegibles = recorrer(carpeta)
    id_elegida = uuid.uuid4().hex
    elegidas[id_elegida] = [ruta for _, ruta in archivos]
    return jsonify(
        id=id_elegida, ruta=str(carpeta), archivos=[r for r, _ in archivos], carpetas=vacias, ilegibles=ilegibles
    )


@app.post("/api/tutorial")
def ver_tutorial():
    seccion = re.sub(r"[^a-z-]", "", request.args.get("seccion", ""))
    ventana.abrir_tutorial(f"http://{request.host}/static/tutorial.html#{seccion}")
    return jsonify(ok=True)


@app.get("/api/actualizacion")
def ver_actualizacion():
    return jsonify(actualizador.buscar() if "buscar" in request.args else actualizador.datos)


@app.post("/api/actualizacion")
def instalar_actualizacion():
    if not INSTALADA:
        return jsonify(mensaje="Esta copia no se instaló con el instalador."), 400
    if motor.en_curso:
        return jsonify(mensaje="Hay una conversión en curso. Esperá a que termine."), 409
    return jsonify(actualizador.instalar())


@app.post("/api/salir")
def salir():
    threading.Timer(0.5, cerrar_aplicacion).start()
    return jsonify(ok=True)


@app.post("/api/trabajos")
def crear_trabajo():
    datos = request.get_json()
    todas = [limpiar(r) for r in datos["archivos"]]
    carpetas = [limpiar(r) for r in datos["carpetas"]]
    indices = [
        i
        for i, r in enumerate(todas)
        if r[-1].lower() not in ARCHIVOS_DEL_SISTEMA and not r[-1].startswith("~$")
    ]
    if not indices:
        return jsonify(mensaje="Solo hay archivos internos de Windows, nada para convertir."), 400
    rutas = [todas[i] for i in indices]

    # Una sola carpeta elegida: la salida lleva su nombre. Varias cosas sueltas: fecha y hora.
    raices = {r[0] for r in rutas + carpetas}
    if len(raices) == 1 and all(len(r) > 1 for r in rutas):
        nombre = raices.pop()
        rutas = [r[1:] for r in rutas]
        carpetas = [c[1:] for c in carpetas if len(c) > 1]
    else:
        nombre = f"Archivos {datetime.now():%Y-%m-%d %H.%M}"

    try:
        nombre = crear_carpeta(nombre)
    except OSError:
        logging.exception("No se pudo crear la carpeta de resultados")
        mensaje = f"Windows no dejó crear la carpeta de resultados en {SALIDA}. Revisá los permisos o el antivirus."
        return jsonify(mensaje=mensaje), 500
    todas_las_carpetas = set(carpetas) | {r[:-1] for r in rutas if len(r) > 1}
    for carpeta in todas_las_carpetas:
        ruta_larga(SALIDA / nombre / Path(*carpeta)).mkdir(parents=True, exist_ok=True)

    destinos = elegir_destinos(rutas, todas_las_carpetas)
    archivos = [Archivo("/".join(r), "/".join(d)) for r, d in zip(rutas, destinos)]
    trabajo = Trabajo(uuid.uuid4().hex, nombre, archivos)
    trabajos[trabajo.id] = trabajo
    return jsonify(
        id=trabajo.id,
        nombre=nombre,
        ruta=str(trabajo.carpeta),
        paralelos=PARALELOS,
        omitidos=len(todas) - len(rutas),
        carpetas=["/".join(c) for c in carpetas],
        # `i` es la posición en el servidor; `fuente`, en la lista que mandó el navegador.
        archivos=[
            {"i": i, "fuente": fuente, "origen": a.origen, "destino": a.destino}
            for i, (fuente, a) in enumerate(zip(indices, archivos))
        ],
    )


@app.put("/api/trabajos/<id_trabajo>/archivos/<int:i>")
def convertir_archivo(id_trabajo, i):
    trabajo, archivo = buscar(id_trabajo, i)
    idioma = request.args.get("idioma", "auto")
    if idioma not in IDIOMAS_OCR:
        abort(400)
    descriptor, temporal = tempfile.mkstemp(prefix="mdconinterfaz_")
    try:
        with os.fdopen(descriptor, "wb") as copia:
            if "elegida" in request.args:
                original = elegidas[request.args["elegida"]][int(request.args["fuente"])]
                try:
                    with open(original, "rb") as lectura:
                        shutil.copyfileobj(lectura, copia, 1024 * 1024)
                except OSError:
                    archivo.estado = "error"
                    archivo.mensaje = "No se pudo leer: se movió o lo tiene bloqueado otro programa."
                    return jsonify(estado=archivo.estado, mensaje=archivo.mensaje)
            else:
                shutil.copyfileobj(request.stream, copia, 1024 * 1024)
        nombre = archivo.origen.rsplit("/", 1)[-1]
        archivo.estado, archivo.mensaje = motor.convertir(
            temporal, nombre, str(trabajo.ruta_de(archivo)), idioma
        )
    finally:
        try:
            os.unlink(temporal)
        except PermissionError:
            pass  # un proceso recién cancelado todavía lo tiene abierto
    return jsonify(estado=archivo.estado, mensaje=archivo.mensaje)


@app.post("/api/trabajos/<id_trabajo>/cerrar")
def cerrar_trabajo(id_trabajo):
    """Deja en la carpeta la lista de lo que no se convirtió, si hubo algo."""
    trabajo = buscar(id_trabajo)
    for i, motivo in request.get_json()["motivos"].items():
        buscar(id_trabajo, int(i))[1].mensaje = motivo
    pendientes = [a for a in trabajo.archivos if a.estado not in ("ok", "ocr")]
    if pendientes:
        lineas = ["# Archivos que no se convirtieron", ""]
        for a in pendientes:
            lineas.append(f"- `{a.origen}`: {a.mensaje or 'Quedó sin procesar.'}")
        informe, n = ruta_larga(trabajo.carpeta) / "_NO_CONVERTIDOS.md", 2
        while informe.exists():
            informe, n = informe.with_name(f"_NO_CONVERTIDOS ({n}).md"), n + 1
        informe.write_text("\n".join(lineas) + "\n", encoding="utf-8")
    return jsonify(ok=True)


@app.get("/api/trabajos/<id_trabajo>/archivos/<int:i>")
def ver_archivo(id_trabajo, i):
    trabajo, archivo = buscar(id_trabajo, i)
    ruta = trabajo.ruta_de(archivo)
    if not ruta.is_file():
        return jsonify(mensaje="El .md ya no está en la carpeta: se movió o se borró."), 404
    return send_file(
        ruta,
        mimetype="text/plain; charset=utf-8",
        as_attachment="descargar" in request.args,
        download_name=ruta.name,
    )


@app.get("/api/trabajos/<id_trabajo>/zip")
def descargar_zip(id_trabajo):
    trabajo = buscar(id_trabajo)
    temporal = tempfile.TemporaryFile()
    comprimir(trabajo, temporal)
    peso = temporal.tell()
    temporal.seek(0)
    respuesta = send_file(
        temporal,
        mimetype="application/zip",
        as_attachment=True,
        download_name=f"{trabajo.nombre}.zip",
    )
    respuesta.content_length = peso
    return respuesta


def comprimir(trabajo, destino):
    raiz = ruta_larga(trabajo.carpeta)
    with zipfile.ZipFile(destino, "w", zipfile.ZIP_DEFLATED) as comprimido:
        for ruta in sorted(raiz.rglob("*")):
            comprimido.write(ruta, Path(trabajo.nombre, ruta.relative_to(raiz)))


@app.post("/api/trabajos/<id_trabajo>/guardar")
def guardar_como(id_trabajo):
    """En la ventana propia: pregunta dónde guardar el ZIP, o un solo .md si viene `archivo`."""
    if "archivo" in request.args:
        trabajo, archivo = buscar(id_trabajo, int(request.args["archivo"]))
        ruta = trabajo.ruta_de(archivo)
        if not ruta.is_file():
            return jsonify(mensaje="El .md ya no está en la carpeta: se movió o se borró."), 404
        destino = ventana.elegir_destino(ruta.name, "Markdown (*.md)")
    else:
        trabajo, ruta = buscar(id_trabajo), None
        destino = ventana.elegir_destino(f"{trabajo.nombre}.zip", "Archivo ZIP (*.zip)")
    if destino is None:
        return jsonify(guardado=False)
    try:
        if ruta:
            shutil.copyfile(ruta, ruta_larga(destino))
        else:
            comprimir(trabajo, ruta_larga(destino))
    except shutil.SameFileError:
        pass  # eligió el mismo .md de los resultados
    except OSError:
        logging.exception("No se pudo guardar en %s", destino)
        return jsonify(mensaje="Windows no dejó guardar ahí. Elegí otra carpeta."), 500
    return jsonify(guardado=True)


@app.post("/api/trabajos/<id_trabajo>/abrir")
def abrir_carpeta(id_trabajo):
    carpeta = buscar(id_trabajo).carpeta
    if not carpeta.is_dir():
        return jsonify(mensaje="La carpeta ya no está: se movió o se borró."), 404
    os.startfile(carpeta)
    return jsonify(ok=True)
