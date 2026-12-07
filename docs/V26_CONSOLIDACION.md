# Versión 26.0 | Migración asistida — consolidación

## Qué cambia respecto a v25.2

- **Decisiones guiadas.** La revisión muestra una advertencia pendiente por vez, botones para revisar, vista previa antes de aprobar, navegación a la siguiente decisión y un listado completo plegable. El servidor vuelve a calcular el estado usando los valores *efectivos* (origen + reglas aprobadas + correcciones manuales).
- **Tres estados con significado verificable.** Pendiente = falta decidir; corregido = el aviso de calidad ya no se detecta tras las decisiones; conservado sin corregir = se documentó conservar el valor, por lo que seguirá presente en los reportes. **Corregido no significa verdad empresarial demostrada**.
- **Fechas.** Además de DD-Mon-AAAA con abreviaturas inglesas, la regla interpreta de forma estricta nombres de meses españoles e ingleses (p. ej. `31-diciembre-2024`). No elige de forma autónoma entre día/mes/año y mes/día/año; no repara días imposibles. Cada conversión exige autorización y puede revertirse.
- **ML con función comprobable.** El modelo sigue usando los encabezados y se abstiene ante incertidumbre. Si está validado y predice `date` o `amount`, puede descubrir reglas opcionales para columnas cuyo nombre no reconoce la heurística. Solo se ofrecen si el contenido presenta patrones convertibles inequívocos. Puede priorizar revisiones. No modifica datos ni tipos de columnas; el usuario debe ver ejemplos e impacto y aprobar la regla explícitamente.
- **Navegación simple.** Los rangos avanzados de Excel y acciones secundarias se encuentran en desplegables, con apertura automática de rangos que tienen fórmulas, combinaciones o advertencias. Se conservan todas las herramientas anteriores (corrección manual, comparación, datos ausentes, claves, relaciones, ERD, simulación, descarga).
- **Pruebas locales** de CSV y XLSX, normalización, reversión, valores preservados, privacidad, sugerencias supervisadas simuladas y comprobación SQLite. El instalador las repite con la imagen del backend recién construida y verifica el proxy interno.
- **Despliegue no destructivo.** La actualización crea imágenes Docker con etiquetas `aws-v26`; deja intactas las `aws-v25`. Antes del cambio se respaldan los archivos modificados. Nunca sobrescribe `.env`, Caddyfile o los volúmenes. Ante un error intenta restaurar archivos y activar las imágenes anteriores.

## Límites y cautelas

- Las métricas publicadas por `/api/ml/metrics` proceden del conjunto de evaluación del modelo y no prueban la precisión en datos empresariales externos.
- El aprendizaje no supervisado sigue siendo **orientativo**: detección de similitud/anomalías basada en muestras. No se eliminan ni fusionan registros automáticamente.
- Una fila mal formada, una fecha ambigua, una relación empresarial desconocida y los archivos de Excel complejos pueden exigir intervención humana; **no se inventan datos**.
- Se puede continuar con advertencias documentadas, pero el informe las distingue del éxito de integridad SQLite. La validación de SQLite no certifica todos los datos del negocio.
- La protección existente de la aplicación en AWS utiliza Caddy y autenticación básica. Las métricas están accesibles dentro de la misma autenticación; **no se desactiva la protección para hacerlas públicas**.
- El frontend fue verificado sintácticamente de forma local; la compilación completa de React/Vite necesita descargar dependencias npm y queda como requisito **obligatorio** del instalador. Nunca dar por completada una instalación hasta pasar el build y las pruebas reales dentro de EC2.

## Criterios de aceptación manual (usuario final)

1. Cargar CSV y Excel, confirmar de forma explícita cualquier exclusión de rangos y observar un resumen claro.
2. Revisar la primera advertencia: abrir impacto, verificar original/propuesto, autorizar regla o conservar sin cambiar. Confirmar que el estado se actualiza y que los originales se preservan.
3. Probar fecha inválida y ambigua, y comprobar que no cambia sin autorización.
4. En Organizar tablas, comprobar que propuestas ML están respaldadas por validación real de valores. Una recomendación sin evidencia se debe abstener.
5. Simular y generar SQLite, abrir el ZIP, verificar el manifiesto, recuentos, reportes, ERD, audit y SQLite `PRAGMA integrity_check`.
6. Abrir el dominio con HTTPS, iniciar sesión por Caddy y comprobar `/api/`, `/api/health`, `/api/ml/metrics` y la comunicación frontend→backend.
7. Evaluar con datos empresariales externos **con etiquetas verificadas**. Sin esas pruebas, no proclamar exactitud real del 91.55% fuera del corpus de evaluación.

## Rutas

- `https://migracion.portafoliodany.com/` — aplicación.
- `https://migracion.portafoliodany.com/api/` — información de la API.
- `https://migracion.portafoliodany.com/api/health` — salud.
- `https://migracion.portafoliodany.com/api/ml/metrics` — métricas del clasificador (requiere autenticación existente).
- `GET /api/sessions/{token}/review/guide` — estado guiado, read-only, de la sesión vigente.

## Ejecutar pruebas locales

```bash
cd DataBridge_AWS_v23/backend
PYTHONPATH=. python -m pytest -q tests/test_v26_guidance.py
```

El instalador las ejecuta también en la imagen Docker nueva antes de sustituir los contenedores existentes.
