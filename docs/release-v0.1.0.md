# BloxBot v0.1.0

BloxBot es una herramienta local para revisar scripts de Roblox y encontrar señales que conviene comprobar a mano.

## Qué revisa

- Scripts duplicados.
- Posibles usos de `loadstring`.
- Comentarios TODO.
- Loops que pueden congelar el juego.

Los avisos son pistas para revisar; no confirman por sí solos que un script sea malicioso.

## Qué necesitas

- Windows 10 u 11.
- Python 3.10 o más nuevo.
- Roblox Studio para usar el plugin de conexión.

## Cómo empezar

1. Descarga BloxBot desde [este ZIP de la rama main](https://github.com/10743791-ai/bloxbot/archive/refs/heads/main.zip).
2. Extrae el contenido del ZIP.
3. Haz doble clic en `INICIAR_BLOXBOT.bat`.
4. En Roblox Studio, importa `roblox-plugin/BloxBotBridge.lua` como plugin local.
5. Abre el panel BloxBot en Studio y pulsa **Connect to BloxBot**.
6. Pulsa **Scan Explorer + scripts** para iniciar el escaneo. Después, en la ventana de BloxBot, pulsa **Load Studio scan** para ver el informe.

## Pruébalo en 1 minuto

1. Abre BloxBot.
2. Pulsa **Choose folder…** y elige la carpeta `ejemplo-para-probar` incluida en el repositorio.
3. Pulsa **Scan project**.
4. Revisa el grupo duplicado de `Monedas.lua` y `Monedas2.lua`, el posible `loadstring` de `Puerta.lua` y el TODO de `Notas.lua`.

Es una muestra falsa y segura. El ejemplo de `loadstring` solo se analiza como texto; no se ejecuta.

## Privacidad

BloxBot corre en tu PC y no sube tu código a internet. Escanear no modifica tu juego ni los archivos de la carpeta elegida.

## Estado honesto

Esta es una versión de prueba. BloxBot todavía no genera código con IA automáticamente. Los avisos del escáner son pistas para revisar a mano, no una prueba definitiva de que exista una backdoor o un problema en el juego.
