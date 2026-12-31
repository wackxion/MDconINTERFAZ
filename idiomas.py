"""Reconoce en qué idioma está una hoja, mirando sus palabras más comunes.

Un lector en español entiende bien las letras de los otros idiomas y solo se equivoca con
los acentos. Por eso alcanza con una primera lectura, comparando las palabras sin acentos.
Es el mismo archivo que usa la versión web.
"""

import re
import unicodedata

# El español también lee bien el inglés, así que los dos comparten lector.
LECTORES = {"es": "spa", "en": "spa", "pt": "por", "fr": "fra", "it": "ita", "de": "deu"}

_COMUNES = {
    "es": """el la los las de del que y en un una por con para se no es su sus al lo como mas pero le ya o si
        porque muy sin sobre este esta entre cuando fue son tambien hasta desde nos ni ser ha han fecha cantidad
        precio nombre numero gracias usted cliente pago hoja calle factura importe descripcion direccion telefono
        vencimiento mesa efectivo tarjeta""",
    "en": """the of and to in is it you that was for on are with as at be this have from or by not but what we
        can your if will our they his her which has had were been their an all date price name number thank please
        invoice customer amount street payment page receipt description address phone quantity qty item due card cash""",
    "pt": """o a os as de do da dos das que e em um uma por com para se nao sua seu ao no na nos nas mais mas foi
        ou quando voce esta sao pela pelo tambem ate isso ele ela ser tem sem sobre entre data quantidade preco nome
        numero obrigado cliente rua pagamento folha fatura descricao endereco telefone vencimento valor dinheiro cartao
        recibo troco""",
    "fr": """le la les de des du que et en un une pour avec est pas dans il elle vous nous sur au aux ce cet cette
        par mais ou plus sont votre notre qui sous ne se son sa ses ete etre a leur date quantite prix nom numero
        merci client facture montant rue tva adresse telephone designation echeance especes carte recu ttc""",
    "it": """il lo la i gli le di del della dello dei delle che e in un una uno per con non si da dal al alla sono
        ma piu ha come anche nel nella sul questo questa suo sua stato era tra data quantita prezzo nome numero
        grazie cliente fattura importo pagamento via totale indirizzo telefono descrizione scadenza contanti carta
        ricevuta scontrino resto""",
    "de": """der die das und ist in den dem des von zu zum zur mit sich auf fur nicht ein eine einer eines im es an
        werden wird wurde aus er hat dass sie wir ihre ihr bei oder sind als auch nach am um datum menge preis
        name nummer danke kunde rechnung betrag strasse gesamt summe mwst anschrift telefon bezeichnung stuck
        fallig karte bar beleg""",
}
_COMUNES = {idioma: set(palabras.split()) for idioma, palabras in _COMUNES.items()}
# Solo cuentan las que delatan a un idioma: "de" o "la" están en varios.
_PROPIAS = {
    idioma: palabras.difference(*(otras for otro, otras in _COMUNES.items() if otro != idioma))
    for idioma, palabras in _COMUNES.items()
}
MINIMO = 2  # palabras propias; con menos no hay seguridad


def _llano(texto):
    letras = unicodedata.normalize("NFD", texto.lower())
    return "".join(c for c in letras if not unicodedata.combining(c))


def reconocer(texto):
    """El lector que corresponde a ese texto, o None si no alcanza para saberlo."""
    palabras = re.findall(r"[^\W\d_]+", _llano(texto))
    puntos = {idioma: sum(p in propias for p in palabras) for idioma, propias in _PROPIAS.items()}
    primero, segundo = sorted(puntos, key=puntos.get, reverse=True)[:2]
    if puntos[primero] < MINIMO or puntos[primero] <= 2 * puntos[segundo]:
        return None
    return LECTORES[primero]
