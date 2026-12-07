# Verificación realizada antes de entregar v25

- **220/220** pruebas existentes de regresión del backend pasaron, excluyendo la suite exclusiva de métricas sintéticas v24 porque ya no describe el nuevo sistema.
- **3/3** pruebas nuevas v25 pasaron (sin artefacto verificado no emitir predicciones; endpoint ML de solo lectura; normalización conservadora). Total: **223 pruebas**.
- El entrenador fue probado de principio a fin con un conjunto pequeño **de prueba sintético**: produjo `classifier.joblib` y `metrics.json`, y deshabilitó correctamente las sugerencias por cobertura insuficiente. Es una comprobación técnica, NO evidencia del rendimiento sobre datos reales.
- Se revisó que el corpus público fijado use commit `5b7532786101722ad9cd0084da85eab414349009` y hash de blob Git `e6dc1a0ca538dbac8711109f47a1682b7f4fb3c7`.
- La compilación completa de React no fue posible en este entorno porque faltaban dependencias descargables desde npm. Se incorporó una actualización de texto/tipos sin cambios de estructura visual. La compilación del frontend se verificará mediante Docker en AWS.
- No se ejecutó aquí el entrenamiento completo con el corpus real de 14 MB porque no se pudo descargar al contenedor local. El entrenamiento real se ha automatizado y **ocurrirá en el build de AWS**. **No se publica ninguna cifra de exactitud real hasta ver sus métricas**.
- El instalador valida salud del backend y conserva un respaldo de archivos al actualizar. Ni `.env`, ni configuración de Caddy, ni credenciales, ni volúmenes se incluyen en la actualización.

## Pruebas de aceptación en EC2 después del build

1. `sudo docker compose ps`: backend saludable, frontend y Caddy activos.
2. `sudo docker compose exec -T backend python -c 'from app.ml import evaluate; print(evaluate())'`: revisar precisión y `model_validated`.
3. En una sesión nueva, cargar MovieLens y abrir **Organizar tablas**. Si el modelo superó el umbral, deben aparecer sugerencias revisables.
4. Generar SQLite con las relaciones aprobadas y comprobar que `result.db`, reportes, diagrama y verificación siguen descargándose normalmente.
5. En una migración con encabezados ambiguos, confirmar que el sistema no hace cambios automáticos.
