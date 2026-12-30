# Guía de instalación y conexión

## Antes de empezar

- Windows 10 u 11.
- Python 3.10 o posterior. BloxBot no instala Python por ti.
- Roblox Studio.

## Instala BloxBot

1. **Descarga:** [Baja el ZIP de BloxBot](https://github.com/10743791-ai/34er/archive/refs/heads/main.zip) y elige **Extraer todo**.
2. **Prepara Python:** si no lo tienes, instala Python 3.10 o posterior desde [python.org](https://www.python.org/downloads/windows/). Después, abre la carpeta extraída y haz doble clic en `INICIAR_BLOXBOT.bat`.
3. **Importa el plugin:** en Roblox Studio, importa `roblox-plugin/BloxBotBridge.lua` como plugin local. Luego pulsa el botón **BloxBot** de la barra de herramientas para abrir su panel.
4. **Conecta:** en el panel, pulsa **Connect to BloxBot**. Si Studio pregunta si permites la conexión local, acepta solo si estás usando la copia de BloxBot que descargaste y confías en ella.
5. **Escanea:** pulsa **Scan Explorer + scripts** en Studio. Al terminar, vuelve a la ventana de BloxBot y pulsa **Load Studio scan** para leer el informe.

## Si algo falla

- Si Windows no reconoce `py`, instala Python y habilita Python Launcher durante la instalación.
- Si no abre la ventana, comprueba que Python incluya Tcl/Tk (Tkinter).
- Si aparece un error del puerto `8765`, puede que otra aplicación ya lo esté usando.
- Para cerrar el servicio que inició el lanzador, cierra la ventana de BloxBot.

El lanzador no instala Roblox Studio ni importa el plugin automáticamente. La primera conexión y el escaneo se inician desde Roblox Studio.
