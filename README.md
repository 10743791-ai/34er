# BloxBot

**Analizador local de scripts para Roblox Studio.** Detecta scripts duplicados y patrones que merecen revisión, sin subir tu código a internet.

BloxBot funciona en tu PC junto a Roblox Studio. Está pensado para creadores que quieren revisar proyectos con muchos scripts antes de hacer cambios.

## Qué revisa

- Scripts duplicados.
- Posibles llamadas ejecutables a `loadstring(`.
- Comentarios `TODO` olvidados.
- Loops que podrían afectar el rendimiento.

## Prueba rápida sin tocar tu juego

La carpeta [`examples/demo-scan/`](examples/demo-scan/) contiene tres muestras Lua para copiar a un proyecto vacío de prueba. El escáner actual recibe los scripts desde Roblox Studio; no escanea directamente una carpeta del disco.

1. Crea un proyecto vacío en Roblox Studio.
2. En `ServerStorage`, crea tres objetos **Script** y ponles la propiedad **Disabled = true**.
3. Copia el contenido de `DuplicadoA.lua` en el primer Script y el de `DuplicadoB.lua` en el segundo.
4. Copia `ReferenciaTexto.lua` en el tercero.
5. Abre el plugin BloxBot, conecta la aplicación y pulsa **Scan Explorer + scripts**.
6. En la ventana de BloxBot, pulsa **Load Studio scan** para consultar el informe.

Los dos primeros archivos son duplicados intencionales. El tercero contiene una referencia a `loadstring` dentro de una cadena; el analizador ignora cadenas y comentarios, por lo que no debe confundir ese texto con una llamada ejecutable. Los scripts están deshabilitados para evitar que se ejecuten en el proyecto de prueba.

## Captura del reporte

La captura real de un escaneo se añadirá aquí cuando se genere desde una ejecución verificada de BloxBot. No se publica una imagen simulada como si fuera un resultado real.

## Descarga e instalación

**Requisitos actuales:** Windows 10 u 11, Python 3.10 o posterior y Roblox Studio.

[Descargar BloxBot (ZIP de la rama principal)](https://github.com/10743791-ai/34er/archive/refs/heads/main.zip)

1. Descarga el ZIP y elige **Extraer todo**.
2. Abre la carpeta y ejecuta `INICIAR_BLOXBOT.bat`.
3. En Roblox Studio, importa `roblox-plugin/BloxBotBridge.lua` como plugin local.
4. Abre el panel BloxBot y pulsa **Connect to BloxBot**.
5. Pulsa **Scan Explorer + scripts**. Al terminar, en la ventana de BloxBot pulsa **Load Studio scan** para ver el informe.

Consulta la [guía de instalación y solución de problemas](docs/GUIA_DE_INSTALACION.md).

## Privacidad y seguridad

- El análisis se realiza localmente; el código del proyecto no se sube a internet.
- El escaneo no lee datos de jugadores ni modifica el juego.
- No ejecutes scripts desconocidos. BloxBot analiza archivos; los ejemplos incluidos son datos de prueba.
- Antes de aplicar una edición aprobada, BloxBot guarda una copia de seguridad.

## Estado del proyecto

BloxBot ayuda a revisar y organizar proyectos. No genera código con IA automáticamente y todavía requiere Python; no se ofrece un ejecutable de Windows hasta que exista una compilación probada y verificable.

Más información: [detalles técnicos](docs/DETALLES_TECNICOS.md) · [licencia MIT](LICENSE).
