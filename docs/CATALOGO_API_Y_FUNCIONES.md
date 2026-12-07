# Catálogo completo de API y funciones

> Inventario generado del código v27.2. Todas las rutas siguientes están definidas en `backend/app/main.py`. No confundir `/api/health` con `/healthz` del frontend ni `/health` sin prefijo.

## A. Rutas HTTP: método, ubicación y uso

| Método | Ruta | Línea | ¿Qué hace? |
|---|---|---:|---|
| `GET` | `/api/` | 88 | Información y versión del backend; no inicia migraciones. |
| `GET` | `/api/config` | 105 | Límites de carga y retención visibles para el frontend. |
| `GET` | `/api/health` | 108 | Salud HTTP básica del backend; es el healthcheck de Docker. |
| `GET` | `/api/assistant/status` | 116 | Indica si el proveedor generativo está configurado; no ejecuta generación. |
| `GET` | `/api/assistant/guide/{topic}` | 121 | Genera o devuelve de caché una orientación genérica de etapa; no consulta datos de sesión. |
| `POST` | `/api/sessions/{token}/assistant/explain` | 127 | Explicación estadística opcional, con consentimiento explícito. No es el flujo visual principal. |
| `POST` | `/api/sessions` | 135 | Crea una sesión temporal y devuelve token UUID. |
| `POST` | `/api/sessions/{token}/review/refresh-suggestions` | 146 | Recalcula sugerencias de sesiones antiguas sin borrar aprobaciones. |
| `GET` | `/api/sessions/{token}` | 172 | Consulta estado no sensible o elimina la sesión (según método). |
| `DELETE` | `/api/sessions/{token}` | 176 | Consulta estado no sensible o elimina la sesión (según método). |
| `POST` | `/api/sessions/{token}/upload` | 240 | Importa CSV/XLSX validados a la sesión; operación atómica. |
| `POST` | `/api/sessions/{token}/inspect` | 286 | Inspecciona rangos/hojas sin finalizar una importación compleja. |
| `POST` | `/api/sessions/{token}/review-preview` | 374 | Previsualiza rangos de Excel elegidos. |
| `POST` | `/api/sessions/{token}/import-reviewed` | 396 | Importa las selecciones Excel aprobadas. |
| `PUT` | `/api/sessions/{token}/review-decisions` | 463 | Guarda decisiones de conservar hallazgos sin corregir. |
| `PUT` | `/api/sessions/{token}/approvals` | 490 | Guarda reglas de transformación aprobadas. |
| `GET` | `/api/sessions/{token}/cell` | 511 | Obtiene una celda concreta para revisión. |
| `PUT` | `/api/sessions/{token}/edits` | 531 | Guarda correcciones puntuales explícitas. |
| `PUT` | `/api/sessions/{token}/schema` | 556 | Guarda el esquema de claves/tipos/relaciones tras validación. |
| `POST` | `/api/sessions/{token}/simulate` | 567 | Ejecuta preflight y SQLite temporal; no publica resultado. |
| `GET` | `/api/sessions/{token}/quality/current` | 627 | Calcula observaciones después de cambios aprobados. |
| `GET` | `/api/sessions/{token}/review/guide` | 639 | Entrega acciones guiadas y evidencia del modelo cuando está validado. |
| `GET` | `/api/sessions/{token}/schema/key-candidates` | 663 | Propone identificadores con evidencia de unicidad. |
| `GET` | `/api/sessions/{token}/schema/type-candidates` | 671 | Propone tipos usando los valores ya transformados. |
| `POST` | `/api/sessions/{token}/generate` | 679 | Generación síncrona confirmada, crea SQLite y reportes. |
| `POST` | `/api/sessions/{token}/generation-jobs` | 789 | Inicia generación asíncrona con seguimiento. |
| `GET` | `/api/sessions/{token}/generation-jobs/{job_id}` | 815 | Consulta estado/progreso de la generación. |
| `POST` | `/api/sessions/{token}/generation-jobs/{job_id}/cancel` | 823 | Solicita cancelación de trabajo activo. |
| `GET` | `/api/sessions/{token}/downloads/{filename}` | 830 | Descarga un archivo de la lista permitida tras verificación. |
| `GET` | `/api/sessions/{token}/erd` | 837 | Devuelve SVG del diagrama de esquema actual. |
| `GET` | `/api/metrics` | 842 | Alias de evaluación ML. No son métricas de tráfico. |
| `GET` | `/api/ml/metrics` | 843 | Métricas de la evaluación supervisada y procedencia del entrenamiento. |
| `GET` | `/api/sessions/{token}/ml` | 847 | Predicciones por encabezado y anomalías exploratorias de la sesión. |
| `GET` | `/api/sessions/{token}/review/record` | 883 | Muestra fila concreta y comparación, sin modificar. |
| `GET` | `/api/sessions/{token}/review/findings` | 893 | Paginación de filas que corresponden a un hallazgo. |
| `GET` | `/api/sessions/{token}/review/suggestion-impact` | 957 | Muestra impacto, ejemplos antes/después de una regla. |
| `GET` | `/api/sessions/{token}/preview` | 987 | Vista de muestra de tablas importadas. |

## B. Contratos y precauciones

- **Datos de respuesta:** FastAPI devuelve JSON para estado/sugerencias y binario para descargas; los errores suelen ser `{"detail": ...}` con estado HTTP 4xx/5xx.
- **Sesión:** `{token}` es un UUID devuelto por `POST /api/sessions`; nunca inventar token. Un 404/410 puede indicar sesión inexistente o caducada.
- **Confirmaciones:** `POST .../generate` necesita cuerpo `{"confirmed":true}`. `PUT /approvals` y `PUT /schema` actualizan decisiones explícitas.
- **Rutas públicas de prueba:** `/api/`, `/api/health`, `/api/config`, `/api/ml/metrics`, `/api/assistant/status`, `/api/assistant/guide/schema`, `/version.json`.
- **Producción:** `APP_ENV=production` desactiva `/api/docs` y `/api/openapi.json`; no se debe mostrar un 404 como fallo.
- **Autenticación:** Caddy protege el dominio con Basic Auth. El token de sesión no sustituye la autenticación externa.
- **Errores útiles:** 400 solicitud inválida, 401 acceso no autorizado por Caddy, 404 recurso no encontrado, 409 operación simultánea, 410 sesión caducada, 413 tamaño excesivo, 422 contenido/decisión inválida, 429 límite de sesiones o consultas, 503 proveedor generativo no disponible.
- **Rendimiento:** el trabajo asíncrono se inicia con `/generation-jobs`, se consulta con `GET` y se cancela con `POST .../cancel`.

## C. Todas las funciones Python definidas en el proyecto

Este inventario incluye funciones públicas y auxiliares: permite localizar cada una por archivo y línea. **Las funciones con guion bajo suelen ser auxiliares internas**, no rutas web. Para entender su papel en el flujo, consulta el manual principal y los ejemplos de esta misma carpeta.

### `backend/app/ai_assistant.py`

| Función / método | Línea | Responsabilidad / comentario del código |
|---|---:|---|
| `_provider` | 31 | Selecciona el proveedor generativo configurado por variables de entorno. |
| `is_configured` | 36 | Comprueba activación y existencia de la clave del proveedor elegido. |
| `availability` | 47 | Devuelve estado y política de datos de la asistencia. |
| `_prepare_context` | 56 | Reduce hallazgos de sesión a recuentos y categorías, sin nombres ni filas. |
| `_limit_requests` | 81 | Aplica límites horarios por sesión y globales a explicaciones opcionales. |
| `_extract_text` | 97 | Extrae el texto utilizable de una respuesta estructurada de OpenAI. |
| `explain` | 111 | Consulta explicaciones opcionales con consentimiento y contexto minimizado. |
| `_generate_stage_text` | 199 | Envía solamente una instrucción genérica de etapa al proveedor. |
| `stage_guide` | 254 | Entrega guía de etapa, con caché y respuesta fija si la IA falla. |

### `backend/app/artifact_verify.py`

| Función / método | Línea | Responsabilidad / comentario del código |
|---|---:|---|
| `sha256` | 14 | Calcula la huella SHA-256 de un archivo sin cargarlo completo en memoria. |
| `verify_payload` | 22 | Comprueba integridad SQLite, claves, conteos, esquema, auditoría y PDF. |
| `verify_directory` | 69 | Compara manifiesto de huellas y contenido real del ZIP exportado. |

### `backend/app/engine.py`

| Función / método | Línea | Responsabilidad / comentario del código |
|---|---:|---|
| `safe_identifier` | 17 | Normaliza nombres de tablas/campos a identificadores seguros y únicos. |
| `quote` | 29 | Escapa nombres SQL como identificadores de SQLite. |
| `parse_csv` | 32 | Decodifica y divide CSV en encabezados y filas con validaciones. |
| `parse_excel` | 58 | Lee datos Excel utilizando valores almacenados, no fórmulas ejecutadas. |
| `is_iso_datetime` | 96 | Verifica un formato ISO de fecha/hora reconocible. |
| `infer_type` | 105 | Propone tipo según valores observados, sin aprobación automática. |
| `infer_type.integer` | 110 | Auxiliar interno para convertir estrictamente enteros. |
| `make_tables` | 131 | Convierte bloques tabulares importados en estructuras de tablas internas. |
| `profile` | 167 | Resume columnas, valores distintos/vacíos y hallazgos exploratorios. |
| `evenly_sample` | 177 | Muestrea posiciones distribuidas a lo largo de una tabla grande. |
| `similar_pairs` | 183 | Compara nombres/contactos con RapidFuzz para señalar posibles semejanzas. |
| `anomaly_rows` | 206 | Detecta anomalías numéricas en muestra mediante IsolationForest. |
| `month_date_iso` | 240 | Convierte fecha inequívoca con mes escrito a AAAA-MM-DD. |
| `date_interpretations` | 254 | Enumera interpretaciones DMY/MDY válidas sin decidir por el usuario. |
| `missing_rule_id` | 270 | Codifica un marcador de ausencia como identificador de regla revisable. |
| `missing_marker_in_rule` | 273 | Recupera marcador de ausencia desde identificador aprobado. |
| `_missing_markers_for_rules` | 280 | Memoriza marcadores de ausencia autorizados para reglas concretas. |
| `approved_missing_markers` | 287 | Consulta marcadores de vacío aprobados para tabla y campo. |
| `transform_value` | 290 | Aplica al valor solo reglas de transformación que fueron aprobadas. |
| `resolve_cell` | 313 | Resuelve precedencia entre original, correcciones automáticas y edición manual. |
| `suggestions` | 345 | Crea propuestas revisables y ejemplos, usando evidencia ML solo como señal. |
| `apply_approved` | 430 | Construye vistas de datos con reglas autorizadas para comprobación. |
| `default_schema` | 443 | Crea esquema conservador inicial con identificador por fila. |
| `normalized_schema` | 446 | Normaliza metadatos/restricciones del esquema propuesto. |
| `validate_schema` | 460 | Comprueba tablas, columnas, claves y relaciones declaradas antes de generar. |
| `converted` | 486 | Convierte un valor al tipo SQL solicitado o informa incompatibilidad. |
| `generate` | 514 | Crea SQLite de forma controlada y audita cambios efectivos. |
| `erd_svg` | 641 | Genera diagrama SVG de tablas y conexiones aprobadas. |

### `backend/app/guidance.py`

| Función / método | Línea | Responsabilidad / comentario del código |
|---|---:|---|
| `build_guide` | 23 | Construye la lista priorizada de decisiones guiadas desde calidad, reglas y ML. |

### `backend/app/insights.py`

| Función / método | Línea | Responsabilidad / comentario del código |
|---|---:|---|
| `norm` | 14 | Normaliza nombres usados al inferir coincidencias entre campos. |
| `relation_proposals` | 17 | Detecta posibles relaciones entre tablas con coincidencia de valores. |
| `relationship_diagnostics` | 74 | Señala referencias faltantes o relaciones ambiguas/incompatibles. |
| `quality_findings` | 130 | Reúne diagnósticos de calidad sin modificar los datos. |
| `migration_preflight` | 257 | Comprueba todas las celdas efectivas y restricciones antes de generar. |

### `backend/app/jobs.py`

| Función / método | Línea | Responsabilidad / comentario del código |
|---|---:|---|
| `GenerationJob.public` | 41 | Serializa el estado no privado de un trabajo de generación. |
| `ResourceBudget.__init__` | 49 | Inicializa estructura de trabajo, límites o gestor según clase. |
| `ResourceBudget.check` | 59 | Verifica presupuesto de CPU, tiempo y memoria de la generación. |
| `GenerationManager.__init__` | 72 | Inicializa estructura de trabajo, límites o gestor según clase. |
| `GenerationManager._prune` | 77 | Descarta referencias de trabajos terminados obsoletos. |
| `GenerationManager.active` | 83 | Determina si una sesión ya tiene generación activa. |
| `GenerationManager.at_capacity` | 87 | Comprueba límite de trabajos en cola o ejecutándose. |
| `GenerationManager.status` | 91 | Recupera progreso, estado y errores del trabajo. |
| `GenerationManager.update` | 97 | Registra avance del trabajo de generación. |
| `GenerationManager.submit` | 101 | Encola/inicia ejecución controlada por sesión. |
| `GenerationManager._run` | 112 | Ejecuta el proceso de generación y captura cancelaciones/fallos. |
| `GenerationManager.cancel` | 136 | Solicita cancelación de un trabajo activo. |

### `backend/app/main.py`

| Función / método | Línea | Responsabilidad / comentario del código |
|---|---:|---|
| `ensure_editable` | 24 | Impide cambiar una sesión mientras genera un resultado. |
| `lifespan` | 28 | Inicia y detiene la limpieza periódica de sesiones expiradas. |
| `lifespan.janitor` | 29 | Tarea local que ejecuta limpieza periódica de sesiones. |
| `fail` | 47 | Convierte errores de validación a respuestas HTTP 422. |
| `path_for` | 52 | Verifica token UUID y vigencia de sesión; resuelve carpeta temporal. |
| `read` | 61 | Lee estado persistido y opcionalmente filas desde tables.json. |
| `save` | 69 | Guarda estado y tablas temporalmente con escrituras controladas. |
| `public` | 80 | Suprime campos internos/filas de la respuesta para navegador. |
| `cleanup` | 83 | Elimina carpetas temporales de sesiones caducadas. |
| `api_home` | 89 | Devuelve JSON con estado, versión y rutas de interés. |
| `public_config` | 106 | Devuelve límites públicos de archivos y sesiones. |
| `health` | 109 | Indica disponibilidad HTTP mínima del proceso FastAPI. |
| `assistant_status` | 117 | Consulta la configuración activa de IA generativa. |
| `automatic_stage_guidance` | 122 | Expone guía automática por tema sin consultar datos privados. |
| `assistant_explain` | 128 | Expone explicación opcional de sesión con consentimiento. |
| `new_session` | 136 | Crea sesión UUID temporal con estado inicial. |
| `refresh_suggestions` | 147 | Recalcula propuestas conservando ediciones y aprobaciones. |
| `get_session` | 173 | Devuelve estado actual de la sesión sin filas completas. |
| `delete_session` | 177 | Elimina archivos de una sesión cuando se solicita. |
| `verified_semantic_hints` | 183 | Obtiene etiquetas ML aceptadas para sugerencias condicionadas a datos. |
| `_validate_and_commit_upload` | 202 | Importa atómicamente archivos validados y calcula perfiles y reglas. |
| `upload` | 241 | Recibe CSV/XLSX multipart con límites y SHA-256 por origen. |
| `_sha256_file` | 277 | Calcula huella de archivo temporal inspeccionado. |
| `inspect_upload` | 287 | Inspecciona archivos y hojas antes de aceptar rangos. |
| `preview_selection` | 375 | Devuelve vista previa de rangos escogidos en Excel. |
| `commit_reviewed_upload` | 397 | Materializa selección explícita de rangos de Excel. |
| `put_review_decisions` | 464 | Guarda avisos conservados sin transformarlos. |
| `approvals` | 491 | Valida/guarda lista de reglas aceptadas por el usuario. |
| `get_cell` | 512 | Consulta el valor de una celda determinada. |
| `put_edits` | 532 | Registra correcciones puntuales de celdas. |
| `schema_update` | 557 | Comprueba y guarda tipos, clave principal y relaciones. |
| `simulate` | 568 | Genera temporalmente para probar tipos, restricciones y alertas. |
| `effective_quality_tables` | 597 | Construye filas efectivas para evaluar calidad tras aprobaciones. |
| `remaining_quality` | 617 | Devuelve hallazgos tras aplicar correcciones autorizadas. |
| `pending_relationships` | 621 | Identifica propuestas de relaciones aún no aprobadas. |
| `current_quality_review` | 628 | Devuelve progreso de calidad actualizado. |
| `guided_review` | 640 | Construye cola de acciones prioritarias y evidencia ML. |
| `review_key_candidates` | 664 | Expone candidatos a clave primaria con comprobación de unicidad. |
| `review_type_candidates` | 672 | Expone tipos de columnas compatibles con datos finales. |
| `generate_download` | 680 | Exige confirmación antes de generar síncronamente. |
| `_generate_locked` | 686 | Coordina SQLite, informes, auditoría, PDF, hashes y ZIP verificado. |
| `start_generation` | 790 | Inicia tarea asíncrona con avance y límites. |
| `start_generation.run` | 803 | Proceso local del endpoint de generación asíncrona. |
| `generation_status` | 816 | Informa estado de un trabajo de generación. |
| `cancel_generation` | 824 | Solicita cancelar generación sin publicar salida incompleta. |
| `download` | 831 | Sirve exclusivamente los artefactos permitidos y generados. |
| `erd` | 838 | Devuelve SVG del diagrama de esquema. |
| `ml_metrics` | 844 | Entrega evaluación técnica del clasificador supervisado. |
| `ml_analysis` | 848 | Entrega etiquetas ML y anomalías de la sesión. |
| `review_table` | 867 | Localiza una tabla de origen dentro de la sesión. |
| `review_row_values` | 872 | Reconstruye valores originales/efectivos de una fila. |
| `review_record` | 884 | Muestra fila revisable y una comparación opcional. |
| `review_finding_records` | 894 | Pagina las filas relacionadas con un hallazgo. |
| `review_suggestion_impact` | 958 | Pagina ejemplos antes/después para una regla propuesta. |
| `preview` | 988 | Muestra pequeñas vistas de las tablas importadas. |

### `backend/app/ml.py`

| Función / método | Línea | Responsabilidad / comentario del código |
|---|---:|---|
| `model_and_metrics` | 18 | Carga de la imagen el clasificador validado y sus métricas. |
| `evaluate` | 37 | Devuelve métricas y política de aceptación del modelo. |
| `predict` | 41 | Clasifica encabezados con probabilidades; puede abstenerse. |
| `_abstained` | 68 | Construye respuesta cuando un nombre no admite clasificación confiable. |

### `backend/app/ml_features.py`

| Función / método | Línea | Responsabilidad / comentario del código |
|---|---:|---|
| `normalize` | 17 | Normaliza encabezado antes de construir características. |
| `features` | 23 | Prepara representación textual para los vectorizadores TF-IDF. |

### `backend/app/quality_progress.py`

| Función / método | Línea | Responsabilidad / comentario del código |
|---|---:|---|
| `identity` | 14 | Construye identidad de un hallazgo para comparar estados. |
| `quality_evolution` | 18 | Compara hallazgos iniciales y finales; resueltos, conservados y pendientes. |
| `_candidate_name_score` | 61 | Pondera nombres como señales débiles de posibles claves. |
| `key_candidates` | 71 | Comprueba unicidad, vacíos y nombres para posibles identificadores. |
| `type_candidates` | 109 | Comprueba tipos compatibles sobre los valores efectivos. |

### `backend/app/quality_v9.py`

| Función / método | Línea | Responsabilidad / comentario del código |
|---|---:|---|
| `compact` | 14 | Simplifica nombres usados en reglas de comparación. |
| `semantic_text_column` | 30 | Reconoce campos textuales según su función probable. |
| `parse_unambiguous_datetime` | 40 | Interpreta fechas no ambiguas para comparaciones seguras. |
| `cross_column_findings` | 77 | Detecta inconsistencias verificables entre campos de la misma fila. |
| `annotate_findings` | 149 | Clasifica y explica hallazgos como revisión o información. |

### `backend/app/readers.py`

| Función / método | Línea | Responsabilidad / comentario del código |
|---|---:|---|
| `read_csv` | 15 | Carga CSV, detecta delimitador y codificación con precauciones. |
| `_value` | 57 | Extrae valor de celda Excel respetando datos de origen. |
| `read_xlsx` | 68 | Carga libros XLSX sin ejecutar fórmulas ni macros. |
| `read_tabular_file` | 157 | Selecciona lector CSV/XLSX según extensión permitida. |

### `backend/app/report_pdf.py`

| Función / método | Línea | Responsabilidad / comentario del código |
|---|---:|---|
| `build_report_pdf` | 23 | Construye informe PDF impreso con resultados y límites. |
| `build_report_pdf.p` | 43 | Inserta párrafo en el PDF respetando estilo. |
| `build_report_pdf.heading` | 45 | Inserta título de sección de reporte PDF. |
| `build_report_pdf.printable_table` | 47 | Inserta tabla de PDF con salto y encabezados. |
| `build_report_pdf.footer` | 98 | Dibuja el pie de página y número. |

### `backend/app/reporting.py`

| Función / método | Línea | Responsabilidad / comentario del código |
|---|---:|---|
| `h` | 26 | Escapa texto externo para evitar HTML inyectado. |
| `n` | 30 | Formatea contadores enteros del reporte. |
| `row` | 34 | Construye una fila de tabla HTML escapada. |
| `table` | 38 | Crea tabla HTML accesible o mensaje de ausencia. |
| `build_report_html` | 45 | Genera informe visual HTML y anexo técnico. |

### `backend/app/sheet_blocks.py`

| Función / método | Línea | Responsabilidad / comentario del código |
|---|---:|---|
| `_workbook` | 27 | Abre libro XLSX de modo controlado. |
| `_sheet_features` | 42 | Identifica celdas con fórmulas o rangos combinados. |
| `_range_features` | 114 | Calcula características de un rectángulo seleccionado. |
| `_scan` | 131 | Recorre las celdas no vacías de las hojas. |
| `_groups` | 175 | Agrupa consecutivos de filas o columnas. |
| `_heading_key` | 186 | Normaliza valor de posible encabezado. |
| `_looks_like_summary` | 190 | Reconoce filas con aspecto de resumen y no de datos. |
| `_range_label` | 194 | Convierte coordenadas numéricas a etiqueta Excel legible. |
| `_preview_cells` | 200 | Muestra un conjunto limitado de celdas sin importar aún. |
| `_duplicate_header_diagnostics` | 208 | Señala encabezados repetidos o ambiguos para revisión. |
| `suggest_table_name` | 253 | Sugiere nombre seguro de tabla a partir de encabezados. |
| `preview_review_xlsx` | 263 | Previsualiza rangos Excel elegidos sin autorizar importación. |
| `_candidate` | 299 | Construye candidato de tabla a partir de bloque contiguo. |
| `inspect_xlsx` | 352 | Analiza hojas y bloques susceptibles de importación. |
| `extract_selected_xlsx` | 406 | Extrae exactamente rangos confirmados y registra exclusiones. |

## D. Funciones principales de React y pantallas

| Línea (aprox.) | Símbolo | Utilidad |
|---:|---|---|
| 184 | `App` | Componente raíz con estado de sesión, navegación y las cinco pantallas. |
| 166 | `StageGuidance` | Guía automática breve basada en `/api/assistant/guide/{topic}`. |
| 151 | `ErdGraph` | Representación interactiva de tablas y relaciones. |
| 132 | `ManualRelation` | Formulario avanzado de relación manual. |
| 488 | `perform` | Gestiona ejecución y estados de carga/errores. |
| 512 | `upload` | Inspecciona archivos y prepara la importación. |
| 563 | `confirmImport` | Importa rangos seleccionados con aprobación. |
| 578 | `updateApprovals` | Guarda reglas de corrección aprobadas. |
| 582 | `updateSchema` | Valida/guarda tipos, claves y relaciones. |
| 587 | `editPK` | Ajusta el identificador principal de una tabla. |
| 441 | `applyKeyBundle` | Aplica un conjunto de claves sugeridas tras revisión. |
| 447 | `applyRelationBundle` | Aplica conexiones verificadas tras aprobación. |
| 615 | `simulate` | Solicita validación previa. |
| 616 | `generate` | Inicia generación con confirmación. |
| 623 | `cancelGeneration` | Cancela generación activa. |
| 630 | `download` | Descarga un artefacto verificado. |
| 635 | `refreshQuality` | Recalcula el estado de calidad actual. |
| 642 | `openFinding` | Abre revisión de un hallazgo concreto. |
| 654 | `openImpact` | Prepara la vista previa de una sugerencia. |
| 648 | `saveReviewDecision` | Conserva aviso sin modificar registros. |
| 664 | `openEdit` | Abre edición puntual. |
| 668 | `saveEdit` | Guarda corrección explícita de una celda. |
| 491 | `newMigration` | Confirma el inicio de una nueva sesión. |
| 490 | `reset` | Restablece estado visual y token de la pestaña. |
| 675 | `go` | Controla navegación entre etapas. |

**Rangos de las pantallas:** la etapa Importar aparece en `step===0`, Revisar en `step===1`, Organizar en `step===2`, Validar en `step===3`, Descargar en `step===4`, todo dentro de `frontend/src/main.tsx`. La lógica visual de componentes se distribuye en este mismo archivo grande; `frontend/src/style.css` contiene estilos.

## E. Rutas no-FastAPI y archivos de configuración

| Recurso | Dónde | Significado |
|---|---|---|
| `/healthz` | `frontend/nginx.conf` | Responde `ok` en texto plano; salud básica de Nginx. |
| `/version.json` | `frontend/public/version.json`, `frontend/nginx.conf` | Identifica el frontend publicado. |
| `/api/` (proxy) | `frontend/nginx.conf` | Redirige la petición al backend `backend:8000/api/`. |
| Docker healthcheck | `compose.yaml` | Pregunta desde backend por `http://127.0.0.1:8000/api/health`. |
| HTTPS y Basic Auth | `Caddyfile` en servidor | Acceso externo. No va en el ZIP del proyecto para evitar reemplazar secretos/configuración. |
| DNS | Cloudflare | El registro A apunta a la IP pública EC2; no es parte del código. |
