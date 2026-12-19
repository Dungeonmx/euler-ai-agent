"""Respuestas que el LLM corta a mitad del texto.

Pasó en producción: el servidor del LLM cortó la conexión a mitad del stream,
la excepción no traía mensaje y el log decía solo "Error en agent:". Además la
respuesta parcial quedaba guardada como si fuera válida.
"""

import asyncio
import json
import logging

from langchain_core.messages import AIMessageChunk, HumanMessage

from services import chat as chat_service


class _CorteSinMensaje(Exception):
    """Como ``httpx.ReadTimeout('')``: una falla de red con ``str(e) == ''``."""


class _EjecutorQueSeCorta:
    async def astream(self, *args, **kwargs):
        for token in ("La inscripción ", "tiene **3 etapas**", " y la"):
            yield {"type": "messages", "data": (AIMessageChunk(content=token), {})}
        raise _CorteSinMensaje()


def _agente(monkeypatch):
    for clave, valor in {
        "LLM_MODEL": "falso",
        "LLM_TEMPERATURE": "0",
        "LLM_BASE_URL": "http://127.0.0.1:9",
        "LLM_API_KEY": "x",
    }.items():
        monkeypatch.setenv(clave, valor)
    from models import agent as agent_module

    def no_sintetizar(*args, **kwargs):
        raise AssertionError("no hay que generar audio de una respuesta cortada")

    monkeypatch.setattr(agent_module, "synthesize_text", no_sintetizar)
    agente = agent_module.Agent()
    agente.agent_executor = _EjecutorQueSeCorta()
    agente._config = lambda conversation_id: {}
    return agente


def test_mid_stream_failure_sends_error_without_final_text(monkeypatch, caplog):
    agente = _agente(monkeypatch)

    async def recolectar():
        return [
            (tipo, datos, raw)
            async for tipo, datos, raw in agente.event_generator(
                [HumanMessage(content="hola")], conversation_id=106
            )
        ]

    with caplog.at_level(logging.ERROR, logger="euler"):
        eventos = asyncio.run(recolectar())
    tipos = [t for t, _, _ in eventos]

    assert tipos == ["text", "text", "text", "error", "done"]
    # Sin `final_text`: el cliente sabe que el texto quedó a medias.
    assert "final_text" not in tipos

    # El detalle nunca va vacío, aunque la excepción no traiga mensaje.
    error_raw = next(r for t, _, r in eventos if t == "error")
    assert json.loads(error_raw.split("data: ", 1)[1]) == {"detail": "_CorteSinMensaje"}


def test_mid_stream_failure_logs_exception_type(monkeypatch, caplog):
    agente = _agente(monkeypatch)

    async def consumir():
        async for _ in agente.event_generator([HumanMessage(content="hola")], conversation_id=106):
            pass

    from models.logger import logger

    logger.addHandler(caplog.handler)
    try:
        asyncio.run(consumir())
    finally:
        logger.removeHandler(caplog.handler)

    registro = next(r for r in caplog.records if "Error en agent" in r.getMessage())
    assert "_CorteSinMensaje" in registro.getMessage()
    assert "conv=106" in registro.getMessage()
    # `logger.exception` adjunta el traceback.
    assert registro.exc_info is not None


def test_incomplete_answers_are_marked():
    cortada = chat_service.assistant_message(
        "La inscripción tiene 3 etapas y la", None, source="llm", cacheable=False, tools=[], incompleta=True
    )
    assert cortada["incompleta"] is True
    assert cortada["cacheable"] is False

    completa = chat_service.assistant_message("Listo.", None, source="llm", cacheable=True, tools=[])
    assert "incompleta" not in completa
