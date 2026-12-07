# Seguridad y alcance de la versión AWS

## Controles incorporados

- Autenticación HTTP Basic en Caddy (usuario y hash bcrypt, con HTTPS automático), sin credenciales incluidas.
- Frontend React servido por Nginx; API consumida en `/api` y resuelta al backend por red privada de Docker.
- Contenedor backend sin puertos publicados, sin acceso saliente por red aislada, usuario no root, `cap_drop: ALL`, read-only root y `/data` como volumen efímero persistente hasta la expiración.
- Proceso Uvicorn de un worker, CPU/RAM/PID acotados; una generación simultánea y cola corta de trabajos.
- Límite adicional de sesiones activas (12) y caducidad; límites de carga por archivo y total de solicitud.
- Documentación OpenAPI/Swagger no publicada en modo `APP_ENV=production`.
- Nginx agrega no-store al API, CSP y encabezados protectores; Caddy envía HSTS al dominio activo.
- Rotación básica de logs para evitar crecimiento infinito de JSON logs de Docker.

## Riesgos y decisiones pendientes para servicio público

1. **Piloto privado, no producto abierto al público.** Basic Auth es compartido; no hay cuentas individuales, auditoría por usuario, protección de contraseñas fallidas ni antivirus. Usa archivos de prueba no confidenciales.
2. La lógica de análisis de XLSX y CSV opera en memoria, y las restricciones de recursos son parcialmente cooperativas. Archivos hostiles o compresión extrema requieren medidas adicionales y aislamiento más fuerte.
3. Versiones npm/Python sin lockfile reproducible: antes del lanzamiento abierto generar, verificar y mantener fijadas dependencias, escanear imágenes y planificar parches.
4. No se ofrece alta disponibilidad, backups de sesiones ni escalado horizontal. Los trabajos en proceso pueden perderse al reiniciar el contenedor.
5. La política Cloudflare Free/Pro de 100 MB es **por solicitud** y puede generar HTTP 413 si varios CSV juntos exceden el máximo.
6. La protección del origen con Cloudflare Proxied necesita firewall/WAF correctamente configurados si se quiere impedir acceso directo por IP; Basic Auth sigue siendo obligatoria en ambos casos.
7. El nombre interno `DataBridge` no aparece en la UI pública; es sólo un identificador interno de organización del proyecto y no debe utilizarse como marca visible.

## Verificaciones antes de subir a AWS

- `python -m compileall backend/app` desde la raíz del ZIP extraído.
- `python scripts/verificar_paquete_aws.py` verifica la estructura estática, limpieza y ausencia de `.env`.
- `sudo docker compose config --quiet` requiere el `.env` **real** con SITE_HOST y hash bcrypt, antes de levantar contenedores.
- Probar `sudo docker compose up --build -d`, endpoint interno de salud y flujo funcional completo, desde navegador en HTTPS.
- Verificar con una prueba HTTP sin credenciales que devuelve 401, y que los puertos 8000 y 8080 NO están publicados.

No afirmar que AWS ya funciona hasta realizar los pasos y las pruebas en una instancia real.
