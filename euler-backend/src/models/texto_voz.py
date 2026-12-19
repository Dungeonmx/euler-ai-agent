"""Texto para el TTS a partir de una respuesta en Markdown.

El LLM responde con Markdown (negritas, títulos, listas, tablas y enlaces) para
que el widget lo muestre con formato. Ese mismo texto se convierte en audio, y
el TTS lee lo que recibe: sin esta limpieza el avatar diría "asterisco",
"numeral" o una URL entera letra por letra.

``texto_para_voz`` deja solo lo que se dice en voz alta:

- negritas, cursivas y código: se quitan las marcas y queda el texto;
- enlaces ``[texto](url)``: queda el texto; las URLs sueltas se omiten;
- títulos, ítems de lista y filas de tabla: cada uno termina en un punto, así
  el TTS hace la pausa que en pantalla da el salto de línea;
- separadores (``---``) y filas ``|---|`` de las tablas: se borran.

Un texto sin Markdown (los avisos de las guardas) sale igual que entró.
"""

from __future__ import annotations

import re

_FENCE = re.compile(r"^\s*(```|~~~)")
_SEPARADOR = re.compile(r"^\s*([-*_])(\s*\1){2,}\s*$")
_FILA_SEPARADORA = re.compile(r"^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$")
_TITULO = re.compile(r"^\s{0,3}#{1,6}\s+")
_CITA = re.compile(r"^\s*(>\s*)+")
_VINETA = re.compile(r"^\s*[-*+]\s+")
_NUMERADA = re.compile(r"^\s*\d+[.)]\s+")

_IMAGEN = re.compile(r"!\[([^\]]*)\]\([^)]*\)")
_ENLACE = re.compile(r"\[([^\]]+)\]\((?:<[^>]*>|[^)]*)\)")
_URL = re.compile(r"<?https?://[^\s<>]*[^\s<>.,;:!?)]>?")
_NEGRITA = re.compile(r"(\*\*|__)(?=\S)(.+?)(?<=\S)\1")
_CURSIVA_AST = re.compile(r"(?<![\w*])\*(?=\S)([^*\n]+?)(?<=\S)\*(?![\w*])")
_CURSIVA_GUION = re.compile(r"(?<![\w_])_(?=\S)([^_\n]+?)(?<=\S)_(?![\w_])")
_TACHADO = re.compile(r"~~(?=\S)(.+?)(?<=\S)~~")
_CODIGO = re.compile(r"`([^`\n]*)`")

_PUNTUACION_FINAL = (".", "!", "?", ":", ";", "…", ",")


def texto_para_voz(texto: str) -> str:
    """Convierte una respuesta en Markdown en texto plano para leer en voz alta."""
    if not texto:
        return ""

    frases: list[str] = []
    for linea in texto.splitlines():
        if _FENCE.match(linea) or _SEPARADOR.match(linea) or _FILA_SEPARADORA.match(linea):
            continue

        es_bloque = False
        if _TITULO.match(linea):
            linea = _TITULO.sub("", linea).rstrip("# ")
            es_bloque = True
        linea = _CITA.sub("", linea)
        if _VINETA.match(linea) or _NUMERADA.match(linea):
            linea = _NUMERADA.sub("", _VINETA.sub("", linea))
            es_bloque = True

        if linea.strip().startswith("|"):
            celdas = [c.strip() for c in linea.strip().strip("|").split("|")]
            linea = ", ".join(c for c in celdas if c)
            es_bloque = True

        linea = _limpiar_en_linea(linea)
        if not linea:
            continue

        if es_bloque and not linea.endswith(_PUNTUACION_FINAL):
            linea += "."
        frases.append(linea)

    return " ".join(frases)


def _limpiar_en_linea(linea: str) -> str:
    linea = _IMAGEN.sub(r"\1", linea)
    linea = _ENLACE.sub(r"\1", linea)
    linea = _URL.sub("", linea)
    linea = _NEGRITA.sub(r"\2", linea)
    linea = _CURSIVA_AST.sub(r"\1", linea)
    linea = _CURSIVA_GUION.sub(r"\1", linea)
    linea = _TACHADO.sub(r"\1", linea)
    linea = _CODIGO.sub(r"\1", linea)
    # Lo que quede de un enlace a medio cerrar o de una marca suelta.
    linea = linea.replace("**", "")
    linea = re.sub(r"\s+([.,;:!?])", r"\1", linea)
    linea = re.sub(r"\(\s*\)", "", linea)
    return re.sub(r"\s{2,}", " ", linea).strip()
