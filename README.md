# BloxBot

![BloxBot encuentra scripts duplicados y posibles backdoors](docs/assets/bloxbot-banner.svg)

Encuentra scripts duplicados y posibles backdoors en tu juego de Roblox, sin subir tu código a internet.

Funciona en tu PC junto a Roblox Studio. Es para creadores que tienen muchos scripts mezclados y ya no saben cuál es cuál.

## Qué revisa

- Scripts duplicados.
- `require(123...)` o `rbxassetid` para cargar módulos externos (riesgo alto). No marca `require(script.Parent.Modulo)`.
- `HttpGet`, `HttpPost` y `RequestAsync` para conexiones a internet (riesgo medio). `DataStore:GetAsync()` no se marca por sí solo.
- `InsertService:LoadAsset()` para cargar recursos (riesgo medio).
- Texto posiblemente oculto: `string.char` con 8 o más números o cadenas con 8 o más escapes (riesgo medio).
- Posibles usos de `loadstring` (riesgo alto). Si se combina con una petición HTTP, BloxBot eleva el aviso y explica que podría bajar código y ejecutarlo.
- TODO olvidados y loops que pueden congelar tu juego.

Cada aviso incluye nivel (alto, medio o bajo), título, explicación y qué revisar. Son pistas para revisar a mano, no pruebas de que exista una backdoor.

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

La carpeta `ejemplo-para-probar` contiene cinco archivos Lua de muestra. Para probar el escáner local:

1. Abre BloxBot.
2. Pulsa **Choose folder…** y elige la carpeta `ejemplo-para-probar`.
3. Pulsa **Scan project**.
4. El escaneo de ejemplo muestra el grupo duplicado `Monedas.lua` y `Monedas2.lua`, `loadstring` en `Puerta.lua`, la nota TODO de `Notas.lua` y `string.char` con ocho números en `Sospechoso.lua` (riesgo medio).

Es un ejemplo falso y seguro: `Sospechoso.lua` solo construye la palabra “BloxBot!” en memoria; no conecta a internet ni carga assets. El texto de `loadstring` de `Puerta.lua` solo se analiza, no se ejecuta. Escanear no modifica ningún archivo.

## Estado honesto

Hoy BloxBot revisa y ayuda a ordenar tu proyecto. Todavía no genera código con IA automáticamente.

Más información: [detalles técnicos](docs/DETALLES_TECNICOS.md) · [licencia MIT](LICENSE).
