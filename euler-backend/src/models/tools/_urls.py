"""URLs listas para que el LLM las copie en un enlace Markdown.

Algunas URLs de la base de la facultad tienen espacios y tildes (por ejemplo,
``.../carreras/Ingeniería en Sistemas/planesDeEstudio/...pdf``). El LLM las
copia tal cual, y una URL con espacios rompe el enlace: el widget solo toma
hasta el primer espacio y el resto queda como texto suelto.

``url_segura`` codifica los espacios y los caracteres no ASCII (``%20``,
``%C3%AD``) y deja intacto todo lo demás, incluidos los ``%`` que ya venían
codificados, así una URL correcta no cambia.
"""

from __future__ import annotations

from urllib.parse import quote

# Caracteres reservados de una URL (RFC 3986) más ``%``: no se tocan.
_SEGUROS = ":/?#[]@!$&'()*+,;=%~"


def url_segura(url: str | None) -> str:
    """Devuelve la URL sin espacios ni caracteres no ASCII."""
    return quote((url or "").strip(), safe=_SEGUROS)
