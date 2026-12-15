"""Tools de la base de conocimiento de la Facultad de Ingeniería (UNLPam).

Exponen al agente la base en Markdown configurada con ``KNOWLEDGE_BASE_DIR``
(ver ``services/knowledge_base.py``). Son de solo lectura. Ante un problema
lanzan ``ToolException`` con un texto que el LLM puede transmitir: así el
resultado queda marcado como error (ver ``_errores.py``). Una búsqueda sin
resultados o una ruta inexistente no son errores: se contestan normalmente.

Flujo esperado: ``buscar_base_conocimiento`` → ``leer_pagina_base_conocimiento``
con la ruta de un resultado. ``listar_base_conocimiento`` sirve para recorrer
secciones (por ejemplo, las materias de un plan).
"""

from __future__ import annotations

from langchain.tools import tool
from pydantic import Field

from models.logger import logger
from models.tools._errores import ToolException, con_errores_controlados
from services.knowledge_base import formatear_busqueda, get_knowledge_base, leer, listar

_NO_DISPONIBLE = (
    "La base de conocimiento de la facultad no está disponible en este momento. "
    "Indicá al usuario que consulte https://www.ing.unlpam.edu.ar."
)
_ERROR = (
    "No se pudo consultar la base de conocimiento en este momento. "
    "Por favor, intentá más tarde."
)


@tool
def buscar_base_conocimiento(
    consulta: str = Field(
        description=(
            "Palabras clave a buscar, en español. Ej.: 'correlativas base de datos', "
            "'calendario académico 2026', 'equivalencias', 'inscripción ingresantes'."
        ),
    ),
    cantidad: int = Field(
        default=5, description="Cantidad de resultados a devolver, entre 1 y 10."
    ),
) -> str:
    """Busca en la base de conocimiento oficial de la Facultad de Ingeniería de la UNLPam.

    Úsala ANTES de responder cualquier pregunta sobre la facultad: materias y
    asignaturas (correlativas, carga horaria, contenidos mínimos, docentes),
    planes de estudio, trámites (equivalencias, reinscripción, licencias),
    calendario académico, ingreso e ingresantes, becas, prácticas, trabajo
    final, planta docente, concursos, autoridades, historia, contacto,
    Consejo Directivo (actas y resoluciones), servicios y sistemas en línea
    (SIU Guaraní, Campus, etc.).

    No contiene noticias: para novedades usá get_recent_news.

    Devuelve títulos, rutas y un fragmento de cada página encontrada. Después
    leé la página más relevante con leer_pagina_base_conocimiento usando su ruta.
    """
    cantidad = max(1, min(int(cantidad or 5), 10))
    try:
        kb = get_knowledge_base()
        if kb is None:
            raise ToolException(_NO_DISPONIBLE)
        respuesta = formatear_busqueda(kb, consulta or "", limite=cantidad)
        logger.debug(
            f"Tool buscar_base_conocimiento | consulta={consulta!r} | cantidad={cantidad}"
        )
        return respuesta
    except ToolException:
        raise
    except Exception as e:
        logger.error(f"Error en buscar_base_conocimiento: {e}")
        raise ToolException(_ERROR) from e


@tool
def leer_pagina_base_conocimiento(
    ruta: str = Field(
        description=(
            "Ruta de la página tal como la devuelven buscar_base_conocimiento o "
            "listar_base_conocimiento. Ej.: '04-estudiantes/tramites-academicos'."
        ),
    ),
    seccion: str = Field(
        default="",
        description=(
            "Opcional. Título de una sección de la página (ej.: 'Contenidos mínimos') "
            "o un texto a ubicar dentro de ella. Vacío = página completa."
        ),
    ),
    parte: int = Field(
        default=1,
        description="Parte a leer cuando la página es larga y viene dividida (1, 2, 3…).",
    ),
) -> str:
    """Lee una página de la base de conocimiento de la Facultad de Ingeniería de la UNLPam.

    Devuelve el contenido en Markdown, las rutas de las páginas enlazadas
    (que también se pueden leer) y la URL de la fuente oficial. Las páginas
    largas vienen divididas en partes: el encabezado indica cuántas hay y
    cómo pedir la siguiente.
    """
    try:
        kb = get_knowledge_base()
        if kb is None:
            raise ToolException(_NO_DISPONIBLE)
        respuesta = leer(kb, ruta or "", seccion=seccion or "", parte=int(parte or 1))
        logger.debug(
            f"Tool leer_pagina_base_conocimiento | ruta={ruta!r} | seccion={seccion!r} "
            f"| parte={parte}"
        )
        return respuesta
    except ToolException:
        raise
    except Exception as e:
        logger.error(f"Error en leer_pagina_base_conocimiento: {e}")
        raise ToolException(_ERROR) from e


@tool
def listar_base_conocimiento(
    carpeta: str = Field(
        default="",
        description=(
            "Carpeta a listar. Vacío = secciones principales. "
            "Ej.: '02-oferta-academica/carreras/ingenieria-en-sistemas/plan-2023/materias'."
        ),
    ),
) -> str:
    """Lista el contenido de una carpeta de la base de conocimiento de la facultad.

    Muestra las subcarpetas y páginas (con su ruta y resumen). Útil para
    recorrer una sección: las carreras, los planes de una carrera, las materias
    de un plan o las sesiones del Consejo Directivo de un año.
    """
    try:
        kb = get_knowledge_base()
        if kb is None:
            raise ToolException(_NO_DISPONIBLE)
        respuesta = listar(kb, carpeta or "")
        logger.debug(f"Tool listar_base_conocimiento | carpeta={carpeta!r}")
        return respuesta
    except ToolException:
        raise
    except Exception as e:
        logger.error(f"Error en listar_base_conocimiento: {e}")
        raise ToolException(_ERROR) from e


con_errores_controlados(
    buscar_base_conocimiento,
    leer_pagina_base_conocimiento,
    listar_base_conocimiento,
)
