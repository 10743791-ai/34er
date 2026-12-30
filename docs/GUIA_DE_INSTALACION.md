# Guía de instalación y conexión

## Requisitos

- Windows 10 u 11.
- Python 3.10 o posterior.
- Python Launcher (`py`) y Tkinter/Tcl-Tk instalados.
- Roblox Studio.

## Instalar BloxBot

1. Descarga el [ZIP de BloxBot](https://github.com/10743791-ai/34er/archive/refs/heads/main.zip).
2. En Windows, haz clic derecho en el ZIP y selecciona **Extraer todo**.
3. Abre la carpeta extraída y ejecuta `INICIAR_BLOXBOT.bat`.
4. En Roblox Studio, importa `roblox-plugin/BloxBotBridge.lua` como plugin local.
5. Pulsa **BloxBot** en la barra de herramientas de Studio para abrir el panel.
6. En el panel, pulsa **Connect to BloxBot**.
7. Si Studio muestra una solicitud de permiso para conectarse a localhost, acepta solo si acabas de iniciar tu propia copia de BloxBot y reconoces la conexión.
8. Pulsa **Scan Explorer + scripts**. Cuando termine, vuelve a la ventana de BloxBot y pulsa **Load Studio scan**.

## Probar sin tocar tu juego real

El escáner actual recibe los scripts desde Roblox Studio; no analiza directamente una carpeta del disco. Para probar las muestras de [`examples/demo-scan/`](../examples/demo-scan/):

1. Crea un proyecto vacío en Roblox Studio.
2. En `ServerStorage`, crea tres objetos **Script** y establece **Disabled = true** en cada uno.
3. Copia el contenido de `DuplicadoA.lua` y `DuplicadoB.lua` en dos scripts separados.
4. Copia el contenido de `ReferenciaTexto.lua` en el tercero.
5. Conecta BloxBot y ejecuta el escaneo desde el plugin.

Los dos primeros deben aparecer como duplicados. El tercero incluye la palabra `loadstring` dentro de una cadena, no una llamada ejecutable; el analizador debe ignorar cadenas y comentarios. Mantén los scripts deshabilitados durante la prueba.

## Solución de problemas

### 1. «No tengo Python» o Windows no reconoce `py`

BloxBot todavía necesita Python; no hay un instalador EXE independiente verificado. Descarga Python 3.10 o posterior desde [python.org](https://www.python.org/downloads/windows/). Durante la instalación, habilita Python Launcher y asegúrate de incluir **Tcl/Tk and IDLE**. Cierra y vuelve a abrir la terminal o el Explorador antes de ejecutar el BAT.

### 2. Roblox Studio no conecta con BloxBot

- Abre primero BloxBot con `INICIAR_BLOXBOT.bat` y deja su ventana abierta.
- Comprueba que el plugin local BloxBot esté habilitado en Studio.
- Pulsa **Connect to BloxBot** desde el panel del plugin.
- Si el puerto local 8765 está ocupado, cierra la otra aplicación que lo usa o reinicia Windows y vuelve a intentarlo.
- Revisa el registro en `%TEMP%\bloxbot-service.log` si el lanzador muestra un error.

### 3. Studio pide permiso para acceder a localhost

La conexión local es parte del puente entre el plugin y BloxBot. Permítela únicamente cuando hayas iniciado BloxBot desde la carpeta que descargaste y esperes esa conexión. Si no reconoces la solicitud, pulsa **Denegar** y cierra el plugin. No aceptes solicitudes inesperadas de otras aplicaciones.

## Cerrar BloxBot

Cierra la ventana de BloxBot para terminar el servicio local iniciado por el lanzador.

## Límites conocidos

El lanzador no instala Python ni Roblox Studio y tampoco importa el plugin automáticamente. La primera conexión y el escaneo se inician desde Roblox Studio. BloxBot no ejecuta los scripts analizados.
