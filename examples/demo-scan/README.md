# Demostración de escaneo

Estos archivos Lua son muestras independientes para probar el análisis a través del plugin de Roblox Studio. El analizador actual no escanea directamente carpetas del disco.

- **DuplicadoA.lua** y **DuplicadoB.lua** tienen contenido idéntico para demostrar la detección de duplicados.
- **ReferenciaTexto.lua** contiene el texto loadstring dentro de una cadena; no invoca la función ni descarga código. El analizador debe ignorar cadenas y comentarios al buscar llamadas ejecutables.

Para la prueba, crea tres objetos Script en ServerStorage de un proyecto vacío, establece Disabled = true en los tres y copia el contenido de cada archivo en uno. Después ejecuta el escaneo desde el plugin BloxBot. No es necesario añadirlos a un juego publicado.
