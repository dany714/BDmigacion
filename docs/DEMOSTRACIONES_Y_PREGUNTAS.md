# Guion de demostración completa y preguntas de evaluación

**Objetivo:** demostrar funcionamiento real sin alterar datos personales, credenciales ni archivos originales. **Versión documental:** v27.2. **Duración sugerida de una presentación académica:** 12 a 18 minutos, ajustable al tiempo asignado. Todos los comandos de servidor se ejecutan **en Ubuntu por SSH**, dentro del directorio indicado; los de subida con SCP se hacen desde PowerShell de Windows.

## 1. Preparación antes de exponer (sin imprimir secretos)

1. Confirmar el acceso a `https://migracion.portafoliodany.com/` con la contraseña de Caddy. No mostrar `.env` ni claves API.
2. Abrir una ventana privada del navegador para evitar caché anterior.
3. Tener a mano un archivo CSV sintético y, opcionalmente, los tres archivos públicos de MovieLens utilizados en las pruebas (`movies.csv`, `ratings.csv`, `users.csv`).
4. Verificar que los contenedores estén levantados:

```bash
cd /home/ubuntu/migracion/DataBridge_AWS_v23
sudo docker compose ps
```

**Interpretación:** `backend` debe estar `healthy`; `frontend` y `caddy` `running`. Si el backend está saludable, su proceso responde a la consulta HTTP mínima, pero la migración aún debe probarse por separado.

## 2. Demostración de arquitectura y salud (1–2 min)

Desde el navegador ya autenticado, abrir por separado:

- `https://migracion.portafoliodany.com/version.json` → versión/build del frontend.
- `https://migracion.portafoliodany.com/api/` → JSON con estado/version y enlaces de la API.
- `https://migracion.portafoliodany.com/api/health` → `{"status":"ok"}`.
- `https://migracion.portafoliodany.com/api/config` → límites del backend.
- `https://migracion.portafoliodany.com/api/ml/metrics` → métricas del clasificador.
- `https://migracion.portafoliodany.com/api/assistant/status` → estado de configuración generativa.
- `https://migracion.portafoliodany.com/api/assistant/guide/schema` → texto orientador; campo `generated` informa si lo generó un proveedor.

**Qué decir:** «El navegador muestra React; Nginx envía las peticiones `/api` a FastAPI; Docker consulta `/api/health`; la API entrega JSON, no necesariamente una página HTML. Un JSON bien formado muestra que el endpoint funciona». Aclarar que el mismo dominio externo requiere Caddy Basic Auth y HTTPS.

### Prueba por terminal independiente de DNS y Caddy

```bash
cd /home/ubuntu/migracion/DataBridge_AWS_v23
sudo docker compose exec -T backend python -c 'import urllib.request;print(urllib.request.urlopen("http://127.0.0.1:8000/api/health",timeout=6).read().decode())'
```

Esperado: `{"status":"ok"}`. Muestra que FastAPI responde **dentro** del contenedor. Para frontend Nginx:

```bash
sudo docker compose exec -T frontend wget -qO- http://127.0.0.1/healthz
```

Esperado: `ok`. Esto no certifica una migración ni prueba que Cloudflare esté bien configurado.

## 3. Demostración sintética integral automatizada (2–3 min)

El paquete trae `backend/scripts/demo_integral.py`, que crea una sesión temporal con dos filas ficticias, importa, simula, autoriza la generación, descarga el ZIP, verifica las huellas SHA-256, comprueba PDF/HTML y carga SQLite en memoria para ejecutar `PRAGMA integrity_check`. Finalmente elimina la sesión.

```bash
cd /home/ubuntu/migracion/DataBridge_AWS_v23
sudo docker compose exec -T backend python /service/scripts/demo_integral.py
```

Esperado: **siete comprobaciones consecutivas**. Si falla alguna, el script termina con código de salida diferente de cero. No lo ejecutes mientras haya una actualización de contenedores en curso. Esta prueba demuestra el recorrido técnico con datos inventados, sin depender de la disponibilidad de una API generativa.

**Qué decir:** «Para no depender de una pantalla, también validamos directamente las rutas HTTP: importamos registros de prueba, simulamos, generamos el artefacto, comprobamos su contenido y verificamos SQLite. Al final no queda sesión de demostración».

## 4. Demostración manual de cinco etapas (6–8 min)

### Etapa 1 - Importar

Subir archivos. Mostrar el resumen de filas y nombres de tabla. Explicar que primero se detectan columnas y límites; no se modifica el contenido original. Si se utiliza Excel con distintas zonas, mostrar la selección explícita de rangos.

### Etapa 2 - Revisar

En el dataset público de ejemplo hay fechas con mes escrito. Abrir una sugerencia y mostrar `01-Jan-1995` frente a `1995-01-01`, **sin aprobar todavía**. Indicar cuántas filas cambiarían. Aprobar solo si la interpretación corresponde a los datos. Explicar que las correcciones son funciones deterministas verificadas, no texto inventado por el modelo generativo. Si aparece una observación de vacío, explicar que no se rellena automáticamente.

### Etapa 3 - Organizar

Mostrar tablas. Explicar `__source_row` y los posibles IDs propios. Abrir una propuesta de clave y comprobar unicidad. Mostrar las dos relaciones propuestas entre valoraciones, películas y usuarios; explicar que una coincidencia del 100 % debe complementarse con el significado de negocio. Abrir el diagrama. No mostrar por defecto métricas técnicas a usuarios novatos; abrir herramientas avanzadas solo para responder preguntas.

### Etapa 4 - Validar

Ejecutar validación. Explicar que se comprueban todos los registros para tipos y restricciones (las muestras solo corresponden a los análisis exploratorios). Cuando la simulación pase, autorizar generación; observar el progreso y el estado final.

### Etapa 5 - Descargar

Descargar `result.db` e `report.pdf`. Abrir el informe; señalar el resumen, transformaciones y relaciones, seguido de observaciones y limitaciones. Descargar `result.zip` para ver `report.json`, `audit.json`, `issues.json`, `verification.json`. No modificar a mano ningún archivo del resultado si luego se pretende verificar la huella.

## 5. Demostrar integridad de SQLite (opcional, sin instalar programas de escritorio)

Descargar el ZIP a Ubuntu o trabajar con el ZIP ya exportado en tu computadora. El siguiente ejemplo se ejecuta en una copia local cuyo directorio contiene `result.db`:

```bash
python3 - <<'PY'
import sqlite3
con=sqlite3.connect('result.db')
print('integridad:',con.execute('PRAGMA integrity_check').fetchone()[0])
print('fallos relacionales:',con.execute('PRAGMA foreign_key_check').fetchall())
print('tablas:',con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall())
con.close()
PY
```

**Resultado deseado:** `integridad: ok`, lista de fallos relacionales vacía `[]` y las tablas esperadas. Un `[]` solo valida relaciones realmente declaradas en SQLite; no certifica las que el usuario no haya aprobado.

## 6. Demostrar que el reporte es confiable

Extrae el ZIP final, sin editar archivos. `verification.json` almacena el SHA-256 de cada artefacto. Comprueba con Python:

```bash
python3 - <<'PY'
import json, hashlib, pathlib
manifest=json.loads(pathlib.Path('verification.json').read_text(encoding='utf8'))
for nombre,huella in manifest['artifacts_sha256'].items():
    calculado=hashlib.sha256(pathlib.Path(nombre).read_bytes()).hexdigest()
    print(nombre,'OK' if calculado==huella else 'NO COINCIDE')
    assert calculado==huella
PY
```

También puedes abrir `audit.json` para encontrar la operación, campo y cantidad de celdas cambiadas; `report.json` recoge el total y la estructura. **No se compara el hash de `result.zip` consigo mismo**, porque sería circular; su hash se puede calcular externamente al descargarlo.

## 7. Enseñar aprendizaje supervisado sin confundirlo con validaciones

Abrir `/api/ml/metrics`. Mostrar `accuracy`, `macro_f1`, `accepted_precision`, `coverage`, `test_samples` y `training_provenance`. Aclarar:

- Son resultados de clasificación de **encabezados**, no exactitud de una migración empresarial.
- El modelo se entrena a partir de un corpus público fijado por hash durante el build de Docker.
- Una clase sugerida no define sola una clave o un tipo SQLite: hacen falta comprobaciones sobre los registros y aprobación.
- El modelo puede abstenerse cuando no hay evidencia suficiente.

Para ver una sesión concreta, `GET /api/sessions/{token}/ml` necesita un token real y devolverá también predicciones y muestras de anomalías. No expongas tokens de sesiones reales ante terceros.

## 8. Enseñar ML no supervisado (opcional)

Abrir herramientas avanzadas y mostrar «registros similares / valores inusuales». Explicar `IsolationForest`: busca valores estadísticamente alejados en una muestra, no errores probados; su límite de muestra es hasta 3,000 filas. RapidFuzz señala textos similares, no duplica la función de los duplicados exactos ni fusiona registros.

## 9. Enseñar IA generativa sin datos privados

Abrir `/api/assistant/status`; `available: true` significa **configurada**, no prueba que Gemini esté respondiendo. Abrir `/api/assistant/guide/schema`; si `generated: true`, se usó el proveedor (o su respuesta guardada en caché), y si `generated: false`, aparece el texto local. Deja clara la privacidad: esta guía envía exclusivamente un texto público fijo sobre la etapa, no registros, columnas, archivos ni recuentos. Una caída del proveedor no impide importar ni exportar.

## 10. Preguntas difíciles y respuestas precisas

**«¿Por qué `/api/` regresa JSON?»** Porque FastAPI es un backend de datos; React es la interfaz gráfica. JSON facilita que navegador y otros programas consuman estado y resultados.

**«¿Por qué `/api/docs` da 404?»** En producción se desactiva expresamente la documentación automática para reducir superficie; el catálogo está en los documentos del proyecto.

**«¿Por qué `health` devuelve ok aunque un archivo falle?»** Solo verifica que el proceso HTTP responda. Un archivo concreto se valida con `simulate`, `generate` y comprobaciones del ZIP.

**«¿La IA puede editar registros?»** No. La IA generativa redacta guías genéricas; el ML clasifica encabezados; únicamente el motor de reglas ejecuta transformaciones autorizadas.

**«¿Qué sucede si Gemini falla?»** Se utiliza guía fija local y el proceso de migración continúa. No se transfiere información del usuario en la guía automática.

**«¿Qué sucede si apago EC2?»** El sitio dejará de estar disponible mientras la instancia esté detenida. Puede cambiar la IP pública si no hay Elastic IP; los volúmenes EBS pueden seguir generando costos.

**«¿Cómo se corrige un 404?»** Primero confirmar qué ruta está realmente definida. `/api/` y `/api/health` son distintas de `/health` y de `/api/docs` desactivada en producción.

**«¿Qué garantiza `verification.json`?»** Coherencia técnica del paquete, hashes y resultados de comprobación. No garantiza que cada valor represente correctamente un hecho de la realidad.

**«¿Por qué no eliminamos valores atípicos?»** Porque pueden ser válidos. El sistema advierte, pero evita pérdida de datos por decisiones automáticas sin contexto.

**«¿Cuál es el aporte social?»** Facilita que personas no especialistas produzcan una base portable y auditada, con resguardo de originales y claridad sobre transformaciones.

**«¿Cuáles son las limitaciones pendientes?»** Pruebas de carga en múltiples tamaños, auditoría de seguridad externa, métricas empresariales de precisión de ML y monitoreo de producción. La validación técnica no elimina la necesidad de revisar el significado de los datos.

## 11. Cierre sugerido de la exposición

> «Esta solución transforma archivos CSV y Excel en una base SQLite descargable. Su valor no es solo convertir formatos: permite revisar, autorizar y verificar los cambios, conservar la trazabilidad y entregar un informe comprensible. Utilizamos aprendizaje automático para sugerir interpretaciones y una guía generativa opcional para facilitar las decisiones, pero la integridad depende de validaciones explícitas y del control del usuario».
