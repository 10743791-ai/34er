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
- Si BloxBot indica que falta Tkinter o Tcl/Tk, abre el instalador de Python, selecciona **Modify/Modificar** y habilita **Tcl/Tk and IDLE**. Si esa opción no aparece, instala Python desde python.org con Tcl/Tk e IDLE incluidos.
- Si aparece un error del puerto `8765`, cierra la otra aplicación que lo esté usando y vuelve a iniciar BloxBot. BloxBot no termina procesos ajenos.
- El iniciador comprueba Python y Tcl/Tk antes de abrir la ventana. Los errores y la salida de inicio se guardan en `%TEMP%\bloxbot-service.log`; puedes abrir esa ruta desde el Explorador pegándola en la barra de direcciones.
- Si falta `app.py` o `bloxbot_desktop.py`, extrae de nuevo el ZIP completo en una carpeta nueva y ejecuta `INICIAR_BLOXBOT.bat` desde esa carpeta.

## Propuestas opcionales con Gemini

El botón **Proponer con Gemini** puede enviar la instrucción y el texto del script seleccionado a la API de Google Gemini. Necesitas una clave de API de Gemini en la variable de entorno `GEMINI_API_KEY`; de forma opcional, puedes definir el modelo con `GEMINI_MODEL` (el valor predeterminado es `gemini-2.5-flash`). Configura las variables antes de iniciar BloxBot. La clave se mantiene en memoria y se envía en un encabezado de autenticación; no se guarda en disco.

Antes de cada solicitud, BloxBot muestra una confirmación. Solo se admiten scripts de hasta 64 KB. El código y la instrucción se envían a Google y podrían aplicarse límites o cargos de acuerdo con tu cuenta y las condiciones del proveedor. La respuesta solo reemplaza el texto del editor de propuesta. No se modifica ningún archivo hasta que revises las diferencias y apruebes el cambio. La salida de IA puede ser incorrecta: revísala y pruébala.

Gemini se configura con una temperatura baja y una sola respuesta candidata para priorizar cambios mínimos y predecibles. El código existente que no se necesita modificar debe permanecer igual.

## Seguridad y límites

BloxBot funciona en tu PC. El servicio escucha solo en `127.0.0.1`, no publica tu proyecto en internet, y el análisis de scripts es de solo lectura. Los cambios a archivos siguen requiriendo revisar la diferencia y confirmar. El plugin de Roblox Studio debe importarse manualmente y los análisis de Studio se inician con el botón correspondiente.

Los análisis de Studio están limitados a 1.500 objetos del Explorer, 500 scripts, 32 KB por script y 2 MB de código fuente total. Los objetos que no sean scripts y excedan el límite de Explorer se omiten y se cuentan en el informe.

El iniciador no instala Python, no instala Roblox Studio, no instala automáticamente el plugin y no convierte BloxBot en una aplicación EXE independiente. La ejecución en Windows y Roblox Studio debe probarse en el PC donde se vaya a utilizar.
