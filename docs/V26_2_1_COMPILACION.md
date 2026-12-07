# v26.2.1 — corrección de compilación del frontend

Corrige las tres familias de errores de TypeScript detectadas en el log de `npm run build` de v26.2:

- `TS6133`: se elimina la variable sin uso `qualityNeedsRefresh`.
- `TS2345`: se tipa explícitamente la salida de `flatMap` en las recomendaciones ML (`MlAction[]`), con `key` y `type` opcionales.
- `TS18046`: el tipo de los elementos de `mlActions` deja de inferirse como `unknown`.

El backend sigue anunciando versión lógica 26.2; la compilación corregida del frontend se identifica como v26.2.1 y `version.json` publica `{ "version":"26.2", "build":"26.2.1", ... }`. No se modifican los modelos, los archivos originales, las sesiones ni los secretos.

El instalador obliga a construir ambos servicios, ejecutar las pruebas, servir los nuevos assets y verificar que el JS contiene `v26.2.1`. Si falla, revierte. Comprobar la ruta pública HTTPS y la experiencia de navegador sigue siendo necesario.
