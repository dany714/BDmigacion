# v26.1: corrección de despliegue y sesiones importadas anteriormente

- Se identifica la versión del frontend en la esquina superior (`v26.1`).
- La respuesta pública `/api/` anuncia `26.1`.
- Las sesiones importadas con una versión anterior muestran un botón para recalcular propuestas. Este proceso **no aplica correcciones**, no borra aprobaciones ni reescribe archivos originales.
- En la decisión principal se ve la conversión original → propuesta, su alcance y el botón de autorización cuando existe una regla verificable.
- Tras aprobar o revertir una corrección, el frontend recalcula el estado de hallazgos sin intervención manual.
- Sigue disponible la revisión técnica avanzada, pero no es necesaria para la acción guiada.

## Comprobación después del despliegue

1. `curl -fsS https://migracion.portafoliodany.com/api/` (con autenticación si corresponde) debe anunciar `26.1`.
2. Abrir la aplicación y comprobar el pequeño rótulo `v26.1`.
3. Si la sesión contiene sugerencias antiguas, pulsar `Actualizar propuestas`.
4. Abrir `movies.release_date`: debe ofrecer la vista previa `01-Jan-1995 → 1995-01-01` si el archivo contiene fechas compatibles.
5. Aprobar solo si la interpretación es correcta. Confirmar cuántos valores cambiaron y que el aviso se recalcula.

La prueba del instalador es interna a EC2. Validar también desde el navegador y completar una migración real.
