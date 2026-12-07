# API y métricas — corrección v25.1

Se mantiene la arquitectura de v25: Caddy (TLS y Basic Auth) → Nginx (frontend) → FastAPI (backend).

## Rutas bajo el dominio HTTPS

- `/api/`: estado y enlaces de consulta, ahora 200 en vez de 404.
- `/api/health`: estado del backend.
- `/api/config`: límites públicos no sensibles.
- `/api/ml/metrics`: informe completo de ML, **ya existía en v25 y se conserva**.
- `/api/metrics`: alias de solo lectura para el mismo informe.
- `/api`: redirige a `/api/`.

Las rutas GET no modifican sesiones. Se mantiene la autenticación básica a nivel de Caddy (no se expone la métrica sin contraseña si la instalación está protegida). No se activan los documentos automáticos de FastAPI en producción.

La IP pública de EC2 no tiene por qué tener un certificado válido para `https://IP`. Abre el subdominio configurado en Cloudflare. El `308` de Caddy al visitar `http://localhost` se debe a la redirección HTTPS del proxy; no indica que FastAPI esté caído.

## Comprobaciones en servidor

```bash
cd /home/ubuntu/migracion/DataBridge_AWS_v23
sudo docker compose ps
sudo docker compose exec -T backend python -c 'import urllib.request; print(urllib.request.urlopen("http://127.0.0.1:8000/api/").read().decode())'
sudo docker compose exec -T backend python -c 'import urllib.request; print(urllib.request.urlopen("http://127.0.0.1:8000/api/ml/metrics").read().decode())'
sudo docker compose exec -T frontend wget -qO- http://127.0.0.1/api/
```

Para pruebas desde el navegador utiliza el dominio HTTPS y accede con las credenciales ya configuradas. El instalador hace pruebas reales dentro de los contenedores y conserva respaldo del código anterior.

## Precisión de métricas

El endpoint refleja los valores de `metrics.json` generado durante la compilación de la imagen, sin cambiar el clasificador. Una precisión alta en el corpus público no equivale a validación independiente en datos empresariales. El usuario conserva el control sobre claves, relaciones y correcciones.
