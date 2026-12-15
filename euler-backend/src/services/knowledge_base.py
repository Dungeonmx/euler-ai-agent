"""Base de conocimiento de la Facultad de Ingeniería (UNLPam) en Markdown.

La base es una carpeta de archivos ``.md`` con front matter YAML (``titulo``,
``resumen``, ``categoria``, ``etiquetas``, ``fuente``…) generada fuera de este
repo (ver ``README.md`` de la base). Su ubicación se configura con
``KNOWLEDGE_BASE_DIR``.

Este módulo la carga una vez en memoria y ofrece tres operaciones, que usan las
tools de ``models/tools/knowledge_base.py``:

- ``buscar``: búsqueda de texto completo sin tildes ni mayúsculas, con ranking
  BM25 y bonus por título, encabezados y etiquetas.
- ``leer``: contenido de una página, recortado en partes para no inundar el
  contexto del LLM (hay actas del Consejo Directivo de 400 KB).
- ``listar``: navegación por carpetas.

Las rutas que manda el LLM solo se buscan en el índice ya cargado: nunca se
arma una ruta de disco a partir de ellas.

Solo usa la biblioteca estándar.
"""

from __future__ import annotations

import json
import math
import os
import posixpath
import re
import threading
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from models.logger import logger

DEFAULT_MAX_CHARS = 6000
MIN_MAX_CHARS = 500
MAX_RELATED = 25
MAX_LIST_ENTRIES = 80
_BM25_K1 = 1.2
_BM25_B = 0.75

_FM_RE = re.compile(r"^---\n(.*?)\n---\n", re.S)
_HEADING_RE = re.compile(r"^(#{1,6})[ \t]+(.+?)[ \t]*#*[ \t]*$", re.M)
_SEARCH_HEADING_RE = re.compile(r"^#{2,3} (.+)$", re.M)
_LINK_RE = re.compile(r'(!?)\[([^\]]*)\]\(([^)\s]+)(?:\s+"[^"]*")?\)')
_TERM_RE = re.compile(r"[a-z0-9]+")

_STOPWORDS = frozenset(
    {
        # Las de servidor.py
        "de", "la", "el", "en", "y", "a", "los", "las", "del", "que", "un", "una",
        "por", "con", "para", "al", "o", "se",
        # Palabras de pregunta frecuentes en consultas en lenguaje natural
        "cual", "cuales", "como", "cuando", "donde", "quien", "quienes", "es",
        "son", "hay", "sobre", "mi", "mis", "me", "lo", "le", "les", "su", "sus",
        "este", "esta", "esto", "the", "of", "and", "to", "in", "is", "what",
        # Verbos de intención que no describen el tema
        "hago", "hacer", "pedir", "puedo", "quiero", "necesito", "saber", "tengo",
        "debo",
    }
)


# ---------------------------------------------------------------------------
# Normalización y parseo (portado de herramientas/construir_indice.py)
# ---------------------------------------------------------------------------

_TRANSLATION: dict[int, str] = {}


def normalizar(texto: str | None) -> str:
    """Minúsculas y sin tildes, **conservando la longitud** del texto.

    Cada carácter se reemplaza por exactamente uno (``á``→``a``, ``ñ``→``n``,
    los que no tienen equivalente ASCII → espacio). Así una posición encontrada
    en el texto normalizado sirve para recortar el original.
    """
    if not texto:
        return ""
    for char in set(texto):
        code = ord(char)
        if code > 127 and code not in _TRANSLATION:
            ascii_ = (
                unicodedata.normalize("NFKD", char).encode("ascii", "ignore").decode()
            )
            _TRANSLATION[code] = ascii_[:1] if ascii_ else " "
    return texto.translate(_TRANSLATION).lower()


def leer_front_matter(texto: str) -> tuple[dict, str]:
    """Lee el subconjunto de YAML que usa la base (cadenas, listas y números)."""
    match = _FM_RE.match(texto)
    if not match:
        return {}, texto
    meta: dict = {}
    clave = None
    for linea in match.group(1).split("\n"):
        if linea.startswith("  - ") and clave:
            valor = linea[4:]
            meta.setdefault(clave, []).append(
                json.loads(valor) if valor.startswith('"') else valor
            )
            continue
        if ":" not in linea:
            continue
        k, v = linea.split(":", 1)
        k, v = k.strip(), v.strip()
        clave = k
        try:
            if not v:
                meta[k] = []
            elif v.startswith("[") or v.startswith('"'):
                meta[k] = json.loads(v)
            elif re.fullmatch(r"-?\d+", v):
                meta[k] = int(v)
            else:
                meta[k] = v
        except json.JSONDecodeError:
            meta[k] = v
    return meta, texto[match.end():]


def texto_plano(md: str) -> str:
    texto = re.sub(r"!\[[^\]]*\]\([^)]*\)", " ", md)
    texto = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", texto)
    texto = re.sub(r"<[^>]+>", " ", texto)
    texto = re.sub(r"[#*_>|`]+", " ", texto)
    texto = re.sub(r"-{3,}", " ", texto)
    return re.sub(r"\s+", " ", texto).strip()


def _como_lista(valor) -> list[str]:
    if isinstance(valor, list):
        return [str(v) for v in valor if str(v).strip()]
    if isinstance(valor, str) and valor.strip():
        return [valor]
    return []


# ---------------------------------------------------------------------------
# Modelo en memoria
# ---------------------------------------------------------------------------


@dataclass
class Pagina:
    ruta: str
    titulo: str
    resumen: str
    categoria: str
    etiquetas: list[str]
    fuentes: list[str]
    orden: int | None
    cuerpo: str
    # Campos normalizados para buscar (como ``TEXTOS`` en servidor.py)
    tn: str = ""
    palabras_titulo: tuple[str, ...] = ()
    h: str = ""
    e: str = ""
    pn: str = ""


@dataclass
class KnowledgeBase:
    directorio: Path
    paginas: dict[str, Pagina] = field(default_factory=dict)
    # Ruta de carpeta -> título (el de su index.md, o el nombre embellecido)
    carpetas: dict[str, str] = field(default_factory=dict)
    # Largo medio del texto normalizado, para la normalización de BM25
    largo_promedio: float = 0.0


@dataclass
class Resultado:
    pagina: Pagina
    puntos: float
    coincidencias: int
    fragmento: str


def cargar(directorio: Path) -> KnowledgeBase:
    """Lee todos los ``.md`` de ``directorio`` y arma el índice en memoria."""
    kb = KnowledgeBase(directorio=directorio)
    for carpeta, subcarpetas, archivos in os.walk(directorio):
        subcarpetas.sort()
        for nombre in sorted(archivos):
            if not nombre.endswith(".md"):
                continue
            absoluta = os.path.join(carpeta, nombre)
            relativa = os.path.relpath(absoluta, directorio).replace(os.sep, "/")
            ruta = relativa[:-3]
            try:
                with open(absoluta, encoding="utf-8") as archivo:
                    texto = archivo.read()
            except (OSError, UnicodeDecodeError) as error:
                logger.warning(f"Base de conocimiento: no se pudo leer {relativa}: {error}")
                continue

            meta, cuerpo = leer_front_matter(texto)
            titulo = str(meta.get("titulo") or ruta.rsplit("/", 1)[-1])
            etiquetas = _como_lista(meta.get("etiquetas"))
            orden = meta.get("orden")
            kb.paginas[ruta] = Pagina(
                ruta=ruta,
                titulo=titulo,
                resumen=str(meta.get("resumen") or ""),
                categoria=str(meta.get("categoria") or ""),
                etiquetas=etiquetas,
                fuentes=_como_lista(meta.get("fuente")),
                orden=orden if isinstance(orden, int) else None,
                cuerpo=cuerpo,
                tn=normalizar(titulo),
                palabras_titulo=tuple(_TERM_RE.findall(normalizar(titulo))),
                h=normalizar(" ".join(_SEARCH_HEADING_RE.findall(cuerpo))),
                e=normalizar(" ".join(etiquetas)),
                pn=normalizar(texto_plano(cuerpo)),
            )

    if kb.paginas:
        kb.largo_promedio = sum(len(p.pn) for p in kb.paginas.values()) / len(kb.paginas)

    for ruta in kb.paginas:
        partes = ruta.split("/")
        for i in range(1, len(partes)):
            carpeta = "/".join(partes[:i])
            if carpeta not in kb.carpetas:
                indice = kb.paginas.get(f"{carpeta}/index")
                kb.carpetas[carpeta] = (
                    indice.titulo
                    if indice
                    else re.sub(r"^\d+-", "", partes[i - 1]).replace("-", " ").capitalize()
                )
    return kb


# ---------------------------------------------------------------------------
# Carga perezosa y cacheada
# ---------------------------------------------------------------------------

_lock = threading.Lock()
_cache: KnowledgeBase | None = None
_cache_key: str | None = None
_warned_missing = False


def knowledge_base_dir() -> Path | None:
    raw = os.environ.get("KNOWLEDGE_BASE_DIR", "").strip().strip('"').strip("'")
    if not raw:
        return None
    return Path(raw).expanduser()


def max_chars() -> int:
    try:
        valor = int(os.environ.get("KNOWLEDGE_BASE_MAX_CHARS", DEFAULT_MAX_CHARS))
    except ValueError:
        valor = DEFAULT_MAX_CHARS
    return max(MIN_MAX_CHARS, valor)


def get_knowledge_base() -> KnowledgeBase | None:
    """Devuelve la base cargada, o ``None`` si no está configurada o no existe.

    La primera llamada lee los archivos (~1 s para la base completa); las
    siguientes usan la copia en memoria. Para tomar una base regenerada hay que
    reiniciar el backend.
    """
    global _cache, _cache_key, _warned_missing

    directorio = knowledge_base_dir()
    if directorio is None or not directorio.is_dir():
        if not _warned_missing:
            _warned_missing = True
            if directorio is None:
                logger.warning(
                    "KNOWLEDGE_BASE_DIR no está definido: las tools de la base de "
                    "conocimiento no tendrán datos."
                )
            else:
                logger.warning(
                    f"KNOWLEDGE_BASE_DIR apunta a {directorio}, que no existe o no es "
                    f"una carpeta: las tools de la base de conocimiento no tendrán datos."
                )
        return None

    clave = str(directorio.resolve())
    with _lock:
        if _cache is None or _cache_key != clave:
            inicio = time.perf_counter()
            _cache = cargar(directorio)
            _cache_key = clave
            logger.info(
                f"Base de conocimiento cargada: {len(_cache.paginas)} páginas desde "
                f"{directorio} en {time.perf_counter() - inicio:.2f} s"
            )
        return _cache


def reset_cache() -> None:
    """Descarta la base en memoria (para tests o recargas)."""
    global _cache, _cache_key, _warned_missing
    with _lock:
        _cache = None
        _cache_key = None
        _warned_missing = False


# ---------------------------------------------------------------------------
# Búsqueda
# ---------------------------------------------------------------------------


def _terminos(consulta_normalizada: str) -> list[str]:
    crudos = _TERM_RE.findall(consulta_normalizada)
    terminos = [t for t in crudos if t not in _STOPWORDS] or crudos
    vistos: list[str] = []
    for termino in terminos:
        # Plural simple: "materias" también encuentra "materia".
        if len(termino) > 4 and termino.endswith("s"):
            termino = termino[:-1]
        # Género: "decano" también encuentra "decana".
        if len(termino) > 5 and termino[-1] in "oa":
            termino = termino[:-1]
        if termino not in vistos:
            vistos.append(termino)
    return vistos


def _fragmento(plano: str, pn: str, terminos: list[str], largo: int = 260) -> str:
    posiciones = [pn.find(t) for t in terminos if pn.find(t) >= 0]
    pos = min(posiciones, default=0)
    inicio = max(0, pos - 80)
    texto = plano[inicio:inicio + largo]
    return ("…" if inicio > 0 else "") + texto + ("…" if inicio + largo < len(plano) else "")


def _bonus_titulo(termino: str, palabras: tuple[str, ...]) -> float:
    """Bonus por aparecer en el título, solo como palabra o comienzo de palabra.

    Así «física i» no premia a «Física III» y «sistem» sí premia a «Sistemas».
    """
    if any(p == termino for p in palabras):
        return 4.0
    if len(termino) > 2 and any(p.startswith(termino) for p in palabras):
        return 3.0
    return 0.0


def _contiene_frase(texto: str, frase: str) -> bool:
    return re.search(rf"(?<![a-z0-9]){re.escape(frase)}(?![a-z0-9])", texto) is not None


def _idf(total: int, frecuencia: int) -> float:
    return math.log(1 + (total - frecuencia + 0.5) / (frecuencia + 0.5))


def buscar(kb: KnowledgeBase, consulta: str, limite: int = 5) -> tuple[list[Resultado], int, bool]:
    """Busca ``consulta`` en la base.

    Ranking BM25 sobre el cuerpo (la frecuencia de cada término se normaliza
    por el largo de la página, así las actas de cientos de KB no ganan solo por
    mencionarlo todo), con bonus por aparecer en el título, los encabezados o
    las etiquetas, y por la frase completa. Cada término pesa según lo raro que
    es en la base (IDF).

    Se exige al menos la mitad de los términos. Devuelve
    ``(resultados, total, parcial)``; ``parcial`` es ``True`` cuando ninguna
    página contiene todos.
    """
    frase = normalizar(consulta).strip().strip('"').strip()
    terminos = _terminos(frase)
    if not terminos or not kb.paginas:
        return [], 0, False

    # Primera pasada: en qué páginas aparece cada término (para el IDF).
    apariciones: list[dict[str, int]] = []
    frecuencia = dict.fromkeys(terminos, 0)
    for pagina in kb.paginas.values():
        conteos = {}
        for termino in terminos:
            ocurrencias = pagina.pn.count(termino)
            if ocurrencias or termino in pagina.tn or termino in pagina.e:
                conteos[termino] = ocurrencias
                frecuencia[termino] += 1
        apariciones.append(conteos)

    total_paginas = len(kb.paginas)
    idf = {t: _idf(total_paginas, frecuencia[t]) for t in terminos}
    promedio = kb.largo_promedio or 1.0
    minimo = max(1, (len(terminos) + 1) // 2)

    puntuados: list[tuple[float, int, Pagina]] = []
    for pagina, conteos in zip(kb.paginas.values(), apariciones):
        if len(conteos) < minimo:
            continue
        normalizacion = _BM25_K1 * (1 - _BM25_B + _BM25_B * len(pagina.pn) / promedio)
        puntos = 0.0
        for termino, ocurrencias in conteos.items():
            peso = ocurrencias * (_BM25_K1 + 1) / (ocurrencias + normalizacion)
            peso += _bonus_titulo(termino, pagina.palabras_titulo)
            if termino in pagina.h:
                peso += 1.0
            if termino in pagina.e:
                peso += 1.0
            puntos += idf[termino] * peso
        if len(terminos) > 1 and _contiene_frase(pagina.tn, frase):
            puntos += 5.0
        elif len(terminos) > 1 and frase in pagina.pn:
            puntos += 2.0
        if pagina.tn == frase:
            puntos += 10.0
        # Las páginas que cubren más términos de la consulta van primero.
        puntos *= 0.5 + 0.5 * len(conteos) / len(terminos)
        puntuados.append((puntos, len(conteos), pagina))

    parcial = bool(puntuados) and not any(c == len(terminos) for _, c, _ in puntuados)
    puntuados.sort(key=lambda p: (-p[0], p[2].ruta))
    resultados = [
        Resultado(
            pagina=pagina,
            puntos=round(puntos, 3),
            coincidencias=coincidencias,
            fragmento=_fragmento(texto_plano(pagina.cuerpo), pagina.pn, terminos),
        )
        for puntos, coincidencias, pagina in puntuados[:limite]
    ]
    return resultados, len(puntuados), parcial


def formatear_busqueda(kb: KnowledgeBase, consulta: str, limite: int = 5) -> str:
    resultados, total, parcial = buscar(kb, consulta, limite)
    if not resultados:
        return (
            f"No encontré páginas de la base de conocimiento sobre «{consulta}». "
            "Probá con otras palabras clave (por ejemplo, el nombre de la materia, "
            "carrera o trámite) o recorré las secciones con listar_base_conocimiento."
        )

    lineas = [f"Resultados para «{consulta}» ({len(resultados)} de {total}):"]
    if parcial:
        lineas.append(
            "(Ninguna página contiene todas las palabras; se muestran las que "
            "contienen la mayoría.)"
        )
    for i, resultado in enumerate(resultados, 1):
        pagina = resultado.pagina
        lineas.append("")
        lineas.append(f"{i}. {pagina.titulo}")
        lineas.append(f"   ruta: {pagina.ruta}")
        detalle = [d for d in (pagina.categoria, pagina.resumen) if d]
        if detalle:
            lineas.append(f"   {' · '.join(detalle)}")
        if resultado.fragmento:
            lineas.append(f"   Fragmento: {resultado.fragmento}")
    lineas.append("")
    lineas.append(
        "Para ver el contenido completo usá leer_pagina_base_conocimiento con la ruta."
    )
    return "\n".join(lineas)


# ---------------------------------------------------------------------------
# Lectura
# ---------------------------------------------------------------------------


def resolver_ruta(kb: KnowledgeBase, ruta: str | None) -> str | None:
    """Convierte lo que manda el LLM en una ruta del índice, o ``None``.

    Acepta ``x``, ``x.md``, ``/x``, ``base/x``, ``x#ancla`` y carpetas (``x`` →
    ``x/index``). No toca el disco.
    """
    texto = (ruta or "").strip().strip("`'\"").replace("\\", "/")
    texto = texto.split("#", 1)[0].strip().strip("/")
    if texto.startswith("base/"):
        texto = texto[len("base/"):]
    if texto.endswith(".md"):
        texto = texto[:-3]
    texto = posixpath.normpath(texto) if texto else ""
    if texto in ("", "."):
        texto = "index"
    if texto in kb.paginas:
        return texto
    if f"{texto}/index" in kb.paginas:
        return f"{texto}/index"
    return None


@dataclass
class _Encabezado:
    nivel: int
    titulo: str
    inicio: int


def _encabezados(cuerpo: str) -> list[_Encabezado]:
    encabezados = []
    en_codigo = False
    posicion = 0
    for linea in cuerpo.split("\n"):
        if linea.lstrip().startswith("```"):
            en_codigo = not en_codigo
        elif not en_codigo:
            match = _HEADING_RE.match(linea)
            if match:
                encabezados.append(
                    _Encabezado(len(match.group(1)), match.group(2).strip(), posicion)
                )
        posicion += len(linea) + 1
    return encabezados


def _extraer_seccion(cuerpo: str, seccion: str) -> tuple[str, str] | None:
    objetivo = normalizar(seccion).strip()
    if not objetivo:
        return None
    encabezados = _encabezados(cuerpo)
    elegido = next(
        (h for h in encabezados if normalizar(h.titulo).strip() == objetivo), None
    ) or next((h for h in encabezados if objetivo in normalizar(h.titulo)), None)
    if elegido is None:
        return None
    fin = next(
        (
            h.inicio
            for h in encabezados
            if h.inicio > elegido.inicio and h.nivel <= elegido.nivel
        ),
        len(cuerpo),
    )
    return elegido.titulo, cuerpo[elegido.inicio:fin].strip("\n")


def _partir(texto: str, maximo: int) -> list[str]:
    """Parte en bloques de hasta ``maximo`` caracteres, cortando por líneas."""
    partes: list[str] = []
    actual: list[str] = []
    largo = 0

    def cerrar():
        nonlocal actual, largo
        if actual:
            partes.append("\n".join(actual))
        actual, largo = [], 0

    for linea in texto.split("\n"):
        while len(linea) > maximo:
            cerrar()
            corte = linea.rfind(" ", 0, maximo)
            if corte < maximo // 2:
                corte = maximo
            partes.append(linea[:corte])
            linea = linea[corte:].lstrip()
        if actual and largo + len(linea) + 1 > maximo:
            cerrar()
        actual.append(linea)
        largo += len(linea) + 1
    cerrar()

    partes = [p.strip("\n") for p in partes if p.strip()]
    return partes or [""]


def _renderizar(kb: KnowledgeBase, ruta: str, texto: str) -> tuple[str, list[str]]:
    """Quita los enlaces internos (dejando el texto) y junta sus destinos.

    Los enlaces relativos (``../materias/x.md``) no le sirven al usuario final;
    las rutas se listan aparte para que el LLM pueda seguirlas con la tool.
    """
    directorio = posixpath.dirname(ruta)
    relacionadas: list[str] = []

    def reemplazo(match: re.Match) -> str:
        imagen, etiqueta, destino = match.groups()
        if imagen:
            return etiqueta
        if destino.startswith(("http://", "https://", "mailto:")):
            return match.group(0)
        objetivo = destino.split("#", 1)[0]
        if objetivo.endswith(".md"):
            destino_ruta = posixpath.normpath(posixpath.join(directorio, objetivo))[:-3]
            if (
                destino_ruta in kb.paginas
                and destino_ruta != ruta
                and destino_ruta not in relacionadas
            ):
                relacionadas.append(destino_ruta)
        return etiqueta

    return _LINK_RE.sub(reemplazo, texto), relacionadas


def leer(
    kb: KnowledgeBase,
    ruta: str,
    seccion: str = "",
    parte: int = 1,
    maximo: int | None = None,
) -> str:
    """Devuelve el contenido de una página como texto para el LLM."""
    maximo = maximo or max_chars()
    resuelta = resolver_ruta(kb, ruta)
    if resuelta is None:
        sugerencias, _, _ = buscar(
            kb, (ruta or "").replace("-", " ").replace("/", " "), limite=5
        )
        mensaje = f"No existe la página «{ruta}» en la base de conocimiento."
        if sugerencias:
            mensaje += "\nPáginas parecidas:\n" + "\n".join(
                f"- {r.pagina.titulo} → ruta: {r.pagina.ruta}" for r in sugerencias
            )
        else:
            mensaje += " Usá buscar_base_conocimiento para encontrar la ruta correcta."
        return mensaje

    pagina = kb.paginas[resuelta]
    contenido = pagina.cuerpo.strip("\n")
    avisos: list[str] = []
    titulos_secciones = [
        h.titulo for h in _encabezados(pagina.cuerpo) if h.nivel <= 3
    ]

    seccion = (seccion or "").strip()
    partes: list[str]
    if seccion:
        extraida = _extraer_seccion(pagina.cuerpo, seccion)
        if extraida is not None:
            avisos.append(f"Sección: {extraida[0]}")
            partes = _partir(extraida[1], maximo)
        else:
            # No es un encabezado: se busca el texto y se muestra la parte
            # donde aparece (útil en actas largas con pocos encabezados).
            partes = _partir(contenido, maximo)
            objetivo = normalizar(seccion).strip()
            terminos = _terminos(objetivo)
            indice = next(
                (i for i, p in enumerate(partes) if objetivo in normalizar(p)), None
            )
            if indice is None and terminos:
                indice = next(
                    (
                        i
                        for i, p in enumerate(partes)
                        if all(t in normalizar(p) for t in terminos)
                    ),
                    None,
                )
            if indice is None:
                disponibles = " · ".join(titulos_secciones) or "(la página no tiene secciones)"
                return (
                    f"La página «{pagina.titulo}» (ruta: {pagina.ruta}) no tiene una "
                    f"sección ni un texto que coincida con «{seccion}».\n"
                    f"Secciones disponibles: {disponibles}"
                )
            avisos.append(
                f"No hay una sección llamada «{seccion}»; se muestra la parte "
                f"donde aparece ese texto."
            )
            parte = indice + 1
    else:
        partes = _partir(contenido, maximo)

    total = len(partes)
    if parte < 1 or parte > total:
        return (
            f"La página «{pagina.titulo}» tiene {total} parte(s); "
            f"pediste la parte {parte}."
        )

    texto, relacionadas = _renderizar(kb, pagina.ruta, partes[parte - 1])

    lineas = [f"# {pagina.titulo}", f"ruta: {pagina.ruta}"]
    if pagina.categoria:
        lineas.append(f"Categoría: {pagina.categoria}")
    if pagina.resumen:
        lineas.append(f"Resumen: {pagina.resumen}")
    lineas.extend(avisos)
    if total > 1:
        siguiente = (
            f" Para seguir leyendo pedí parte={parte + 1}." if parte < total else ""
        )
        lineas.append(f"Parte {parte} de {total}.{siguiente}")
        if parte == 1 and titulos_secciones and not seccion:
            lineas.append(f"Secciones: {' · '.join(titulos_secciones[:40])}")
    lineas.append("")
    lineas.append(texto or "(Página sin contenido.)")

    if relacionadas:
        lineas.append("")
        lineas.append("Páginas enlazadas (podés leerlas con su ruta):")
        for destino in relacionadas[:MAX_RELATED]:
            lineas.append(f"- {kb.paginas[destino].titulo} → ruta: {destino}")
        if len(relacionadas) > MAX_RELATED:
            lineas.append(f"- … y {len(relacionadas) - MAX_RELATED} más")

    if pagina.fuentes:
        lineas.append("")
        lineas.append("Fuente: " + ", ".join(pagina.fuentes[:3]))

    return "\n".join(lineas)


# ---------------------------------------------------------------------------
# Navegación
# ---------------------------------------------------------------------------


def listar(kb: KnowledgeBase, carpeta: str = "") -> str:
    """Lista las subcarpetas y páginas directas de ``carpeta`` (vacío = raíz)."""
    texto = (carpeta or "").strip().strip("`'\"").replace("\\", "/").strip("/")
    if texto.startswith("base/") or texto == "base":
        texto = texto[len("base"):].lstrip("/")
    if texto.endswith("/index"):
        texto = texto[: -len("/index")]
    elif texto == "index":
        texto = ""
    texto = posixpath.normpath(texto) if texto else ""
    if texto == ".":
        texto = ""

    if texto and texto not in kb.carpetas:
        if texto in kb.paginas or texto.removesuffix(".md") in kb.paginas:
            return (
                f"«{texto}» es una página, no una carpeta. Leela con "
                f"leer_pagina_base_conocimiento."
            )
        principales = ", ".join(c for c in kb.carpetas if "/" not in c)
        return (
            f"No existe la carpeta «{carpeta}» en la base de conocimiento. "
            f"Carpetas principales: {principales}"
        )

    prefijo = f"{texto}/" if texto else ""
    subcarpetas: dict[str, int] = {}
    paginas: list[Pagina] = []
    for ruta, pagina in kb.paginas.items():
        if not ruta.startswith(prefijo):
            continue
        resto = ruta[len(prefijo):]
        if "/" in resto:
            nombre = resto.split("/", 1)[0]
            subcarpetas[f"{prefijo}{nombre}"] = subcarpetas.get(f"{prefijo}{nombre}", 0) + 1
        elif resto != "index":
            paginas.append(pagina)

    paginas.sort(key=lambda p: (p.orden if p.orden is not None else 10_000, p.ruta))
    titulo = kb.carpetas.get(texto) if texto else "Base de conocimiento"
    lineas = [f"{titulo} (carpeta: {texto or '/'})"]
    indice = kb.paginas.get(f"{prefijo}index")
    if indice:
        lineas.append(f"Portada de la carpeta → ruta: {indice.ruta}")

    entradas: list[str] = []
    for ruta in sorted(subcarpetas):
        entradas.append(
            f"- [carpeta] {kb.carpetas.get(ruta, ruta)} → carpeta: {ruta} "
            f"({subcarpetas[ruta]} páginas)"
        )
    for pagina in paginas:
        linea = f"- {pagina.titulo} → ruta: {pagina.ruta}"
        if pagina.resumen:
            resumen = pagina.resumen if len(pagina.resumen) <= 120 else pagina.resumen[:117] + "…"
            linea += f" — {resumen}"
        entradas.append(linea)

    if not entradas:
        lineas.append("(Carpeta vacía.)")
    else:
        lineas.extend(entradas[:MAX_LIST_ENTRIES])
        if len(entradas) > MAX_LIST_ENTRIES:
            lineas.append(
                f"- … y {len(entradas) - MAX_LIST_ENTRIES} más "
                f"(usá buscar_base_conocimiento para filtrar)."
            )
    return "\n".join(lineas)
