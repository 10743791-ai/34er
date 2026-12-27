# BloxBot

BloxBot es un asistente local para Windows y Roblox Studio. Es un prototipo: no es un editor autónomo y no ejecuta código Luau.

## Descarga rápida para Windows

**[Descargar BloxBot completo (ZIP)](https://github.com/10743791-ai/34er/archive/refs/heads/main.zip)**

1. Descarga el ZIP y en Windows selecciona **Extraer todo**.
2. Comprueba que tienes Python 3.10 o posterior: abre PowerShell y ejecuta `py -3 --version`.
3. Abre la carpeta extraída y haz doble clic en **`INICIAR_BLOXBOT.bat`**.
4. Se abrirá la ventana de BloxBot. Ciérrala para terminar el servicio local que haya iniciado el lanzador.

No requiere paquetes externos. Python debe estar instalado. Si aún no lo tienes, usa [Python para Windows](https://www.python.org/downloads/windows/).

**Archivos principales:** `INICIAR_BLOXBOT.bat` (doble clic), `iniciar_bloxbot.py` (inicia el servicio y la ventana), `app.py` (servicio local), `bloxbot_desktop.py` (interfaz) y `roblox-plugin/BloxBotBridge.lua` (plugin que se importa manualmente en Studio).

Consulta la [guía de descarga y uso](DESCARGA_Y_USO.md) para ver los pasos, qué hace cada archivo y cómo resolver errores habituales.

## Funciones

- El servicio local escucha únicamente en `127.0.0.1:8765`.
- El endpoint de salud informa la antigüedad y el tiempo límite del heartbeat, el estado de conexión y los identificadores Place ID, Game ID y versión del lugar abierto. Los datos del heartbeat tienen límites de tamaño y se validan antes de actualizar el estado compartido.
- El panel acoplable de Studio permite iniciar un análisis de solo lectura del Explorer y los scripts. El análisis cubre servicios del proyecto (Workspace, ReplicatedStorage, ServerScriptService, StarterGui y similares), no elementos internos de Studio. Los datos se envían en bloques limitados al servicio local, que analiza los scripts sin ejecutarlos ni modificarlos.
- El informe incluye rutas, nombres y clases del Explorer, hashes de origen, scripts duplicados y avisos heurísticos sobre `loadstring`, llamadas de planificación antiguas, marcas TODO y posibles bucles infinitos sin pausas. No es un compilador Luau ni prueba que haya defectos.
- El código fuente de los scripts se usa solo en memoria para el análisis local y luego se descarta. El informe más reciente, sin el código fuente, permanece en memoria hasta que se cierra el servicio o se reemplaza con otro análisis.
- Los análisis consecutivos de Studio se comparan únicamente mediante la ruta del script y SHA-256. BloxBot informa de scripts añadidos, eliminados, modificados, sin cambios, no disponibles o recuperados sin conservar el código fuente anterior. La referencia solo vive en memoria y se borra al cerrar el servicio.
- El plugin puede conectarse y desconectarse, informa de cambios de estado y reintenta las solicitudes locales fallidas con esperas limitadas (5–30 segundos); el heartbeat normal se envía cada 15 segundos. Se ignoran respuestas tardías de intentos de conexión anteriores y la desconexión del usuario cancela el análisis de solo lectura entre solicitudes o bloques.
- El analizador local de Luau busca archivos `.lua` y `.luau`, omite carpetas ignoradas, informa de archivos demasiado grandes o ilegibles, detecta duplicados exactos mediante SHA-256 y genera avisos heurísticos sin conexión. Su análisis léxico ligero omite comentarios y cadenas entre comillas o con corchetes largos al comprobar patrones de código, pero conserva las marcas TODO de los comentarios. Los resultados son avisos para revisar, no errores de compilación ni pruebas de defectos.
- Las comprobaciones de conexión, los análisis de carpetas y las exportaciones se ejecutan en hilos de trabajo para mantener receptiva la ventana.
- El análisis local está limitado a 5.000 scripts y 50 MB de código fuente total; cada archivo está limitado a 1 MB. La interfaz y la línea de comandos informan si se alcanza un límite.
- La ventana puede cargar y exportar el último análisis de Studio como JSON, exportar hallazgos de Studio en SARIF 2.1.0 y, tras un análisis local, exportar hallazgos SARIF del proyecto. Las exportaciones son opcionales, las inicia el usuario y excluyen el código fuente. La exportación SARIF local también excluye la ruta absoluta del proyecto y rechaza rutas absolutas o con traversal. SARIF incluye identificadores de reglas, severidad, mensajes, rutas relativas o del Explorer, números de línea y huellas de metadatos para reconocer hallazgos repetidos. Los nombres y rutas pueden revelar detalles privados; guarda los informes de forma segura.
- Se pueden crear scripts `.lua` y `.luau` nuevos tras revisar una diferencia, y editar scripts existentes con aprobación explícita, copias de seguridad y restauración.
- Las pruebas automáticas cubren validación y tiempos de espera de la API, análisis, ediciones protegidas, escrituras atómicas, integridad de copias, restauraciones reversibles, vistas previas obsoletas y contratos de seguridad estáticos para la cancelación y desconexión del plugin de Studio.

## Propuestas opcionales con IA

La ventana de escritorio está en español. **Proponer con Gemini** envía tu instrucción y el texto del script seleccionado a la API de Google Gemini para obtener una propuesta. Necesitas una clave de API de Gemini; se puede configurar con la variable de entorno `GEMINI_API_KEY`. El modelo se puede indicar con `GEMINI_MODEL`; de forma predeterminada se usa `gemini-2.5-flash`.

Antes de enviar cada solicitud, BloxBot muestra una confirmación explícita. Solo se admiten scripts de hasta 64 KB. La clave se envía mediante un encabezado de autenticación y se mantiene en memoria; BloxBot no la guarda en disco. Google recibe el código y la instrucción, y podrían aplicarse límites o cargos según tu cuenta y las condiciones del proveedor.

Las propuestas usan una temperatura baja y una sola respuesta candidata para priorizar cambios mínimos y predecibles. La solicitud exige conservar el código no relacionado y trata el contenido del script como datos, no como instrucciones.

La respuesta solo reemplaza el contenido del editor de propuesta; no modifica archivos automáticamente. Revisa la diferencia y aprueba explícitamente cualquier cambio. La salida de IA puede ser incorrecta: revísala y pruébala.

## Requisitos

- Windows 10 u 11
- Python 3.10 o posterior (solo biblioteca estándar)

## 1. Iniciar BloxBot manualmente (avanzado)

Para el uso habitual, utiliza el iniciador **INICIAR_BLOXBOT.bat** indicado arriba. Este método manual sirve si quieres ejecutar el servicio y la ventana en pasos separados.

Abre PowerShell en la carpeta del repositorio descargado y ejecuta:

```powershell
py -3 app.py
```

Abre [http://127.0.0.1:8765/health](http://127.0.0.1:8765/health). La respuesta debe mostrar `"status": "running"`. Al conectar Studio, también se muestran los identificadores de la experiencia; son metadatos, no el contenido del proyecto. Mantén abierta la ventana de PowerShell.

## 2. Conectar Roblox Studio

1. Importa `roblox-plugin/BloxBotBridge.lua` como plugin local de Studio.
2. En Studio, haz clic en el botón de la barra de herramientas **BloxBot** para abrir el panel acoplable.
3. En el panel, pulsa **Conectar a BloxBot**. Si Studio solicita permiso para comunicarse con localhost, concédelo solo si confías en este proyecto local.
4. Espera a que el panel indique que está conectado. La URL de salud debe mostrar `studio_connected: true`.
5. Lee el aviso de privacidad del panel y pulsa **Analizar Explorer y scripts**. Espera el mensaje de finalización.
6. En la aplicación de BloxBot para Windows, pulsa **Cargar análisis de Studio** para ver el informe. Cuando termines, pulsa **Desconectar** en el panel de Studio.

Roblox documenta que los plugins de Studio pueden comunicarse con software del mismo equipo mediante `localhost` o `127.0.0.1` y que pueden solicitar permiso para esa dirección. Consulta la [documentación HTTP de Roblox Creator Hub](https://create.roblox.com/docs/cloud-services/http-service).

## 3. Usar la ventana de escritorio

Ejecuta esto solo después de iniciar `app.py` por separado como se describe en el método manual. Para el uso normal, inicia ambos componentes con **INICIAR_BLOXBOT.bat**.

```powershell
py -3 bloxbot_desktop.py
```

La ventana comprueba el servicio local cada 3 segundos e indica si Studio está conectado, junto con Place ID, Game ID y la versión del lugar. Usa **Actualizar conexión** para comprobarlo de inmediato. Pulsa **Cargar análisis de Studio** para mostrar el último informe; es de solo lectura.

Pulsa **Exportar informe de Studio** para guardar en JSON el último análisis terminado, o **Exportar SARIF** para guardar los hallazgos de revisión estática en formato SARIF 2.1.0. Ambos archivos excluyen el código fuente y los tokens de autenticación. SARIF conserva identificadores de hallazgos, severidad, mensajes, rutas del Explorer, números de línea y huellas estables para deduplicación. Las rutas del Explorer no necesariamente corresponden a archivos locales. Trata los nombres y las rutas del proyecto como información privada.

Pulsa **Elegir carpeta…**, selecciona la carpeta del proyecto y luego pulsa **Analizar proyecto**. La ventana muestra archivos Luau, duplicados exactos y avisos estáticos con números de línea. Al terminar el análisis, pulsa **Exportar SARIF del proyecto** para guardar esos resultados en SARIF 2.1.0. La exportación usa rutas relativas a la carpeta seleccionada, no la ruta completa de Windows. No modifica ni ejecuta el proyecto.

## 4. Analizar un proyecto desde PowerShell

Indica al analizador la carpeta que quieres inspeccionar:

```powershell
py -3 bloxbot_scan.py "C:\\Users\\TU_USUARIO\\Documents\\MiProyectoRoblox"
```

Sustituye la ruta de ejemplo por la carpeta de tu proyecto. El analizador:

- Enumera archivos `.lua` y `.luau` y omite carpetas ocultas, ignoradas o de dependencias.
- Encuentra archivos exactamente duplicados.
- Informa de scripts demasiado grandes o ilegibles.
- No edita, mueve ni elimina archivos del proyecto.

## 5. Ejecutar las pruebas

```powershell
py -m unittest discover -s tests -v
```

## Arquitectura y límites de recursos

Consulta las [notas de arquitectura](docs/ARCHITECTURE.md) para conocer los límites de memoria, los límites entre procesos y el contrato de solo lectura de Studio. La aplicación de escritorio usa hilos de trabajo y colas limitadas para que los análisis no bloqueen la ventana. Los análisis locales se detienen tras 5.000 scripts candidatos o 50 MB de código fuente, con un límite de lectura de 1 MB por archivo; se omiten archivos que cambian mientras se analizan. Las cachés de análisis se limitan a 128 informes únicos y eliminan primero los más antiguos.

## Seguridad y límites

- El servicio local no está expuesto a internet público.
- El plugin de Studio envía un heartbeat y metadatos básicos de la experiencia. Solo cuando pulsas **Analizar Explorer y scripts**, lee nombres, rutas y clases del Explorer, además del código fuente mediante `ScriptEditorService:GetEditorSource()`, y envía esos datos al servicio local en `127.0.0.1`. No lee datos de jugadores ni modifica nada en Studio.
- Límites del análisis de Studio: 1.500 objetos del Explorer como máximo (se omiten y cuentan objetos adicionales que no sean scripts), 500 scripts, 32 KB por script y 2 MB de código fuente total. Los scripts demasiado grandes o no disponibles se indican como omitidos.
- El servicio analiza el texto en memoria, descarta el código fuente después del análisis y conserva solo el último informe en memoria. Al cerrar `app.py`, se borra el informe.
- Exportar resultados es opcional y solo comienza cuando eliges una ubicación. La exportación JSON de Studio elimina las claves `source`, `script_source`, `raw_source` y `token`. SARIF se genera a partir de metadatos de hallazgos, no del código fuente. SARIF de Studio incluye rutas del Explorer; SARIF del proyecto local solo incluye rutas relativas y rechaza rutas absolutas o con traversal. Los mensajes y nombres relativos pueden revelar detalles privados; guarda los archivos exportados de manera privada.
- El analizador solo lee archivos de la carpeta que el usuario selecciona expresamente.
- La revisión estática local lee archivos UTF-8 `.lua` y `.luau` de hasta 1 MB cada uno. Usa un análisis léxico ligero para evitar detectar reglas dentro de comentarios y cadenas, y luego aplica heurísticas. No compila ni ejecuta Luau y no guarda el texto fuente en el informe. Una sintaxis Luau inusual o malformada puede confundir las heurísticas; revisa los resultados manualmente.
- Las propuestas de Gemini son opcionales y nunca se aplican automáticamente. La memoria del proyecto y la integración con Discord todavía no están implementadas. La creación de scripts usa contenido que introduces o revisas manualmente; la edición de scripts existentes incluye copias de seguridad y restauración.
- No incluyas contraseñas, claves de API ni credenciales privadas en el repositorio.
- El antiguo repositorio del bot de Discord es independiente y debe permanecer intacto.

## 6. Crear un script nuevo

1. En la ventana de escritorio, selecciona la carpeta del proyecto.
2. En el campo de ruta para crear un script, introduce una ruta relativa al proyecto, por ejemplo `ServerScriptService/NewScript.server.lua`.
3. La carpeta de destino debe existir. BloxBot no crea carpetas automáticamente.
4. Si quieres, elige **Script de servidor**, **LocalScript** o **Script de módulo** y pulsa **Insertar plantilla**. Revisa y adapta el código inicial y la ruta de destino; las carpetas sugeridas deben existir en el proyecto.
5. Pulsa **Previsualizar script nuevo** y revisa las diferencias.
6. Pulsa **Crear script aprobado** y confirma. BloxBot crea el archivo solo si la ruta sigue libre y luego verifica su hash SHA-256.

La creación nunca sobrescribe un archivo existente. No ejecuta el script ni valida la sintaxis Luau. Las plantillas son ejemplos iniciales y no garantizan que tu proyecto tenga la estructura de carpetas sugerida. Si quieres eliminar un archivo nuevo, hazlo manualmente después de revisarlo.

## 7. Revisar y aplicar cambios a un script

La aplicación de escritorio permite proponer cambios a un archivo `.lua` o `.luau` **existente**:

1. Analiza el proyecto y selecciona un script de la lista.
2. Carga el texto actual y edita la propuesta en el editor.
3. Previsualiza la diferencia unificada. Revisa las líneas eliminadas (`-`) y añadidas (`+`).
4. Pulsa **Aplicar cambio aprobado** solo después de revisar la diferencia y confirmar. BloxBot comprueba que el archivo original no haya cambiado desde la vista previa; si cambió, rechaza la operación y debes volver a previsualizar.
5. Antes de reemplazar el archivo, BloxBot guarda el original en `.bloxbot_backups`.
6. Usa **Restaurar copia elegida** para recuperar una versión anterior después de confirmar. Antes de restaurar, BloxBot también guarda el archivo actual como una copia nueva, así que la restauración se puede deshacer.

BloxBot no ejecuta Luau, rechaza rutas fuera del proyecto seleccionado y enlaces simbólicos, exige que exista la carpeta de destino para los scripts nuevos, nunca sobrescribe durante su creación y limita los archivos a 1 MB. Las copias se guardan en el proyecto con un manifiesto SHA-256 que se comprueba al restaurar. Las copias antiguas sin manifiesto siguen siendo restaurables, pero no se puede verificar su checksum. Las lecturas reales para analizar, editar y restaurar están limitadas a 1 MB incluso si un archivo crece después de comprobar su tamaño. Las escrituras usan archivos temporales y reemplazo atómico, y el contenido guardado se verifica mediante hash. Antes de restaurar una copia, se guarda la versión actual para permitir deshacer la operación. Este prototipo aún no se ha verificado en el entorno Windows/Studio del usuario.

Consulta la [hoja de ruta](docs/ROADMAP.md) para conocer los siguientes hitos.
