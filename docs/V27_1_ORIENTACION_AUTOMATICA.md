# v27.1 · Guía contextual y estructura simplificada

## Qué ve la persona

La etapa de revisión, la organización de tablas y la validación muestran una orientación breve en lenguaje claro, sin botones ni preguntas para pedir explicaciones. La etapa de organización conserva un resumen de tablas, recomendaciones verificadas, conexiones que pueden autorizarse y diagrama; todas las métricas del modelo y la edición técnica quedan bajo **Herramientas avanzadas**. Ningún campo, clave o relación se cambia sin autorización.

## IA generativa y privacidad

La ruta `GET /api/assistant/guide/{topic}` únicamente admite `review`, `schema` y `validation`. El proveedor recibe una solicitud general predefinida por etapa y jamás el estado de la sesión, sus nombres de archivos, nombres de tablas, columnas, valores, muestras o estadísticas. Una respuesta se reutiliza entre sesiones por 24 horas; si falla la API se presenta inmediatamente el texto local y las llamadas fallidas se enfrían cinco minutos. Esto evita diálogos de consentimiento repetitivos porque **no se transmiten datos del usuario**. La IA no valida datos ni ejecuta cambios.

Si el usuario desea consultar explicaciones del modelo con datos estadísticos de una sesión, el endpoint legado permanece disponible con consentimiento explícito pero no se muestra en el recorrido habitual.

## Validación en AWS

Ejecutar el instalador y comprobar `/version.json` (27.1 / 27.1.0), `/api/` (27.1) y `/api/assistant/guide/schema` (respuesta de texto). El instalador construye con TypeScript/Vite, ejecuta pruebas de backend, comprueba que Nginx sirve el frontend correcto y restaura el respaldo si algo falla.

## Dependencias de IA

`AI_ENABLED=true`, `AI_PROVIDER=gemini`, `GEMINI_API_KEY` y `GEMINI_MODEL` siguen siendo variables de entorno del servidor. Ninguna clave se añade al frontend ni al ZIP. Sin una clave válida la guía local seguirá visible. Las cuotas gratuitas de proveedores externos pueden variar.
