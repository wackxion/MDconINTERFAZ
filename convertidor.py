"""Convierte UN archivo a Markdown con MarkItDown.

Estas funciones corren en procesos aparte (ver app.py): si un archivo dañado
cuelga o tira abajo la conversión, la aplicación sigue funcionando.
"""

import codecs
import csv
import io
import mimetypes
import re
import shutil
from pathlib import Path

from markitdown import (
    ArchiveLimits,
    MarkItDown,
    PdfLimits,
    StreamInfo,
    UnsupportedFormatException,
)

import ocr
from nombres import separar
from ocr import IMAGENES

MB = 1024 * 1024

AUDIO_VIDEO = {
    ".mp3", ".wav", ".m4a", ".ogg", ".opus", ".flac", ".aac", ".wma",
    ".mp4", ".avi", ".mov", ".mkv", ".wmv", ".webm",
}
OFFICE = {".docx", ".xlsx", ".pptx"}
# Variantes con macros o plantillas: por dentro son iguales a su formato base.
EQUIVALENTES = {
    ".docm": ".docx", ".dotx": ".docx",
    ".xlsm": ".xlsx", ".xltx": ".xlsx",
    ".pptm": ".pptx",
    ".tsv": ".csv",
}  # fmt: skip
BINARIOS = OFFICE | IMAGENES | AUDIO_VIDEO | {".pdf", ".xls", ".msg", ".zip", ".epub"}
TEXTO = {
    ".txt", ".csv", ".log", ".html", ".htm", ".xml", ".json", ".sql", ".ini", ".cfg",
    ".yaml", ".yml", ".srt", ".bat", ".cmd", ".ps1", ".php", ".java", ".cs", ".js", ".ts",
}  # fmt: skip
GUARDAR_COMO = {
    ".doc": "Word y guardalo como .docx",
    ".rtf": "Word y guardalo como .docx",
    ".odt": "Word y guardalo como .docx",
    ".ppt": "PowerPoint y guardalo como .pptx",
    ".pps": "PowerPoint y guardalo como .pptx",
    ".ppsx": "PowerPoint y guardalo como .pptx",
    ".odp": "PowerPoint y guardalo como .pptx",
    ".ods": "Excel y guardalo como .xlsx",
    ".xlsb": "Excel y guardalo como .xlsx",
    ".heic": "Fotos y guardalo como .jpg",
    ".heif": "Fotos y guardalo como .jpg",
}

FIRMA_OLE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"

_markitdown = None


def preparar():
    """Carga MarkItDown una sola vez por proceso (tarda un par de segundos)."""
    global _markitdown
    if _markitdown is None:
        csv.field_size_limit(2**31 - 1)
        # Los límites de fábrica están pensados para servidores públicos y rechazan
        # documentos largos. Acá los archivos son del propio usuario.
        _markitdown = MarkItDown(
            pdf_limits=PdfLimits(
                max_input_bytes=2048 * MB,
                max_chars_per_page=1_000_000,
                max_total_chars=100_000_000,
                max_output_chars=100_000_000,
            ),
            archive_limits=ArchiveLimits(
                max_member_bytes=512 * MB,
                max_total_bytes=2048 * MB,
                max_entries=100_000,
            ),
        )
        _markitdown.register_converter(ocr.ConversorImagen())
        _markitdown.register_converter(ocr.ConversorPdf())
    return _markitdown


def convertir(origen, nombre, salida, idioma="auto"):
    """Convierte `origen` y escribe `salida`. Devuelve (estado, mensaje).

    estado: "ok", "ocr" (convertido, con texto leído de imágenes; el mensaje dice en qué
    idioma, si no es español o inglés), "vacio" (se pudo abrir pero no tiene texto) o
    "error". Solo "ok" y "ocr" escriben el .md.
    """
    ocr.empezar_archivo(idioma)
    origen, salida = Path(origen), Path(salida)
    extension = separar(nombre)[1]
    if origen.stat().st_size == 0:
        return "vacio", "El archivo está vacío."
    if extension == ".md":
        shutil.copyfile(origen, salida)
        return "ok", ""
    if extension == ".rtf":
        # MarkItDown lo tomaría como texto y devolvería los códigos internos de RTF.
        return "error", _sin_soporte(extension)

    try:
        texto = _extraer(origen, nombre, extension)
    except UnsupportedFormatException:
        return "error", _sin_soporte(extension)
    except Exception as error:
        return "error", _explicar(error, origen, extension)

    if texto.startswith(("%PDF-", "PK\x03\x04")):
        # Si un PDF u Office está dañado, MarkItDown a veces copia sus bytes como texto.
        return "error", _danado(extension)
    if not texto.strip():
        if extension in AUDIO_VIDEO | (GUARDAR_COMO.keys() - IMAGENES):
            return "error", _sin_soporte(extension)
        if extension in IMAGENES or extension == ".pdf":
            return "vacio", "No se encontró texto, tampoco con OCR."
        return "vacio", "Se pudo abrir, pero no tiene texto."
    salida.write_text(texto, encoding="utf-8", errors="replace", newline="\n")
    if ocr.AVISO not in texto:
        return "ok", ""
    return "ocr", _idiomas_leidos()


def _idiomas_leidos():
    """Para que la persona note si el idioma detectado no es el correcto."""
    nombres = [ocr.NOMBRES_DE_IDIOMA[i] for i in sorted(ocr.idiomas_leidos) if i in ocr.NOMBRES_DE_IDIOMA]
    if not nombres:
        return ""
    # Un PDF puede tener hojas en español y otras no.
    inicio = "Leído en parte en" if "spa" in ocr.idiomas_leidos else "Leído en"
    return f"{inicio} {' y '.join(nombres)}."


def _extraer(origen, nombre, extension):
    formato = EQUIVALENTES.get(extension, extension)
    codificacion = None
    flujo = origen.open("rb")
    try:
        if formato in IMAGENES:
            # Directo, para enterarse si la imagen está dañada.
            return ocr.leer_archivo_de_imagen(flujo)
        if formato == ".xls":
            # Muchos sistemas exportan "Excel" que en realidad es una página HTML.
            if b"<table" in flujo.read(8192).lower():
                formato = ".html"
            flujo.seek(0)
        if formato not in BINARIOS:
            datos = flujo.read()
            codificacion = _codificacion(datos, formato)
            if codificacion and formato == ".csv":
                datos = _csv_con_comas(datos.decode(codificacion)).encode("utf-8")
                codificacion = "utf-8"
            flujo.close()
            flujo = io.BytesIO(datos)
        info = StreamInfo(extension=formato or None, filename=nombre, charset=codificacion)
        return preparar().convert_stream(flujo, stream_info=info).markdown
    finally:
        flujo.close()


def _codificacion(datos, formato):
    """Detecta la codificación mirando el archivo entero, para no romper los acentos.

    MarkItDown adivina con una muestra; en textos en español a veces se equivoca.
    Devuelve None si no parece texto, y entonces decide MarkItDown.
    """
    if datos.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)):
        return "utf-16"
    if b"\0" in datos:
        return None
    try:
        datos.decode("utf-8")
        return "utf-8-sig" if datos.startswith(codecs.BOM_UTF8) else "utf-8"
    except UnicodeDecodeError:
        pass
    tipo = mimetypes.guess_type("x" + formato)[0] or ""
    if formato in TEXTO or tipo.startswith("text/"):
        try:
            datos.decode("cp1252")  # la de Windows en español
            return "cp1252"
        except UnicodeDecodeError:
            return "latin-1"
    return None


def _csv_con_comas(texto):
    """Excel en español separa con ';' y MarkItDown solo entiende ','."""
    lineas = texto.lstrip("\ufeff\r\n")
    separador = None
    indicado = re.match(r"sep=(.)\r?\n", lineas)  # primera línea que agrega Excel a veces
    if indicado:
        separador = indicado[1]
        lineas = lineas[indicado.end() :]
    else:
        encabezado = lineas.split("\n", 1)[0]
        separador = max(",;\t", key=encabezado.count)
    if separador == ",":
        return lineas
    salida = io.StringIO(newline="")
    csv.writer(salida).writerows(csv.reader(io.StringIO(lineas, newline=""), delimiter=separador))
    return salida.getvalue()


def _sin_soporte(extension):
    if extension in GUARDAR_COMO:
        return f"MarkItDown no lee {extension}. Abrilo con {GUARDAR_COMO[extension]}."
    if extension in AUDIO_VIDEO:
        return "Es audio o video: esta aplicación no hace transcripciones."
    return f"MarkItDown no lee archivos {extension or 'sin extensión'}."


def _explicar(error, origen, extension):
    detalle = str(error).lower()
    with origen.open("rb") as archivo:
        firma = archivo.read(8)
    # Un .docx/.xlsx/.pptx con contraseña se guarda dentro de un contenedor OLE.
    if "password" in detalle or (extension in OFFICE and firma == FIRMA_OLE):
        return "Está protegido con contraseña. Sacale la contraseña y volvé a cargarlo."
    if "limitexceeded" in type(error).__name__.lower():
        return "Es demasiado grande para convertirlo."
    return _danado(extension)


def _danado(extension):
    return f"No se pudo leer: está dañado o no es realmente un archivo {extension or 'válido'}."
