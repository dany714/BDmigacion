# Manual completo y guía de exposición | Migración asistida a SQLite

**Referencia técnica:** versión de código v27.2 (basada en v27.1). **Uso público:** la aplicación no muestra nombre comercial. **Ámbito:** piloto privado en AWS; el paquete no se despliega automáticamente. **Actualización del manual:** diciembre de 2026.

> Cómo leerlo: este documento explica el proyecto de principio a fin. El inventario exhaustivo de rutas y funciones está en `CATALOGO_API_Y_FUNCIONES.md`; la operación real en `OPERACION_AWS_Y_SEGURIDAD.md`; las demostraciones en `DEMOSTRACIONES_Y_PREGUNTAS.md`; y el informe en `INFORMES_Y_VERIFICACION.md`. No confundir resultados de pruebas locales con pruebas de producción.

## 1. ¿Qué problema resuelve?

Las personas reciben archivos CSV y Excel con estructuras distintas: columnas con nombres inconsistentes, números o fechas escritos de maneras diferentes, celdas vacías, posibles claves repetidas y tablas sin conexiones declaradas. Cargar esos archivos directamente en una base SQL puede resultar en errores de tipo, relaciones inválidas o pérdida de trazabilidad. La aplicación ofrece un **asistente temporal y local a la sesión** para convertir un conjunto de archivos tabulares en una base **SQLite** `.db`, descargarla y conocer qué cambió y por qué.

**Qué ofrece**: importación controlada, revisión de calidad, transformaciones aprobadas, sugerencias de estructura, relaciones opcionales, simulación, generación verificable, diagrama entidad-relación, informe HTML/PDF, datos estructurados y un paquete ZIP auditable.

**Qué no hace**: no escribe en bases de datos externas, no corrige información empresarial ambigua por su cuenta, no garantiza que todos los valores sean verdaderos, no convierte por defecto archivos de cualquier formato, no se presenta como plataforma multiusuario pública de producción. Los archivos originales son inmutables para el proceso: se generan artefactos nuevos.

**Utilidad social y práctica:** reduce barreras técnicas para estudiantes, pequeñas organizaciones y usuarios sin experiencia en SQL, conservando la posibilidad de auditar transformaciones y evitando la automatización ciega de datos inciertos.

## 2. Tecnologías utilizadas y función de cada una

| Tecnología | Ubicación real | Para qué sirve |
|---|---|---|
| React + TypeScript | `frontend/src/main.tsx` | Asistente visual de cinco etapas, decisiones, muestras y descargas. |
| Vite | `frontend/vite.config.ts`, `frontend/package.json` | Compila el frontend estático; `npm run build` ejecuta `tsc -b && vite build`. |
| Nginx | `frontend/nginx.conf` | Sirve React y redirige internamente `/api/` a FastAPI. |
| FastAPI + Pydantic | `backend/app/main.py` | API HTTP, validación de solicitudes y sesiones de migración. |
| Python + openpyxl | `backend/app/readers.py`, `sheet_blocks.py` | Lectura y revisión de CSV/XLSX, hojas, rangos y encabezados. |
| SQLite | `backend/app/engine.py` | Materializa las tablas, claves y relaciones aprobadas en `result.db`. |
| scikit-learn + joblib | `backend/app/ml.py`, `scripts/train_public_columns.py`, `engine.py` | Clasificación supervisada de encabezados y detección exploratoria de anomalías. |
| RapidFuzz | `backend/app/engine.py` | Búsqueda limitada de registros textuales parecidos. |
| IA generativa opcional | `backend/app/ai_assistant.py` | Redacta indicaciones breves para las etapas; no ejecuta conversiones. |
| ReportLab | `backend/app/report_pdf.py` | Genera el nuevo informe PDF dentro del resultado verificable. |
| Docker Compose | `compose.yaml`, Dockerfiles | Ejecuta frontend, backend y Caddy como servicios separados. |
| Caddy | `Caddyfile` **existente en EC2**, `compose.yaml` | HTTPS y autenticación básica frontal. No se debe reemplazar el archivo de producción con el paquete. |
| Cloudflare | Zona DNS del dominio (externa al repositorio) | Resuelve el subdominio a la instancia EC2 y, si está activado, proporciona proxy y reglas de red. |
| AWS EC2 | Instancia Ubuntu externa al repositorio | Hospeda contenedores, puertos 80/443 y volúmenes temporales. |

**Una API no es inteligencia artificial.** Es una interfaz de comunicación entre programas mediante HTTP. El aprendizaje automático es otra parte del backend; la IA generativa es otra integración opcional. El proyecto funciona sin el servicio generativo.

## 3. Arquitectura del recorrido completo

```mermaid
flowchart LR
    U[Usuario / Navegador] --> CF[DNS / proxy Cloudflare]
    CF --> CA[Caddy: HTTPS + Basic Auth]
    CA --> NG[Nginx + React]
    NG -- /api/* --> API[FastAPI :8000, red interna]
    API --> TEMP[(Volumen temporal /data)]
    API --> P[Lectores, reglas, validación y ML]
    P --> DB[(SQLite result.db)]
    P --> R[PDF, HTML, JSON y SVG]
    API -. Guía opcional sin datos privados .-> GEN[Gemini / OpenAI]
```

- **Entrada pública:** Caddy publica puertos 80 y 443; el backend no publica `8000` directamente.
- **Frontend:** Nginx entrega los recursos web. La aplicación solicita información con `fetch` y rutas que empiezan por `/api`.
- **Backend:** FastAPI recibe solicitudes y mantiene datos temporales de cada sesión en el volumen Docker montado como `/data`.
- **Procesamiento:** Python valida y transforma únicamente valores autorizados; SQLite se genera como archivo separado.
- **Salida:** SQLite, informes y manifiesto se empaquetan y se descargan; no se carga un servidor de bases de datos externo.

## 4. Las cinco etapas: qué se ve, dónde está el código y qué demostrar

### Etapa 1 — Importar

**Objetivo para el usuario:** entregar archivos CSV o XLSX. **Interfaz:** `frontend/src/main.tsx`, renderizado `step===0`. **API:** `POST /api/sessions`, `POST /api/sessions/{token}/inspect` y, según formato y revisión, `POST /api/sessions/{token}/upload`, `POST /api/sessions/{token}/review-preview`, `POST /api/sessions/{token}/import-reviewed`.

**Qué ocurre:** el servidor crea un token UUID de sesión. Comprueba cantidad, tamaño, extensión y contenido de cada archivo; calcula SHA-256; lee CSV o Excel, detecta tablas y perfila valores. En Excel con varias secciones se revisan rangos y encabezados antes de importar; no se importan a escondidas subconjuntos válidos si otro archivo falla.

**Cómo demostrar:** carga un CSV de prueba; muestra número de registros y tablas. Explica que la aplicación no modifica el CSV original. Para una demostración académica de XLSX, usa un archivo sin datos sensibles y revisa una hoja con más de un rango identificable.

**Límites por defecto del Compose de referencia:** `MAX_FILES=8`, `MAX_UPLOAD_MB=70`, `MAX_TOTAL_UPLOAD_MB=80`, `MAX_ROWS=125000`, `MAX_CELLS=2500000`. Confirma los valores vigentes con `/api/config`; son configurables y no garantizan que el proxy de Cloudflare acepte cualquier tamaño.

### Etapa 2 — Revisar datos

**Objetivo:** localizar observaciones, comparar ejemplos y decidir qué corregir. **Interfaz:** `step===1`, funciones `openImpact`, `updateApprovals`, `openFinding`, `saveReviewDecision`, `openEdit`, `saveEdit`. **Backend:** `engine.suggestions`, `engine.transform_value`, `engine.resolve_cell`, `insights.quality_findings`, `quality_progress.quality_evolution`, `guidance.build_guide`.

**Tres conceptos que no se deben confundir:** **propuesta** = sugerencia pendiente; **corregido** = regla autorizada que realmente cambió valores; **revisado sin cambios** = el usuario decidió conservarlos y la observación sigue documentada. Una observación informativa, como un campo opcional vacío, no es necesariamente un error.

**Ejemplo de la prueba real:** `01-Jan-1995` se normaliza a `1995-01-01` solo al aprobar la conversión. Se alteraron 1,681 celdas de fecha y tres títulos con espacios; 1,684 cambios en total. Las fechas imposibles o ambiguas requieren revisión contextual; no deben suponerse.

**Control de consistencia:** las vistas previas, la simulación, el almacenamiento SQLite y la auditoría comparten `resolve_cell`; una edición manual distinta puede tener prioridad. Ningún archivo de origen se sobrescribe.

### Etapa 3 — Organizar tablas

**Objetivo:** entender cómo identificar y conectar registros. **Interfaz:** `step===2`, `updateSchema`, `editPK`, `addRelation`, `applyKeyBundle`, `applyRelationBundle`, `ErdGraph`. **Backend:** `engine.default_schema`, `engine.validate_schema`, `insights.relation_proposals`, `quality_progress.key_candidates`, `type_candidates`, `ml.predict`.

**Identificador o clave primaria:** campo que distingue cada fila. Si el usuario no elige uno, la aplicación puede usar el número de fila de origen (`__source_row`). Un campo candidato se propone por su unicidad real; el modelo de ML solo ofrece evidencia complementaria por el nombre de la columna.

**Relación o clave foránea:** referencia desde una tabla a otra (por ejemplo, `ratings.movie_id -> movies.movie_id`). Se comprueba que el destino tenga valores únicos y las referencias coincidan. Aunque el 100 % coincida, la equivalencia de significado debe confirmarla el usuario.

**Formato/afinidad SQLite:** opciones como TEXT, INTEGER, REAL, DATE, DATETIME y DECIMAL_TEXT. No convertir códigos postales con ceros iniciales a INTEGER sin comprobar su semántica. DATE y DATETIME se almacenan como texto en SQLite bajo las validaciones programadas.

**Cómo demostrar:** muestra los campos identificadores y dos relaciones propuestas en MovieLens. Abre el diagrama, autoriza una relación verificable y observa el vínculo. Puedes dejar tablas separadas sin arriesgar datos.

### Etapa 4 — Validar

**Objetivo:** verificar estructura y datos antes de generar. **Interfaz:** `step===3`, `simulate`, `generate`, `cancelGeneration`. **API:** `POST /api/sessions/{token}/simulate`, `POST .../generation-jobs`, `GET .../generation-jobs/{job_id}`.

**Qué se comprueba:** tipo y nulabilidad de celdas; unicidad/claves; compatibilidad de relaciones; conteo de filas; reglas autorizadas; valores que realmente cambiarían. La simulación crea temporalmente una SQLite para comprobar el resultado y no publica el paquete definitivo. Si falla, el sistema informa el problema. Si es correcta, se solicita confirmación para generar.

**Importante:** `200 OK` de `/api/health` significa que el proceso HTTP responde, no que cada dataset haya sido validado; la validación de migración usa `/simulate` y verificaciones del artefacto.

### Etapa 5 — Descargar

**Objetivo:** recibir la base utilizable y evidencia de su creación. **Interfaz:** `step===4`, `download`. **API:** `GET /api/sessions/{token}/downloads/{filename}`. **Backend:** `_generate_locked` construye el conjunto; `artifact_verify` verifica; `reporting` y `report_pdf` crean los informes.

**Archivos:** `result.db` (base), `report.pdf` (resumen profesional), `report.html` (resumen con anexo), `erd.svg` (diagrama), `report.json` (metadatos), `audit.json` (transformaciones), `issues.json` (hallazgos), `exclusions.json` (exclusiones aprobadas), `verification.json` (huellas y comprobaciones), `result.zip` (todos los anteriores).

**Por qué importa el reporte:** explica qué hubo antes y después, cuáles cambios fueron aprobados, la estructura y relaciones creadas, observaciones remanentes, limitaciones y procedencia. No es solo una afirmación de que la migración fue exitosa.

## 5. Ejecución interna de una migración

1. `new_session` crea un UUID y estado aislado.
2. `upload`/`inspect_upload` validan archivos y límites, extraen metadatos y verifican integridad del contenido.
3. `readers.read_tabular_file` y `sheet_blocks` detectan rangos y leen filas; `engine.make_tables` normaliza identificadores de nombres para SQL.
4. `engine.profile` calcula resúmenes; `insights.quality_findings` y `engine.suggestions` detectan observaciones y posibilidades de corrección.
5. `verified_semantic_hints` pregunta al clasificador entrenado únicamente si existe un artefacto validado; `guidance.build_guide` prioriza recomendaciones que también superan comprobaciones independientes.
6. El usuario aprueba reglas (`PUT /approvals`), modificaciones puntuales (`PUT /edits`) y estructura (`PUT /schema`).
7. `migration_preflight` y `simulate` prueban restricciones con los datos efectivos.
8. `_generate_locked` llama `engine.generate` para crear SQLite y auditar cada cambio; escribe SVG, JSON, HTML, PDF.
9. `artifact_verify.verify_payload` comprueba `PRAGMA integrity_check`, `PRAGMA foreign_key_check`, recuentos, esquema y auditoría.
10. Se registra `verification.json` con SHA-256 de artefactos; `verify_directory` comprueba el ZIP y su contenido. Se publican únicamente artefactos completos en la carpeta de sesión.

## 6. Modelo supervisado: exacto papel y evidencia

Se entrena **durante la construcción de la imagen Docker**, no durante cada migración, con nombres de columnas tomados de un corpus público fijado por hash y commit (`backend/scripts/train_public_columns.py`). Procesa encabezados con características TF-IDF de palabras y caracteres y un clasificador LinearSVC calibrado. Las etiquetas disponibles son identificador, fecha, cantidad/importe, persona, contacto y otro. Aplica umbrales de probabilidad y diferencia entre clases; puede abstenerse.

**Resultados de la evaluación entregada en v27.1:** 3,267 muestras de entrenamiento, 598 de validación, 497 de prueba; exactitud ≈91.55 %, macro F1 ≈87.52 %, precisión de sugerencias aceptadas ≈95.78 %, cobertura ≈81.09 %. El dataset contiene etiquetas semánticas y algunas débiles, por lo que no equivale a un estudio con datos empresariales independientes. No interpretar “99 % en un campo” como certeza absoluta.

**Punto exacto de uso:** `main.verified_semantic_hints` y `main.guided_review` consultan `ml.predict`. La clasificación puede apoyar la priorización de tipos o claves, pero `engine.suggestions`/`quality_progress` verifican los valores. Ninguna predicción aprueba datos, crea relaciones ni modifica columnas sola. **Cómo demostrar:** visita `/api/ml/metrics`; luego importa un CSV y entra en **Organizar**; abre una sugerencia y explica la comprobación que respalda la propuesta. En modo técnico, `GET /api/sessions/{token}/ml` expone predicciones y estado de validación.

**Limitación clave:** la API de métricas mide el modelo con ejemplos de prueba; **no** mide tráfico HTTP, disponibilidad del servidor ni precisión general de migraciones.

## 7. Modelo no supervisado y similitud

`engine.anomaly_rows` toma una muestra distribuida de hasta 3,000 filas, selecciona columnas numéricas compatibles, excluye códigos e identificadores y usa `IsolationForest` con `contamination=0.03`, 60 árboles y semilla `42`; devuelve como máximo 40 índices de filas para explorar. Este algoritmo aprende patrones sin etiquetas y destaca observaciones aisladas. **No declara que un dato es incorrecto.**

`engine.similar_pairs` elige campos textuales parecidos a nombre/empresa/contacto, toma una muestra distribuida hasta 3,000 filas, compara con RapidFuzz (`ratio`) y ofrece como máximo 40 parejas por encima del umbral 90. No fusiona ni borra registros. El análisis complementario se presenta fuera del recorrido principal.

**Cómo demostrar:** mostrar el panel avanzado, explicar el significado de una fila inusual y por qué no se modifica. Una alerta no obliga al usuario a realizar una corrección.

## 8. IA generativa: alcance real, privacidad y funcionamiento

`backend/app/ai_assistant.py` soporta Gemini u OpenAI, si el administrador configura `AI_ENABLED=true` y las variables de API correspondientes en `.env`. La función **automática actual** es `stage_guide(topic)` a través de `GET /api/assistant/guide/review|schema|validation`. Usa únicamente tres temas públicos predefinidos, redacta dos frases de orientación, almacena caché temporal y tiene un texto fijo alternativo si la API externa no responde. El proveedor externo **no recibe** identificadores de sesión, nombres de tablas o columnas, filas ni estadísticas al usar esta ruta.

Existe además una ruta heredada opcional `POST /api/sessions/{token}/assistant/explain` con consentimiento explícito y resumen estadístico minimizado; **no es el panel principal del frontend v27.2**. Se documenta por transparencia, aunque el usuario no tenga que utilizarla. La IA nunca aplica cambios, ejecuta SQL ni sustituye validaciones.

**Prueba recomendada:** visitar `/api/assistant/status` para conocer el estado de configuración, y `/api/assistant/guide/schema` para leer el texto. `generated: true` indica que respondió un proveedor; `generated: false` indica orientación fija. `available: true` por sí solo solo comprueba configuración, no una respuesta externa real.

**Precaución:** la clave se conserva únicamente en el servidor; no la pegues en el chat, no se incluye en archivos ZIP de entrega y no debe exponerse en el navegador.

## 9. ¿Qué son `/api/`, `/api/health` y `/healthz`?

- **`/api/`**: endpoint de bienvenida/información de FastAPI; devuelve JSON con estado, versión y rutas documentadas. No tiene una página visual porque es una API.
- **`/api/health`**: comprobación mínima del proceso FastAPI; respuesta `{"status":"ok"}`. Docker la utiliza en su `healthcheck` para decidir si el contenedor backend está saludable.
- **`/healthz`**: endpoint de Nginx en el contenedor frontend, con respuesta `ok` en texto plano; verifica que Nginx atiende solicitudes, no SQLite ni el modelo.
- **`/version.json`**: archivo estático con versión/build del frontend. Ayuda a distinguir un despliegue correcto de recursos antiguos almacenados en caché.
- **`/api/ml/metrics`** y **`/api/metrics`**: exactamente el mismo reporte de evaluación del clasificador supervisado, en JSON.
- **`/api/assistant/status`**: informa si el proveedor generativo está configurado, no certifica una consulta real.
- **`/api/docs`** y **`/api/openapi.json`**: documentación automática de FastAPI **desactivada en producción** por `APP_ENV=production`; pueden devolver 404 y eso es esperado.
- **`/health`** sin prefijo `/api` no está definido como endpoint de FastAPI en esta versión. No inventar su existencia durante la exposición.

**Un HTTP 404 significa ruta no definida**; no demuestra por sí solo que la API esté caída. **Un HTTP 200 en `/api/health` no demuestra integridad de una migración**; esa prueba se realiza sobre `result.db` y `verification.json`.

## 10. Qué significa una base útil y verificada

Una SQLite útil no es solo un archivo existente. Debe tener filas y columnas con nombres coherentes, tipos compatibles, identificadores comprensibles y relaciones correctas cuando se hayan confirmado. Los reportes indican qué fue corregido sin perder los originales. El control `PRAGMA integrity_check` prueba consistencia interna del archivo; `PRAGMA foreign_key_check` prueba referencias de relaciones declaradas. Ninguna de estas pruebas certifica que un dato de negocio sea verdadero o vigente.

**Ejemplo de demostración fundamentado en `result (1)(7).zip` (7 de diciembre de 2026):** 3 tablas (`movies` 1,682; `ratings` 100,000; `users` 943); 102,625 registros de origen y destino; 1,681 fechas y tres títulos normalizados; dos relaciones (`ratings.movie_id -> movies.movie_id`, `ratings.user_id -> users.user_id`); cero violaciones de claves foráneas; cuatro observaciones informativas remanentes. La migración conserva valores opcionales vacíos en lugar de inventarlos.

## 11. Límites, riesgo y operaciones que requieren decisión

- Las etiquetas generadas con ML no confirman significado empresarial; hay abstenciones y posibles errores de clasificación.
- Datos sin formato inequívoco, fechas regionales ambiguas y conflictos semánticos no deben corregirse silenciosamente.
- Las claves y relaciones se deben confirmar. Elegir por valores únicos **no prueba significado**.
- Los análisis de similitud y anomalía usan muestras, no toda la base.
- Las sesiones tienen duración temporal (`RETENTION_HOURS`); no son almacenamiento permanente.
- El reporte puede contener nombres de archivos, columnas, tipos y observaciones; se debe compartir con cuidado.
- Se ejecuta como piloto privado detrás de Caddy/Basic Auth; no retirar protección sin auditoría, límites de uso, monitoreo y control de identidades.
- La IA externa puede tener cuotas, términos de uso y límites de proveedor; la migración debe funcionar cuando no esté disponible.
- El entrenamiento ML exige descargar un conjunto público fijado por hash durante la construcción de Docker; sin acceso o integridad no comprobada, el build puede fallar.
- El frontend no es la base de datos; Nginx no ejecuta modelos. El backend no se expone por Internet de forma directa.

## 12. Respuestas para una defensa académica

**¿Qué innovó el proyecto?** Integra un asistente de migración que transforma archivos tabulares en una SQLite verificable, con decisiones humanas y evidencia técnica, ML para clasificación orientativa de encabezados, detección exploratoria de anomalías e IA generativa opcional para orientación contextual.

**¿Dónde está la IA?** En `ml.py`/`train_public_columns.py` (supervisado), `engine.anomaly_rows` (no supervisado) y `ai_assistant.py` (generativa). Son funciones diferentes; ninguna sustituye las reglas de integridad.

**¿Por qué no dejar que la IA cambie todo automáticamente?** Porque una transformación sin contexto puede corromper datos válidos. El motor permite proponer, previsualizar, autorizar y verificar, pero no adivina significados ambiguos.

**¿Cómo sabes que no se perdieron filas?** Comparando recuentos originales y finales, auditoría, verificación del esquema y SQLite; `artifact_verify.verify_payload` comprueba los totales de todas las tablas y restricciones.

**¿Cómo sabes que sí aplicó las 1,681 fechas?** `audit.json` documenta la operación, `report.json` cuenta cambios verificados y el motor comparó los valores efectivos del SQLite generado con los esperados tras la regla aprobada. Puedes consultar ejemplos antes/después y verlos en `result.db`.

**¿Por qué SQLite?** Es portable, independiente de un servidor, fácil de descargar e inspeccionar con herramientas externas, y permite constraints, claves y consultas SQL. El proyecto no pretende migrar directamente a una infraestructura empresarial de bases externas.

**¿Qué significa API?** Application Programming Interface: una interfaz para que frontend y backend se comuniquen con solicitudes HTTP y respuestas JSON.

**¿Cuál es el éxito final?** Una persona sin experiencia en SQL puede importar archivos, entender las advertencias, autorizar cambios, descargar una SQLite y comprobar cómo se generó mediante un informe comprensible.

## 13. Ruta de estudio recomendada (sin saltarse componentes)

Estudia en este orden: arquitectura y endpoints (documento de catálogo); lectura/importación (`readers`, `sheet_blocks`); limpieza y tipos (`engine`, `quality_v9`, `insights`); esquema (`quality_progress`); ML (`ml`, script de entrenamiento); IA (`ai_assistant`); generación (`main._generate_locked`, `engine.generate`); verificadores (`artifact_verify`); informes (`reporting`, `report_pdf`); interfaz React; despliegue Docker/Nginx/Caddy/Cloudflare. Finalmente ejecuta la demostración sintética y la demostración de MovieLens del documento de pruebas.
