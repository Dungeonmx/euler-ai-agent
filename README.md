# Euler AI Agent

Agente de IA con avatar 3D, voz natural y chat en tiempo real, **incrustable en cualquier web con una sola línea de HTML**.

## Características

- **Chat con LLM local** — Modelo LFM2.5-1.2B ejecutado con llama.cpp
- **Text-to-Speech natural** — Qwen3-TTS con API de inferencia
- **Avatar 3D con lip-sync** — Three.js + wawa-lipsync en tiempo real
- **Visualizador de audio** — Animación de ondas del audio generado
- **Widget embebible** — Shadow DOM + carga diferida, se agrega con un `<script>` y no toca el sitio anfitrión
- **Base de conocimiento de la facultad** — el agente busca y lee una base en Markdown (materias, trámites, calendario, Consejo Directivo…) con tools propias

## Estructura del proyecto

```
euler-ai-agent/
├── euler-backend/
│   ├── src/
│   │   ├── main.py          # Punto de entrada (FastAPI + uvicorn)
│   │   ├── api.py           # Endpoints: /chat, /audio/{filename} + CORS
│   │   ├── tts.py           # Motor TTS (API Qwen3-TTS)
│   │   └── v2g.py           # Voice to Gesture (Audio2Face)
│   ├── .models/             # Modelo LLM (ignorados en git)
│   │   └── LFM2.5-1.2B-Instruct-Q4_K_M.gguf
│   ├── audios/
│   │   └── generated/              # Audios generados (ignorados en git)
│   ├── animaicones/         # Animaciones USD generadas
│   ├── docker-compose.yml  # llama.cpp container
│   └── requerimentes.txt    # Dependencias Python
└── euler-frontend/
    ├── public/
    │   ├── iniciar.js       # EL SNIPPET: el archivo que se incrusta
    │   ├── models/          # Avatar 3D (.glb)
    │   └── images/          # Avatar del botón
    ├── src/
    │   ├── main.jsx         # Entry del bundle del widget
    │   ├── mount.jsx        # Montaje en Shadow DOM
    │   ├── config.js        # Rutas absolutas y comunicación entre bundles
    │   ├── components/
    │   │   ├── ChatWidget.jsx   # Panel de chat ( acá van los cambios visuales )
    │   │   ├── Avatar.jsx       # Avatar 3D con wawa-lipsync
    │   │   └── Experience.jsx   # Escena Three.js
    │   ├── index.css        # Estilos del widget
    │   └── App.jsx
    ├── index.html           # Carga el snippet real; solo lo usa `npm run dev`
    ├── package.json
    └── vite.config.js
```

## Requisitos

- Python 3.10+
- Node.js 18+ (o Bun)
- Docker (para llama.cpp)
- CPU (el backend corre en CPU, GPU es opcional)

---

## Instalación paso a paso

### Paso 1 — Clonar el repositorio

```bash
git clone https://github.com/Dungeonmx/euler-ai-agent.git
cd euler-ai-agent
```

### Paso 2 — Configurar el backend

```bash
cd euler-backend

# Crear entorno virtual
python3 -m venv .venv

# Activar entorno virtual
source .venv/bin/activate

# Instalar dependencias
pip install -r requerimentes.txt
```

### Paso 3 — Crear la carpeta donde se almacenaran los audios generados

```bash
mkdir -p audios/generated
```

### Paso 4 — Iniciar llama.cpp (servidor LLM) e iniciar qwen3tts.cpp (servidor TTS)

Primero descarga los modelos en la carpeta `.models/`
- https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF/resolve/main/qwen-talker-1.7b-customvoice-Q4_K_M.gguf?download=true
- https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF/resolve/main/qwen-tokenizer-12hz-Q4_K_M.gguf?download=true
- https://huggingface.co/viniciusianni/LFM2.5-1.2B-Instruct-Q4_K_M-GGUF/resolve/main/lfm2.5-1.2b-instruct-q4_k_m.gguf?download=true

```bash
mkdir .models && \
curl -L -o .models/qwen-talker-1.7b-customvoice-Q4_K_M.gguf https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF/resolve/main/qwen-talker-1.7b-customvoice-Q4_K_M.gguf?download=true && \
curl -L -o .models/qwen-tokenizer-12hz-Q4_K_M.gguf https://huggingface.co/Serveurperso/Qwen3-TTS-GGUF/resolve/main/qwen-tokenizer-12hz-Q4_K_M.gguf?download=true && \
curl -L -o .models/LFM2.5-1.2B-Instruct-Q4_K_M.gguf https://huggingface.co/viniciusianni/LFM2.5-1.2B-Instruct-Q4_K_M-GGUF/resolve/main/lfm2.5-1.2b-instruct-q4_k_m.gguf?download=true
```

Luego lanza los contenedores

```bash
docker compose -f docker-compose.yml up -d
```

Esto inicia el servidor llama.cpp en `http://localhost:8010` y el servidor qwen3tts.cpp en `http://localhost:8019`.

Verifica que está corriendo:

```bash
curl http://localhost:8010/health
```

### Paso 5 — Iniciar el backend (API + TTS)

```bash
# Desde euler-backend/ (con el venv activado)
python src/main.py
```

Verás:
```
INFO:     Started server process
INFO:     Uvicorn running on http://0.0.0.0:8000
```

La API estará disponible en `http://localhost:8000`.

### Paso 6 — Configurar el frontend

```bash
cd euler-frontend

# Con Bun (recomendado):
bun install

# O con npm:
npm install
```

### Paso 7 — Iniciar el frontend

```bash
# Con Bun:
bun dev

# O con npm:
npm run dev
```

El frontend estará disponible en `http://localhost:5173`.

---

## El widget: cómo se mete en una web externa

### La línea que se agrega al sitio

En el HTML de cualquier página, antes de `</body>`:

```html
<script src="https://www.ing.unlpam.edu.ar/euler/js/iniciar.js"
        data-api="https://api.ing.unlpam.edu.ar"></script>
```

Eso es todo. El sitio anfitrión **no instala nada, no compila nada y no toca su CSS**. El script va con `async`, así que no frena el renderizado de la página.

### Qué pasa por detrás

Son dos archivos, con dos costos bien distintos:

| Archivo | Qué es | Cuándo se descarga |
|---|---|---|
| `iniciar.js` | El snippet. Dibuja el botón flotante con DOM plano. **6 KB (3 KB con gzip).** | Al cargar la página |
| `euler-chat.js` | El chatbot: React + three.js + Tailwind. **1,2 MB (332 KB con gzip).** | Recién cuando el visitante toca el botón |
| `models/*.glb` | El avatar 3D. **11 MB.** | Recién cuando se abre el panel |

La carga diferida es lo que hace que esto sea aceptable en una página pública: un visitante que nunca abre el chatbot se descarga **3 KB**, no 1,2 MB.

Por qué no se rompe el sitio anfitrión:

- **Shadow DOM** — el widget se monta en su propio árbol de estilos. El CSS de la página no lo alcanza y el del widget no sale. Da igual si el sitio tiene un `* { box-sizing }` o un `button { font-family }` agresivo.
- **Estilos inline en el host** — la geometría y el `z-index` van como estilos inline, que ganan contra cualquier selector de la página.
- **Rutas absolutas** — los assets se resuelven contra la URL del widget, no contra la de la página. Sin esto, el avatar daría 404 en cualquier sitio que no tenga un `/images/robot.svg`.
- **CORS en el backend** — sin `CORSMiddleware` el navegador bloquea el `fetch` antes de que llegue al servidor.

### Atributos del snippet

| Atributo | Para qué sirve | Si se omite |
|---|---|---|
| `data-api` | URL del backend de la API | Usa rutas relativas (solo sirve al probar en local) |
| `data-base` | Carpeta donde vive el resto de los archivos | Usa la misma carpeta que el `iniciar.js` |

### Cómo trabajar con los cambios

Hay **dos escenarios distintos**, y cada uno necesita un número distinto de terminales.

#### A) Cambiar cosas — lo que se usa el 99% del tiempo

**Dos terminales:**

```bash
# Terminal 1 — Backend
cd ~/Dev/euler-ai-agent/euler-backend
python src/main.py                                          # http://localhost:8000

# Terminal 2 — Frontend
cd ~/Dev/euler-ai-agent/euler-frontend
npm run dev                                                 # http://localhost:5173
```

Abrís **`http://localhost:5173`**. Aparece el botón flotante abajo a la derecha, igual
que en producción, porque el `index.html` de desarrollo carga el mismo `iniciar.js` que
usa cualquier sitio externo. El proxy de Vite le manda los mensajes al backend, así que
**el chat responde**.

Acá tenés **HMR**: editás, guardás, el navegador se actualiza solo. No hay que recompilar.

#### B) Verlo embebido en una página ajena

**Tres terminales**, porque estás simulando tres servidores reales:

```bash
# Terminal 1 — Backend
cd ~/Dev/euler-ai-agent/euler-backend
python src/main.py                                          # http://localhost:8000

# Terminal 2 — Los archivos del widget
cd ~/Dev/euler-ai-agent/euler-frontend
npm run build && npm run preview                            # http://localhost:4173

# Terminal 3 — La página que lo incrusta
cd ~/Dev/pagina-gatitos
python3 -m http.server 5174                                # http://localhost:5174
```

Abrís **`http://localhost:5174`**.

> **Importante:** `pagina-gatitos` **no contiene el chatbot**. Es un HTML con una sola
> línea relevante:
>
> ```html
> <script src="http://localhost:4173/iniciar.js" data-api="http://localhost:8000"></script>
> ```
>
> Pide `iniciar.js` al **4173**. Si el terminal 2 no está levantado, ese script da 404, no
> se dibuja el botón, y el sitio se ve normal sin ningún error que te avise. **Ese es el
> síntoma más confuso: si en 5174 no aparece nada, falta el `npm run preview`.**

Si vas a iterar sobre el build: editás → `npm run build` → recargás. ~3 segundos, y es el
mismo ciclo que va a tener la página de la facultad.

#### Tabla de puertos

| Puerto | Quién lo levanta | Qué se ve |
|---|---|---|
| **8000** | `python src/main.py` | La API del chat. No se navega. |
| **4173** | `npm run preview` | **Nada.** Es solo la carpeta de archivos. |
| **5173** | `npm run dev` | El chatbot suelto, con su botón flotante. |
| **5174** | `http.server` en `pagina-gatitos` | La veterinaria **con el chatbot abajo a la derecha**. |

`localhost:4173` da 404 a propósito: `dist/` no tiene `index.html`, porque el widget no
es una página, es un componente que se inyecta en la de otro.

> **Nota sobre puertos:** `npm run dev` (5173) y `npm run preview` (4173) sí pueden correr
> juntos, van a puertos distintos. Lo que no pueden es competir por el mismo: por eso
> ambos tienen `strictPort: true`, así que si el puerto está ocupado Vite **falla** en vez
> de correrse silenciosamente a otro y robarle el puerto a `pagina-gatitos`.


### Dónde se hacen los cambios visuales

Todo en `euler-frontend/`:

| Qué querés cambiar | Dónde |
|---|---|
| Colores, tamaños, posición, textos del **panel** | `src/components/ChatWidget.jsx` |
| **Negritas, links y cursivas** en las respuestas | `src/components/RichText.jsx` |
| El **botón de copiar** la respuesta | `src/components/CopyButton.jsx` |
| **Saneado del texto** que devuelve el LLM | `src/sanitize.js` |
| El **botón flotante** | `public/iniciar.js` (está en CSS plano, arriba del archivo) |
| Animaciones, tipografía, **sombras** | `src/index.css` |
| El avatar de Euler (robotito) | `public/images/robot.svg` |

El avatar es **un solo archivo SVG** compartido por el botón flotante y por el header del
panel, y lleva sus propias animaciones declaradas adentro (parpadeo, balanceo y latido de
las antenas). Al ir cargado con `<img>`, un SVG no puede tocar el CSS ni el DOM de la
página de afuera, que es justo el aislamiento que se quiere.

El botón NO se dibuja en React, a propósito: si se dibujara en los dos lados (en el snippet y en el widget), cada cambio visual habría que aplicarlo en dos lugares y tarde o temprano se desincronizan. Por eso el snippet dibuja el botón y React solo el panel.

El botón flotante es un **interruptor**: si el chat está cerrado lo abre, y si está
abierto lo cierra, igual que la cruz. Como el botón y el panel son dos bundles
distintos, se avisan con eventos (`euler:chat:open`, `euler:chat:close`,
`euler:chat:state`).

> **Ojo con los degradados.** Van escritos como `bg-[linear-gradient(to_right,#4f46e5,#db2777)]` y no como `bg-linear-to-r from-indigo-500 to-pink-500`. Las utilidades de gradiente de Tailwind v4 dependen de `@property`, que **no funciona dentro de un Shadow DOM**: el `--tw-gradient-stops` queda inválido y el degradado desaparece sin dar ningún error en la consola. Está documentado en `ChatWidget.jsx`.

> **Lo mismo pasa con las sombras.** `shadow-sm` y `shadow-2xl` también se apoyan en
> `@property` (`--tw-shadow`, `--tw-ring-shadow`, …), así que dentro del Shadow DOM el
> `box-shadow` compute en `none` y el panel se queda sin sombra: blanco sobre una página
> blanca, invisible. Las sombras van escritas a mano en clases propias
> (`.shadow-panel`, `.shadow-bubble`, `.shadow-float`) en `src/index.css`.

### Que el bot no pueda inyectar código

La respuesta del LLM es texto sin confiable: se lo trata como si viniera de cualquiera.
Hay tres capas, de la más fuerte a la más débil:

1. **El render.** Las respuestas se arman con nodos de React (`src/components/RichText.jsx`),
   nunca con `dangerouslySetInnerHTML`. React escapa el HTML, así que un `<script>` se
   muestra como texto y no se ejecuta.
2. **El saneado** (`src/sanitize.js`). Antes de pintar, el texto pasa por `sanitizeText()`:
   se borran los bloques de código ejecutable (`<script>`, `<iframe>`, `<svg>`, …), los tags
   HTML conocidos, los tags con manejadores de evento (`onerror=`, `onclick=`, …), los
   bloques de PHP (`<?php … ?>`) y los comentarios. Los links solo se vuelven `<a>` si el
   esquema es `http` o `https`: un `javascript:` en un `href` se ejecuta con un click.
   Es la red de seguridad para el día que alguien meta un `innerHTML` sin querer.
3. **El prompt** (backend). `euler-backend/prompts/system_prompt.md` le pide al modelo
   Markdown simple (negritas, listas, tablas, enlaces con texto ancla corto), le prohíbe
   generar código y lo limita al rol institucional.

El botón de copiar también copia el texto ya saneado, así que al portapapeles no viaja
markup.

### Antes de subir a producción

1. Subir el contenido de `euler-frontend/dist/` al servidor, en la ruta que apunte el `src` del snippet.
2. Poner `CORS_ORIGINS` en el `.env` del backend con los dominios reales, en vez del `*` por defecto:
   ```
   CORS_ORIGINS=https://www.ing.unlpam.edu.ar,https://ing.unlpam.edu.ar
   ```
   Sin esto, en un dominio real el chat no responde nada (aunque en local funcione, porque el proxy de Vite oculta el problema).
3. Dejar `SYSTEM_PROMPT` vacía (o sin definir) en el `.env` del servidor: si tiene un valor, reemplaza a `prompts/system_prompt.md` y el modelo sigue con las reglas viejas. Al arrancar, el log dice de dónde se tomó el prompt.

---

## System prompt y formato de las respuestas

El prompt está en `euler-backend/prompts/system_prompt.md`, versionado junto al código. Se relee solo cuando el archivo cambia, así que un ajuste se toma en la consulta siguiente sin reiniciar. `SYSTEM_PROMPT_FILE` apunta a otro archivo; `SYSTEM_PROMPT`, si tiene valor, reemplaza al archivo.

Define el rol institucional (orientar, no enseñar contenidos de las materias), el uso de las tools, los enlaces (siempre con texto ancla corto) y el formato: el modelo responde en **Markdown** con títulos, listas, tablas y negritas.

Ese Markdown tiene dos destinos:

- **El widget** lo dibuja con `euler-frontend/src/components/RichText.jsx`: títulos, listas (con sublistas), tablas con scroll horizontal, citas para advertencias, negritas, cursivas y enlaces. Las URLs sueltas largas se muestran acortadas (`dominio/…/archivo.pdf`).
- **El TTS** recibe el texto sin marcas (`euler-backend/src/models/texto_voz.py`): se leen los textos de los enlaces pero no las URLs, y los títulos, ítems y filas de tabla terminan en punto para que la voz haga la pausa.

Las tools codifican las URLs que vienen de la base (`models/tools/_urls.py`): algunas tienen espacios y tildes, y el modelo las copiaba tal cual, rompiendo el enlace.

---

## Endpoints de la API


### POST /chat

Envía un mensaje y recibe la respuesta del LLM + audio sintetizado.

**Cuerpo de la solicitud:**

```json
{
  "messages": [
    { "role": "user", "content": "Hola, ¿cómo estás?" }
  ]
}
```

**Respuesta:**

```json
{
  "messages": [
    { "role": "user", "content": "Hola, ¿cómo estás?" },
    { "role": "assistant", "content": "¡Hola! Estoy bien, ¿y tú?" }
  ],
  "audio_url": "/audio/assistant_20260817_142010_abc12345.wav"
}
```

**Ejemplo con curl:**

```bash
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"Hola, ¿cómo estás?"}]}'
```

**Con respuesta formateada:**

```bash
curl -s -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"Cuéntame un chiste"}]}' | python3 -m json.tool
```

**Con historial de conversación (múltiples mensajes):**

```bash
curl -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{
    "messages": [
      {"role": "user", "content": "Mi nombre es Benjamín"},
      {"role": "assistant", "content": "¡Hola Benjamín!"},
      {"role": "user", "content": "¿Cómo me llamo?"}
    ]
  }'
```

### GET /audio/{filename}

Descarga el audio generado.

**Ejemplo con curl (usando el filename de la respuesta anterior):**

```bash
curl -o audio.wav http://localhost:8000/audio/assistant_20260817_142010_abc12345.wav
```

### GET /conversations/{id}

Devuelve una conversación guardada. Cada mensaje lleva un `timestamp` en UTC
(ISO 8601) que pone el servidor: el del usuario es la hora en que llegó la
pregunta y el del asistente, la hora en que la respuesta quedó lista (antes de
generar el audio). Los mensajes guardados antes de este cambio no lo tienen.

```bash
curl -s http://localhost:8000/conversations/1 | python3 -m json.tool
```

```json
{
  "id": 1,
  "messages": {
    "messages": [
      { "role": "user", "content": "¿Qué carreras hay?", "hash": "…", "timestamp": "2026-12-12T14:03:22.123456+00:00" },
      { "role": "assistant", "content": "…", "source": "llm", "cacheable": true, "audio": "/audio/assistant_….wav", "timestamp": "2026-12-12T14:03:27.891011+00:00" }
    ]
  },
  "last_activity": "2026-12-12T14:03:31.002003Z",
  "expires_at": "2026-12-12T15:03:31.002003Z"
}
```

Para que los mensajes se anexen a la misma conversación, enviá en cada turno el
`conversation_id` que devuelve la respuesta (en `/chat/stream`, el evento
`conversation_id`).

### CRUD /datos-entrenamiento

Documentos que se usan como datos de entrenamiento. Requiere que la tabla exista:

```bash
cd euler-backend && .venv/bin/alembic upgrade head
```

| Método | Ruta | Descripción |
|--------|------|-------------|
| `POST` | `/datos-entrenamiento` | Crea un documento |
| `GET` | `/datos-entrenamiento?page=1&per_page=20` | Lista los documentos (paginado) |
| `GET` | `/datos-entrenamiento/{id}` | Obtiene un documento |
| `PUT` | `/datos-entrenamiento/{id}` | Reemplaza título y contenido |
| `DELETE` | `/datos-entrenamiento/{id}` | Elimina un documento |

**Cuerpo de la solicitud (`POST` y `PUT`):**

```json
{
  "titulo": "Reglamento académico",
  "contenido": "Texto completo del documento..."
}
```

**Respuesta de un documento:**

```json
{
  "id": 1,
  "titulo": "Reglamento académico",
  "contenido": "Texto completo del documento...",
  "created_at": "2026-10-29T14:20:10.123456Z"
}
```

**Respuesta del listado:**

```json
{
  "items": [
    {
      "id": 1,
      "titulo": "Reglamento académico",
      "contenido": "Texto completo del documento...",
      "created_at": "2026-10-29T14:20:10.123456Z"
    }
  ],
  "total": 1,
  "page": 1,
  "per_page": 20,
  "pages": 1
}
```

**Ejemplos con curl:**

```bash
# Crear
curl -X POST http://localhost:8000/datos-entrenamiento \
  -H "Content-Type: application/json" \
  -d '{"titulo":"Reglamento académico","contenido":"Texto completo del documento..."}'

# Listar (paginado)
curl -s "http://localhost:8000/datos-entrenamiento?page=1&per_page=20" | python3 -m json.tool

# Obtener uno
curl -s http://localhost:8000/datos-entrenamiento/1 | python3 -m json.tool

# Actualizar (reemplazo total: se envían ambos campos)
curl -X PUT http://localhost:8000/datos-entrenamiento/1 \
  -H "Content-Type: application/json" \
  -d '{"titulo":"Reglamento 2026","contenido":"Texto actualizado..."}'

# Eliminar
curl -X DELETE http://localhost:8000/datos-entrenamiento/1
```

Validaciones: `titulo` entre 1 y 500 caracteres, `contenido` no vacío (se recorta con `strip`), `page >= 1` y `per_page` entre 1 y 100. Un `id` inexistente devuelve `404`; un cuerpo inválido, `422`. El esquema interactivo está en `http://localhost:8000/docs`.

### GET /documentos-conversor/formatos

Lista los formatos que acepta el conversor de documentos.

```bash
curl -s http://localhost:8000/documentos-conversor/formatos | python3 -m json.tool
```

```json
{
  "formats": [
    {
      "extension": ".pdf",
      "mime_type": "application/pdf",
      "description": "Documento PDF"
    },
    {
      "extension": ".docx",
      "mime_type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
      "description": "Documento Word"
    },
    {
      "extension": ".pptx",
      "mime_type": "application/vnd.openxmlformats-officedocument.presentationml.presentation",
      "description": "Presentacion PowerPoint"
    },
    {
      "extension": ".xlsx",
      "mime_type": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
      "description": "Planilla Excel"
    }
  ]
}
```

### POST /documentos-conversor/convertir

Recibe un documento (`multipart/form-data`, campo `file`) y devuelve su contenido como Markdown: texto plano con títulos, listas y tablas mínimas, listo para alimentar al LLM. Lo convierte [MarkItDown](https://github.com/microsoft/markitdown).

```bash
curl -s -X POST http://localhost:8000/documentos-conversor/convertir \
  -F "file=@reglamento.pdf" | python3 -m json.tool
```

**Respuesta:**

```json
{
  "filename": "reglamento.pdf",
  "extension": ".pdf",
  "markdown": "# Reglamento académico\n\n...",
  "characters": 1234
}
```

**Errores:**

| Código | Motivo |
|--------|--------|
| `400` | El archivo está vacío |
| `413` | Supera el límite de `DOCUMENT_MAX_MB` (20 MB por defecto) |
| `415` | Extensión no soportada |
| `422` | El archivo no se pudo convertir (dañado o no corresponde al formato) |

El endpoint no guarda nada en la base: solo convierte y devuelve el texto. La conversión corre en un hilo aparte para no bloquear el event loop. El límite de tamaño se configura con `DOCUMENT_MAX_MB` en el `.env`.

---

## Base de conocimiento de la facultad

El agente tiene tres tools de solo lectura sobre una base de conocimiento en Markdown, generada a partir de <https://www.ing.unlpam.edu.ar> (627 páginas: fichas de asignaturas con correlativas y contenidos mínimos, planes de estudio, trámites, calendario académico, ingreso, planta docente, actas del Consejo Directivo, etc.). La base no está en este repo; el backend la lee desde la carpeta que indique `KNOWLEDGE_BASE_DIR`.

| Tool | Qué hace |
|---|---|
| `buscar_base_conocimiento(consulta, cantidad=5)` | Búsqueda de texto completo (sin tildes ni mayúsculas, ranking BM25 con bonus por título). Devuelve título, ruta, resumen y un fragmento de cada página |
| `leer_pagina_base_conocimiento(ruta, seccion="", parte=1)` | Contenido de una página. Las largas vienen en partes de `KNOWLEDGE_BASE_MAX_CHARS` caracteres; `seccion` devuelve solo un encabezado o la parte donde aparece un texto. Incluye las páginas enlazadas y la URL de la fuente |
| `listar_base_conocimiento(carpeta="")` | Subcarpetas y páginas de una carpeta, para recorrer la base |

Configuración en `euler-backend/.env`:

```bash
# Carpeta base/ de la base de conocimiento (entre comillas si tiene espacios)
KNOWLEDGE_BASE_DIR="/home/usuario/Documents/base de conocimiento facultad de ingenieria/base"
# Tamaño máximo de cada parte que devuelve leer_pagina_base_conocimiento
KNOWLEDGE_BASE_MAX_CHARS=6000
```

- La base se carga en memoria al arrancar (≈1 s). Si se regenera con `herramientas/actualizar.sh`, hay que reiniciar el backend.
- Si `KNOWLEDGE_BASE_DIR` falta o no existe, el backend arranca igual: se registra un warning y las tools le responden al LLM que la base no está disponible.
- Las rutas que manda el LLM solo se buscan en el índice en memoria; nunca se abre un archivo a partir de ellas.
- El system prompt (`euler-backend/prompts/system_prompt.md`) ya le indica al modelo que consulte la base con `buscar_base_conocimiento` antes de responder sobre la facultad.

Prueba rápida, sin LLM:

```bash
cd euler-backend/src
../.venv/bin/python -c "from models.tools import buscar_base_conocimiento as b; print(b.invoke({'consulta': 'correlativas base de datos'}))"
```

---

## Ejemplos de consultas

Estas son algunas consultas de prueba para verificar que todo funciona:

```bash
# Saludo simple
curl -s -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"Hola"}]}' | python3 -m json.tool
```

```bash
# Pregunta de conocimiento
curl -s -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"¿Cuál es la capital de Francia?"}]}' | python3 -m json.tool
```

```bash
# Pregunta matemática
curl -s -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"Cuánto es 25 por 4?"}]}' | python3 -m json.tool
```

```bash
# Generar audio y descargarlo en un solo comando
curl -s -X POST http://localhost:8000/chat \
  -H "Content-Type: application/json" \
  -d '{"messages":[{"role":"user","content":"Di hola al mundo"}]}' \
  | python3 -c "import sys,json; print(json.load(sys.stdin)['audio_url'])" \
  | xargs -I {} curl -o respuesta.wav "http://localhost:8000/{}"
```
