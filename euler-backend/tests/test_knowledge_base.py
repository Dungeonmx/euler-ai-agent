"""Tests de la base de conocimiento (servicio y tools).

Usan una base de prueba en ``tmp_path``; no dependen de la base real.
"""

from pathlib import Path

import pytest

from services import knowledge_base as kbmod
from services.knowledge_base import (
    buscar,
    cargar,
    formatear_busqueda,
    leer,
    leer_front_matter,
    listar,
    normalizar,
    resolver_ruta,
)


def _md(path: Path, front: str, body: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"---\n{front}\n---\n\n{body}", encoding="utf-8")


@pytest.fixture
def base_dir(tmp_path: Path) -> Path:
    base = tmp_path / "base"
    _md(
        base / "index.md",
        'titulo: "Facultad de Ingeniería"\ncategoria: "Portada"',
        "Bienvenidos. Ver [Trámites](04-estudiantes/tramites-academicos.md).\n",
    )
    _md(
        base / "04-estudiantes" / "index.md",
        'titulo: "Estudiantes"\ncategoria: "Estudiantes"',
        "Sección de estudiantes.\n",
    )
    _md(
        base / "04-estudiantes" / "tramites-academicos.md",
        'titulo: "Trámites académicos"\ncategoria: "Estudiantes"\norden: 3\n'
        "fuente:\n"
        '  - "https://www.ing.unlpam.edu.ar/tramites"\n'
        "extraido: 2026-12-14",
        "Información de trámites.\n\n"
        "## Reinscripción\n\nTodos los años hay que reinscribirse en el SIU-Guaraní.\n\n"
        "## Equivalencias\n\nLas equivalencias internas se piden al terminar los turnos.\n"
        "Ver [la portada](../index.md) y [el sitio](https://www.ing.unlpam.edu.ar).\n\n"
        "### Equivalencias externas\n\nPara materias de otra institución.\n\n"
        "## Licencias\n\nLicencias estudiantiles por maternidad.\n",
    )
    _md(
        base / "02-oferta-academica" / "carreras" / "sistemas" / "materias" / "base-de-datos-i.md",
        'titulo: "Base de Datos I (Ingeniería en Sistemas, plan 2023)"\n'
        'resumen: "Tercer Año, Primer Cuatrimestre. 96 h."\n'
        'categoria: "Asignaturas"\n'
        'etiquetas: ["asignatura", "Ingeniería en Sistemas", "plan 2023"]',
        "| Dato | Valor |\n|---|---|\n"
        "| Correlativas | [Programación](programacion.md) |\n\n"
        "## Contenidos mínimos\n\n- Modelo relacional.\n- SQL.\n\n"
        "## Docentes\n\n- [Pérez](../../../../05-docentes/planta.md#perez) — Prof.\n",
    )
    _md(
        base / "02-oferta-academica" / "carreras" / "sistemas" / "materias" / "programacion.md",
        'titulo: "Programación (Ingeniería en Sistemas, plan 2023)"\n'
        'categoria: "Asignaturas"',
        "Primera materia de programación.\n",
    )
    _md(
        base / "01-institucional" / "acta-larga.md",
        'titulo: "Reunión del Consejo Directivo"\ncategoria: "Consejo Directivo"',
        "## Temario\n\n"
        + "\n".join(f"Punto {i}: asunto administrativo de rutina." for i in range(400))
        + "\nPunto final: se aprueba el reglamento de becas.\n",
    )
    (base / "notas.txt").write_text("no es markdown", encoding="utf-8")
    return base


@pytest.fixture
def kb(base_dir: Path):
    return cargar(base_dir)


@pytest.fixture
def env_base(base_dir: Path, monkeypatch):
    monkeypatch.setenv("KNOWLEDGE_BASE_DIR", str(base_dir))
    kbmod.reset_cache()
    yield base_dir
    kbmod.reset_cache()


# --- Parseo ----------------------------------------------------------------


def test_front_matter_parsea_tipos():
    meta, cuerpo = leer_front_matter(
        "---\n"
        'titulo: "Hola: mundo"\n'
        "orden: 3\n"
        'etiquetas: ["a", "b"]\n'
        "fuente:\n"
        '  - "https://x/1"\n'
        '  - "https://x/2"\n'
        "extraido: 2026-12-14\n"
        "---\n"
        "Cuerpo"
    )
    assert meta["titulo"] == "Hola: mundo"
    assert meta["orden"] == 3
    assert meta["etiquetas"] == ["a", "b"]
    assert meta["fuente"] == ["https://x/1", "https://x/2"]
    assert meta["extraido"] == "2026-12-14"
    assert cuerpo == "Cuerpo"


def test_front_matter_ausente():
    assert leer_front_matter("Solo texto") == ({}, "Solo texto")


def test_normalizar_conserva_largo():
    texto = "Inscripción — Año «2026» ñandú"
    normalizado = normalizar(texto)
    assert len(normalizado) == len(texto)
    assert normalizado.startswith("inscripcion")
    assert "ano" in normalizado and "nandu" in normalizado


def test_cargar_ignora_no_markdown_y_arma_carpetas(kb):
    assert "notas" not in kb.paginas
    assert "04-estudiantes/tramites-academicos" in kb.paginas
    assert kb.carpetas["04-estudiantes"] == "Estudiantes"
    # Sin index.md se embellece el nombre de la carpeta
    assert kb.carpetas["02-oferta-academica"] == "Oferta academica"
    pagina = kb.paginas["04-estudiantes/tramites-academicos"]
    assert pagina.orden == 3
    assert pagina.fuentes == ["https://www.ing.unlpam.edu.ar/tramites"]


# --- Búsqueda --------------------------------------------------------------


def test_buscar_ignora_tildes_y_mayusculas(kb):
    resultados, total, parcial = buscar(kb, "TRAMITES ACADEMICOS")
    assert resultados[0].pagina.ruta == "04-estudiantes/tramites-academicos"
    assert not parcial
    assert total >= 1


def test_buscar_prioriza_titulo(kb):
    resultados, _, _ = buscar(kb, "base de datos")
    assert resultados[0].pagina.ruta.endswith("materias/base-de-datos-i")


def test_buscar_plural_encuentra_singular(kb):
    resultados, _, _ = buscar(kb, "licencias")
    assert resultados[0].pagina.ruta == "04-estudiantes/tramites-academicos"


def test_buscar_acta_larga_no_gana_a_pagina_especifica(kb):
    # "becas" aparece una vez al final del acta larga y en ningún otro lado:
    # igual se encuentra.
    resultados, _, _ = buscar(kb, "reglamento de becas")
    assert resultados[0].pagina.ruta == "01-institucional/acta-larga"
    # Pero una consulta que coincide con una página corta la pone primero.
    resultados, _, _ = buscar(kb, "equivalencias")
    assert resultados[0].pagina.ruta == "04-estudiantes/tramites-academicos"


def test_buscar_relaja_a_la_mitad_de_los_terminos(kb):
    # "astronomia" no está en ninguna página: sin relajar no habría resultados.
    resultados, _, parcial = buscar(kb, "equivalencias astronomia")
    assert parcial
    assert resultados[0].pagina.ruta == "04-estudiantes/tramites-academicos"


def test_buscar_sin_terminos_utiles(kb):
    assert buscar(kb, "¿?") == ([], 0, False)


def test_buscar_fragmento_con_tildes(kb):
    resultados, _, _ = buscar(kb, "reinscripcion")
    assert "SIU-Guaraní" in resultados[0].fragmento


def test_formatear_busqueda_sin_resultados(kb):
    texto = formatear_busqueda(kb, "astronomia")
    assert "No encontré" in texto


def test_formatear_busqueda_incluye_rutas(kb):
    texto = formatear_busqueda(kb, "base de datos", limite=1)
    assert "ruta: 02-oferta-academica/carreras/sistemas/materias/base-de-datos-i" in texto
    assert "Tercer Año" in texto


# --- Lectura ---------------------------------------------------------------


@pytest.mark.parametrize(
    "entrada",
    [
        "04-estudiantes/tramites-academicos",
        "04-estudiantes/tramites-academicos.md",
        "/04-estudiantes/tramites-academicos",
        "base/04-estudiantes/tramites-academicos.md",
        "04-estudiantes/tramites-academicos#equivalencias",
    ],
)
def test_resolver_ruta_variantes(kb, entrada):
    assert resolver_ruta(kb, entrada) == "04-estudiantes/tramites-academicos"


def test_resolver_ruta_carpeta_y_raiz(kb):
    assert resolver_ruta(kb, "04-estudiantes") == "04-estudiantes/index"
    assert resolver_ruta(kb, "") == "index"


@pytest.mark.parametrize("entrada", ["../../etc/passwd", "../base/index", "no-existe"])
def test_resolver_ruta_rechaza_fuera_del_indice(kb, entrada):
    assert resolver_ruta(kb, entrada) is None


def test_leer_inexistente_no_toca_disco(kb):
    texto = leer(kb, "../../etc/passwd")
    assert texto.startswith("No existe la página")
    assert "root:" not in texto


def test_leer_reescribe_enlaces_y_agrega_fuente(kb):
    texto = leer(kb, "04-estudiantes/tramites-academicos")
    assert texto.startswith("# Trámites académicos")
    # Enlace interno: queda el texto y la ruta se lista aparte
    assert "Ver la portada y" in texto
    assert "../index.md" not in texto
    assert "- Facultad de Ingeniería → ruta: index" in texto
    # Enlace externo: se conserva
    assert "[el sitio](https://www.ing.unlpam.edu.ar)" in texto
    assert "Fuente: https://www.ing.unlpam.edu.ar/tramites" in texto


def test_leer_enlace_con_ancla_y_destino_inexistente(kb):
    texto = leer(kb, "02-oferta-academica/carreras/sistemas/materias/base-de-datos-i")
    assert "Programación (Ingeniería en Sistemas, plan 2023) → ruta: " in texto
    # planta.md no existe en la base: queda solo el texto
    assert "Pérez — Prof." in texto
    assert "05-docentes/planta" not in texto


def test_leer_seccion_incluye_subsecciones(kb):
    texto = leer(kb, "04-estudiantes/tramites-academicos", seccion="equivalencias")
    assert "Sección: Equivalencias" in texto
    assert "internas" in texto
    assert "Equivalencias externas" in texto
    assert "Licencias estudiantiles" not in texto
    assert "Reinscripción" not in texto.split("Sección:")[1]


def test_leer_seccion_por_texto(kb):
    texto = leer(kb, "01-institucional/acta-larga", seccion="reglamento de becas", maximo=1000)
    assert "se aprueba el reglamento de becas" in texto
    assert "No hay una sección llamada" in texto


def test_leer_seccion_inexistente_lista_disponibles(kb):
    texto = leer(kb, "04-estudiantes/tramites-academicos", seccion="astronomia")
    assert "no tiene una sección" in texto
    assert "Reinscripción" in texto and "Licencias" in texto


def test_leer_recorta_en_partes(kb):
    primera = leer(kb, "01-institucional/acta-larga", maximo=1000)
    assert "Parte 1 de " in primera
    assert "pedí parte=2" in primera
    assert "Secciones: Temario" in primera
    total = int(primera.split("Parte 1 de ")[1].split(".")[0])
    assert total > 5

    segunda = leer(kb, "01-institucional/acta-larga", parte=2, maximo=1000)
    assert "Parte 2 de " in segunda
    cuerpo = segunda.split("\n\n", 1)[1]
    assert len(cuerpo) <= 1200

    ultima = leer(kb, "01-institucional/acta-larga", parte=total, maximo=1000)
    assert "reglamento de becas" in ultima
    assert "pedí parte=" not in ultima


def test_leer_parte_fuera_de_rango(kb):
    texto = leer(kb, "04-estudiantes/tramites-academicos", parte=9)
    assert "tiene 1 parte(s)" in texto


def test_leer_linea_gigante_se_parte(kb):
    partes = kbmod._partir("palabra " * 1000, 500)
    assert len(partes) > 1
    assert all(len(p) <= 500 for p in partes)


# --- Navegación ------------------------------------------------------------


def test_listar_raiz(kb):
    texto = listar(kb)
    assert "[carpeta] Estudiantes → carpeta: 04-estudiantes (2 páginas)" in texto
    assert "Portada de la carpeta → ruta: index" in texto


def test_listar_subcarpeta_con_resumen(kb):
    texto = listar(kb, "02-oferta-academica/carreras/sistemas/materias/")
    assert "Base de Datos I" in texto
    assert "Tercer Año, Primer Cuatrimestre" in texto


def test_listar_pagina_o_inexistente(kb):
    assert "es una página" in listar(kb, "04-estudiantes/tramites-academicos")
    assert "No existe la carpeta" in listar(kb, "../../etc")


# --- Tools y configuración -------------------------------------------------


def test_tools_sin_configuracion(monkeypatch):
    from models.tools import (
        buscar_base_conocimiento,
        leer_pagina_base_conocimiento,
        listar_base_conocimiento,
    )

    monkeypatch.delenv("KNOWLEDGE_BASE_DIR", raising=False)
    kbmod.reset_cache()
    try:
        for tool, args in (
            (buscar_base_conocimiento, {"consulta": "x"}),
            (leer_pagina_base_conocimiento, {"ruta": "index"}),
            (listar_base_conocimiento, {}),
        ):
            assert "no está disponible" in tool.invoke(args)
    finally:
        kbmod.reset_cache()


def test_tools_carpeta_inexistente(monkeypatch, tmp_path):
    from models.tools import buscar_base_conocimiento

    monkeypatch.setenv("KNOWLEDGE_BASE_DIR", str(tmp_path / "no-existe"))
    kbmod.reset_cache()
    try:
        assert "no está disponible" in buscar_base_conocimiento.invoke({"consulta": "x"})
    finally:
        kbmod.reset_cache()


def test_tools_con_base(env_base):
    from models.tools import (
        buscar_base_conocimiento,
        leer_pagina_base_conocimiento,
        listar_base_conocimiento,
    )

    busqueda = buscar_base_conocimiento.invoke({"consulta": "equivalencias", "cantidad": 50})
    assert "ruta: 04-estudiantes/tramites-academicos" in busqueda

    pagina = leer_pagina_base_conocimiento.invoke(
        {"ruta": "04-estudiantes/tramites-academicos", "seccion": "Licencias"}
    )
    assert "maternidad" in pagina

    assert "04-estudiantes" in listar_base_conocimiento.invoke({})


def test_tools_no_lanzan_excepciones(env_base, monkeypatch):
    from models.tools import buscar_base_conocimiento

    def explota(*_args, **_kwargs):
        raise RuntimeError("boom")

    monkeypatch.setattr(
        "models.tools.knowledge_base.formatear_busqueda", explota
    )
    assert "No se pudo consultar" in buscar_base_conocimiento.invoke({"consulta": "x"})


def test_cache_se_reusa(env_base):
    primera = kbmod.get_knowledge_base()
    assert primera is kbmod.get_knowledge_base()


def test_max_chars_env(monkeypatch):
    monkeypatch.setenv("KNOWLEDGE_BASE_MAX_CHARS", "10")
    assert kbmod.max_chars() == kbmod.MIN_MAX_CHARS
    monkeypatch.setenv("KNOWLEDGE_BASE_MAX_CHARS", "abc")
    assert kbmod.max_chars() == kbmod.DEFAULT_MAX_CHARS
