# BloxBot

![BloxBot encuentra scripts duplicados y posibles backdoors](docs/assets/bloxbot-banner.svg)

Encuentra scripts duplicados y posibles backdoors en tu juego de Roblox. El escaneo no sube tu código a internet; solo sale de tu PC si activas la IA en la nube y confirmas el envío.

Funciona en tu PC junto a Roblox Studio. Es para creadores que tienen muchos scripts mezclados y ya no saben cuál es cuál.

## Lenguajes compatibles

El escaneo de carpetas local puede revisar:

- **Luau** (`.lua`, `.luau`): reglas específicas para Roblox, como `require` por ID, peticiones HTTP, `InsertService:LoadAsset`, `loadstring` y texto codificado.
- **Python** (`.py`): uso de `eval`/`exec`, solicitudes con `requests`, `httpx` o `urllib`, y ejecución de procesos.
- **JavaScript** (`.js`, `.jsx`, `.mjs`, `.cjs`) y **TypeScript** (`.ts`, `.tsx`): uso de `eval`, `new Function`, `fetch`, `axios`, solicitudes HTTP y procesos externos.

En todos los lenguajes también busca archivos duplicados y notas TODO en comentarios. Estos análisis son comprobaciones estáticas sencillas, no un análisis completo de cada lenguaje ni una prueba de que un archivo sea malicioso. Los avisos son pistas para revisar a mano.

**Importante:** el análisis del proyecto local admite estos cuatro lenguajes. El escaneo conectado directamente a Roblox Studio sigue revisando scripts Luau del juego.

El indicador **Languages** de GitHub se calcula automáticamente según los archivos del repositorio; tras subir estos archivos a `main`, GitHub actualizará sus estadísticas de lenguaje.

## Qué revisa

- Scripts duplicados.
- `require(123...)` o `rbxassetid` para cargar módulos externos (riesgo alto). No marca `require(script.Parent.Modulo)`.
- `HttpGet`, `HttpPost` y `RequestAsync` para conexiones a internet (riesgo medio). `DataStore:GetAsync()` no se marca por sí solo.
- `InsertService:LoadAsset()` para cargar recursos (riesgo medio).
- Texto posiblemente oculto: `string.char` con 8 o más números o cadenas con 8 o más escapes (riesgo medio).
- Posibles usos de `loadstring` (riesgo alto). Si se combina con una petición HTTP, BloxBot eleva el aviso y explica que podría bajar código y ejecutarlo.
- TODO olvidados y loops que pueden congelar tu juego.

Cada aviso incluye nivel (alto, medio o bajo), título, explicación y qué revisar. Son pistas para revisar a mano, no pruebas de que exista una backdoor.

Ejemplo ilustrativo de reporte:

```text
Puerta.lua | posible loadstring | línea 12
Monedas.lua | duplicado de Monedas2.lua
```

## Generar un sistema (sin IA)

El primer sistema es **Monedas con tabla de puntos**: dos scripts hechos con plantillas, sin IA ni internet.

1. En BloxBot, elige la carpeta de tu proyecto y pulsa **Generar sistema…**.
2. Revisa cada script y dónde va en Studio.
3. Pulsa **Guardar en la carpeta del proyecto** y confirma. Si algún archivo ya existe, no se guarda nada.
4. BloxBot **no los mete en Studio**: en `ServerScriptService` crea un `Script` por cada uno y pega el código (botón **Copiar este script**).
5. En `Workspace`, crea una `Part`, márcala **Anchored** y añádele la etiqueta (Tag) `Moneda`. Pulsa **Play** y tócala.

Solo el servidor suma monedas; no hay ningún `RemoteEvent` para pedirlas. Esto no evita que un tramposo se teletransporte hasta una moneda. Las monedas **no se guardan** al salir del juego.

## Asistente con memoria del proyecto

Pregunta sobre tu proyecto con la IA local o en la nube (actívala primero; ver abajo).

1. Elige la carpeta, pulsa **Scan project** y luego **Asistente y memoria…**.
2. Guarda notas cortas (por ejemplo: "La moneda del juego se llama Monedas"). Puedes verlas y borrarlas.
3. Escribe una pregunta, elige qué incluir y pulsa **Preguntar**.

- Las notas se guardan sin cifrar en `.bloxbot_memory.json`, dentro de la carpeta del proyecto. Si compartes la carpeta, se van con ella. No pongas contraseñas ni claves.
- Las preguntas y respuestas **no se guardan**, y el asistente no recuerda la pregunta anterior.
- La lista de scripts y avisos es la del último **Scan project**. El código solo se incluye si marcas la casilla (un script, máximo 16 KB).
- Con la IA en la nube, antes de enviar verás **todo** el texto que saldrá de tu PC.
- El asistente solo responde; no cambia archivos.

## IA local (opcional)

BloxBot puede usar un modelo de IA que corre en tu propia PC con [Ollama](https://ollama.com/download). Está **apagada** cada vez que abres BloxBot. No necesita claves ni cuentas.

1. Instala Ollama y ábrelo.
2. En una ventana de comandos, escribe `ollama pull qwen2.5-coder:7b` (descarga de varios GB; necesita internet solo esta vez). En una PC con poca memoria prueba `qwen2.5-coder:3b` y escribe ese nombre en **Modelo**.
3. En BloxBot, elige tu carpeta, pulsa **Scan project** y elige un script `.lua` o `.luau`.
4. Marca **IA local (Ollama)**.
5. Pulsa **Explicar avisos** o **Sugerir arreglo**.
6. Una sugerencia solo aparece en el cuadro de propuesta. Para guardarla, pulsa **Preview diff**, revisa los cambios y pulsa **Apply approved change**. BloxBot pide confirmación y hace una copia de seguridad antes.

Límites: scripts de hasta 16 KB, leídos desde la carpeta de tu PC (no directamente desde Studio). BloxBot solo se conecta a `127.0.0.1:11434` y rechaza los modelos en la nube de Ollama. Para apagar también las funciones en la nube dentro de Ollama, define la variable de Windows `OLLAMA_NO_CLOUD=1`.

## IA en la nube con API key (opcional)

No necesitas instalar un modelo, pero **tu script sale de tu PC**. Está apagada cada vez que abres BloxBot.

1. Crea una API key en la página de tu proveedor:

| Proveedor | Dónde crear la clave | Costo del modelo preestablecido, por 1 millón de tokens (revisado el 30/12/2026) |
|---|---|---|
| Gemini | [aistudio.google.com/apikey](https://aistudio.google.com/apikey) | `gemini-3.8-flash`: tiene nivel gratis con límites. De pago: $0.75 entrada y $3.75 salida hasta el 31/12/2026; $1.50 y $7.50 desde el 01/01/2027 ([precios](https://ai.google.dev/gemini-api/docs/pricing)) |
| Groq | [console.groq.com/keys](https://console.groq.com/keys) | `openai/gpt-oss-120b`: tiene nivel gratis con límites (8,000 tokens por minuto: un script largo puede no caber). De pago: $0.33 entrada y $0.71 salida ([precios](https://console.groq.com/docs/models)) |
| OpenAI | [platform.openai.com/api-keys](https://platform.openai.com/api-keys) | `gpt-6-luna`: sin nivel gratis; $0.10 entrada y $0.50 salida ([precios](https://developers.openai.com/api/docs/pricing)) |

2. En BloxBot, carga tu carpeta y elige un script.
3. Marca **IA en la nube (API key)**, elige el proveedor y pega la clave en **API key**. Con **Otro** puedes escribir la URL (solo `https://`) y el modelo de un servicio compatible con OpenAI.
4. Pulsa **Explicar avisos** o **Sugerir arreglo**, lee el aviso y confirma. Nada se guarda sin **Preview diff** y **Apply approved change**.

Ten en cuenta:
- La API de Gemini exige tener **18 años o más**. En su nivel gratis, Google puede usar lo que envíes para mejorar sus productos y puede haber revisión humana ([condiciones](https://ai.google.dev/gemini-api/terms)).
- No compartas tu clave ni la pegues en un script. Si se filtra, bórrala en la página del proveedor.
- Los precios y los nombres de modelos cambian. Si un modelo deja de existir, escribe otro en **Modelo**.

## Privacidad

- El escaneo, el plugin y la IA local funcionan en tu PC y no suben tu código a internet.
- Excepción: si activas **IA en la nube (API key)** y confirmas el aviso, ese script completo y sus avisos se envían al proveedor que elegiste (usa el proxy de tu sistema si tienes uno). Se aplican sus condiciones de privacidad y de cobro.
- La API key se escribe en la ventana y solo queda en memoria: BloxBot no la guarda en disco ni la escribe en registros. Se borra al cerrar o al cambiar la URL.
- Escanear no lee datos de jugadores ni modifica tu juego.
- Antes de aplicar una edición aprobada, BloxBot guarda una copia de seguridad.

## Descarga rápida para Windows

Necesitas Windows 10 u 11 y Python 3.10 o más nuevo.
Si no tienes Python, descárgalo desde [Python para Windows](https://www.python.org/downloads/windows/).

**[Descargar BloxBot completo (ZIP)](https://github.com/10743791-ai/bloxbot/archive/refs/heads/main.zip)**

1. Descarga el ZIP y elige **Extraer todo**.
2. Abre la carpeta y haz doble clic en **`INICIAR_BLOXBOT.bat`**.
3. En Roblox Studio, importa el plugin `roblox-plugin/BloxBotBridge.lua` como plugin local.
4. Abre BloxBot en Studio y pulsa **Connect to BloxBot**.
5. Pulsa **Scan Explorer + scripts**. Al terminar, en la ventana de BloxBot pulsa **Load Studio scan** para ver el informe.

Consulta la [guía de instalación paso a paso](docs/GUIA_DE_INSTALACION.md) si necesitas ayuda para importar el plugin o aprobar la conexión local.

## Pruébalo en 1 minuto

La carpeta `ejemplo-para-probar` contiene cinco muestras Lua y una muestra de Python, JavaScript y TypeScript. Para probar el escáner local:

1. Abre BloxBot.
2. Pulsa **Choose folder…** y elige la carpeta `ejemplo-para-probar`.
3. Pulsa **Scan project**.
4. El escaneo muestra el grupo duplicado `Monedas.lua` y `Monedas2.lua`, `loadstring` en `Puerta.lua`, la nota TODO de `Notas.lua` y `string.char` con ocho números en `Sospechoso.lua` (riesgo medio). También verás los tres archivos de ejemplo Python, JavaScript y TypeScript en el inventario.

Los ocho archivos de ejemplo son pequeños y no contienen conexiones reales ni cargas externas. El texto de `loadstring` de `Puerta.lua` solo se analiza, no se ejecuta. Escanear no modifica ningún archivo.

## Estado honesto

Hoy BloxBot revisa y ayuda a ordenar tu proyecto. La IA (local o en la nube) es opcional y sus respuestas pueden estar equivocadas: nunca cambia archivos por su cuenta.

Más información: [detalles técnicos](docs/DETALLES_TECNICOS.md) · [licencia MIT](LICENSE).
