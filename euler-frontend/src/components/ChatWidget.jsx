import { useEffect, useRef, useState } from "react";
import { lipsyncManager } from "../App";
import {
  API_BASE,
  announceOpenState,
  assetUrl,
  clearOpenRequest,
  consumeOpenRequest,
  onCloseRequest,
  onOpenRequest,
} from "../config";
import { CopyButton } from "./CopyButton";
import { RichText, plainText } from "./RichText";
import { ToolActivity } from "./ToolActivity";

/*
  El panel de chat. El boton flotante NO se dibuja aca: lo dibuja
  `public/iniciar.js`, que es el archivo que se incrusta en la pagina
  anfitriona. Si se dibujara en los dos lados, un cambio visual al boton
  habria que aplicarlo en dos lugares y se desincronizarian.

  ATENCION con los degradados: van como `bg-[linear-gradient(...)]` con los
  colores escritos a mano, y no como `bg-linear-to-r from-indigo-500 to-pink-500`.

  La razon: las utilidades de gradiente de Tailwind v4 se apoyan en
  `@property` para componer los color stops. Dentro de un Shadow DOM esas
  declaraciones no se aplican, `--tw-gradient-stops` queda invalido y el
  `background-image` termina computando en `none`: el degradado desaparece
  sin ningun error en consola. Verificado en Chromium.

  Como el Shadow DOM es justamente lo que hace que el widget se pueda
  incrustar en cualquier sitio, no se pueden usar las utilidades de gradiente
  de Tailwind. Si alguna vez se actualiza Tailwind, hay que volver a probar esto.

  Lo mismo pasa con las sombras de Tailwind (`shadow-sm`, `shadow-2xl`): se
  apilan sobre variables que arrancan con valores iniciales de `@property`, que
  no se aplican en un shadow tree, y el `box-shadow` computa en `none`. Por eso
  las sombras van en clases propias, escritas a mano, en `src/index.css`.
*/
const AVATAR_SRC = assetUrl("images/robot.svg");

/*
  Avisos para cuando algo falla.

  Van escritos para una persona que abrio un chat de la facultad, no para un
  log: a nadie le sirve ver "HTTP 500" o "Failed to fetch". Se distinguen tres
  casos porque son tres situaciones distintas desde el lado del visitante:

    AVISO_TIMEOUT   el sistema esta lento, es transitorio y el usuario no hizo
                    nada mal.
    AVISO_SERVIDOR  fallo de nuestro lado; no vamos a mostrarle el detalle.
    AVISO_CONEXION  probablemente su internet, algo que si puede revisar.

  El detalle tecnico igual se consola con `console.error`, para depurar sin
  ensuciar la conversacion.
*/
const AVISO_TIMEOUT =
  "Perdón, estoy tardando demasiado en pensar esto. Ya estoy trabajando para solucionarlo, probá de nuevo en un momento.";
const AVISO_SERVIDOR =
  "Uy, algo falló de mi lado. Ya lo estoy revisando. Probá de nuevo en un ratito.";
/*
  Se muestra debajo de una respuesta que se corto antes de terminar (por
  tiempo, por un fallo del LLM o de la conexion). Si fue por tiempo, el
  backend igual termina y guarda la respuesta completa: al reenviar la misma
  pregunta, la guarda de preguntas repetidas la devuelve al instante.
*/
const AVISO_INCOMPLETA =
  "La respuesta quedó incompleta. Enviame la pregunta de nuevo para verla entera.";
const AVISO_CONEXION =
  "No pude conectarme. Revisá tu conexión a internet y probá de nuevo.";

/*
  Cuando el front deja de esperar y corta la peticion. Sin esto, si el LLM se
  cuelga, los tres puntitos quedan girando para siempre y el input se queda
  bloqueado: no hay forma de recuperarse sin recargar la pagina.

  Son dos topes:

    SIN_NOVEDADES  tiempo maximo sin recibir NADA del backend. Se reinicia con
                   cada pedazo del stream (una herramienta, una palabra). Un
                   backend vivo que esta trabajando nunca llega a cortarse.
    MAXIMO         techo absoluto para toda la respuesta, por si el stream
                   sigue mandando cosas pero no termina nunca.

  Antes habia un unico tope de 90 s contado desde que se mandaba la pregunta, y
  cortaba respuestas largas a la mitad aunque el modelo estuviera escribiendo:
  con dos herramientas, el razonamiento y la redaccion, una respuesta normal
  tarda entre 1 y 2,5 minutos. El silencio mas largo de un turno sano es el
  razonamiento antes de la primera palabra (~30 s), que no se transmite.

  Los dos se cancelan en cuanto llega el texto final (`final_text`): mientras
  se genera el audio no cuenta.
*/
const TIMEOUT_SIN_NOVEDADES_MS = 90 * 1000;
const TIMEOUT_MAXIMO_MS = 5 * 60 * 1000;

/*
  El panel no se muestra hasta que esta TODO listo.

  Antes pasaba esto: en el primer render se veía el texto del panel y recien
  despues arrancaba la animacion de entrada. Ademas las tipografias se
  descargan aparte, asi que el texto tambien podia aparecer un instante con la
  tipografia del sistema y saltar recien despues a Inter.

  La solucion es la de siempre: primero se pinta invisible, y cuando todo esta
  listo (fuentes cargadas, un frame pintado) se le da play a la animacion. El
  "show" es ese momento.
*/
const siguienteFrame = () =>
  new Promise((resolve) => requestAnimationFrame(() => resolve()));

const esperarFuentes = async () => {
  if (!document.fonts) return;

  const carga = (async () => {
    try {
      // `load` pide la fuente aunque todavia no se este usando; `ready` espera
      // a que terminen de cargar todas.
      await document.fonts.load('400 1rem "Inter"');
      await document.fonts.load('600 1rem "Inter"');
      await document.fonts.ready;
    } catch (error) {
      // Si las fuentes no se pueden cargar, el chat abre igual.
    }
  })();

  // Techo: si el servidor de fuentes no contesta, el chat tiene que abrir
  // igual. Mejor mostrarlo con la tipografia del sistema que no mostrarlo.
  await Promise.race([
    carga,
    new Promise((resolve) => setTimeout(resolve, 1500)),
  ]);
};

export const ChatWidget = () => {
  const [isOpen, setIsOpen] = useState(consumeOpenRequest);
  const [messages, setMessages] = useState([]);
  const [inputValue, setInputValue] = useState("");
  const [isLoading, setIsLoading] = useState(false);
  const [isReady, setIsReady] = useState(false);
  const scrollRef = useRef(null);
  const audioRef = useRef(null);
  // Id de la conversacion en el backend. Con el, cada turno se anexa a la
  // misma fila y cada mensaje se guarda una sola vez (con su timestamp real).
  // Es un ref y no estado porque se lee y escribe dentro del stream.
  const conversationIdRef = useRef(null);

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
    }
  }, [messages, isLoading]);

  // La marca de "abrir" ya se leyo: se limpia, asi de acá en adelante el
  // snippet tiene que avisar con el evento para abrir el panel.
  useEffect(() => {
    clearOpenRequest();
  }, []);

  // Si el widget ya esta en memoria y el snippet (o el sitio) pide abrirlo, se
  // abre al instante sin volver a descargarlo.
  useEffect(() => onOpenRequest(() => setIsOpen(true)), []);

  // Al reves: el snippet (o el sitio) puede pedir cerrar el panel.
  useEffect(() => onCloseRequest(() => setIsOpen(false)), []);

  // El boton flotante vive en otro bundle (`public/iniciar.js`) y no comparte
  // memoria con este. Le avisamos si el panel esta abierto para que su click
  // sirva de las dos cosas: abrir cuando esta cerrado, cerrar cuando esta
  // abierto.
  useEffect(() => {
    announceOpenState(isOpen);
  }, [isOpen]);

  // El "show": se espera a que las fuentes esten y a que el navegador haya
  // pintado el panel invisible, y recien ahi se le da play a la animacion.
  useEffect(() => {
    if (!isOpen) return;

    let cancelado = false;

    const mostrar = async () => {
      // Un frame para que el navegador pinte el panel (todavia invisible) y
      // pida las fuentes.
      await siguienteFrame();
      await esperarFuentes();
      // Dos frames mas: el ultimo arranca la animacion desde el principio.
      await siguienteFrame();
      await siguienteFrame();

      if (!cancelado) setIsReady(true);
    };

    mostrar();

    return () => {
      cancelado = true;
    };
  }, [isOpen]);

  const playAudio = (audioUrl) => {
    if (!audioRef.current) return;
    lipsyncManager.connectAudio(audioRef.current);
    audioRef.current.src = audioUrl;
    audioRef.current.play().catch(() => {});
  };

  const sendMessage = async () => {
    if (lipsyncManager.audioContext?.state === "suspended") {
      lipsyncManager.audioContext.resume();
    }
    const text = inputValue.trim();
    if (!text || isLoading) return;

    const userMessage = { role: "user", content: text };
    const newMessages = [...messages, userMessage];
    setMessages(newMessages);
    setInputValue("");
    setIsLoading(true);
    const assistantMsgIndex = newMessages.length;
    // `tools`: las herramientas que el modelo va usando, en vivo (ver
    // `ToolActivity`).
    setMessages((prev) => [
      ...prev,
      { role: "assistant", content: "", tools: [] },
    ]);

    // Cambia solo el mensaje del asistente de este turno. Se mezcla con lo que
    // ya tiene para no perder las tools al escribir el texto (o un aviso).
    const updateAssistant = (cambio) =>
      setMessages((prev) => {
        const actual = prev[assistantMsgIndex];
        // Se borro la conversacion mientras llegaba la respuesta: ya no hay
        // mensaje que actualizar (y no hay que crear uno suelto).
        if (actual?.role !== "assistant") return prev;
        const updated = [...prev];
        updated[assistantMsgIndex] = {
          ...actual,
          ...(typeof cambio === "function" ? cambio(actual) : cambio),
        };
        return updated;
      });

    const parseJson = (data) => {
      try {
        return JSON.parse(data);
      } catch {
        return null;
      }
    };

    let accumulatedText = "";
    // `final_text` llego: el texto esta completo. Si la peticion se corta
    // antes, lo que se ve es solo una parte de la respuesta.
    let textoCompleto = false;

    const controller = new AbortController();
    const timerMaximo = setTimeout(() => controller.abort(), TIMEOUT_MAXIMO_MS);
    let timerSinNovedades = setTimeout(
      () => controller.abort(),
      TIMEOUT_SIN_NOVEDADES_MS
    );
    const hayNovedades = () => {
      if (textoCompleto) return;
      clearTimeout(timerSinNovedades);
      timerSinNovedades = setTimeout(
        () => controller.abort(),
        TIMEOUT_SIN_NOVEDADES_MS
      );
    };
    const cancelarTimers = () => {
      clearTimeout(timerMaximo);
      clearTimeout(timerSinNovedades);
    };
    // Para poder elegir el aviso despues: si llego la respuesta pero venia mal,
    // el problema no fue la conexion.
    let llegoRespuesta = false;

    try {
      const postChat = (body) =>
        fetch(`${API_BASE}/chat/stream`, {
          method: "POST",
          headers: { "Content-Type": "application/json" },
          body: JSON.stringify(body),
          signal: controller.signal,
        });

      // Con id, el backend solo anexa el ultimo mensaje: no hace falta mandar
      // el historial. Sin id, se manda todo para que la conversacion nueva
      // arranque con contexto.
      // Al backend solo le sirven rol y texto (no las tools que se mostraron).
      const historial = newMessages.map(({ role, content }) => ({
        role,
        content,
      }));
      const conversationId = conversationIdRef.current;
      let response = await postChat(
        conversationId
          ? { messages: [userMessage], conversation_id: conversationId }
          : { messages: historial }
      );

      // 404 con id: la conversacion ya no existe en el backend (se borro).
      // Se reintenta una vez como conversacion nueva, con el historial completo.
      if (response.status === 404 && conversationId) {
        conversationIdRef.current = null;
        response = await postChat({ messages: historial });
      }
      llegoRespuesta = true;

      // /chat/stream responde text/event-stream, no JSON. Parsear el cuerpo con
      // response.json() consume el stream entero y falla con "Unexpected
      // character at line 1", porque el cuerpo empieza con "event:".
      if (!response.ok) {
        updateAssistant({ content: AVISO_SERVIDOR });
        return;
      }

      const reader = response.body.getReader();
      const decoder = new TextDecoder("utf-8");
      let buffer = "";

      // El estado del SSE (evento y datos) tiene que sobrevivir entre chunks:
      // un evento puede quedar partido entre dos lecturas del reader.
      let currentEvent = null;
      let currentData = [];

      const processEvent = () => {
        const data = currentData.join("\n");

        if (currentEvent === "conversation_id" && data) {
          const id = Number(data.trim());
          if (Number.isInteger(id) && id > 0) conversationIdRef.current = id;
        } else if (currentEvent === "tool_call" && data) {
          // El modelo decidio usar una herramienta: aparece girando.
          const llamada = parseJson(data);
          if (llamada) {
            updateAssistant((actual) => ({
              tools: [
                ...(actual.tools || []),
                {
                  id: llamada.id || null,
                  name: llamada.tool_name,
                  input: llamada.input || {},
                  status: "running",
                },
              ],
            }));
          }
        } else if (currentEvent === "tool_output") {
          // La herramienta termino. Se empareja por `id`: corren en paralelo y
          // pueden terminar en otro orden. Sin `id` (un backend viejo, que
          // manda el resultado en crudo) se marca la primera que siga girando.
          const salida = parseJson(data);
          updateAssistant((actual) => {
            const tools = [...(actual.tools || [])];
            const enCurso = (t) => t.status === "running";
            let i = salida?.id
              ? tools.findIndex((t) => enCurso(t) && t.id === salida.id)
              : -1;
            if (i < 0 && salida?.tool_name) {
              i = tools.findIndex(
                (t) => enCurso(t) && t.name === salida.tool_name
              );
            }
            if (i < 0) i = tools.findIndex(enCurso);
            if (i < 0) return {};
            tools[i] = {
              ...tools[i],
              status: salida?.status === "error" ? "error" : "done",
            };
            return { tools };
          });
        } else if (currentEvent === "text" && data) {
          accumulatedText += data;
          updateAssistant({ content: accumulatedText });
        } else if (currentEvent === "final_text" && data) {
          // El backend manda el mensaje final del LLM, que tiene los espacios
          // correctos. Reemplaza lo acumulado por tokens sin agregar otro globo.
          accumulatedText = data;
          textoCompleto = true;
          updateAssistant({ content: accumulatedText, incompleta: false });
          // El texto ya esta completo: el tiempo restante es solo el TTS.
          // No abortar la conexion mientras se genera el audio.
          cancelarTimers();
        } else if (currentEvent === "audio" && data) {
          // El backend emite `audio` recien despues de escribir el archivo,
          // asi que no hace falta hacer polling.
          playAudio(`${API_BASE}${data.trim()}`);
        } else if (currentEvent === "error") {
          console.error("El backend reporto un error en el stream", data);
          // El backend usa `error` para dos cosas: si llega despues de
          // `final_text` fallo solo el audio y el texto esta bien; si llega
          // antes, fallo el LLM a mitad de la respuesta.
          if (!accumulatedText) {
            updateAssistant({ content: AVISO_SERVIDOR });
          } else if (!textoCompleto) {
            updateAssistant({ incompleta: true });
          }
        } else if (currentEvent === "done") {
          setIsLoading(false);
        }

        currentEvent = null;
        currentData = [];
      };

      const handleLine = (rawLine) => {
        if (rawLine.endsWith("\r")) rawLine = rawLine.slice(0, -1);

        if (rawLine === "") {
          processEvent();
          return;
        }
        if (rawLine.startsWith(":")) return;

        const colon = rawLine.indexOf(":");
        const field = colon === -1 ? rawLine : rawLine.slice(0, colon);
        let fieldValue = colon === -1 ? "" : rawLine.slice(colon + 1);
        if (fieldValue.startsWith(" ")) fieldValue = fieldValue.slice(1);

        if (field === "event") currentEvent = fieldValue;
        else if (field === "data") currentData.push(fieldValue);
      };

      while (true) {
        const { done, value } = await reader.read();
        if (done) break;
        hayNovedades();

        buffer += decoder.decode(value, { stream: true });
        const lines = buffer.split("\n");
        buffer = lines.pop();

        for (const line of lines) handleLine(line);
      }

      // Si el backend cierra sin la linea en blanco final, no perder el evento.
      if (buffer) handleLine(buffer);
      if (currentData.length > 0) processEvent();

      // El stream termino sin `final_text` (el servidor cerro la conexion a
      // mitad de la respuesta, sin error de red): lo que hay es solo una parte.
      if (accumulatedText && !textoCompleto) {
        updateAssistant({ incompleta: true });
      }

    } catch (error) {
      console.error("Chat error:", error);

      // `AbortError` con esta forma solo lo dispara nuestro `setTimeout`, o sea
      // que es un timeout. Si llego la respuesta pero algo fallo despues, el
      // problema fue del servidor; si no llego nada, de la conexion.
      const porTiempo = error?.name === "AbortError";
      const aviso = porTiempo
        ? AVISO_TIMEOUT
        : llegoRespuesta
          ? AVISO_SERVIDOR
          : AVISO_CONEXION;

      if (!accumulatedText) {
        // Reemplaza el placeholder; no agrega una segunda burbuja de asistente.
        updateAssistant({ content: aviso });
      } else if (!textoCompleto) {
        // Se corto a mitad de la respuesta: el texto que llego se deja, pero
        // marcado, para que no parezca que la respuesta termina ahi.
        updateAssistant({ incompleta: true });
      }
      // Si el texto ya estaba completo (fallo solo el audio), no se toca.
    } finally {
      cancelarTimers();
      setIsLoading(false);
      // Si la respuesta se corto (timeout, error), ninguna herramienta puede
      // quedar girando para siempre.
      updateAssistant((actual) =>
        actual.tools?.some((t) => t.status === "running")
          ? {
              tools: actual.tools.map((t) =>
                t.status === "running" ? { ...t, status: "stopped" } : t
              ),
            }
          : {}
      );
    }
  };

  const clearChat = () => {
    setMessages([]);
    // Limpiar el chat arranca una conversacion nueva en el backend.
    conversationIdRef.current = null;
  };

  const closeIcon = (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      className="h-4 w-4"
    >
      <path d="M18 6 6 18M6 6l12 12" />
    </svg>
  );

  const sendIcon = (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="h-4 w-4"
    >
      <path d="M22 2 11 13M22 2l-7 20-4-9-9-4Z" />
    </svg>
  );

  const trashIcon = (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      className="h-4 w-4"
    >
      <path d="M3 6h18M8 6V4a2 2 0 0 1 2-2h4a2 2 0 0 1 2 2v2m3 0v14a2 2 0 0 1-2 2H7a2 2 0 0 1-2-2V6" />
    </svg>
  );

  const copyIcon = (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="h-3.5 w-3.5"
    >
      <rect x="9" y="9" width="12" height="12" rx="2" />
      <path d="M5 15H4a2 2 0 0 1-2-2V4a2 2 0 0 1 2-2h9a2 2 0 0 1 2 2v1" />
    </svg>
  );

  const checkIcon = (
    <svg
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.5"
      strokeLinecap="round"
      strokeLinejoin="round"
      className="h-3.5 w-3.5"
    >
      <path d="M20 6 9 17l-5-5" />
    </svg>
  );

  return (
    <>
      <audio ref={audioRef} className="hidden" crossOrigin="anonymous" />

       {isOpen && (
         /*
           En mobile el panel no llega al borde inferior de la pantalla: deja
           una franja de 6rem para el boton flotante. Si el panel la tapara, el
           boton quedaria debajo y no habria forma de cerrar el chat tocando
           el logo (que es lo mismo que hace la cruz).

           Y `opacity-0` mientras no este listo: el panel se pinta invisible y
           la animacion arranca solo cuando ya esta todo cargado (ver
           `isReady`). `pointer-events-none` para que, en esa franja, no se
           pueda tocar nada invisible.
         */
         <div className={`${isReady ? "animate-pop-in" : "opacity-0 pointer-events-none"} fixed z-50 flex flex-col overflow-hidden border border-gray-300 bg-white shadow-panel bottom-24 right-0 h-[calc(100dvh-6rem)] w-full rounded-2xl sm:bottom-24 sm:right-6 sm:h-[min(36rem,calc(100dvh-8rem))] sm:w-[min(22rem,calc(100vw-3rem))] sm:rounded-2xl`}>
           <header className="flex items-center gap-3 bg-[linear-gradient(to_right,#4f46e5,#db2777)] px-4 py-3">
             <img
               src={AVATAR_SRC}
               alt="Avatar de Euler"
               className="h-9 w-9 rounded-full border-2 border-white object-cover shadow-bubble"
             />
             <div className="flex-1">
               {/*
                 Etiqueta "Beta": el mismo aviso va en el boton flotante
                 (`public/iniciar.js`). Va con `border` y no con `ring`: el
                 ring de Tailwind es un box-shadow que dentro del Shadow DOM
                 computa en `none` (ver el comentario de arriba).
               */}
               <h2 className="flex items-center gap-1.5 text-sm font-semibold leading-tight text-white">
                 Euler
                 <span className="rounded-full border border-white/50 bg-white/20 px-1.5 py-px text-[10px] font-semibold uppercase leading-tight tracking-wider text-white">
                   Beta
                 </span>
               </h2>
               <p className="flex items-center gap-1.5 text-xs text-white/90">
                 <span className="inline-block h-1.5 w-1.5 rounded-full bg-green-200" />
                 En línea
               </p>
             </div>
             <button
               className="flex h-8 w-8 items-center justify-center rounded-full text-white transition-colors hover:bg-white/25 cursor-pointer"
               aria-label="Cerrar chat"
               onClick={() => setIsOpen(false)}
             >
               {closeIcon}
             </button>
           </header>

           <div className="relative h-40 bg-[radial-gradient(circle_at_top,#8b5cf6,#6366f1_55%,#4f46e5)] flex items-center justify-center">
             <img
               src={AVATAR_SRC}
               alt="Avatar de Euler"
               className="h-36 w-36 drop-shadow-[0_6px_16px_rgba(15,23,42,0.25)]"
             />
           </div>

           <div
             ref={scrollRef}
             className="flex-1 space-y-2.5 overflow-y-auto bg-gray-100 px-3 py-3"
           >
             {messages.length === 0 && (
               <div className="flex flex-col items-center gap-1.5 pt-6 text-center">
                 <p className="text-sm text-gray-600">
                   ¡Hola! Soy Euler, tu asistente virtual.
                 </p>
                 <p className="text-xs text-gray-500">
                   Escribe un mensaje para comenzar.
                 </p>
               </div>
             )}
             {messages.map((msg, index) =>
               // El globo del asistente arranca vacio: es donde se va
               // acumulando el stream. Hasta que llega la primera palabra no
               // se dibuja: solo se ven los tres puntitos y, si el modelo ya
               // esta usando herramientas, la lista de herramientas.
               msg.role === "assistant" && !msg.content && !msg.tools?.length ? null : (
               <div
                 key={index}
                 className={`flex ${
                   msg.role === "user" ? "justify-end" : "justify-start"
                 }`}
               >
                 {msg.role === "user" ? (
                   <div className="max-w-[80%] rounded-2xl rounded-br-md bg-[linear-gradient(to_right,#4f46e5,#7c3aed)] px-3 py-2 text-[13px] leading-snug whitespace-pre-wrap text-white shadow-bubble">
                     <RichText text={msg.content} variant="user" />
                   </div>
                 ) : (
                   <div className="flex max-w-[80%] min-w-0 flex-col items-start gap-1.5">
                     <ToolActivity tools={msg.tools} />
                     {msg.content && (
                       <div className="group relative max-w-full">
                         <div className="rounded-2xl rounded-bl-md border border-gray-300 bg-white px-3 py-2 text-[13px] leading-snug text-gray-800 shadow-bubble select-text">
                           <RichText text={msg.content} variant="assistant" />
                           {msg.incompleta && (
                             <p className="mt-2 border-t border-gray-200 pt-1.5 text-[11px] leading-snug text-gray-500 italic">
                               {AVISO_INCOMPLETA}
                             </p>
                           )}
                         </div>
                         <CopyButton text={plainText(msg.content)} />
                       </div>
                     )}
                   </div>
                 )}
               </div>
               )
             )}
             {isLoading && (
               <div className="flex items-center justify-start gap-1 py-1">
                 <span className="flex items-center gap-1 rounded-full bg-white px-3 py-2.5 shadow-bubble">
                   <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-gray-500 [animation-delay:0ms]" />
                   <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-gray-500 [animation-delay:150ms]" />
                   <span className="h-1.5 w-1.5 animate-bounce rounded-full bg-gray-500 [animation-delay:300ms]" />
                 </span>
               </div>
             )}
           </div>

           <div className="border-t border-gray-300 bg-white px-3 py-3">
             <form
               className="flex items-center gap-2"
               onSubmit={(e) => {
                 e.preventDefault();
                 sendMessage();
               }}
             >
               <button
                 type="button"
                 className="flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-gray-500 transition-colors hover:bg-gray-200 hover:text-gray-800 cursor-pointer"
                 aria-label="Borrar conversación"
                 onClick={clearChat}
               >
                 {trashIcon}
               </button>
               <input
                 type="text"
                 className="h-9 min-w-0 flex-1 rounded-full border border-gray-300 bg-gray-100 px-4 text-sm text-gray-900 placeholder-gray-500"
                 placeholder="Escribe tu mensaje..."
                 value={inputValue}
                 onChange={(e) => setInputValue(e.target.value)}
                 disabled={isLoading}
               />
               <button
                 type="submit"
                 className="flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-[linear-gradient(to_right,#4f46e5,#7c3aed)] text-white shadow-float transition-transform hover:scale-105 disabled:opacity-50 cursor-pointer"
                 aria-label="Enviar mensaje"
                 disabled={isLoading || !inputValue.trim()}
               >
                 {sendIcon}
               </button>
             </form>
           </div>
         </div>
       )}
    </>
  );
};
