"""Registro de las herramientas que usó el agente en un turno.

Se guarda en el mensaje del asistente, en el campo ``tools``:

    {
        "id": "call_a1",                 # id de la llamada (el del tool_call)
        "step": 1,                       # paso del modelo; las llamadas en paralelo comparten paso
        "name": "buscar_base_conocimiento",
        "input": {"consulta": "...", "cantidad": 5},
        "status": "success",             # success | error | interrupted
        "started_at": "2026-...+00:00",  # ISO 8601 UTC, o None si no se conoce
        "finished_at": "2026-...+00:00",
    }

No se guarda el resultado de la herramienta: puede ser una página entera de la
base de conocimiento y la conversación crecería sin control.

``interrupted`` marca una herramienta que se pidió pero cuyo resultado nunca
llegó (el agente falló o se cortó en el medio).

Funciones puras, sin DB ni LLM: se pueden testear solas.
"""

from __future__ import annotations

from collections.abc import Iterable
from typing import Any

STATUS_SUCCESS = "success"
STATUS_ERROR = "error"
STATUS_INTERRUPTED = "interrupted"
_RUNNING = "running"


class ToolUsageRecorder:
    """Junta las llamadas a herramientas a medida que llegan del stream."""

    def __init__(self) -> None:
        self._tools: list[dict[str, Any]] = []

    def called(
        self,
        *,
        id: str | None,
        name: str,
        input: dict | None,
        step: int,
        at: str | None,
    ) -> None:
        self._tools.append(
            {
                "id": id,
                "step": step,
                "name": name,
                "input": dict(input or {}),
                "status": _RUNNING,
                "started_at": at,
                "finished_at": None,
            }
        )

    def finished(
        self,
        *,
        id: str | None,
        name: str | None,
        status: str | None,
        at: str | None,
    ) -> None:
        """Cierra la llamada que corresponde a este resultado.

        Se busca por ``id`` porque las herramientas corren en paralelo y pueden
        terminar en otro orden. Sin ``id``, la primera en curso con ese nombre.
        """
        tool = self._pending(lambda t: id is not None and t["id"] == id)
        if tool is None and name:
            tool = self._pending(lambda t: t["name"] == name)
        if tool is None:
            return
        tool["status"] = STATUS_ERROR if status == STATUS_ERROR else STATUS_SUCCESS
        tool["finished_at"] = at

    def records(self) -> list[dict[str, Any]]:
        """Las herramientas listas para guardar.

        Las que siguen en curso pasan a ``interrupted``: si el turno terminó y
        no llegó su resultado, ya no va a llegar.
        """
        result = []
        for tool in self._tools:
            tool = dict(tool)
            if tool["status"] == _RUNNING:
                tool["status"] = STATUS_INTERRUPTED
            result.append(tool)
        return result

    def _pending(self, match) -> dict[str, Any] | None:
        return next(
            (t for t in self._tools if t["status"] == _RUNNING and match(t)),
            None,
        )


def hubo_fallas(tools: Iterable[dict[str, Any]]) -> bool:
    """¿Alguna herramienta falló o no llegó a terminar?

    Una respuesta así no se reutiliza (``cacheable: false``): se armó sin datos
    que faltaron (la base caída, por ejemplo), y si se repite la pregunta hay
    que volver a consultar, que para entonces puede andar.
    """
    return any(t.get("status") in (STATUS_ERROR, STATUS_INTERRUPTED) for t in tools)


def tools_from_messages(messages: Iterable[Any]) -> list[dict[str, Any]]:
    """Reconstruye el registro a partir de los mensajes que devolvió el agente.

    Es para ``/chat`` (sin streaming), que recibe todo junto al final: se sabe
    qué herramientas se usaron y cómo terminaron, pero no cuándo, así que
    ``started_at`` y ``finished_at`` quedan en ``None``.

    ``messages`` tiene que ser solo lo que agregó el agente en este turno, no
    el historial que se le pasó.
    """
    recorder = ToolUsageRecorder()
    step = 0
    for msg in messages:
        tool_calls = getattr(msg, "tool_calls", None)
        if tool_calls:
            step += 1
            for tc in tool_calls:
                recorder.called(
                    id=tc.get("id"),
                    name=tc.get("name", ""),
                    input=tc.get("args"),
                    step=step,
                    at=None,
                )
        elif getattr(msg, "type", None) == "tool":
            recorder.finished(
                id=getattr(msg, "tool_call_id", None),
                name=getattr(msg, "name", None),
                status=getattr(msg, "status", None),
                at=None,
            )
    return recorder.records()
