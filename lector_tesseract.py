"""Lee una hoja con Tesseract, para los idiomas que el OCR de Windows no trae.

Los datos de cada idioma están en la carpeta tessdata, así que funciona sin internet.
Es el mismo lector que usa la versión web.
"""

import os
import re
import sys
from functools import lru_cache
from pathlib import Path
from statistics import mean, median

os.environ.setdefault("OMP_THREAD_LIMIT", "1")  # ya hay varios procesos convirtiendo a la vez

import numpy as np
from PIL import Image, ImageFilter
from tesserocr import OEM, PSM, PyTessBaseAPI

DATOS = Path(getattr(sys, "_MEIPASS", Path(__file__).resolve().parent)) / "tessdata"
LADO_MAXIMO = 5000  # píxeles
ALTO_IDEAL = 22  # píxeles de alto de un renglón; medido: con letras más chicas o más grandes hay más errores
CONFIANZA_MINIMA = 30  # de 100; por debajo suelen ser manchas y dibujos
CONFIANZA_BUENA = 60
CONFIANZA_CIFRA = 85  # para las cifras sueltas, que no tienen palabras al lado que las confirmen


@lru_cache
def _motor(idioma):
    # Tesseract no abre rutas con eñes o acentos, como la de un usuario "Muñoz".
    # Entrando a la carpeta, la ruta que recibe es solo un punto.
    antes = os.getcwd()
    os.chdir(DATOS)
    try:
        return PyTessBaseAPI(path=".", lang=idioma, oem=OEM.LSTM_ONLY)
    finally:
        os.chdir(antes)


def _palabras(imagen, idioma, por_renglones=False):
    """Lista de (palabra, izquierda, arriba, derecha, abajo, confianza de 0 a 100)."""
    motor = _motor(idioma)
    # El modo común se saltea columnas de las tablas. SPARSE_TEXT busca en toda la hoja;
    # SINGLE_BLOCK ve las cifras sueltas, pero se confunde más.
    motor.SetPageSegMode(PSM.SINGLE_BLOCK if por_renglones else PSM.SPARSE_TEXT)
    motor.SetImageBytes(imagen.tobytes(), imagen.width, imagen.height, 1, imagen.width)
    motor.SetSourceResolution(200)
    motor.Recognize()
    palabras = []
    for fila in motor.GetTSVText(0).split("\n"):
        campos = fila.split("\t")
        if campos[0] == "5":  # una palabra
            x, y, ancho, alto = map(int, campos[6:10])
            palabras.append((campos[11], x, y, x + ancho, y + alto, float(campos[10])))
    return palabras


class Tramo:
    """Palabras seguidas de un mismo renglón, con su lugar en la hoja."""

    def __init__(self, palabra):
        self.texto, self.x0, self.y0, self.x1, self.y1 = palabra

    def sigue(self, palabra):
        """¿Esa palabra viene después, en el mismo renglón y sin un hueco de columna?"""
        _, x0, y0, _, y1 = palabra
        encimados = min(self.y1, y1) - max(self.y0, y0)
        return (
            encimados > 0.5 * min(self.alto, y1 - y0)
            and -0.5 * self.alto < x0 - self.x1 < 1.1 * max(self.alto, y1 - y0)
        )

    def sumar(self, palabra):
        texto, _, y0, x1, y1 = palabra
        self.texto += " " + texto
        self.x1, self.y0, self.y1 = max(self.x1, x1), min(self.y0, y0), max(self.y1, y1)

    @property
    def alto(self):
        return self.y1 - self.y0

    @property
    def centro(self):
        return (self.y0 + self.y1) / 2


def _reconocer(imagen, idioma):
    palabras = _palabras(imagen, idioma)
    if not any(p[5] >= CONFIANZA_BUENA and len(re.findall(r"\w", p[0])) >= 3 for p in palabras):
        return []  # en un paisaje o un dibujo cree ver letras sueltas
    tramos = []
    # De izquierda a derecha: cada palabra se suma al tramo que tiene justo antes.
    for texto, x0, y0, x1, y1, confianza in sorted(palabras, key=lambda p: p[1]):
        if confianza < CONFIANZA_MINIMA or not texto.strip():
            continue
        palabra = texto, x0, y0, x1, y1
        anterior = next((t for t in reversed(tramos) if t.sigue(palabra)), None)
        if anterior:
            anterior.sumar(palabra)
        else:
            tramos.append(Tramo(palabra))
    for tramo in tramos:
        tramo.texto = re.sub(r"(?<=\d[.,])[oO0]{2}\b", "00", tramo.texto)  # 1.500,oo
        tramo.texto = re.sub(r"\bN\*(?=\s?\d|$)", "Nº", tramo.texto)
    return tramos


def palabras_limpias(tramos):
    """Separa lo que parece una palabra o un número de los garabatos."""
    todas = [p.strip(".,;:()¿?¡!\"'") for t in tramos for p in t.texto.split()]
    todas = [p for p in todas if p]
    limpias = [
        p for p in todas if re.fullmatch(r"[^\W\d_]?[a-zà-ÿ]+|[A-ZÀ-Ý]+|[\d.,/:$%-]*\d[\d.,/:$%-]*", p)
    ]
    return todas, limpias


def parece_derecha(tramos):
    todas, limpias = palabras_limpias(tramos)
    return len(todas) >= 5 and len(limpias) / len(todas) >= 0.75 and mean(map(len, todas)) >= 3


def puntaje(tramos):
    return sum(len(p) for p in palabras_limpias(tramos)[1] if len(p) >= 3)


def leer_tramos(imagen, idioma):
    """Los tramos de texto de una hoja en grises, con su lugar."""
    imagen = _enderezar(_emparejar_luz(_ajustar(imagen, 1)))
    tramos = _reconocer(imagen, idioma)
    if not tramos and max(imagen.size) < 2000:
        imagen = _ajustar(imagen, 2)  # quizá la letra es demasiado chica
        tramos = _reconocer(imagen, idioma)
    if not parece_derecha(tramos):
        # Hoja girada o de cabeza: el motor no se da cuenta. Se prueban las cuatro posiciones.
        opciones = [(imagen, tramos)]
        for giro in (Image.Transpose.ROTATE_90, Image.Transpose.ROTATE_270, Image.Transpose.ROTATE_180):
            girada = imagen.transpose(giro)
            opciones.append((girada, _reconocer(girada, idioma)))
            if parece_derecha(opciones[-1][1]):
                break
        imagen, tramos = max(opciones, key=lambda o: puntaje(o[1]))
    if not tramos:
        return []

    # Segunda lectura con la letra en su tamaño ideal.
    escala = min(3, LADO_MAXIMO / max(imagen.size), ALTO_IDEAL / median(t.alto for t in tramos))
    if escala > 1.25:
        ampliada = _ajustar(imagen, escala)
        mejorados = _reconocer(ampliada, idioma)
        if puntaje(mejorados) >= 0.9 * puntaje(tramos):
            imagen, tramos = ampliada, mejorados
    return tramos + _cifras_sueltas(imagen, tramos, idioma)


def _cifras_sueltas(imagen, tramos, idioma):
    """Las cifras que están solas en su columna, como las cantidades de una factura.

    El motor las saltea al buscar texto suelto, pero las ve si lee por renglones. De esa
    segunda lectura se toman solo los números cortos que caen en un lugar vacío de una tabla.
    """
    def comparten_renglon(a, b):
        return min(a.y1, b.y1) - max(a.y0, b.y0) > 0.5 * min(a.alto, b.alto)

    if not any(comparten_renglon(a, b) for i, a in enumerate(tramos) for b in tramos[:i]):
        return []  # no hay columnas
    alto = median(t.alto for t in tramos)
    sueltas = []
    for texto, *lugar, confianza in _palabras(imagen, idioma, por_renglones=True):
        cifra = Tramo((texto, *lugar))
        if (
            confianza >= CONFIANZA_CIFRA
            and re.fullmatch(r"\d{1,3}%?", texto)
            and 0.5 * alto < cifra.alto < 1.5 * alto
            and any(comparten_renglon(cifra, t) for t in tramos)
            and not any(comparten_renglon(cifra, t) and cifra.x0 < t.x1 and t.x0 < cifra.x1 for t in tramos)
        ):
            sueltas.append(cifra)
    return sueltas


def _emparejar_luz(imagen):
    """Aclara las sombras de una foto, para que el papel quede parejo."""
    chica = imagen.copy()
    chica.thumbnail((300, 300))
    papel = chica.filter(ImageFilter.MaxFilter(7)).filter(ImageFilter.GaussianBlur(7))
    oscuro, medio, claro = np.percentile(np.asarray(papel), (5, 50, 95))
    if medio < 90 or claro - oscuro < 25:
        return imagen  # luz pareja, o una captura en modo oscuro
    papel = np.asarray(papel.resize(imagen.size, Image.Resampling.BILINEAR), dtype=np.float32)
    pareja = np.asarray(imagen, dtype=np.float32) * 255 / np.maximum(papel, 1)
    return Image.fromarray(np.clip(pareja, 0, 255).astype(np.uint8))


def _enderezar(imagen):
    """Corrige hasta 15 grados: con el ángulo justo, los renglones y los blancos se separan más."""
    chica = imagen.copy()
    chica.thumbnail((900, 900))
    gris = np.asarray(chica, dtype=np.int16)
    tinta = Image.fromarray((np.abs(gris - np.median(gris)) > 50).astype(np.uint8) * 255)

    def nitidez(angulo):
        girada = np.asarray(tinta.rotate(angulo), dtype=np.float32)
        # Por filas y por columnas, porque la hoja puede estar acostada.
        return max(np.square(np.diff(girada.sum(axis=eje))).sum() for eje in (0, 1))

    angulo = max(range(-15, 16), key=nitidez)
    angulo = max((angulo + paso / 5 for paso in range(-5, 6)), key=nitidez)
    if abs(angulo) < 0.5 or nitidez(angulo) < 1.2 * nitidez(0):
        return imagen
    return imagen.rotate(angulo, Image.Resampling.BICUBIC, expand=True, fillcolor=255)


def _ajustar(imagen, escala):
    escala = min(escala, LADO_MAXIMO / max(imagen.size))
    if escala == 1:
        return imagen
    return imagen.resize([max(1, round(m * escala)) for m in imagen.size], Image.Resampling.LANCZOS)
