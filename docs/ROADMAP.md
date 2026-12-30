# Hoja de ruta de BloxBot

BloxBot es un acompañante local para Windows. El código terminado aún debe probarse en Windows y Roblox Studio para considerarse verificado en el equipo del usuario.

## Hito 0 — conexión local

- [x] Servicio local limitado a `127.0.0.1:8765`.
- [x] Endpoints de salud y heartbeat con validación estricta de JSON, tipo de contenido y tamaño de petición.
- [x] Vencimiento del heartbeat medido con reloj monotónico.
- [x] El plugin de Studio informa cambios de conexión y reintenta con espera limitada.
- [x] Ignorar respuestas tardías y cancelar escaneos activos al desconectar.
- [x] Pruebas unitarias de validación de API y vencimiento de conexión.
- [ ] Verificar los permisos de conexión local y el plugin en Windows.

## Hito 1 — inspección de solo lectura

- [x] El usuario elige explícitamente la carpeta del proyecto.
- [x] Inventario de archivos `.lua` y `.luau`.
- [x] Detección de duplicados exactos mediante SHA-256.
- [x] Omitir carpetas ocultas y dependencias comunes; no seguir enlaces simbólicos.
- [x] Informar de archivos grandes e ilegibles.
- [x] Ventana de escritorio para elegir una carpeta y ver resultados de solo lectura.
- [x] Pistas de análisis estático sin conexión y con números de línea.
- [x] Exportar hallazgos locales en SARIF 2.1.0 usando solo rutas relativas.
- [x] Ignorar comentarios y cadenas en reglas de código; buscar TODO/FIXME/HACK en comentarios.
- [ ] Añadir memoria local específica del proyecto.

## Hito 2 — cambios de archivos controlados

- [x] Preparar cambios sin escribirlos.
- [x] Mostrar diferencias unificadas.
- [x] Exigir que el archivo, el hash original y la propuesta sigan iguales antes de aplicar.
- [x] Exigir aprobación para editar, crear scripts y restaurar copias.
- [x] Crear scripts `.lua` y `.luau` sin sobrescribir rutas existentes.
- [x] Usar reemplazo atómico para ediciones y restauraciones.
- [x] Verificar copias de seguridad y contenido guardado con SHA-256.
- [x] Guardar manifiestos SHA-256 y verificarlos al restaurar.
- [x] Limitar las lecturas reales aunque un archivo crezca después de comprobar su tamaño.
- [x] Guardar la versión actual antes de restaurar una anterior.
- [x] Probar vistas previas obsoletas, rutas inseguras e integridad de copias.
- [ ] Verificar el flujo completo en Windows con un proyecto de prueba desechable.

## Hito 3 — inspección de Roblox Studio

- [x] Panel acoplable de Studio.
- [x] Escaneo iniciado por el usuario.
- [x] Lectura de nombres, rutas, clases y código de scripts mediante `ScriptEditorService`.
- [x] Envío por bloques limitados y autenticados, con cancelación.
- [x] Análisis local sin ejecutar Luau; informar hashes, pistas y duplicados exactos.
- [x] Señalar `ModuleScript` sin referencias textuales como candidatos para revisar, no como scripts definitivamente sin uso.
- [x] Descartar el código fuente al terminar el análisis.
- [x] Mostrar el último escaneo en la aplicación de Windows.
- [x] Exportar informes JSON sanitizados y hallazgos SARIF sin código fuente.
- [x] Comparar escaneos consecutivos con rutas y hashes mantenidos en memoria.
- [ ] Verificar el escaneo completo en Windows y Roblox Studio.
- [ ] Incorporar un parser real de Luau antes de ofrecer diagnósticos sintácticos.

## Hito 4 — funciones opcionales

- [ ] Añadir planificación opcional con IA; la app básica debe seguir funcionando sin API de pago.
- [ ] Añadir memoria de proyecto con almacenamiento y reinicio bajo control del usuario.
- [ ] Mantener aislada cualquier integración con Discord.
- [ ] Añadir notificaciones cuando el flujo local esté estable.

## Pruebas y aceptación

- [x] Compilar módulos Python y ejecutar pruebas unitarias en Python 3.10, 3.11 y 3.12 mediante GitHub Actions.
- [x] Confirmar ejecuciones exitosas de GitHub Actions en esas versiones.
- [ ] Verificar la app y el plugin juntos en Windows y Roblox Studio.

El plugin envía un heartbeat y metadatos básicos de la experiencia. Solo cuando el usuario inicia un escaneo, lee nombres, rutas, clases y código para el análisis local. No lee datos de jugadores ni modifica el juego. La edición remota desde Studio sigue deshabilitada.
