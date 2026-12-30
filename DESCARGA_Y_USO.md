# Descarga y uso de BloxBot

La guía completa de instalación, conexión y solución de errores está en [docs/GUIA_DE_INSTALACION.md](docs/GUIA_DE_INSTALACION.md).

## Requisitos actuales
- Windows 10 u 11.
- Python 3.10 o posterior, con Python Launcher (py) y Tkinter.
- Roblox Studio.

## Problemas frecuentes
- **No tienes Python:** instálalo desde [python.org](https://www.python.org/downloads/windows/) e incluye Python Launcher y Tcl/Tk.
- **Studio no conecta:** inicia BloxBot primero, habilita el plugin local y comprueba que el puerto 8765 esté libre.
- **Studio pide permiso para localhost:** permite la conexión solo si acabas de iniciar tu copia de BloxBot y reconoces la solicitud.

Para probar el analizador sin tocar un juego, revisa [examples/demo-scan](examples/demo-scan/). Los archivos son ejemplos locales y no ejecutan código remoto.