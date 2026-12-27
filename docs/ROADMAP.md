# Hoja de ruta de BloxBot

BloxBot sigue siendo un prototipo de asistente local para Windows. El código terminado no se considera verificado en el PC del usuario hasta probarlo en Windows y Roblox Studio.

## Hito 0 — conexión local

- [x] El servicio local escucha únicamente en `127.0.0.1:8765`.
- [x] Endpoints de salud y heartbeat con validación estricta de JSON, tipo de contenido y tamaño de solicitud.
- [x] La antigüedad del heartbeat se mide con un reloj monotónico y vence después de 25 segundos.
- [x] El plugin de Studio informa los cambios de conexión y reintenta con esperas limitadas.
- [x] Se ignoran respuestas tardías de intentos de conexión previos y se cancelan análisis activos al desconectar.
- [x] Las pruebas unitarias cubren la validación de la API y el vencimiento de la conexión.
- [x] Se añadieron cachés de análisis acotadas para equipos con poca memoria.
- [x] El formato del análisis local se separó del controlador Tkinter.
- [ ] Continuar separando los trabajadores de red y exportación de la aplicación de escritorio.
- [ ] Verificar en el PC Windows del usuario los permisos de localhost y el comportamiento del plugin.

## Hito 1 — inspección de proyectos en solo lectura

- [x] El usuario elige explícitamente una carpeta del proyecto.
- [x] Inventario de archivos `.lua` y `.luau`.
- [x] Detección de archivos exactamente duplicados mediante SHA-256.
- [x] Omisión de carpetas ocultas y dependencias habituales; se ignoran enlaces simbólicos.
- [x] Avisos para archivos demasiado grandes o ilegibles.
- [x] Selector de carpetas y resultados de análisis de solo lectura en la aplicación de escritorio.
- [x] Avisos heurísticos de revisión estática sobre scripts locales UTF-8 con números de línea.
- [x] Exportación SARIF 2.1.0 de hallazgos locales con rutas relativas, sin código fuente ni ruta absoluta del proyecto.
- [x] Se omiten comentarios y cadenas entre comillas o con corchetes largos al comprobar heurísticas de código; las marcas TODO/FIXME/HACK solo se detectan en comentarios.
- [ ] Añadir memoria local específica del proyecto.

## Hito 2 — cambios de archivos controlados

- [x] Preparación de cambios sin escribir archivos.
- [x] Vista de diferencias unificada.
- [x] Se exige que el script revisado exacto, el hash del archivo original y el hash de la propuesta sigan intactos antes de aplicar.
- [x] Aprobación explícita para editar, crear scripts y restaurar copias.
- [x] Creación de archivos `.lua` y `.luau` sin sobrescribir rutas existentes.
- [x] Archivos temporales y reemplazo atómico al editar o restaurar.
- [x] Verificación de copias y contenido guardado con SHA-256.
- [x] Manifiestos SHA-256 persistentes para copias nuevas, verificados antes de restaurar.
- [x] Lecturas de disco reales limitadas a 1 MB incluso si el archivo crece tras comprobar su tamaño.
- [x] Se guarda el archivo actual antes de restaurar una copia anterior para permitir deshacer la restauración.
- [x] Pruebas de vistas previas obsoletas, traversal de rutas, integridad de copias y restauraciones reversibles.
- [ ] Verificar el flujo completo en el PC Windows del usuario con un proyecto desechable.

## Hito 3 — inspección de Studio en solo lectura

- [x] Panel acoplable de Studio.
- [x] El usuario debe pulsar **Analizar Explorer y scripts** para recopilar datos del proyecto.
- [x] Lectura de nombres, rutas, clases de objetos del Explorer y código fuente mediante `ScriptEditorService`.
- [x] Envío en bloques limitados y autenticados, con límites de elementos y código fuente y opción de cancelación.
- [x] Análisis local sin ejecutar Luau; incluye avisos heurísticos, hashes y duplicados exactos.
- [x] Se descarta el código fuente tras el análisis y se conserva solo el informe más reciente en memoria.
- [x] La ventana de Windows muestra el último análisis de Studio.
- [x] Exportación JSON explícita y saneada en cuanto a privacidad del último informe de Studio.
- [x] Exportación SARIF 2.1.0 de hallazgos estáticos sin código fuente ni tokens de autenticación.
- [x] Comparación de análisis consecutivos usando solo rutas y huellas SHA-256 en memoria.
- [x] El análisis se limita a los servicios del proyecto; cuenta los objetos no relacionados con scripts omitidos.
- [ ] Verificar el análisis completo en el PC Windows del usuario y Roblox Studio.
- [ ] Mejorar el análisis con un parser Luau real antes de afirmar que se diagnostica sintaxis.

## Hito 4 — IA y Discord opcionales

- [x] Propuestas opcionales de cambios de scripts mediante la API de Google Gemini; el resto de la aplicación funciona sin configurar IA.
- [x] Consentimiento explícito por solicitud, límite de tamaño de script, clave en memoria y flujo de revisión/aprobación antes de escribir.
- [ ] Añadir memoria de proyecto con almacenamiento y reinicio controlados por el usuario.
- [ ] Mantener la integración de Discord aislada y preservar los comandos existentes del antiguo bot.
- [ ] Añadir notificaciones cuando el flujo local sea estable.

## Comprobaciones automáticas y aceptación

- [x] GitHub Actions compila los archivos Python y ejecuta pruebas unitarias con Python 3.10, 3.11 y 3.12 en pushes a cualquier rama, pull requests hacia `main` y ejecución manual.
- [x] Confirmar mediante ejecución manual que las acciones de GitHub pasan en Python 3.10, 3.11 y 3.12.
- [ ] Verificar la aplicación y el plugin juntos en Windows y Roblox Studio.

El plugin de Studio envía heartbeat y metadatos básicos de la experiencia. Cuando el usuario inicia un análisis de forma explícita, lee nombres, rutas, clases y código fuente del Explorer para análisis local; no lee datos de jugadores ni modifica el lugar. La edición remota desde Studio sigue deshabilitada. El antiguo repositorio del bot de Discord es independiente y no debe modificarse como parte del trabajo de BloxBot.
