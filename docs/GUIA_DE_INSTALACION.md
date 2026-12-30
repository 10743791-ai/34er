# Guía de instalación y conexión

## Antes de empezar

- Windows 10 u 11.
- Python 3.10 o posterior. BloxBot no instala Python por ti.
- Roblox Studio.

## Instala BloxBot

1. **Descarga:** [Baja el ZIP de BloxBot](https://github.com/10743791-ai/bloxbot/archive/refs/heads/main.zip) y elige **Extraer todo**.
2. **Prepara Python:** si no lo tienes, instala Python 3.10 o posterior desde [python.org](https://www.python.org/downloads/windows/). Durante la instalación, incluye Python Launcher y Tcl/Tk. Después, abre la carpeta extraída y haz doble clic en `INICIAR_BLOXBOT.bat`.
3. **Importa el plugin:** en Roblox Studio, importa `roblox-plugin/BloxBotBridge.lua` como plugin local. Luego pulsa el botón **BloxBot** de la barra de herramientas para abrir su panel.
4. **Conecta:** en el panel, pulsa **Connect to BloxBot**. Si Studio pregunta si permites la conexión local, acepta solo si estás usando la copia de BloxBot que descargaste y confías en ella.
5. **Escanea:** pulsa **Scan Explorer + scripts** en Studio. Al terminar, vuelve a la ventana de BloxBot y pulsa **Load Studio scan** para leer el informe.

## Si algo falla

- **Windows no encuentra Python o `py` no funciona:** BloxBot necesita Python 3.10 o posterior y el lanzador de Windows (`py`). Instala Python desde [python.org](https://www.python.org/downloads/windows/) y activa Python Launcher durante la instalación. Asegúrate también de incluir Tcl/Tk. Abre una terminal en la carpeta de BloxBot y comprueba con `py -3 --version`. Si el comando sigue sin funcionar, vuelve a ejecutar el instalador de Python y agrega o repara Python Launcher.
- **Studio no conecta con BloxBot:** primero abre BloxBot con `INICIAR_BLOXBOT.bat` y deja abierta su ventana. En Roblox Studio, pulsa el botón **BloxBot** de la barra de herramientas y después **Connect to BloxBot**. La app usa el servicio local en `127.0.0.1:8765`; si la app no está abierta o el servicio no inició, Studio no podrá conectarse. Puedes pulsar **Refresh connection** en la ventana de BloxBot para volver a comprobar el estado.
- **Studio pide permiso para localhost:** es normal que Studio pida permiso para comunicarse con un programa local. Acepta solo si abriste la copia de BloxBot que descargaste y confías en ella. Si no reconoces la solicitud, no la aceptes.
- **La ventana de BloxBot se cierra o no abre:** inicia siempre con `INICIAR_BLOXBOT.bat` y no abras `app.py` ni `bloxbot_desktop.py` por separado. Comprueba que Python sea 3.10 o posterior y que incluya Tcl/Tk (Tkinter). Si faltan archivos, descarga y extrae de nuevo el ZIP completo. Si aparece un error del puerto `8765`, otra aplicación puede estar usando ese puerto. El registro del servicio se guarda en `%TEMP%\bloxbot-service.log`; revisa su contenido si el servicio no inicia.

El lanzador no instala Roblox Studio ni importa el plugin automáticamente. La primera conexión y el escaneo de Studio se inician desde Roblox Studio. Para cerrar BloxBot, cierra su ventana; el lanzador detiene el servicio local que él mismo inició.
