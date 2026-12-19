from models.tools._urls import url_segura


def test_spaces_and_accents_are_encoded():
    url = (
        "https://www.ing.unlpam.edu.ar/media/uploads/carreras/Ingeniería en Sistemas/"
        "planesDeEstudio/2015/2018-12-05_095235.4559994_7_2017_213.pdf"
    )
    assert url_segura(url) == (
        "https://www.ing.unlpam.edu.ar/media/uploads/carreras/Ingenier%C3%ADa%20en%20Sistemas/"
        "planesDeEstudio/2015/2018-12-05_095235.4559994_7_2017_213.pdf"
    )


def test_valid_urls_are_unchanged():
    for url in (
        "https://www.ing.unlpam.edu.ar/novedades/123/?a=1&b=dos#seccion",
        "https://x.com/ya%20codificada.pdf",
        "https://x.com/(parentesis)/~user",
    ):
        assert url_segura(url) == url


def test_empty_and_none():
    assert url_segura(None) == ""
    assert url_segura("  ") == ""
