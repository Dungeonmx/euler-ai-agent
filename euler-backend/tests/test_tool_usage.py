"""Registro de herramientas que se guarda en el mensaje del asistente.

No usa DB ni LLM real: el agente de los tests de integracion corre con un
modelo falso que pide herramientas de mentira.
"""

import asyncio
import json

from langchain.agents import create_agent
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_core.tools import ToolException, tool

from services import chat as chat_service
from guards.service import check, decorate_user_message
from services.tool_usage import ToolUsageRecorder, hubo_fallas, tools_from_messages


# ---------------------------------------------------------------- recorder


def test_recorder_pairs_results_by_id_even_out_of_order():
    rec = ToolUsageRecorder()
    rec.called(id="c1", name="buscar", input={"consulta": "a"}, step=1, at="t0")
    rec.called(id="c2", name="buscar", input={"consulta": "b"}, step=1, at="t0")

    rec.finished(id="c2", name="buscar", status="error", at="t2")
    rec.finished(id="c1", name="buscar", status="success", at="t3")

    first, second = rec.records()
    assert (first["id"], first["status"], first["finished_at"]) == ("c1", "success", "t3")
    assert (second["id"], second["status"], second["finished_at"]) == ("c2", "error", "t2")
    assert first["input"] == {"consulta": "a"}
    assert first["step"] == second["step"] == 1
    assert first["started_at"] == "t0"


def test_recorder_without_id_closes_first_running_with_that_name():
    rec = ToolUsageRecorder()
    rec.called(id=None, name="leer", input={}, step=1, at=None)
    rec.called(id=None, name="buscar", input={}, step=1, at=None)

    rec.finished(id=None, name="buscar", status="success", at="t1")

    leer, buscar = rec.records()
    assert buscar["status"] == "success"
    assert leer["status"] == "interrupted"


def test_recorder_marks_unfinished_tools_as_interrupted():
    rec = ToolUsageRecorder()
    rec.called(id="c1", name="buscar", input={}, step=1, at="t0")

    (tool,) = rec.records()
    assert tool["status"] == "interrupted"
    assert tool["finished_at"] is None


def test_recorder_ignores_results_without_a_matching_call():
    rec = ToolUsageRecorder()
    rec.finished(id="nadie", name="nada", status="success", at="t1")
    assert rec.records() == []


def test_recorder_records_are_copies():
    rec = ToolUsageRecorder()
    rec.called(id="c1", name="buscar", input={}, step=1, at="t0")
    rec.records()[0]["status"] = "cambiado"
    assert rec.records()[0]["status"] == "interrupted"


def test_tools_from_messages_counts_steps_and_has_no_times():
    messages = [
        AIMessage(content="", tool_calls=[
            {"name": "buscar", "args": {"consulta": "a"}, "id": "c1"},
            {"name": "carreras", "args": {}, "id": "c2"},
        ]),
        ToolMessage(content="ok", tool_call_id="c1", name="buscar"),
        ToolMessage(content="fallo", tool_call_id="c2", name="carreras", status="error"),
        AIMessage(content="", tool_calls=[{"name": "leer", "args": {"ruta": "x"}, "id": "c3"}]),
        ToolMessage(content="ok", tool_call_id="c3", name="leer"),
        AIMessage(content="Respuesta final"),
    ]

    tools = tools_from_messages(messages)

    assert [(t["id"], t["step"], t["status"]) for t in tools] == [
        ("c1", 1, "success"),
        ("c2", 1, "error"),
        ("c3", 2, "success"),
    ]
    assert all(t["started_at"] is None and t["finished_at"] is None for t in tools)


# ------------------------------------------------------------ hubo_fallas


def test_hubo_fallas_con_error_o_interrumpida():
    assert hubo_fallas([{"status": "success"}, {"status": "error"}])
    assert hubo_fallas([{"status": "interrupted"}])


def test_hubo_fallas_sin_fallas():
    assert not hubo_fallas([{"status": "success"}, {"status": "success"}])
    assert not hubo_fallas([])  # contesto sin usar herramientas


def test_respuesta_con_tool_fallida_no_se_reutiliza():
    """De punta a punta: el `cacheable` que se guarda decide la cache."""
    tools = [{"id": "c1", "name": "get_carreras", "status": "error"}]
    respuesta = chat_service.assistant_message(
        "No pude consultar las carreras ahora.",
        None,
        source="llm",
        cacheable=not hubo_fallas(tools),
        tools=tools,
    )
    assert respuesta["cacheable"] is False

    historial = [
        decorate_user_message({"role": "user", "content": "¿Qué carreras hay?"}),
        respuesta,
    ]
    # La misma pregunta otra vez va al LLM (y vuelve a consultar la base).
    assert check("que carreras hay", historial).action == "allow"


# ------------------------------------------------------- assistant_message


def test_assistant_message_keeps_tools_only_for_llm_answers():
    tools = [{"id": "c1", "name": "buscar", "status": "success"}]

    llm = chat_service.assistant_message("Hola", None, source="llm", cacheable=True, tools=tools)
    assert llm["tools"] == tools

    sin_tools = chat_service.assistant_message("Hola", None, source="llm", cacheable=True, tools=[])
    assert sin_tools["tools"] == []

    cache = chat_service.assistant_message("Hola", None, source="cache", cacheable=True, tools=tools)
    assert "tools" not in cache

    viejo = chat_service.assistant_message("Hola", None, source="llm", cacheable=True)
    assert "tools" not in viejo


# --------------------------------------------- agente real con modelo falso


@tool
def buscar(consulta: str) -> str:
    """Busca algo."""
    return f"resultado de {consulta}"


@tool
def romper(motivo: str) -> str:
    """Siempre falla.

    Con ``ToolException`` + ``handle_tool_error`` la tool devuelve un
    ``ToolMessage`` con ``status="error"``. Una excepcion comun, en cambio,
    corta el agente entero (comportamiento por defecto de LangChain v1).
    """
    raise ToolException(motivo)


romper.handle_tool_error = True


class _FakeToolModel(GenericFakeChatModel):
    # El modelo falso no sabe transmitir por tokens un mensaje que solo trae
    # tool_calls ("No generations found in stream"): que conteste entero.
    disable_streaming: bool = True

    def bind_tools(self, tools, **kwargs):
        return self


def _respuestas():
    return iter([
        AIMessage(content="", tool_calls=[
            {"name": "buscar", "args": {"consulta": "edad"}, "id": "c1"},
            {"name": "romper", "args": {"motivo": "x"}, "id": "c2"},
        ]),
        AIMessage(content="", tool_calls=[{"name": "buscar", "args": {"consulta": "otra"}, "id": "c3"}]),
        AIMessage(content="Listo."),
    ])


def _agente_falso(monkeypatch):
    for clave, valor in {
        "LLM_MODEL": "falso",
        "LLM_TEMPERATURE": "0",
        "LLM_BASE_URL": "http://127.0.0.1:9",
        "LLM_API_KEY": "x",
    }.items():
        monkeypatch.setenv(clave, valor)
    from models import agent as agent_module

    monkeypatch.setattr(agent_module, "synthesize_text", lambda *a, **k: None)
    agente = agent_module.Agent()
    agente.agent_executor = create_agent(
        _FakeToolModel(messages=_respuestas()), tools=[buscar, romper]
    )
    agente._config = lambda conversation_id: {}
    return agente


def test_stream_events_carry_ids_steps_and_status(monkeypatch):
    agente = _agente_falso(monkeypatch)

    async def recolectar():
        return [
            (tipo, datos, raw)
            async for tipo, datos, raw in agente.event_generator([HumanMessage(content="hola")])
        ]

    eventos = asyncio.run(recolectar())

    llamadas = [d for t, d, _ in eventos if t == "tool_call"]
    assert [(d["id"], d["name"], d["step"]) for d in llamadas] == [
        ("c1", "buscar", 1),
        ("c2", "romper", 1),
        ("c3", "buscar", 2),
    ]

    salidas = {d["id"]: d["status"] for t, d, _ in eventos if t == "tool_output"}
    assert salidas == {"c1": "success", "c2": "error", "c3": "success"}

    # Al cliente le llega JSON con el id, sin el resultado de la herramienta.
    raw_salida = next(r for t, _, r in eventos if t == "tool_output")
    payload = json.loads(raw_salida.split("data: ", 1)[1])
    assert set(payload) == {"id", "tool_name", "status"}


def test_invoke_output_after_input_has_only_this_turn(monkeypatch):
    """`/chat` corta el estado del agente en `len(messages)`: lo de antes es el historial."""
    agente = _agente_falso(monkeypatch)
    historial = [
        HumanMessage(content="pregunta vieja"),
        AIMessage(content="respuesta vieja"),
        HumanMessage(content="hola"),
    ]

    resultado = agente.invoke(historial)
    tools = tools_from_messages(resultado["messages"][len(historial):])

    assert [(t["id"], t["step"], t["status"]) for t in tools] == [
        ("c1", 1, "success"),
        ("c2", 1, "error"),
        ("c3", 2, "success"),
    ]
    assert resultado["messages"][-1].content == "Listo."
