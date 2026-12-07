# Versión 27.0 — Migración asistida

## Alcance

La interfaz conserva las cinco etapas y todos los mecanismos de aprobación existentes. En la vista principal solo se muestran decisiones pendientes, sugerencias verificadas y acciones de avance. Registros, comparaciones, evolución de calidad, anotaciones y análisis no supervisado se encuentran en **Herramientas avanzadas y registros**. Las métricas de ML se ofrecen en **Cómo se obtuvieron las recomendaciones**, sin competir con las acciones.

La generación SQLite, la validación de relaciones, los historiales de cambios, las descargas de reportes y la integridad permanecen en el motor anterior. No se eliminan capacidades; se reduce su exposición por defecto.

## IA generativa real, opcional y de alcance limitado

API del servidor: `POST /api/sessions/{token}/assistant/explain` y `GET /api/assistant/status`.

- Tecnología: OpenAI Responses API; modelo configurable con `OPENAI_MODEL` (valor predeterminado `gpt-6-luna`).
- Requiere `AI_ENABLED=true`, `OPENAI_API_KEY` y autorización individual por consulta en la interfaz. La cuenta API requiere facturación independiente del uso de ChatGPT.
- Se envían solo conteos y categorías de hallazgos calculados en el servidor. No se envían los archivos originales, registros, valores de celdas, nombres de archivos, columnas, tablas ni identificadores de sesiones.
- Se establece `store: false`. Esto desactiva el almacenamiento de estado de respuesta; **no se afirma retención cero** por parte del proveedor.
- La IA no puede ejecutar SQL, cambiar esquemas, aprobar propuestas, consultar bases de datos, descargar registros ni generar archivos.
- Las explicaciones no se guardan en los archivos de la sesión. Hay límites en memoria de ocho peticiones/hora por sesión y 80/hora global; se reinician al reiniciar el backend.
- Si la API externa falla o no está configurada, la migración funciona sin depender de ella.

## Configuración AWS

Dentro de `/home/ubuntu/migracion/DataBridge_AWS_v23/.env` añadir si se desea habilitar la IA:

```ini
AI_ENABLED=true
OPENAI_API_KEY=tu_clave_real_aqui
OPENAI_MODEL=gpt-6-luna
```

Editar localmente en EC2. No enviar este archivo a ChatGPT ni incluirlo en ZIP, repositorio o captura. Ejecutar `chmod 600 .env` después de editar. Para desactivar la IA, establecer `AI_ENABLED=false`; con la clave vacía la API declarará `available:false`. Reiniciar **solo backend** con `sudo docker compose up -d --no-build --force-recreate backend` tras modificar `.env`.

La red adicional `ai_egress` permite al backend hacer peticiones salientes HTTPS al proveedor. No publica puertos. Caddy sigue proporcionando autenticación y HTTPS.

**Costos:** las llamadas externas pueden generar cargos por tokens y tráfico. Configure límites de consumo en la plataforma del proveedor. El uso no requiere IA para completar la migración.

## Comprobaciones

1. `/version.json` -> `version=27.0`, `build=27.0.0`.
2. `/api/` -> `version=27.0`.
3. `/api/assistant/status` -> `available:true` únicamente cuando se activa y proporciona clave.
4. Etapa 2: vista principal sencilla, mejoras optativas dentro de Herramientas avanzadas.
5. Etapa 3: recomendaciones claras y clasificación/metricas técnicas plegadas.
6. Etapa 4: validación completa y generación SQLite.
7. Etapa 5: base y reporte principales, resto de archivos en detalle.
8. Abrir el asistente, otorgar consentimiento, generar una explicación; comprobar que no aplica ningún cambio. Se debe comprobar contra OpenAI con una clave propia para certificar el servicio externo real.
9. Ejecutar pruebas Python y la compilación real `npm run build` en Docker. Las pruebas locales con proveedor simulado no certifican el acceso del servidor a OpenAI.

## Precaución en migraciones existentes

Se conserva la clave de sesión del navegador. La sesión antigua se puede recuperar mientras no caduque y sus propuestas se recalculan sin aprobar cambios nuevos. Si se abre una sesión vencida se necesitará volver a importar.
