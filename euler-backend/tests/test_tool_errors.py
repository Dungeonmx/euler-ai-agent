"""Las tools reportan sus fallas como error (``status="error"``), no como resultado.

Se invocan con el formato de ``ToolCall``, igual que lo hace el agente: así
devuelven un ``ToolMessage`` con su ``status``. Sin DB ni LLM: las consultas se
reemplazan con monkeypatch.
"""

import pytest

from models.tools import (
    buscar_base_conocimiento,
    get_carreras,
    get_recent_news,
    leer_pagina_base_conocimiento,
    listar_base_conocimiento,
)
from models.tools import careers, faculty_news
from models.tools import knowledge_base as kb_tools

KB_TOOLS = [
    (buscar_base_conocimiento, {"consulta": "x"}),
    (leer_pagina_base_conocimiento, {"ruta": "index"}),
    (listar_base_conocimiento, {}),
]


def _llamar(tool, args):
    return tool.invoke({"name": tool.name, "args": args, "id": "c1", "type": "tool_call"})


def _romper(*args, **kwargs):
    raise RuntimeError("se cayó la base")


@pytest.mark.parametrize("tool,args", KB_TOOLS)
def test_kb_no_disponible_es_error(monkeypatch, tool, args):
    monkeypatch.setattr(kb_tools, "get_knowledge_base", lambda: None)

    msg = _llamar(tool, args)

    assert msg.status == "error"
    assert "no está disponible" in msg.content
    assert msg.tool_call_id == "c1"


@pytest.mark.parametrize(
    "tool,args,funcion",
    [
        (buscar_base_conocimiento, {"consulta": "x"}, "formatear_busqueda"),
        (leer_pagina_base_conocimiento, {"ruta": "index"}, "leer"),
        (listar_base_conocimiento, {}, "listar"),
    ],
)
def test_kb_falla_inesperada_es_error_con_texto_amable(monkeypatch, tool, args, funcion):
    monkeypatch.setattr(kb_tools, "get_knowledge_base", lambda: object())
    monkeypatch.setattr(kb_tools, funcion, _romper)

    msg = _llamar(tool, args)

    assert msg.status == "error"
    assert msg.content == kb_tools._ERROR
    # El detalle tecnico va al log, no al LLM.
    assert "se cayó la base" not in msg.content


def test_kb_resultado_normal_es_success(monkeypatch):
    monkeypatch.setattr(kb_tools, "get_knowledge_base", lambda: object())
    monkeypatch.setattr(kb_tools, "formatear_busqueda", lambda kb, q, limite: "Sin resultados.")

    msg = _llamar(buscar_base_conocimiento, {"consulta": "nada"})

    assert msg.status == "success"
    assert msg.content == "Sin resultados."


@pytest.mark.parametrize("args", [{}, {"carrera": "sistemas"}])
def test_carreras_falla_es_error(monkeypatch, args):
    monkeypatch.setattr(careers, "fetch_all_careers", _romper)
    monkeypatch.setattr(careers, "search_careers", _romper)

    msg = _llamar(get_carreras, args)

    assert msg.status == "error"
    assert "No se pudo consultar la información de carreras" in msg.content


def test_carreras_sin_coincidencias_no_es_error(monkeypatch):
    monkeypatch.setattr(careers, "search_careers", lambda term: [])
    monkeypatch.setattr(careers, "fetch_all_careers", lambda: [])

    msg = _llamar(get_carreras, {"carrera": "astronomia"})

    assert msg.status == "success"
    assert "No encontré ninguna carrera" in msg.content


def test_novedades_falla_es_error(monkeypatch):
    monkeypatch.setattr(faculty_news, "fetch_faculty_news", _romper)

    msg = _llamar(get_recent_news, {"cantidad": 3})

    assert msg.status == "error"
    assert msg.content == faculty_news._ERROR


def test_novedades_vacias_no_es_error(monkeypatch):
    monkeypatch.setattr(faculty_news, "fetch_faculty_news", lambda n: [])

    msg = _llamar(get_recent_news, {"cantidad": 3})

    assert msg.status == "success"
    assert "No hay novedades" in msg.content


def test_invocacion_directa_sigue_devolviendo_el_texto(monkeypatch):
    """Fuera del agente (`tool.invoke(args)`) la falla vuelve como texto, sin excepcion."""
    monkeypatch.setattr(kb_tools, "get_knowledge_base", lambda: None)
    assert "no está disponible" in buscar_base_conocimiento.invoke({"consulta": "x"})
