<p align="center">
  <img src="static/icono.png" width="112" alt="Ícono: una carpeta verde con una hoja y el símbolo de Markdown">
</p>

<h1 align="center">Convertir a Markdown</h1>

Aplicación de Windows que pasa archivos y carpetas completas a Markdown (`.md`). Si le das una carpeta con subcarpetas, te devuelve la misma estructura con cada archivo convertido.

Usa [MarkItDown](https://github.com/microsoft/markitdown), de Microsoft, y le suma una ventana, la conversión de carpetas y la lectura de fotos y PDF escaneados.

**[Descargar el instalador](https://github.com/wackxion/MDconINTERFAZ/releases/latest)** (Windows 10 u 11 de 64 bits)

¿No querés instalar nada? Hay una versión web que tampoco sube tus archivos: **[mdinterfaz.com.ar](https://mdinterfaz.com.ar)**

![Una carpeta convertida: el árbol original, los .md y la vista previa de una factura escaneada](static/tutorial/4-vista.png)

## Qué hace

- Convierte archivos sueltos o carpetas enteras y conserva las subcarpetas, incluso las vacías.
- Junta en una lista todo lo que cargues y empieza cuando tocás **Iniciar conversión**.
- Lee fotos y PDF escaneados en español, inglés, portugués, francés, italiano y alemán. Reconoce el idioma solo.
- Muestra cada resultado para copiarlo, guardarlo o descargar todo en un ZIP.
- Anota en `_NO_CONVERTIDOS.md` lo que no pudo convertir, con el motivo.
- Avisa al abrirse si hay una versión nueva y la instala solo si aceptás.
- Tiene modo claro y oscuro.

Todo se convierte en tu computadora: tus archivos no salen a internet y los originales no se modifican. Lo único que consulta en línea es el número de la última versión, en este repositorio.

## Instalar

1. Descargá `Instalador-MDconINTERFAZ-X.Y.Z.exe` desde [la última versión](https://github.com/wackxion/MDconINTERFAZ/releases/latest).
2. Abrilo y seguí los pasos. No hace falta Python ni permisos de administrador.
3. Si aparece "Windows protegió su PC", es porque el programa no tiene firma digital. Elegí **Más información** y después **Ejecutar de todas formas**.

Los resultados se guardan en Descargas, dentro de `Convertidos a Markdown`.

## Usar

1. Arrastrá archivos o carpetas a la ventana, o usá **Elegir carpeta** o **Elegir archivos**. Podés cargar varias cosas.
2. Tocá **Iniciar conversión** y esperá a que termine. Con un clic en un archivo ves su contenido.
3. Usá **Abrir carpeta** o **Descargar ZIP**.

El tutorial completo está en el enlace **Tutorial** de la aplicación.

## Formatos

| Se convierten | No se convierten |
|---|---|
| PDF, Word (`.docx`), Excel (`.xlsx`, `.xls`), PowerPoint (`.pptx`) | Formatos viejos: `.doc`, `.ppt`, `.rtf` |
| HTML, CSV, JSON, XML, EPUB, texto y código | Audio y video |
| Correos de Outlook (`.msg`) y archivos ZIP | Letra manuscrita, al menos no de forma confiable |
| Fotos y PDF escaneados, con OCR | Fotos `.heic` de iPhone, en la versión instalada |

> [!WARNING]
> El OCR puede cambiar un número o una letra sin avisar. Los archivos leídos así aparecen como **Leído con OCR**. Controlá importes, fechas y códigos contra el original.

## Trabajar con el código

Hace falta Windows y Python 3.10 o posterior.

```powershell
git clone https://github.com/wackxion/MDconINTERFAZ.git
cd MDconINTERFAZ
.\Iniciar.bat
```

La primera vez, `Iniciar.bat` crea un entorno propio en `.venv` e instala las bibliotecas. En este modo los resultados quedan en `Convertidos`, dentro del proyecto.

| Archivo | Para qué sirve |
|---|---|
| `iniciar.py` | Arranca el programa y evita que se abra dos veces |
| `ventana.py` | Muestra la ventana y los selectores de Windows |
| `app.py` | Recibe los archivos y arma las carpetas, el ZIP y el informe |
| `convertidor.py` | Convierte un archivo con MarkItDown y explica los errores |
| `ocr.py` | Lee fotos y páginas escaneadas, y rearma renglones y tablas |
| `lector_tesseract.py` y `tessdata/` | El lector para los idiomas que no trae Windows, y sus datos |
| `idiomas.py` | Reconoce el idioma de cada hoja por sus palabras |
| `actualizaciones.py` | Busca, descarga e instala versiones nuevas |
| `tema.py` | Guarda si se eligió el modo claro o el oscuro |
| `version.py` | Número de versión y repositorio donde se publica |
| `static/` | La interfaz, el ícono y el tutorial |
| `instalador/` | Lo necesario para crear el instalador |

### Publicar una versión

1. En `version.py`, subí `VERSION` y describí el cambio en `NOVEDADES`.
2. Ejecutá `instalador\Crear instalador.bat`. Deja en `instalador\salida` el instalador, una copia sin número y `version.json`.
3. Creá una publicación en GitHub con la etiqueta `vX.Y.Z`, igual a `VERSION`, y adjuntá los tres archivos.

La aplicación compara su número con el de `version.json` y verifica la huella SHA-256 del instalador antes de abrirlo. Si falta alguno de esos dos archivos, la actualización no funciona. La copia sin número es la que baja el botón de la página web.

## Apoyar el proyecto

Es gratis. Si te ahorró tiempo, podés [invitarme un cafecito](https://cafecito.app/wackxion).

## Créditos

- [MarkItDown](https://github.com/microsoft/markitdown), de Microsoft (licencia MIT), hace la conversión.
- [Tesseract](https://github.com/tesseract-ocr/tesseract) (licencia Apache 2.0), con [tesserocr](https://github.com/sirfz/tesserocr), lee los idiomas que no trae Windows. Los datos de `tessdata/` son de [tessdata_fast](https://github.com/tesseract-ocr/tessdata_fast), con la misma licencia.
- [pywebview](https://pywebview.flowrl.com/), [Flask](https://flask.palletsprojects.com/), [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) y [Pillow](https://python-pillow.github.io/) hacen posible el resto.
- El instalador se crea con [PyInstaller](https://pyinstaller.org/) e [Inno Setup](https://jrsoftware.org/isinfo.php).

Las licencias de las bibliotecas van incluidas con el programa instalado, en `_internal\licencias`.
