# Operación en AWS, seguridad, configuración y solución de errores

**Servidor de referencia de la conversación:** EC2 Ubuntu en `us-east-1`, dominio `migracion.portafoliodany.com`. La IP pública ha cambiado durante las pruebas; **no hardcodear una IP**. El proyecto opera en `/home/ubuntu/migracion/DataBridge_AWS_v23`. Estos datos describen el entorno conocido, no garantizan que el DNS actual apunte correctamente.

## 1. Estructura del despliegue

- `compose.yaml`: tres servicios (`backend`, `frontend`, `caddy`) y volúmenes `temporary_data`, `caddy_data`, `caddy_config`; redes `internal`, `edge` y `ai_egress`.
- `backend/Dockerfile`: instala dependencias Python, entrena/valida el artefacto ML público durante build, ejecuta Uvicorn como usuario sin privilegios en el puerto interno 8000.
- `frontend/Dockerfile`: compila TypeScript y Vite; sirve `/usr/share/nginx/html` mediante Nginx en puerto 80 interno.
- `frontend/nginx.conf`: `/api/` se dirige a `http://backend:8000/api/`; `/version.json` y `/index.html` evitan caché prolongada; `/healthz` verifica Nginx; cabeceras de seguridad básicas.
- `Caddyfile` de producción: administra el dominio externo, HTTPS y Basic Auth. Se conserva en EC2; **no se distribuye ni se sobrescribe** como parte de esta actualización.
- `.env`: credenciales y configuración privada del servidor; no debe incluirse en entregables ni imprimirse en clase.

## 2. Variables de entorno importantes

| Variable | Función | Precaución |
|---|---|---|
| `SITE_HOST` | Dominio público que Caddy atiende. | Nombre sin `https://`. |
| `BASIC_AUTH_USER`, `BASIC_AUTH_HASH` | Protección de acceso al sitio. | Nunca compartir hash/contraseña. |
| `APP_ENV=production` | Desactiva documentación automática de FastAPI. | En `compose.yaml`. |
| `MAX_UPLOAD_MB`, `MAX_TOTAL_UPLOAD_MB`, `MAX_FILES` | Límites de carga. | Deben ser coherentes con Nginx y Cloudflare. |
| `MAX_ROWS`, `MAX_CELLS` | Presupuesto máximo de filas/celdas importables. | Proteger memoria y disco. |
| `RETENTION_HOURS` | Caducidad de sesión. | Valor por defecto 2 h. |
| `MAX_ACTIVE_SESSIONS` | Límite de concurrencia de sesiones. | Por defecto 12. |
| `MAX_GENERATION_SECONDS`, `MAX_GENERATION_CPU_SECONDS`, `MAX_GENERATION_RSS_MB` | Límites de ejecución y recursos del proceso de generación. | Revisar según capacidad EC2. |
| `AI_ENABLED`, `AI_PROVIDER` | Habilitar guía generativa, con `gemini` u `openai`. | No necesaria para migrar. |
| `GEMINI_API_KEY`, `OPENAI_API_KEY` | Claves solo de backend. | No incluir en frontend ni logs. |
| `GEMINI_MODEL`, `OPENAI_MODEL` | Modelo del proveedor. | Disponibilidad/cuotas pueden cambiar. |

## 3. Comandos de diagnóstico seguro (Ubuntu)

```bash
cd /home/ubuntu/migracion/DataBridge_AWS_v23
sudo docker compose config --quiet
sudo docker compose ps
sudo docker compose logs --tail=50 backend
sudo docker compose logs --tail=50 frontend
sudo docker compose logs --tail=50 caddy
sudo docker stats --no-stream
sudo df -h
```

**Evitar:** `sudo docker compose config` sin `--quiet` podría mostrar variables interpoladas; nunca compartir esa salida si contiene secretos. Nunca usar `docker compose down -v` para una limpieza normal: puede borrar datos temporales y certificados de Caddy. No detener contenedores mientras se genera una migración.

## 4. Estado de las conexiones y seguridad de red

Solo Caddy publica 80/443. Los puertos 8000 y 80 internos de los servicios no deben abrirse al público. En AWS Security Group, SSH 22 debe estar permitido solo desde la IP del administrador; si cambia esa IP, ajustar la regla. Configurar SSL/TLS de Cloudflare en **Full (strict)** cuando Caddy tenga certificado válido; no usar modo Flexible. Cambiar la IP pública de EC2 obliga a revisar el registro A del dominio. Un `ERR_SSL_PROTOCOL_ERROR` al abrir directamente `https://IP` no demuestra fallo del sitio con dominio: certificados HTTPS se emiten para el nombre de host.

## 5. Caducidad de sesiones y privacidad

`backend/app/main.py` crea UUID temporales y almacena `state.json` y `tables.json` bajo el volumen `/data`. `cleanup` elimina carpetas caducadas; `lifespan` programa una limpieza periódica (aproximadamente cada 15 minutos). La sesión se elimina explícitamente mediante `DELETE /api/sessions/{token}`. El volumen permite sobrevivir reinicios normales de contenedor, pero **no** ofrece almacenamiento permanente; no utilizarlo como copia de respaldo de archivos empresariales.

El sistema usa cabeceras de seguridad, CORS, límites de recursos, usuario sin privilegios y archivos originales separados. Estas medidas son razonables para piloto privado, **no** equivalen a una auditoría de seguridad para servicio público multiusuario. Basic Auth en Caddy controla el acceso general, no identidades por usuario dentro de FastAPI.

## 6. Incidentes y diagnóstico

| Síntoma | Qué significa normalmente | Qué verificar |
|---|---|---|
| `ssh ... port 22: Connection timed out` | No se establece conexión SSH. | IP pública EC2, seguridad SSH, estado, red. |
| `no configuration file provided` | Compose ejecutado desde carpeta sin `compose.yaml`. | `cd /home/ubuntu/migracion/DataBridge_AWS_v23`. |
| `ERR_SSL_PROTOCOL_ERROR` usando IP | No hay certificado/servidor HTTPS válido para esa IP. | Usar el dominio configurado. |
| `/api/` devuelve 404 | Ruta no reconocida o proxy sirve versión antigua. | `/version.json`, `/api/`, logs, nginx.conf. |
| `/api/docs` devuelve 404 | Documentación desactivada en producción. | Comportamiento esperado. |
| `/api/health` devuelve 200 | FastAPI atiende la petición. | No garantiza migración completa. |
| `backend Unhealthy` | Healthcheck fallando. | Logs backend y red interna. |
| Frontend antiguo tras despliegue | Artefacto/cache o build fallido. | Comparar `version.json` y `/api/`, recargar, revisar instalador. |
| `tsc -b` falla | Error de TypeScript. | No publicar hasta compilar. |
| Falta el PDF | Servidor anterior a v27.2 o generación falló. | Versión publicada y artefactos del ZIP. |
| `AI available: false` | Sin configuración o desactivado. | Variables `AI_ENABLED`, proveedor y clave, sin imprimir clave. |
| `generated: false` en la guía | Se utilizó contenido local fijo. | La migración puede seguir sin IA. |
| Error al cargar dataset | Límite, formato, permisos o dato incompatible. | `/api/config`, descripción 422/413 y archivo de ejemplo. |

## 7. Verificación de versión durante una actualización

Una actualización v27.2 correcta debe coincidir en **tres lugares**: `VERSION.txt` en el código, `/version.json` del frontend y `/api/` del backend. El instalador conserva `.env`, `Caddyfile` y volúmenes y ejecuta pruebas antes de dar éxito. Cuando se produce un fallo, intenta restaurar la instalación anterior; antes de repetir, revisa el mensaje exacto y el respaldo informado.

## 8. Mantenimiento y respaldos

- Guardar los archivos fuente y la configuración **separadamente**; mantener `.env` protegido y no distribuirlo.
- Activar alertas de facturación y monitoreo básico en AWS.
- Probar restauración con datos sintéticos; no asumir que el backup del código equivale a respaldo del volumen de sesiones.
- Mantener dependencias y contenedores actualizados con pruebas de regresión; el ML se reentrena en build a partir de corpus público fijado por hash.
- Respetar términos y cuotas de la API externa generativa; es opcional y nunca debe bloquear el proceso principal.
