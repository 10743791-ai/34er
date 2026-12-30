# Cómo usar BloxBot: ventana, escaneo y límites

## Usar la ventana de BloxBot

La ventana comprueba cada 3 segundos si Studio está conectado. También muestra el Place ID, Game ID y la versión del lugar abierto.

- Pulsa **Refresh connection** para comprobar la conexión al momento.
- Pulsa **Load Studio scan** para ver el último escaneo de Studio.
- El informe es de solo lectura: no cambia tu juego.
- Pulsa **Disconnect** en Studio cuando termines.

### Exportar el informe

Exportar es opcional; solo se guarda si eliges dónde guardarlo.

- **Export Studio report** guarda el informe en JSON.
- **Export SARIF** guarda los avisos en SARIF para otras herramientas.
- Los archivos exportados no incluyen tu código fuente ni tokens.
- Las rutas y mensajes sí pueden revelar nombres privados del proyecto; guarda los informes en un lugar privado.

### Escanear una carpeta de tu PC

1. Pulsa **Choose folder…** y elige la carpeta de tu proyecto.
2. Pulsa **Scan project**.
3. Revisa la lista de archivos, duplicados y avisos con número de línea.
4. Si quieres, pulsa **Export project SARIF**.

El escaneo local no modifica ni ejecuta tu proyecto. En el SARIF local las rutas son relativas; no se guarda la ruta completa de tu PC.

## Escanear desde PowerShell

Esto es avanzado. La mayoría puede usar la ventana:

```powershell
py -3 bloxbot_scan.py "C:\Users\YOUR_USER\Documents\MyRobloxProject"
```

Cambia la ruta por la carpeta real de tu proyecto. Este escaneo:

- Revisa archivos Luau (`.lua`, `.luau`), Python (`.py`), JavaScript (`.js`, `.jsx`, `.mjs`, `.cjs`) y TypeScript (`.ts`, `.tsx`).
- Encuentra duplicados exactos.
- Marca archivos muy grandes o que no se pueden leer.
- No edita, mueve ni borra archivos.

## Crear un script nuevo

1. En la ventana, elige la carpeta de tu proyecto.
2. En **Create a new script**, escribe una ruta como `ServerScriptService/NewScript.server.lua`.
3. La carpeta de destino ya debe existir; BloxBot no crea carpetas automáticamente.
4. Si quieres, elige **Server Script**, **LocalScript** o **ModuleScript** y pulsa **Insert template**.
5. Revisa el código y la ruta.
6. Pulsa **Preview new script** y revisa los cambios.
7. Pulsa **Create approved script** y confirma.

Crear un script nunca sobrescribe un archivo existente. BloxBot verifica el archivo creado con SHA-256, no ejecuta el código y no valida la sintaxis de Luau. Las plantillas son ejemplos para empezar; no garantizan que tu proyecto use esas carpetas.

## Editar un script existente

1. Escanea tu proyecto y elige un script de la lista.
2. Carga el texto actual y escribe tu propuesta en el editor.
3. Revisa la vista previa: las líneas con `-` se quitan y las líneas con `+` se agregan.
4. Pulsa **Apply approved change** solo si estás seguro y confirma.

Si el archivo cambió desde que hiciste la vista previa, BloxBot rechaza el cambio para no sobrescribir trabajo nuevo por error. Antes de reemplazarlo, guarda el original en `.bloxbot_backups`. Con **Restore selected backup** puedes volver a la versión anterior; al restaurar también se guarda una copia de la versión actual para que puedas deshacer la restauración.

Límites al crear y editar:

- BloxBot no ejecuta Luau.
- Rechaza rutas fuera de tu proyecto y enlaces simbólicos.
- La carpeta de destino para crear un script debe existir.
- Cada archivo puede medir como máximo 1 MB.

Las comprobaciones de rutas y hashes reducen riesgos, pero no eliminan todas las carreras posibles si otro proceso modifica los mismos archivos al mismo tiempo.

## Seguridad y privacidad

- El servicio local solo escucha en `127.0.0.1:8765`; no está expuesto a internet público.
- Se validan las cabeceras `Host` y, si se envía, `Origin`, para limitar las peticiones a la dirección local.
- El plugin envía una señal de conexión y datos básicos del lugar abierto.
- Al pulsar **Scan Explorer + scripts**, lee nombres, rutas, clases y código de scripts, y lo envía solo al servicio BloxBot de tu PC.
- No lee datos de jugadores y el escaneo no modifica nada en Studio.
- El código se analiza en memoria y después se descarta. El último informe queda en memoria hasta que se cierra el servicio o se realiza otro escaneo.
- La carpeta local solo se lee si tú la eliges.

No hay autenticación entre procesos locales: otro programa con acceso a tu equipo podría consultar o enviar datos al servicio. Usa BloxBot solo en un equipo donde confíes en los programas que ejecutas.

### Límites del escaneo

En Studio:

- Máximo 1.500 objetos del Explorador.
- Máximo 500 scripts.
- Máximo 20 KB por script.
- Máximo 2 MB de código por escaneo.
- Los elementos que superan los límites se marcan como omitidos.

En una carpeta local:

- Máximo 5.000 archivos de código compatibles.
- Máximo 50 MB de texto en total.
- Máximo 1 MB por archivo.
- Si se alcanza un límite, la ventana o la consola te avisan.

### Avisos, no pruebas

BloxBot busca pistas; no da un veredicto final ni es un compilador. En Luau puede señalar `require` por ID, peticiones HTTP, `InsertService:LoadAsset`, `loadstring`, texto codificado, llamadas antiguas de planificación, comentarios TODO y loops que quizá no cedan. En Python revisa `eval`/`exec`, solicitudes HTTP y procesos externos. En JavaScript y TypeScript revisa `eval`/`new Function`, solicitudes HTTP y procesos externos. El escaneo local también encuentra duplicados exactos. Estas comprobaciones son heurísticas; no validan toda la sintaxis de cada lenguaje.

El análisis intenta ignorar comentarios y textos entre comillas al revisar patrones de código; los TODO se buscan en comentarios. En Python, JavaScript y TypeScript las comprobaciones son básicas y pueden pasar por alto código dinámico escrito de formas no contempladas. Una sintaxis inusual puede confundirlo. Revisa cada aviso manualmente.

## Qué todavía no hace

- No genera código con IA automáticamente.
- No conserva memoria del proyecto entre sesiones.
- No tiene un proveedor opcional de IA ni integración con Discord.
- Al crear un script, el código lo escribes tú o partes de una plantilla.

## Archivos principales

- `INICIAR_BLOXBOT.bat`: abre BloxBot con doble clic.
- `iniciar_bloxbot.py`: inicia el servicio local y la ventana.
- `app.py`: servicio local.
- `bloxbot_desktop.py`: ventana de BloxBot.
- `roblox-plugin/BloxBotBridge.lua`: plugin que se importa en Studio.
- [`GUIA_DE_INSTALACION.md`](GUIA_DE_INSTALACION.md): guía de instalación y conexión.

## Para desarrolladores

Requisitos: Windows 10 u 11, Python 3.10 o posterior y solo la biblioteca estándar de Python. No necesitas paquetes externos ni una API de pago.

No subas contraseñas, claves API ni credenciales privadas al repositorio.

Para uso normal, inicia con **INICIAR_BLOXBOT.bat**. Si quieres separar el servicio y la ventana, inicia el servicio desde PowerShell:

```powershell
py -3 app.py
```

Abre [http://127.0.0.1:8765/health](http://127.0.0.1:8765/health). Debe mostrar `"status": "running"`; cuando Studio se conecte, también `"studio_connected": true`. Para abrir la ventana por separado:

```powershell
py -3 bloxbot_desktop.py
```

Ejecuta las pruebas desde la carpeta del proyecto:

```powershell
py -m unittest discover -s tests -v
```

Las pruebas cubren la API, tiempos de espera, escaneo, edición con aprobación, guardado seguro, copias de seguridad, restauración y desconexión de Studio. Las pruebas de contrato del plugin inspeccionan el texto Lua; no ejecutan Roblox Studio ni sustituyen una prueba real en Windows.

Detalles técnicos:

- El plugin envía una señal de conexión cada 15 segundos.
- Si falla la conexión local, reintenta con esperas de 5 a 30 segundos.
- Las respuestas tardías de intentos anteriores se ignoran.
- Al desconectarte, se cancela el escaneo de solo lectura en curso.
- Al comparar escaneos seguidos, BloxBot compara rutas y hashes SHA-256. Marca scripts agregados, borrados, modificados, iguales, no disponibles y recuperados; la comparación se conserva solo en memoria.
- El escaneo local omite carpetas ocultas y dependencias comunes.
- La conexión y el escaneo trabajan en segundo plano para no congelar la ventana.
- SARIF guarda reglas, niveles, mensajes, rutas, líneas y huellas de avisos, no el código fuente.

El servicio no autentica procesos locales. El bot antiguo de Discord es un proyecto separado y no forma parte de BloxBot.
