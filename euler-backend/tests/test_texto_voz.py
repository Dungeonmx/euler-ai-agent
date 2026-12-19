from models.texto_voz import texto_para_voz


def test_plain_text_is_unchanged():
    texto = "Hola, soy Euler, el asistente virtual de la Facultad de Ingeniería. ¿En qué puedo ayudarte?"
    assert texto_para_voz(texto) == texto


def test_removes_bold_italic_and_code_marks():
    assert (
        texto_para_voz("La carrera dura **5 años** *(plan 2017)* y usa `SIU`.")
        == "La carrera dura 5 años (plan 2017) y usa SIU."
    )


def test_links_keep_only_the_anchor_text():
    texto = "Podés ver el [Plan de estudios (PDF)](https://www.ing.unlpam.edu.ar/a%20b.pdf) completo."
    assert texto_para_voz(texto) == "Podés ver el Plan de estudios (PDF) completo."


def test_bare_urls_are_not_read_aloud():
    assert texto_para_voz("Más info en https://www.ing.unlpam.edu.ar.") == "Más info en."


def test_headings_and_lists_become_sentences():
    texto = "## Requisitos\n\n- Título secundario\n- DNI\n\n1. Completá el formulario\n2. Presentá la documentación"
    assert texto_para_voz(texto) == (
        "Requisitos. Título secundario. DNI. Completá el formulario. Presentá la documentación."
    )


def test_tables_are_read_row_by_row_without_separator():
    texto = "| Carrera | Duración |\n|---|:---:|\n| **Sistemas** | 5 años |"
    assert texto_para_voz(texto) == "Carrera, Duración. Sistemas, 5 años."


def test_existing_punctuation_is_not_doubled():
    assert texto_para_voz("- ¿Tenés dudas?\n- Escribinos:") == "¿Tenés dudas? Escribinos:"


def test_horizontal_rules_quotes_and_fences_are_dropped():
    texto = "> **Importante:** la inscripción cierra el viernes.\n\n---\n\n```\nnada\n```"
    assert texto_para_voz(texto) == "Importante: la inscripción cierra el viernes. nada"


def test_snake_case_words_keep_underscores():
    assert texto_para_voz("El archivo plan_2017_final.pdf") == "El archivo plan_2017_final.pdf"


def test_empty_text():
    assert texto_para_voz("") == ""
    assert texto_para_voz("https://x.com") == ""
