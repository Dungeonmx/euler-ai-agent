"""Construcción del payload de mensajes que recibe el LLM.

A partir del historial guardado en Postgres (fuente de verdad) se arma una
secuencia válida para el motor de inferencia:

- solo roles ``user``/``assistant`` (el resto de la metadata se descarta),
- sin turnos consecutivos del mismo rol (vLLM rechaza historiales que no
  alternan, y un turno fallido deja dos preguntas seguidas),
- system prompt controlado por ``LLM_SYSTEM_MODE``: como mensaje ``system``
  (Qwen/llama.cpp) o dentro del primer mensaje del usuario (Gemma, que no
  soporta el rol ``system``).

El system prompt vive en ``prompts/system_prompt.md`` (versionado). Se puede
apuntar a otro archivo con ``SYSTEM_PROMPT_FILE``, y la variable
``SYSTEM_PROMPT`` (si no está vacía) tiene prioridad sobre el archivo. Ver
``load_system_prompt``.

No hay checkpointer: el historial lo aporta la base en cada request, así que la
conversación sobrevive a reinicios y las respuestas de guarda también entran en
el contexto.
"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Iterable, Literal

from langchain_core.messages import AIMessage, BaseMessage, HumanMessage, SystemMessage

from .logger import logger

SystemMode = Literal["system", "first_user"]

BACKEND_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SYSTEM_PROMPT_FILE = BACKEND_ROOT / "prompts" / "system_prompt.md"

# (ruta, mtime) -> texto. Se relee solo si el archivo cambió, así un ajuste del
# prompt se toma en la consulta siguiente sin reiniciar el backend.
_prompt_cache: dict[str, tuple[float, str]] = {}
# Última fuente informada en el log, para no repetir el aviso en cada consulta.
_last_source: str | None = None

_USER_ROLES = frozenset({"user", "human"})
_ASSISTANT_ROLES = frozenset({"assistant", "ai"})


def build_llm_messages(
    history: Iterable[dict] | None,
    *,
    system_prompt: str | None = None,
    mode: str | None = None,
    max_turns: int | None = None,
) -> list[BaseMessage]:
    """Devuelve los mensajes listos para el agente.

    ``history`` es ``conversation.messages["messages"]``: incluye el mensaje
    actual del usuario como último elemento.
    """
    if system_prompt is None:
        system_prompt = load_system_prompt()
    if mode is None:
        mode = os.getenv("LLM_SYSTEM_MODE", "system")
    if max_turns is None:
        max_turns = _env_int("LLM_HISTORY_MAX_TURNS", 0)

    messages = _sanitize(history or [])
    messages = _apply_window(messages, max_turns)

    if not messages:
        # Sin historial no hay nada que preguntar; el endpoint ya valida que
        # haya al menos un mensaje, así que este caso es defensivo.
        return []

    system_prompt = system_prompt.strip()
    if not system_prompt:
        return messages

    if str(mode).strip().lower() == "first_user":
        first = messages[0]
        messages[0] = HumanMessage(
            content=f"{system_prompt}\n\n{first.content}",
            additional_kwargs=first.additional_kwargs,
        )
        return messages

    return [SystemMessage(content=system_prompt), *messages]


def load_system_prompt() -> str:
    """Devuelve el system prompt vigente.

    Orden de prioridad:

    1. ``SYSTEM_PROMPT`` si está definida y no está vacía (compatibilidad con
       los ``.env`` que traen el prompt en una sola línea);
    2. el archivo de ``SYSTEM_PROMPT_FILE`` (relativo a ``euler-backend/`` si no
       es absoluto), por defecto ``prompts/system_prompt.md``.

    Si el archivo no existe o no se puede leer, se loguea el error y se sigue
    sin system prompt: el chat responde igual, aunque sin las reglas.
    """
    from_env = (os.getenv("SYSTEM_PROMPT") or "").strip()
    if from_env:
        _log_source("la variable SYSTEM_PROMPT (tiene prioridad sobre el archivo)")
        return from_env

    raw_path = (os.getenv("SYSTEM_PROMPT_FILE") or "").strip()
    path = Path(raw_path).expanduser() if raw_path else DEFAULT_SYSTEM_PROMPT_FILE
    if not path.is_absolute():
        path = BACKEND_ROOT / path

    try:
        mtime = path.stat().st_mtime
        cached = _prompt_cache.get(str(path))
        if cached and cached[0] == mtime:
            return cached[1]
        text = path.read_text(encoding="utf-8").strip()
    except OSError as error:
        _log_source(f"ninguna: no se pudo leer {path} ({error})", error=True)
        return ""

    _prompt_cache[str(path)] = (mtime, text)
    _log_source(f"el archivo {path}")
    return text


def _log_source(source: str, *, error: bool = False) -> None:
    global _last_source
    if source == _last_source:
        return
    _last_source = source
    if error:
        logger.error(f"System prompt: {source}")
    else:
        logger.info(f"System prompt tomado de {source}")


def _env_int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default


def _sanitize(history: Iterable[dict]) -> list[BaseMessage]:
    """Normaliza roles y garantiza la alternancia user/assistant."""
    messages: list[BaseMessage] = []

    for item in history:
        if not isinstance(item, dict):
            continue

        role = str(item.get("role", "")).strip().lower()
        content = item.get("content")
        if not isinstance(content, str) or not content.strip():
            continue

        if role in _USER_ROLES:
            _append_user(messages, content)
        elif role in _ASSISTANT_ROLES:
            _append_assistant(messages, content)

    # Un historial no puede empezar con una respuesta del asistente.
    while messages and isinstance(messages[0], AIMessage):
        messages.pop(0)

    return messages


def _append_user(messages: list[BaseMessage], content: str) -> None:
    if messages and isinstance(messages[-1], HumanMessage):
        # Dos preguntas seguidas: pasó un turno que falló sin guardar respuesta.
        messages[-1] = HumanMessage(content=f"{messages[-1].content}\n\n{content}")
        return
    messages.append(HumanMessage(content=content))


def _append_assistant(messages: list[BaseMessage], content: str) -> None:
    if messages and isinstance(messages[-1], AIMessage):
        # Solo interesa la última respuesta; las anteriores no aportan y
        # romperían la alternancia.
        messages[-1] = AIMessage(content=content)
        return
    if not messages:
        # Respuesta huérfana al principio del historial: se descarta.
        return
    messages.append(AIMessage(content=content))


def _apply_window(messages: list[BaseMessage], max_turns: int) -> list[BaseMessage]:
    """Conserva los últimos ``max_turns`` turnos de usuario. ``0`` = sin límite."""
    if max_turns <= 0 or not messages:
        return messages

    user_indexes = [
        index for index, message in enumerate(messages) if isinstance(message, HumanMessage)
    ]
    if len(user_indexes) <= max_turns:
        return messages

    # Cortar en el inicio del turno N-ésimo desde el final mantiene la
    # alternancia y deja siempre la pregunta actual.
    return messages[user_indexes[-max_turns]:]
