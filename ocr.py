"""Lee el texto de fotos y PDF escaneados, sin internet.

El español y el inglés los lee el OCR que trae Windows, que es el más rápido. Los demás
idiomas, y el español si a Windows le falta, los lee Tesseract (lector_tesseract.py).
Se conecta a MarkItDown con dos conversores propios, así también alcanza a las imágenes
y los PDF que vienen dentro de un ZIP.
"""

import asyncio
import io
import re
from functools import lru_cache
from itertools import groupby, pairwise
from statistics import mean, median

import pypdfium2 as pdfium
from markitdown import DocumentConverter, DocumentConverterResult
from markitdown.converters import PdfConverter
from PIL import Image, ImageOps, ImageSequence
from winrt.windows.globalization import Language
from winrt.windows.graphics.imaging import BitmapPixelFormat, SoftwareBitmap
from winrt.windows.media.ocr import OcrEngine
from winrt.windows.storage.streams import DataWriter

import idiomas
import lector_tesseract
from lector_tesseract import parece_derecha, puntaje

IMAGENES = {
    ".jpg", ".jpeg", ".png", ".gif", ".bmp", ".webp", ".tif", ".tiff",
    ".avif", ".ico",
}  # fmt: skip
try:
    import pillow_heif  # fotos de iPhone. No va en el instalador: incluye x265, con licencia GPL
except ImportError:
    pass
else:
    pillow_heif.register_heif_opener()
    IMAGENES |= {".heic", ".heif"}
# Pillow entiende decenas de formatos raros, donde aparecen la mayoría de sus fallas de
# seguridad. Se apagan todos menos los que se usan, aunque el archivo diga ser otra cosa.
Image.init()
_USADOS = {"JPEG", "PNG", "GIF", "BMP", "WEBP", "TIFF", "ICO", "AVIF", "HEIF"}
Image.ID[:] = [formato for formato in Image.ID if formato in _USADOS]
AVISO = "con OCR: puede tener errores -->"
PUNTOS_POR_PULGADA = 300
LADO_MAXIMO = 6000  # píxeles; el motor de Windows admite hasta 10000
ALTO_IDEAL = 34  # píxeles de alto de un renglón; medido: con letras más chicas hay más errores


NOMBRES_DE_IDIOMA = {"por": "portugués", "fra": "francés", "ita": "italiano", "deu": "alemán"}

idioma_elegido = "auto"  # o el código de un lector: spa (también lee inglés), por, fra, ita, deu
idioma_actual = "spa"  # el de la última hoja: lo más probable es que la siguiente esté en el mismo
idiomas_leidos = set()  # con cuáles se leyó el archivo


def empezar_archivo(idioma):
    global idioma_elegido, idioma_actual
    idioma_elegido = idioma
    idioma_actual = "spa" if idioma == "auto" else idioma
    idiomas_leidos.clear()


@lru_cache
def motor_de_windows():
    """El OCR de Windows en español, o None si no está instalado."""
    for idioma in OcrEngine.available_recognizer_languages:
        if idioma.language_tag.startswith("es"):
            return OcrEngine.try_create_from_language(Language(idioma.language_tag))
    return None


# ---------- De imagen a texto ----------


class Tramo:
    """Un pedazo de renglón que el motor reconoció junto, con su lugar en la hoja."""

    def __init__(self, linea):
        cajas = [p.bounding_rect for p in linea.words]
        self.texto = re.sub(r"(?<=\d[.,])[oO0]{2}\b", "00", linea.text)  # 1.500,oo
        self.x0 = min(c.x for c in cajas)
        self.x1 = max(c.x + c.width for c in cajas)
        self.y0 = min(c.y for c in cajas)
        self.y1 = max(c.y + c.height for c in cajas)
        self.centro = (self.y0 + self.y1) / 2
        self.alto = self.y1 - self.y0


def _reconocer(imagen):
    """Devuelve (tramos, inclinación en grados)."""

    async def pedir():
        datos = DataWriter()
        datos.write_bytes(imagen.tobytes())
        mapa = SoftwareBitmap.create_copy_from_buffer(
            datos.detach_buffer(), BitmapPixelFormat.GRAY8, imagen.width, imagen.height
        )
        return await motor_de_windows().recognize_async(mapa)

    resultado = asyncio.run(pedir())
    return [Tramo(linea) for linea in resultado.lines], resultado.text_angle or 0


def leer(imagen):
    """Texto de una imagen, con las tablas armadas en Markdown. Vacío si no hay texto."""
    tramos = _leer_tramos(_preparar(imagen))
    if sum(c.isalnum() for t in tramos for c in t.texto) < 3:
        return ""
    return _ordenar(tramos)


def _leer_tramos(imagen):
    global idioma_actual
    tramos = _leer_en(imagen, idioma_actual)
    if idioma_elegido == "auto":
        # Con lo leído se reconoce el idioma. Si es otro, se lee de nuevo con el suyo, y esa
        # lectura vale solo si confirma que era ese.
        propio = _idioma_de(tramos)
        if propio and propio != idioma_actual:
            otros = _leer_en(imagen, propio)
            if _idioma_de(otros) == propio:
                idioma_actual, tramos = propio, otros
    if tramos:
        idiomas_leidos.add(idioma_actual)
    return tramos


def _idioma_de(tramos):
    return idiomas.reconocer(" ".join(t.texto for t in tramos))


def _leer_en(imagen, idioma):
    if idioma == "spa" and motor_de_windows():
        return _leer_con_windows(imagen)
    return lector_tesseract.leer_tramos(imagen, idioma)


def _leer_con_windows(imagen):
    tramos, angulo = _reconocer(imagen)
    if not tramos and max(imagen.size) < 2000:
        imagen = _ajustar(imagen, 2)  # quizá la letra es demasiado chica
        tramos, angulo = _reconocer(imagen)
    if not parece_derecha(tramos):
        # Hoja girada o de cabeza: el motor no se da cuenta. Se prueban las cuatro posiciones.
        opciones = [(imagen, tramos, angulo)]
        for giro in (Image.Transpose.ROTATE_90, Image.Transpose.ROTATE_270, Image.Transpose.ROTATE_180):
            girada = imagen.transpose(giro)
            opciones.append((girada, *_reconocer(girada)))
        imagen, tramos, angulo = max(opciones, key=lambda o: puntaje(o[1]))
    if not tramos:
        return []

    # Segunda lectura con la foto enderezada y la letra en su tamaño ideal.
    escala = min(3, LADO_MAXIMO / max(imagen.size), ALTO_IDEAL / median(t.alto for t in tramos))
    torcida = 0.5 < abs(angulo) < 45
    if escala > 1.15 or torcida:
        if torcida:
            imagen = imagen.rotate(angulo, Image.Resampling.BICUBIC, expand=True, fillcolor=255)
        mejorados, _ = _reconocer(_ajustar(imagen, max(1, escala)))
        if puntaje(mejorados) >= 0.9 * puntaje(tramos):
            return mejorados
    return tramos


def _ajustar(imagen, escala):
    escala = min(escala, LADO_MAXIMO / max(imagen.size))
    if escala == 1:
        return imagen
    return imagen.resize([max(1, round(m * escala)) for m in imagen.size], Image.Resampling.LANCZOS)


def _preparar(imagen):
    imagen = ImageOps.exif_transpose(imagen)  # orientación que guarda el celular
    if imagen.has_transparency_data:
        imagen = imagen.convert("RGBA")
        imagen = Image.alpha_composite(Image.new("RGBA", imagen.size, "white"), imagen)
    imagen = imagen.convert("L")
    return _ajustar(imagen, 1)


# ---------- De tramos sueltos a renglones, columnas y tablas ----------


def _ordenar(tramos):
    renglones = []
    for tramo in sorted(tramos, key=lambda t: t.centro):
        if renglones:
            ultimo = renglones[-1]
            if abs(tramo.centro - mean(t.centro for t in ultimo)) < 0.5 * min(tramo.alto, ultimo[0].alto):
                ultimo.append(tramo)
                continue
        renglones.append([tramo])

    # Un bloque son renglones seguidos del mismo tipo: de un tramo, o de varios.
    bloques = [[renglones[0]]]
    for anterior, actual in pairwise(renglones):
        salto = min(t.y0 for t in actual) - max(t.y1 for t in anterior)
        alto = median(t.alto for t in anterior + actual)
        limite = 0.8 if len(actual) == 1 else 2.5  # las filas de una tabla están más separadas
        if (len(actual) > 1) != (len(anterior) > 1) or salto > limite * alto:
            bloques.append([])
        bloques[-1].append(actual)
    return "\n\n".join(_escribir(b) for b in bloques)


def _escribir(renglones):
    if len(renglones[0]) == 1:
        return "\n".join(r[0].texto for r in renglones)

    # Columnas: franjas verticales que ningún tramo cruza.
    columnas = []
    for tramo in sorted((t for r in renglones for t in r), key=lambda t: t.x0):
        if columnas and tramo.x0 < columnas[-1]["fin"]:
            columnas[-1]["tramos"].append(tramo)
            columnas[-1]["fin"] = max(columnas[-1]["fin"], tramo.x1)
        else:
            columnas.append({"fin": tramo.x1, "tramos": [tramo]})

    if len(renglones) == 1 or len(columnas) == 1:
        return "\n".join(" ".join(t.texto for t in sorted(r, key=lambda t: t.x0)) for r in renglones)

    if all(median(len(t.texto.split()) for t in c["tramos"]) >= 4 for c in columnas):
        # Renglones largos en todas las columnas: es texto a varias columnas, no una tabla.
        return "\n\n".join(
            "\n".join(t.texto for t in sorted(c["tramos"], key=lambda t: t.centro)) for c in columnas
        )

    filas = []
    for renglon in renglones:
        celdas = [
            " ".join(t.texto for t in sorted(renglon, key=lambda t: t.x0) if t in c["tramos"])
            for c in columnas
        ]
        filas.append("| " + " | ".join(celda.replace("|", "\\|") for celda in celdas) + " |")
    filas.insert(1, "| " + " | ".join(["---"] * len(columnas)) + " |")
    return "\n".join(filas)


# ---------- Conversores para MarkItDown ----------


def leer_archivo_de_imagen(flujo):
    with Image.open(flujo) as imagen:
        # Un .tif puede traer varias hojas (faxes y escáneres); en los demás vale la primera.
        hojas = ImageSequence.Iterator(imagen) if imagen.format == "TIFF" else [imagen]
        textos = [t for t in (leer(hoja) for hoja in hojas) if t]
    return f"<!-- Imagen leída {AVISO}\n\n" + "\n\n".join(textos) if textos else ""


class ConversorImagen(DocumentConverter):
    def accepts(self, file_stream, stream_info, **kwargs):
        return (stream_info.extension or "").lower() in IMAGENES

    def convert(self, file_stream, stream_info, **kwargs):
        return DocumentConverterResult(markdown=leer_archivo_de_imagen(file_stream))


class ConversorPdf(PdfConverter):
    """El conversor de MarkItDown, más OCR en las páginas que no traen texto."""

    def convert(self, file_stream, stream_info, **kwargs):
        inicio = file_stream.tell()
        datos = file_stream.read()
        file_stream.seek(inicio)
        try:
            pdf = pdfium.PdfDocument(datos)
        except pdfium.PdfiumError:  # con contraseña o dañado: que lo informe MarkItDown
            return super().convert(file_stream, stream_info, **kwargs)
        try:
            escaneadas = {n for n in range(len(pdf)) if _necesita_ocr(pdf, n)}
            if not escaneadas:
                return super().convert(file_stream, stream_info, **kwargs)
            partes = []
            # Los tramos con texto van a MarkItDown y los escaneados al OCR, en orden.
            for con_ocr, paginas in groupby(range(len(pdf)), escaneadas.__contains__):
                if con_ocr:
                    partes += [_leer_pagina(pdf, n) for n in paginas]
                else:
                    pedazo = _recortar(pdf, list(paginas))
                    partes.append(super().convert(pedazo, stream_info, **kwargs).markdown)
        finally:
            pdf.close()
        return DocumentConverterResult(markdown="\n\n".join(p.strip() for p in partes if p.strip()))


def _necesita_ocr(pdf, numero):
    pagina = pdf[numero]
    texto = pagina.get_textpage()
    letras = sum(not c.isspace() for c in texto.get_text_bounded())
    texto.close()
    if letras >= 200:
        return False
    ancho, alto = pagina.get_size()
    objetos = list(pagina.get_objects(max_depth=3))
    if letras < 30:
        return bool(objetos)
    # Poco texto sobre una imagen grande: un escaneo con un sello o una firma digital.
    for objeto in objetos:
        if objeto.type == pdfium.raw.FPDF_PAGEOBJ_IMAGE:
            x0, y0, x1, y1 = objeto.get_bounds()
            if (x1 - x0) * (y1 - y0) > 0.5 * ancho * alto:
                return True
    return False


def _leer_pagina(pdf, numero):
    pagina = pdf[numero]
    escala = min(PUNTOS_POR_PULGADA / 72, LADO_MAXIMO / max(pagina.get_size()))
    texto = leer(pagina.render(scale=escala, grayscale=True).to_pil())
    return f"<!-- Página {numero + 1} leída {AVISO}\n\n{texto}" if texto else ""


def _recortar(pdf, paginas):
    recorte = pdfium.PdfDocument.new()
    recorte.import_pages(pdf, paginas)
    salida = io.BytesIO()
    recorte.save(salida)
    recorte.close()
    salida.seek(0)
    return salida
