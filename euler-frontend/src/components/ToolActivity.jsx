/*
  Lista de las herramientas que el modelo usa para contestar, en vivo.

  El backend manda un `tool_call` cuando el modelo decide usar una herramienta
  y un `tool_output` cuando esa herramienta termina. Cada paso puede tardar
  bastante (el modelo piensa entre una busqueda y la otra), asi que mostrarlo
  le dice al visitante que Euler esta trabajando y no colgado.

  Cada herramienta tiene un estado:
    running  girando: todavia no llego su `tool_output`.
    done     tilde: termino bien.
    error    cruz: la herramienta fallo.
    stopped  guion: la respuesta se corto (timeout o error) antes de que
             terminara, para que no quede girando para siempre.
*/

/*
  Nombres para el visitante. Van como sustantivos ("Busqueda...") y no como
  verbos ("Buscando..."), porque el mismo texto se ve mientras corre y cuando
  ya termino. Son cortos a proposito: el panel es angosto y lo que mas importa
  es el detalle (el argumento que dice que se busca), que si no se corta.
*/
const humanizarRuta = (ruta) => {
  const ultimo = String(ruta).split("/").filter(Boolean).pop() || "";
  const texto = ultimo.replace(/[-_]+/g, " ").trim();
  return texto ? texto[0].toUpperCase() + texto.slice(1) : "";
};

const DESCRIPCIONES = {
  buscar_base_conocimiento: (input) => ({
    nombre: "Búsqueda",
    detalle: input.consulta ? `«${input.consulta}»` : "",
  }),
  leer_pagina_base_conocimiento: (input) => {
    const pagina = humanizarRuta(input.ruta || "");
    const parte = Number(input.parte) > 1 ? ` (parte ${input.parte})` : "";
    return {
      nombre: "Lectura",
      detalle: pagina ? `«${pagina}»${parte}` : parte.trim(),
    };
  },
  listar_base_conocimiento: (input) => ({
    nombre: "Índice",
    detalle: input.carpeta ? `«${humanizarRuta(input.carpeta)}»` : "",
  }),
  get_carreras: (input) => ({
    nombre: "Carreras",
    detalle: input.carrera ? `«${input.carrera}»` : "",
  }),
  get_recent_news: () => ({
    nombre: "Novedades",
    detalle: "",
  }),
};

export const describirTool = (name, input) => {
  const describir = DESCRIPCIONES[name];
  if (describir) return describir(input || {});
  // Una tool nueva que todavia no tiene nombre lindo: se muestra la suya.
  return { nombre: String(name || "Herramienta").replace(/_/g, " "), detalle: "" };
};

const iconoBase = "h-3.5 w-3.5 shrink-0";

const IconoEstado = ({ status }) => {
  if (status === "running") {
    return (
      <svg viewBox="0 0 24 24" fill="none" className={`${iconoBase} animate-spin text-indigo-500`}>
        <circle cx="12" cy="12" r="9" stroke="currentColor" strokeWidth="3" className="opacity-25" />
        <path d="M21 12a9 9 0 0 0-9-9" stroke="currentColor" strokeWidth="3" strokeLinecap="round" />
      </svg>
    );
  }
  if (status === "done") {
    return (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" className={`${iconoBase} text-green-600`}>
        <path d="M20 6 9 17l-5-5" />
      </svg>
    );
  }
  if (status === "error") {
    return (
      <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" className={`${iconoBase} text-red-500`}>
        <path d="M18 6 6 18M6 6l12 12" />
      </svg>
    );
  }
  return (
    <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" className={`${iconoBase} text-gray-400`}>
      <path d="M6 12h12" />
    </svg>
  );
};

const ETIQUETA_ESTADO = {
  running: "en curso",
  done: "terminada",
  error: "falló",
  stopped: "interrumpida",
};

export const ToolActivity = ({ tools }) => {
  if (!tools?.length) return null;

  return (
    <ul
      className="flex max-w-full flex-col gap-1 rounded-xl border border-gray-200 bg-white/70 px-2.5 py-1.5 text-[11.5px] leading-snug text-gray-600"
      aria-label="Herramientas que usó Euler"
      aria-live="polite"
    >
      {tools.map((tool, i) => {
        const { nombre, detalle } = describirTool(tool.name, tool.input);
        const completo = detalle ? `${nombre}: ${detalle}` : nombre;
        return (
          <li
            key={tool.id || i}
            className="flex min-w-0 items-center gap-1.5"
            title={`${completo} (${ETIQUETA_ESTADO[tool.status] || tool.status})`}
          >
            <IconoEstado status={tool.status} />
            <span className="min-w-0 truncate">
              <span className="font-medium text-gray-700">{nombre}</span>
              {detalle && <span className="text-gray-500"> {detalle}</span>}
            </span>
          </li>
        );
      })}
    </ul>
  );
};
