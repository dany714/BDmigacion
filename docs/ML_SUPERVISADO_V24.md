# Mejoras del clasificador supervisado — actualización v24

## Objetivo

El clasificador de nombres de columnas debe aportar recomendaciones útiles durante **Organizar tablas**, sin convertirse en un motor de cambios automáticos. Se preservan los archivos originales, la estructura de las cinco etapas, el backend de migración y todas las reglas deterministas de validación.

## Cambios

- Modelo: `LogisticRegression` con `FeatureUnion` de TF-IDF por caracteres y palabras, más normalización y características semánticas del encabezado.
- Entrenamiento: 2,383 ejemplos generados/curados en código, seis categorías (`identifier`, `date`, `amount`, `person`, `contact`, `other`). No utiliza archivos subidos para entrenarse.
- Evaluación: 151 nombres de comprobación manualmente etiquetados, separados por nombre normalizado del entrenamiento.
- Regla de publicación: exige al menos 60 casos de evaluación, 30 sugerencias aceptadas, precisión de sugerencias >=85 % y F1 macro >=75 %.
- Abstención: se omiten sugerencias `other`, nombres ambiguos y decisiones de baja confianza.
- Integración: durante «Organizar tablas», la interfaz consulta `/api/sessions/{token}/ml` y presenta sugerencias por tabla. Si las comprobaciones deterministas lo permiten, ofrece revisar la elección de identificador o tipo; nunca la aplica automáticamente.
- API: `/api/ml/metrics` mantiene métricas reproducibles, ahora con recuentos de muestra, F1 macro, precisión al sugerir y cobertura.

## Métricas de la evaluación interna

- Exactitud: **92.72 %** (sobre 151 nombres de prueba).
- F1 macro: **0.9294**.
- Precisión de las sugerencias aceptadas: **96.67 %** (120 sugerencias aceptadas).
- Cobertura: **79.47 %**; el modelo se abstiene en otros casos.

**Limitación:** los ejemplos de entrenamiento y evaluación son nombres sintéticos o curados manualmente. Estas cifras **no demuestran** precisión del modelo sobre datos empresariales reales o sobre nuevas organizaciones. No hay comparación con un conjunto de prueba independiente real. Es una mejora funcional medible, no una validación académica externa concluyente.

## Seguridad y confiabilidad

- Las predicciones solo son metadatos orientativos; no crean claves foráneas ni asignan tipos SQLite.
- Las verificaciones de unicidad, nulidad y compatibilidad de tipos permanecen a cargo del sistema determinista.
- Un modelo con evaluación insuficiente se bloquea y el asistente continúa disponible.
- Este paquete no modifica credenciales, autenticación, DNS, políticas de retención ni límites de Docker.

## Comprobación en AWS

En el directorio existente `~/migracion/DataBridge_AWS_v23`, tras actualizar los cuatro archivos:

```bash
sudo docker compose up -d --build backend frontend
sudo docker compose ps
sudo docker compose exec backend python -c "import urllib.request,json; x=json.load(urllib.request.urlopen('http://127.0.0.1:8000/api/ml/metrics'));print({k:x[k] for k in ('accuracy','macro_f1','samples','test_samples','accepted_precision','accepted_test_samples','coverage')})"
```

En la web, comienza una **nueva** migración de MovieLens; en **Organizar tablas** debe aparecer «Asistencia inteligente para reconocer columnas». Abre `users`, `movies` y `ratings` y comprueba las predicciones. La generación SQLite debe continuar exigiendo decisiones y validaciones.

**Nota:** `docker compose up` puede recrear contenedores; no actualizar mientras exista una migración ejecutándose. El volumen de datos temporales no se elimina si no se usa `down -v`.
