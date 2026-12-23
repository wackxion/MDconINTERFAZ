import re


def separar(nombre):
    """Divide 'informe.pdf' en ('informe', '.pdf'). 'Balance 12.2025' no tiene extensión."""
    m = re.fullmatch(r"(.+)(\.[0-9]*[A-Za-z][A-Za-z0-9]{0,8})", nombre)
    return (m[1], m[2].lower()) if m else (nombre, "")
