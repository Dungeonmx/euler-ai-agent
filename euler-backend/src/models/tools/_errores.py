"""Cómo reportan las tools que algo falló.

Una tool que no pudo hacer su trabajo (la base no responde, la base de
conocimiento no está configurada) lanza ``ToolException`` con un texto para el
LLM, en vez de devolver ese texto como si fuera un resultado. Y se marca con
``handle_tool_error = True`` (``con_errores_controlados``).

Con eso:

- el LLM recibe el mismo texto amable de siempre, y puede contestarle al
  usuario que no se pudo consultar;
- el ``ToolMessage`` sale con ``status="error"``, así que el error queda en el
  stream (``tool_output``) y en el registro de herramientas que se guarda con la
  respuesta (``services/tool_usage.py``). Si se devolviera el texto, quedaría
  guardado como ``success``.

OJO: una excepción que NO sea ``ToolException`` corta el agente entero (es el
comportamiento por defecto de LangChain v1). Por eso cada tool atrapa sus
errores y los convierte.

Un resultado vacío o "no encontré nada" no es un error: es una respuesta válida
y se devuelve normalmente.
"""

from __future__ import annotations

from langchain_core.tools import BaseTool, ToolException

__all__ = ["ToolException", "con_errores_controlados"]


def con_errores_controlados(*tools: BaseTool) -> None:
    """Hace que una ``ToolException`` vuelva al LLM como resultado con error."""
    for tool in tools:
        tool.handle_tool_error = True
