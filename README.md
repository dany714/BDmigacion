# Migración asistida a SQLite — código AWS v27.2

**Proyecto web sin marca pública.** Migración CSV/XLSX → SQLite `.db`, con revisión de datos, aprobaciones, validación y entrega auditable. La versión v27.2 añade un **reporte HTML rediseñado y PDF descargable**, así como documentación completa de exposición, operación y código.

## Primero lee

1. [`docs/MANUAL_COMPLETO_Y_EXPOSICION.md`](docs/MANUAL_COMPLETO_Y_EXPOSICION.md): explicación paso a paso, tecnologías y funciones.
2. [`docs/CATALOGO_API_Y_FUNCIONES.md`](docs/CATALOGO_API_Y_FUNCIONES.md): todas las rutas HTTP y todas las funciones Python con sus archivos y líneas.
3. [`docs/DEMOSTRACIONES_Y_PREGUNTAS.md`](docs/DEMOSTRACIONES_Y_PREGUNTAS.md): comandos, pruebas y defensa académica.
4. [`docs/INFORMES_Y_VERIFICACION.md`](docs/INFORMES_Y_VERIFICACION.md): cada archivo de salida, PDF y validación.
5. [`docs/OPERACION_AWS_Y_SEGURIDAD.md`](docs/OPERACION_AWS_Y_SEGURIDAD.md): EC2, Docker, Nginx, Caddy, Cloudflare y seguridad.

## Flujo

Importar → revisar → organizar → validar → descargar. Las transformaciones, claves y relaciones requieren confirmación; los originales no se sobrescriben. El ML supervisado clasifica encabezados de manera orientativa; el no supervisado identifica valores inusuales; la IA generativa es **opcional** y solo orienta sobre las etapas con texto genérico. No modifica registros.

## Salida

El ZIP verificable incluye `result.db`, `report.pdf`, `report.html`, `report.json`, `audit.json`, `issues.json`, `exclusions.json`, `erd.svg`, `verification.json`. Todas las huellas SHA-256 de los archivos se documentan en el manifiesto de verificación. El reporte no afirma calidad semántica empresarial.

## Servidor

La carpeta de producción conocida es `/home/ubuntu/migracion/DataBridge_AWS_v23`. El `Caddyfile` y `.env` permanecen en el servidor y **no** forman parte de este paquete. Usa `INSTALAR_V27_2_AWS.sh` para actualización acumulativa; realiza pruebas de Docker en EC2 y revierte ante error. La instalación no se ha ejecutado desde este entorno. Configura Cloudflare y HTTPS fuera del repositorio.

## Pruebas locales

```bash
cd DataBridge_AWS_v23
PYTHONPATH=backend python -m pytest -q backend/tests
python scripts/verificar_ui_v27_2.py
```

El frontend se valida con `npm run build` durante la instalación Docker. La prueba integral usa un CSV ficticio: `sudo docker compose exec -T backend python /service/scripts/demo_integral.py`.
