# Descarga y uso de BloxBot (Windows)

## Descargar el archivo completo

**[Descargar BloxBot en ZIP](https://github.com/10743791-ai/34er/archive/refs/heads/main.zip)**

1. Abre el enlace y guarda el archivo ZIP.
2. En Windows, haz clic derecho sobre el ZIP y elige **Extraer todo**.
3. Abre la carpeta extraída.
4. Comprueba que tienes Python 3.10 o posterior. En PowerShell puedes ejecutar `py -3 --version`.
5. Haz doble clic en **INICIAR_BLOXBOT.bat**.

No necesitas instalar paquetes de Python ni introducir tarjeta bancaria. Python sí debe estar instalado; el instalador oficial debe incluir Tcl/Tk (Tkinter). Descárgalo de [python.org para Windows](https://www.python.org/downloads/windows/).

## Qué archivo hace cada cosa

| Archivo | Para qué sirve |
| --- | --- |
| `INICIAR_BLOXBOT.bat` | Archivo que abres con doble clic. |
| `iniciar_bloxbot.py` | Comprueba el servicio, lo inicia si hace falta y abre la ventana. |
| `app.py` | Servicio local de BloxBot en `127.0.0.1:8765`. |
| `bloxbot_desktop.py` | Ventana principal para analizar scripts y revisar cambios. |
| `roblox-plugin/BloxBotBridge.lua` | Plugin que importas manualmente en Roblox Studio. |
| `tests/` | Pruebas automáticas del proyecto. |

## Cómo abrirlo y cerrarlo

- Abre BloxBot con **INICIAR_BLOXBOT.bat**. No abras `app.py` y `bloxbot_desktop.py` por separado cuando uses el iniciador.
- Para cerrar, cierra la ventana de BloxBot. El iniciador detiene el servicio local que él mismo haya iniciado.
- Si el servicio ya estaba funcionando antes, el iniciador lo reutiliza y no lo detiene al cerrar la ventana.

## Si no abre

- Abre PowerShell en la carpeta extraída y ejecuta `py -3 --version`.
- Si Windows dice que no reconoce `py`, instala Python 3.10 o posterior y habilita el Python Launcher durante la instalación.
- Si aparece un error del puerto `8765`, comprueba que no haya otra aplicación ocupándolo.
- El registro del servicio, si se necesita revisar un fallo de inicio, se guarda en el archivo temporal `bloxbot-service.log` de Windows.

## Seguridad y límites

BloxBot funciona en tu PC. El servicio escucha solo en `127.0.0.1`, no publica tu proyecto en internet, y el análisis de scripts es de solo lectura. Los cambios a archivos siguen requiriendo revisar la diferencia y confirmar. El plugin de Roblox Studio debe importarse manualmente y los análisis de Studio se inician con el botón correspondiente.

El iniciador no instala Python, no instala Roblox Studio, no instala automáticamente el plugin y no convierte BloxBot en una aplicación EXE independiente. La ejecución en Windows y Roblox Studio debe probarse en el PC donde se vaya a utilizar.
