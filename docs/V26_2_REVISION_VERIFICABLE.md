# Revisión verificable v26.2

## Error encontrado en v26.1

El instalador anterior exigía versión `26.1` en el backend y, por equivocación, `26.0` en la respuesta de Nginx. Con ambas imágenes actualizadas correctamente, la comprobación fallaba y se restauraban los archivos anteriores. El mensaje de la web del usuario concuerda con una instalación no completada, aunque debe comprobarse en EC2.

## Cambios

- Backend, frontend y metadatos de despliegue exponen versión 26.2.
- Endpoint estático `/version.json` generado por el build de Vite y servido por Nginx con política de no almacenar en caché.
- Interfaz de revisión centrada en una decisión y vista previa colocada bajo el problema correspondiente; las herramientas técnicas siguen opcionales.
- Las sesiones importadas con el motor anterior se actualizan al abrir "Revisar datos" sin reemplazar archivos, aprobaciones ni ediciones. Si no se pueden actualizar, se muestra el error y permite reintentar.
- Identificación visible de diferencia de versiones entre el backend y el frontend.
- Se guarda únicamente el token temporal de sesión y etapa en `sessionStorage`, no el contenido de archivos, para permitir recargar la pestaña y recuperar una sesión que siga activa.
- Un error de construcción, prueba o verificación despliega rollback en lugar de notificar éxito.

## Pruebas

`cd backend && python -m pytest -q tests/test_v26_guidance.py`.

El script de instalación también compila imágenes Docker completas, ejecuta las pruebas dentro de la imagen nueva y verifica rutas de API, `version.json`, HTML y cadena de versión en el JavaScript servido. **Estas pruebas finales solo pueden completarse en AWS**.

## Seguridad

El motor de conversión no modifica los originales. Las fechas sin interpretación inequívoca siguen pendientes. Todas las aprobaciones son explícitas y reversibles. Se mantienen los controles existentes de acceso, Caddy, `.env`, los volúmenes y la caducidad temporal de sesiones.
