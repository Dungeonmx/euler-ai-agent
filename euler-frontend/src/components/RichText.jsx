/*
  Texto con formato para los mensajes del asistente.

  El LLM responde en Markdown (ver `euler-backend/prompts/system_prompt.md`):
  titulos, listas, tablas, negritas y enlaces. Si eso se pinta como texto
  plano, el visitante ve los asteriscos y los numerales crudos.

  Aca va un parser chico que convierte ese Markdown en nodos de React. Nada de
  `dangerouslySetInnerHTML`: el texto viene del LLM y se arma elemento por
  elemento, asi que no hay forma de que se inyecte HTML.

  Bloques (solo en los mensajes del asistente):
    ## Titulo / ### Subtitulo     -> <h3> / <h4>
    - item, * item, + item        -> <ul> (con sublistas por sangria)
    1. paso                       -> <ol> (respeta el numero inicial)
    | a | b | + |---|---|         -> <table> con scroll horizontal
    > aviso                       -> <blockquote> (advertencias destacadas)
    ---                           -> <hr>
    ``` codigo ```                -> <pre> (texto, sin resaltar)
    linea en blanco               -> separa parrafos

  En linea (asistente y visitante):
    **negrita** / __negrita__     -> <strong>
    *cursiva* / _cursiva_         -> <em>
    `codigo`                      -> <code>
    [texto](url)                  -> <a>  (tambien [texto](<url>) y URLs con espacios)
    https://...                   -> <a>  (las URLs largas se muestran acortadas)

  Los mensajes del visitante solo pasan por el formato en linea: lo que escribe
  se muestra tal cual, con sus saltos de linea (`whitespace-pre-wrap`).

  Antes de parsear, el texto pasa por `sanitizeText` (ver `src/sanitize.js`):
  React ya escapa el HTML al pintar, pero el texto se limpia igual para que no
  quede markup en pantalla ni en el portapapeles. Los links, ademas, solo se
  convierten en `<a>` si el esquema es http o https: un `javascript:` en un href
  se ejecuta con un click.
*/

import { isSafeUrl, sanitizeText } from "../sanitize";

const LINK_STYLES = {
  assistant:
    "font-medium text-indigo-700 underline decoration-indigo-300 underline-offset-2 hover:text-indigo-800 hover:decoration-indigo-500 break-words",
  user: "font-medium text-white underline decoration-white/70 underline-offset-2 hover:decoration-white break-words",
};

const BOLD_STYLES = {
  assistant: "font-semibold text-gray-900",
  user: "font-semibold text-white",
};

const CODE_STYLES = {
  assistant: "rounded bg-gray-100 px-1 py-px font-mono text-[12px] text-gray-900",
  user: "rounded bg-white/20 px-1 py-px font-mono text-[12px]",
};

const HEADING_STYLES = {
  1: "text-[15px] font-semibold leading-snug text-gray-900",
  2: "text-[14px] font-semibold leading-snug text-gray-900",
  3: "text-[13px] font-semibold leading-snug text-gray-900",
};

/* ------------------------------------------------------------------------ */
/* En linea                                                                  */
/* ------------------------------------------------------------------------ */

// La URL de un link markdown puede tener un par de parentesis adentro
// ("alert(1)"), asi que se toma el grupo que los balancea en vez de cortar en
// el primer ")".
const URL_MARKDOWN = "[^()\\s]*(?:\\([^()]*\\)[^()\\s]*)*";

// Destino de un link: `<url>` (la forma de CommonMark para URLs con espacios),
// la URL sin espacios con parentesis balanceados, o una URL http(s) con
// espacios hasta el primer ")". Esta ultima no es Markdown valido, pero el LLM
// la copia asi cuando la URL original tiene espacios, y sin esto el link se
// cortaba en el primer espacio y el resto quedaba como texto suelto.
const DESTINO = `<[^<>\\n]+>|${URL_MARKDOWN}|https?:\\/\\/[^()\\n]+?`;

const LINK = `\\[[^\\]\\n]+\\]\\((?:${DESTINO})\\)`;

// El regex se arma por llamada: con la flag `g` el `lastIndex` es compartido y
// dos renders seguidos se pisan.
const tokenPattern = () =>
  new RegExp(
    [
      LINK,
      "\\*\\*(?=\\S)(?:(?!\\*\\*).)+?\\*\\*",
      "__(?=\\S)(?:(?!__).)+?__",
      "(?<![\\w*])\\*(?=[^\\s*])[^*\\n]*?[^\\s*]\\*(?![\\w*])",
      "(?<![\\w_])_(?=[^\\s_])[^_\\n]*?[^\\s_]_(?![\\w_])",
      "`[^`\\n]+`",
      "https?:\\/\\/[^\\s<>\"']+",
    ].join("|"),
    "g"
  );

// Grupo 1: el texto del link. Grupo 2: la URL.
const MARKDOWN_LINK = new RegExp(`^\\[([^\\]]+)\\]\\((${DESTINO})\\)$`);

/* El destino tal como va en el href: sin `<>` y con los espacios codificados. */
const normalizarDestino = (destino) =>
  String(destino).trim().replace(/^<|>$/g, "").trim().replace(/ /g, "%20");

const MAX_URL_VISIBLE = 45;

/*
  Una URL suelta muy larga ocupa varias lineas del globo y no se lee. Se
  muestra `dominio/…/archivo.pdf` y la URL completa queda en el `href` y en el
  `title` (se ve al pasar el mouse).
*/
export const acortarUrl = (url) => {
  if (url.length <= MAX_URL_VISIBLE) return url;
  try {
    const parsed = new URL(url);
    const host = parsed.hostname.replace(/^www\./, "");
    const partes = parsed.pathname.split("/").filter(Boolean);
    let ultima = partes.length ? partes[partes.length - 1] : "";
    try {
      ultima = decodeURIComponent(ultima);
    } catch (error) {
      // Un `%` suelto: se deja como venia.
    }
    if (ultima.length > 24) ultima = `${ultima.slice(0, 21)}…`;
    if (!ultima) return host;
    return partes.length > 1 ? `${host}/…/${ultima}` : `${host}/${ultima}`;
  } catch (error) {
    return `${url.slice(0, MAX_URL_VISIBLE - 1)}…`;
  }
};

const Enlace = ({ href, children, variant }) => (
  <a
    href={href}
    title={href}
    target="_blank"
    rel="noopener noreferrer"
    className={LINK_STYLES[variant]}
  >
    {children}
  </a>
);

const renderToken = (token, variant, key) => {
  const enlace = MARKDOWN_LINK.exec(token);
  if (enlace) {
    const href = normalizarDestino(enlace[2]);
    const etiqueta = enlace[1].trim();
    // Un link con esquema raro (`javascript:`, `data:`) no se convierte en
    // `<a>`: se muestra solo el texto, sin link y sin la URL peligrosa.
    if (!isSafeUrl(href)) {
      return <span key={key}>{renderInline(etiqueta, variant)}</span>;
    }
    // Si el LLM uso la URL como texto del link, se muestra acortada.
    const contenido = /^https?:\/\//i.test(etiqueta)
      ? acortarUrl(etiqueta)
      : renderInline(etiqueta, variant);
    return (
      <Enlace key={key} href={href} variant={variant}>
        {contenido}
      </Enlace>
    );
  }

  if (
    (token.startsWith("**") && token.endsWith("**")) ||
    (token.startsWith("__") && token.endsWith("__"))
  ) {
    return (
      <strong key={key} className={BOLD_STYLES[variant]}>
        {renderInline(token.slice(2, -2), variant)}
      </strong>
    );
  }

  if (token.startsWith("`") && token.endsWith("`")) {
    return (
      <code key={key} className={CODE_STYLES[variant]}>
        {token.slice(1, -1)}
      </code>
    );
  }

  if (
    (token.startsWith("*") && token.endsWith("*")) ||
    (token.startsWith("_") && token.endsWith("_"))
  ) {
    return (
      <em key={key} className="italic">
        {renderInline(token.slice(1, -1), variant)}
      </em>
    );
  }

  // URL suelta. Los signos de puntuacion del final ("...com." o "mas,") no
  // forman parte del link.
  const url = token.replace(/[.,;:!?)]+$/, "");
  const cola = token.slice(url.length);

  if (!isSafeUrl(url)) {
    return <span key={key}>{token}</span>;
  }

  return (
    <span key={key}>
      <Enlace href={url} variant={variant}>
        {acortarUrl(url)}
      </Enlace>
      {cola}
    </span>
  );
};

const renderInline = (texto, variant) => {
  const pattern = tokenPattern();
  const nodes = [];
  let lastIndex = 0;
  let match;

  while ((match = pattern.exec(texto)) !== null) {
    if (match.index > lastIndex) {
      nodes.push(texto.slice(lastIndex, match.index));
    }
    nodes.push(renderToken(match[0], variant, nodes.length));
    lastIndex = match.index + match[0].length;
  }

  if (lastIndex < texto.length) nodes.push(texto.slice(lastIndex));
  return nodes;
};

/* ------------------------------------------------------------------------ */
/* Bloques                                                                   */
/* ------------------------------------------------------------------------ */

const RE_TITULO = /^\s{0,3}(#{1,6})\s+(.*?)\s*#*\s*$/;
const RE_SEPARADOR = /^\s{0,3}([-*_])(?:\s*\1){2,}\s*$/;
const RE_FENCE = /^\s*(```|~~~)/;
const RE_CITA = /^\s{0,3}>\s?/;
const RE_ITEM = /^(\s*)([-*+]|\d{1,9}[.)])\s+(.*)$/;
const RE_FILA_SEPARADORA = /^\s*\|?\s*:?-{2,}:?\s*(\|\s*:?-{2,}:?\s*)*\|?\s*$/;

const esFilaTabla = (linea) => linea.includes("|");

const celdas = (linea) => {
  let fila = linea.trim();
  if (fila.startsWith("|")) fila = fila.slice(1);
  if (fila.endsWith("|")) fila = fila.slice(0, -1);
  return fila.split("|").map((celda) => celda.trim());
};

const alineaciones = (separador) =>
  celdas(separador).map((celda) => {
    const izquierda = celda.startsWith(":");
    const derecha = celda.endsWith(":");
    if (izquierda && derecha) return "center";
    if (derecha) return "right";
    return "left";
  });

const empiezaTabla = (lineas, i) =>
  esFilaTabla(lineas[i]) &&
  i + 1 < lineas.length &&
  RE_FILA_SEPARADORA.test(lineas[i + 1]) &&
  lineas[i + 1].includes("-");

const empiezaBloque = (lineas, i) => {
  const linea = lineas[i];
  return (
    RE_TITULO.test(linea) ||
    RE_SEPARADOR.test(linea) ||
    RE_FENCE.test(linea) ||
    RE_CITA.test(linea) ||
    RE_ITEM.test(linea) ||
    empiezaTabla(lineas, i)
  );
};

const sangria = (texto) => texto.replace(/\t/g, "    ").length;

/*
  Arma el arbol de una lista a partir de sus items. Los que tienen mas
  sangria que el primero quedan como sublista del item anterior.
*/
const armarListas = (items) => {
  const listas = [];
  let i = 0;
  while (i < items.length) {
    const base = items[i].indent;
    const ordenada = items[i].ordenada;
    const lista = { tipo: "lista", ordenada, inicio: items[i].numero, items: [] };

    while (
      i < items.length &&
      items[i].indent >= base &&
      (items[i].indent > base || items[i].ordenada === ordenada)
    ) {
      if (items[i].indent > base && lista.items.length) {
        const hijos = [];
        while (i < items.length && items[i].indent > base) hijos.push(items[i++]);
        lista.items[lista.items.length - 1].hijos.push(...armarListas(hijos));
        continue;
      }
      lista.items.push({ texto: items[i].texto, hijos: [] });
      i += 1;
    }

    listas.push(lista);
    // Un item con menos sangria que el primero (no deberia pasar dentro de
    // un mismo bloque) arranca otra lista en vez de perderse.
    if (i < items.length && items[i].indent < base) {
      listas.push(...armarListas(items.slice(i)));
      break;
    }
  }
  return listas;
};

export const parseBlocks = (texto) => {
  const lineas = texto.replace(/\r\n?/g, "\n").split("\n");
  const bloques = [];
  let i = 0;

  while (i < lineas.length) {
    const linea = lineas[i];

    if (!linea.trim()) {
      i += 1;
      continue;
    }

    if (RE_FENCE.test(linea)) {
      const cierre = linea.trim().slice(0, 3);
      const codigo = [];
      i += 1;
      while (i < lineas.length && !lineas[i].trim().startsWith(cierre)) {
        codigo.push(lineas[i]);
        i += 1;
      }
      i += 1; // la linea de cierre (o el final del texto, si quedo abierto)
      bloques.push({ tipo: "codigo", texto: codigo.join("\n") });
      continue;
    }

    const titulo = RE_TITULO.exec(linea);
    if (titulo) {
      bloques.push({ tipo: "titulo", nivel: titulo[1].length, texto: titulo[2] });
      i += 1;
      continue;
    }

    if (empiezaTabla(lineas, i)) {
      const cabecera = celdas(linea);
      const alinear = alineaciones(lineas[i + 1]);
      const filas = [];
      i += 2;
      while (i < lineas.length && lineas[i].trim() && esFilaTabla(lineas[i])) {
        filas.push(celdas(lineas[i]));
        i += 1;
      }
      bloques.push({ tipo: "tabla", cabecera, alinear, filas });
      continue;
    }

    if (RE_SEPARADOR.test(linea)) {
      bloques.push({ tipo: "separador" });
      i += 1;
      continue;
    }

    if (RE_CITA.test(linea)) {
      const contenido = [];
      while (i < lineas.length && RE_CITA.test(lineas[i])) {
        contenido.push(lineas[i].replace(RE_CITA, ""));
        i += 1;
      }
      bloques.push({ tipo: "cita", bloques: parseBlocks(contenido.join("\n")) });
      continue;
    }

    if (RE_ITEM.test(linea)) {
      const items = [];
      while (i < lineas.length) {
        const item = RE_ITEM.exec(lineas[i]);
        if (item) {
          const marca = item[2];
          const ordenada = /\d/.test(marca);
          items.push({
            indent: sangria(item[1]),
            ordenada,
            numero: ordenada ? parseInt(marca, 10) : 1,
            texto: item[3],
          });
          i += 1;
          continue;
        }
        if (!lineas[i].trim()) {
          // Una linea en blanco entre items no corta la lista.
          let j = i + 1;
          while (j < lineas.length && !lineas[j].trim()) j += 1;
          if (j < lineas.length && RE_ITEM.test(lineas[j])) {
            i = j;
            continue;
          }
          break;
        }
        // Continuacion del item anterior (texto con sangria o cortado).
        if (empiezaBloque(lineas, i) || !/^\s/.test(lineas[i])) break;
        items[items.length - 1].texto += ` ${lineas[i].trim()}`;
        i += 1;
      }
      bloques.push(...armarListas(items));
      continue;
    }

    // Parrafo: lineas seguidas hasta una en blanco o el inicio de otro bloque.
    const parrafo = [linea];
    i += 1;
    while (i < lineas.length && lineas[i].trim() && !empiezaBloque(lineas, i)) {
      parrafo.push(lineas[i]);
      i += 1;
    }
    bloques.push({ tipo: "parrafo", lineas: parrafo.map((l) => l.trim()) });
  }

  return bloques;
};

const renderLista = (lista, variant, key) => {
  const Tag = lista.ordenada ? "ol" : "ul";
  return (
    <Tag
      key={key}
      start={lista.ordenada && lista.inicio !== 1 ? lista.inicio : undefined}
      className={`${lista.ordenada ? "list-decimal pl-5" : "list-disc pl-4"} flex flex-col gap-0.5 marker:text-gray-500`}
    >
      {lista.items.map((item, i) => (
        <li key={i} className="pl-0.5">
          {renderInline(item.texto, variant)}
          {item.hijos.length > 0 && (
            <div className="mt-0.5 flex flex-col gap-0.5">
              {item.hijos.map((hija, j) => renderLista(hija, variant, j))}
            </div>
          )}
        </li>
      ))}
    </Tag>
  );
};

const renderBloque = (bloque, variant, key) => {
  switch (bloque.tipo) {
    case "titulo": {
      const nivel = Math.min(bloque.nivel, 3);
      const Tag = nivel <= 2 ? "h3" : "h4";
      return (
        <Tag key={key} className={HEADING_STYLES[nivel]}>
          {renderInline(bloque.texto, variant)}
        </Tag>
      );
    }
    case "lista":
      return renderLista(bloque, variant, key);
    case "tabla":
      return (
        <div key={key} className="max-w-full overflow-x-auto rounded-lg border border-gray-200">
          <table className="w-full border-collapse text-[12px] leading-snug">
            <thead className="bg-gray-50">
              <tr>
                {bloque.cabecera.map((celda, i) => (
                  <th
                    key={i}
                    style={{ textAlign: bloque.alinear[i] || "left" }}
                    className="border-b border-gray-200 px-2 py-1 font-semibold whitespace-nowrap text-gray-900"
                  >
                    {renderInline(celda, variant)}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {bloque.filas.map((fila, i) => (
                <tr key={i} className="border-b border-gray-100 last:border-b-0">
                  {bloque.cabecera.map((_, j) => (
                    <td
                      key={j}
                      style={{ textAlign: bloque.alinear[j] || "left" }}
                      className="px-2 py-1 align-top"
                    >
                      {renderInline(fila[j] ?? "", variant)}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      );
    case "cita":
      return (
        <blockquote
          key={key}
          className="flex flex-col gap-1.5 rounded-r-lg border-l-2 border-indigo-400 bg-indigo-50 py-1.5 pr-2 pl-2.5 text-gray-800"
        >
          {bloque.bloques.map((hijo, i) => renderBloque(hijo, variant, i))}
        </blockquote>
      );
    case "separador":
      return <hr key={key} className="border-gray-200" />;
    case "codigo":
      return (
        <pre
          key={key}
          className="max-w-full overflow-x-auto rounded-lg bg-gray-100 px-2 py-1.5 font-mono text-[12px] whitespace-pre text-gray-900"
        >
          {bloque.texto}
        </pre>
      );
    default:
      return (
        <p key={key}>
          {bloque.lineas.map((linea, i) => (
            <span key={i}>
              {i > 0 && <br />}
              {renderInline(linea, variant)}
            </span>
          ))}
        </p>
      );
  }
};

export const RichText = ({ text, variant = "assistant" }) => {
  if (!text) return null;

  const limpio = sanitizeText(text);
  if (!limpio) return null;

  // Lo que escribe el visitante no se interpreta como bloques: un "- " o un
  // "1." al principio de su mensaje se muestran tal cual.
  if (variant === "user") return renderInline(limpio, variant);

  return (
    <div className="flex min-w-0 flex-col gap-2 break-words">
      {parseBlocks(limpio).map((bloque, i) => renderBloque(bloque, variant, i))}
    </div>
  );
};

/*
  El texto tal como lo ve el visitante, para copiar.

  Se sacan las marcas de formato (asteriscos, numerales de los titulos, la fila
  `|---|` de las tablas) y los corchetes de los links, pero la URL se deja a la
  vista: al pegar en otro lado, el link tiene que seguir siendo utilizable. Las
  viñetas y los numeros de las listas se conservan.

  Tambien pasa por el saneado, para que al portapapeles no viaje markup.
*/
export const plainText = (text) =>
  sanitizeText(text)
    .split("\n")
    .filter((linea) => !RE_FILA_SEPARADORA.test(linea) || !linea.includes("-"))
    .filter((linea) => !RE_SEPARADOR.test(linea) && !RE_FENCE.test(linea))
    .map((linea) => {
      let limpia = linea.replace(RE_TITULO, "$2").replace(RE_CITA, "");
      if (esFilaTabla(limpia) && limpia.trim().startsWith("|")) {
        limpia = celdas(limpia).join(" | ");
      }
      return limpia;
    })
    .join("\n")
    .replace(
      new RegExp(`\\[([^\\]\\n]+)\\]\\((${DESTINO})\\)`, "g"),
      (_, etiqueta, destino) => {
        const url = normalizarDestino(destino);
        if (!isSafeUrl(url)) return etiqueta;
        return etiqueta.trim() === url ? url : `${etiqueta} (${url})`;
      }
    )
    .replace(/\*\*(?=\S)((?:(?!\*\*).)+?)\*\*/g, "$1")
    .replace(/__(?=\S)((?:(?!__).)+?)__/g, "$1")
    .replace(/(?<![\w*])\*(?=[^\s*])([^*\n]*?[^\s*])\*(?![\w*])/g, "$1")
    .replace(/(?<![\w_])_(?=[^\s_])([^_\n]*?[^\s_])_(?![\w_])/g, "$1")
    .replace(/`([^`\n]+)`/g, "$1");
