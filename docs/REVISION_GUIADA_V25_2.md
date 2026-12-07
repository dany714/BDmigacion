# Revisión guiada de datos y fechas — actualización AWS v25.2

## Lo que se modifica

- En **Revisar datos**, una lista de decisiones diferencia casos pendientes, grupos corregidos y advertencias revisadas y conservadas sin modificaciones.
- Si hay fechas inequívocas del tipo `01-Jan-1995`, se ofrece una **normalización opcional** a `1995-01-01`, con vista previa paginada del impacto real y autorización explícita. No hay cambios automáticos sobre las fuentes.
- El análisis de calidad se actualiza al cambiar una aprobación, corrección puntual o decisión de revisión; el historial completo permanece disponible bajo un desplegable.
- La vista de impacto se presenta en la pantalla principal de revisión, no dentro del panel avanzado de correcciones.
- El asistente del modelo supervisado destaca solo las sugerencias de tipo o identificador que también pasaron las verificaciones del contenido. Las métricas quedan en una zona técnica desplegable.
- El historial marca los grupos corregidos como **Corregido**, aunque continúen apareciendo como incidencias del archivo original en el registro histórico.
- La API conserva el inicio y los endpoints de métricas de la v25.1, así como los modelos y políticas de abstención de la v25.

## Qué NO hace

- El clasificador supervisado **no convierte fechas por sí mismo**. Las conversiones de mes textual son reglas deterministas, comprobables y autorizables. Su contribución continúa siendo reconocer encabezados y priorizar posibles tipos o identificadores, sin sustituir las verificaciones.
- Los formatos ambiguos `02/03/2026` **no** se interpretan como DMY ni MDY automáticamente.
- Los nombres de meses se reconocen solo cuando están abreviados en inglés (Jan…Dec) dentro del patrón estricto DD-Mon-AAAA.
- No se cambian `NULL`, celdas vacías, fechas inválidas, claves ni relaciones sin aprobación.
- No se migran ni reescriben sesiones antiguas. Cada importación nueva analiza y crea sus propias propuestas.

## Ejemplo comprobado con los archivos entregados

En `result (3).zip`, la tabla `movies` tenía 1,682 registros, con 1,681 fechas de lanzamiento en formato DD-Mon-AAAA y una fecha ausente. La prueba local generó la propuesta con 1,681 cambios. Al aprobarla, desapareció la advertencia `fecha_no_reconocida`, se generó la base SQLite y el reporte confirmó 1,681 celdas modificadas y verificadas. Se mantuvo el valor ausente. 

## Instalación en EC2

```bash
cd ~
unzip -q -o Actualizacion_Revision_Guiada_v25_2_AWS.zip -d actualizacion_revision_v25_2
bash ~/actualizacion_revision_v25_2/ACTUALIZAR_REVISION_v25_2.sh
```

El instalador exige `/home/ubuntu/migracion/DataBridge_AWS_v23/.env`, preserva el archivo y los volúmenes, y crea un respaldo previo. Recompila los dos servicios y comprueba API, métricas, normalización autorizada, simulación y SQLite de prueba. Si falla la actualización o sus pruebas, intenta volver a los archivos anteriores. No altera Cloudflare ni Caddy.

## Comprobación manual

1. Abrir el dominio y subir un archivo CSV que contenga una columna de fecha con `01-Jan-1995`.
2. Ver la tarjeta "Fechas: correcciones que sí puedes autorizar", abrir la vista previa y aprobar.
3. Confirmar que el grupo aparece **Corregido** en el historial, y que las sugerencias aprobadas se pueden consultar o revertir.
4. En Organizar tablas, inspeccionar las sugerencias del modelo con comprobación independiente y la evidencia de tipos. El tipo `DATE` requiere confirmación aparte cuando la normalización haga válidos todos los valores no vacíos.
5. Validar, generar y descargar `result.db`, `audit.json`, `issues.json` y `verification.json`.

**Limitación de pruebas:** se ejecutó validación local con FastAPI y SQLite; la compilación completa de React/Vite deberá completarse en el proceso de despliegue. No se verificó el sitio HTTPS externo desde la máquina de prueba.
