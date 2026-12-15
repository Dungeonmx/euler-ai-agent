"""
models/tools — Colección de LangChain tools disponibles para el agente Euler.

Cada módulo dentro de este paquete define una tool independiente.
Para agregar una nueva tool, creá un archivo .py en este directorio
y exportala desde este __init__.py.
"""

from .careers import get_carreras
from .faculty_news import get_recent_news
from .knowledge_base import (
    buscar_base_conocimiento,
    leer_pagina_base_conocimiento,
    listar_base_conocimiento,
)

__all__ = [
    "get_recent_news",
    "get_carreras",
    "buscar_base_conocimiento",
    "leer_pagina_base_conocimiento",
    "listar_base_conocimiento",
]
