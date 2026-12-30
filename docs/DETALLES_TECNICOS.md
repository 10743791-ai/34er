# Detalles técnicos, límites y privacidad

## Qué revisa BloxBot

El escáner puede encontrar archivos `.lua` y `.luau`, duplicados exactos y pistas para revisar:

- Uso de `loadstring`.
- Llamadas de planificación antiguas como `wait`, `spawn` y `delay`.
- Comentarios `TODO`, `FIXME` y `HACK`.
- Bucles infinitos sin una espera evidente.
- `ModuleScript` sin una referencia textual detectada en otros scripts disponibles.

Son heurísticas, no un compilador de Luau ni una prueba de que exista un backdoor. Las referencias dinámicas pueden no detectarse; no borres un módulo basándote solo en esa pista.

## Privacidad y conexión

- El servicio local escucha solo en `127.0.0.1:8765`, no en la red pública.
- El servicio valida `Host` y, si está presente, `Origin` para aceptar únicamente peticiones dirigidas a la dirección local.
- El plugin envía un heartbeat y metadatos básicos de la experiencia. El contenido del proyecto se lee únicamente cuando el usuario inicia un escaneo.
- Durante el escaneo de Studio se envían nombres, rutas, clases y fuentes de scripts al servicio local del mismo equipo. No se leen datos de jugadores ni se modifica el juego.
- El servicio analiza el texto en memoria y descarta el código fuente al terminar. El último informe conserva metadatos, hashes y hallazgos hasta que se cierre el servicio o llegue un escaneo nuevo.
- BloxBot no ejecuta el código Luau que analiza.
- No hay autenticación entre procesos locales: otro programa que se ejecute con acceso a tu equipo podría consultar o enviar datos al servicio. Usa BloxBot solo en un equipo donde confíes en los programas que ejecutas.

## Límites de escaneo

El escaneo de Studio tiene límites de 1.500 instancias, 500 scripts, 20 KB por script y 2 MB de código por escaneo. Los scripts demasiado grandes o cuyo código no está disponible aparecen como omitidos.

El escaneo de una carpeta local analiza archivos UTF-8 `.lua` y `.luau` de hasta 1 MB cada uno, con límites de 5.000 scripts y 50 MB de texto total. Omite carpetas ocultas y dependencias comunes, enlaces simbólicos, archivos demasiado grandes y archivos que no puede leer.

El análisis léxico ignora comentarios y cadenas al revisar patrones de código, pero conserva marcadores TODO de comentarios. Sintaxis inusual o malformada puede confundir las heurísticas; comprueba los hallazgos manualmente.

## Informes

La ventana puede mostrar el último escaneo de Studio y exportarlo como JSON o SARIF 2.1.0. Los informes no incluyen el código fuente ni tokens. Las rutas y mensajes sí pueden revelar nombres privados del proyecto; guarda los archivos exportados en un lugar privado.

El SARIF del escaneo local usa rutas relativas y excluye la carpeta raíz absoluta. El SARIF de Studio puede incluir rutas del Explorador, que no necesariamente coinciden con archivos locales.

## Cambios de archivos

La edición de archivos locales requiere revisar una diferencia y aprobarla explícitamente. Antes de aplicar cambios, BloxBot guarda una copia en `.bloxbot_backups`; también verifica hashes y rechaza una vista previa si el archivo cambió desde que se revisó. La creación de scripts no sobrescribe archivos existentes. Los cambios remotos desde Studio no están habilitados.

Las lecturas y escrituras están limitadas a 1 MB por archivo. Las escrituras usan reemplazo atómico y se verifican. Al restaurar una copia, BloxBot conserva primero la versión actual para que también pueda deshacerse la restauración.

Las comprobaciones de rutas y hashes reducen riesgos, pero no eliminan todas las carreras posibles si otro proceso modifica los mismos archivos al mismo tiempo.

## Modo manual y pruebas

Para iniciar el servicio manualmente desde PowerShell:

```powershell
py -3 app.py
```

La comprobación local está en [http://127.0.0.1:8765/health](http://127.0.0.1:8765/health). Para iniciar la ventana por separado:

```powershell
py -3 bloxbot_desktop.py
```

Ejecuta las pruebas desde la carpeta del proyecto:

```powershell
py -m unittest discover -s tests -v
```

BloxBot usa la biblioteca estándar de Python, no requiere un servicio de IA de pago y todavía necesita validación completa en Windows y Roblox Studio.

Las pruebas de contrato del plugin inspeccionan el texto Lua para proteger algunas condiciones de seguridad, pero no ejecutan Roblox Studio. La validación real del plugin y de los permisos de conexión sigue pendiente en Windows.
