# BloxBot

![BloxBot encuentra scripts duplicados y posibles backdoors](docs/assets/bloxbot-banner.svg)

Encuentra scripts duplicados y posibles backdoors en tu juego de Roblox, sin subir tu código a internet.

Funciona en tu PC junto a Roblox Studio. Es para creadores que tienen muchos scripts mezclados y ya no saben cuál es cuál.

## Qué revisa

- Scripts duplicados.
- Posibles usos de `loadstring`.
- TODO olvidados.
- Loops que pueden congelar tu juego.

Ejemplo ilustrativo de reporte:

```text
Puerta.lua | posible loadstring | línea 12
Monedas.lua | duplicado de Monedas2.lua
```

## Privacidad

- Todo corre en tu PC; no sube tu código a internet.
- Escanear no lee datos de jugadores ni modifica tu juego.
- Antes de aplicar una edición aprobada, BloxBot guarda una copia de seguridad.

## Descarga rápida para Windows

Necesitas Windows 10 u 11 y Python 3.10 o más nuevo.
Si no tienes Python, descárgalo desde [Python para Windows](https://www.python.org/downloads/windows/).

**[Descargar BloxBot completo (ZIP)](https://github.com/10743791-ai/bloxbot/archive/refs/heads/main.zip)**

1. Descarga el ZIP y elige **Extraer todo**.
2. Abre la carpeta y haz doble clic en **`INICIAR_BLOXBOT.bat`**.
3. En Roblox Studio, importa el plugin `roblox-plugin/BloxBotBridge.lua` como plugin local.
4. Abre BloxBot en Studio y pulsa **Connect to BloxBot**.
5. Pulsa **Scan Explorer + scripts**. Al terminar, en la ventana de BloxBot pulsa **Load Studio scan** para ver el informe.

Consulta la [guía de instalación paso a paso](docs/GUIA_DE_INSTALACION.md) si necesitas ayuda para importar el plugin o aprobar la conexión local.

## Pruébalo en 1 minuto

La carpeta `ejemplo-para-probar` contiene cuatro archivos Lua de muestra. Para probar el escáner local:

1. Abre BloxBot.
2. Pulsa **Choose folder…** y elige la carpeta `ejemplo-para-probar`.
3. Pulsa **Scan project**.
4. Debes ver el grupo duplicado de `Monedas.lua` y `Monedas2.lua`, el posible uso de `loadstring` en `Puerta.lua` y la pista TODO de `Notas.lua`.

Es un ejemplo falso y seguro: el texto de `loadstring` solo se analiza, no se ejecuta. Escanear no modifica ningún archivo.

## Estado honesto

Hoy BloxBot revisa y ayuda a ordenar tu proyecto. Todavía no genera código con IA automáticamente.

Más información: [detalles técnicos](docs/DETALLES_TECNICOS.md) · [licencia MIT](LICENSE).
