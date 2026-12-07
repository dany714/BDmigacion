# Aprendizaje supervisado con encabezados reales — v25

## Qué se ha integrado

El proyecto utiliza **clasificación semántica de encabezados** en la etapa **Organizar tablas**. Compara una regresión logística con una SVM lineal calibrada, ambas con TF-IDF de caracteres y palabras. El modelo elegido y las métricas salen del entrenamiento, no están codificados de antemano. Puede abstenerse. Su clasificación NO establece una clave, relación, tipo SQLite ni modifica una celda: el usuario debe revisar las sugerencias y las validaciones deterministas confirman qué opciones son viables.

## Datos de entrenamiento

Fuente: [Semantic Type Reference Set](https://github.com/tsegall/semantic-types), licencia Apache-2.0. El CSV `reference.csv` registra nombres de columnas de archivos abiertos, tipos base y etiquetas semánticas. Se descarga **automáticamente durante la construcción del backend**, desde un commit fijo, verificando su hash de blob Git para evitar cambios inesperados. No se utilizan los archivos de los usuarios para entrenar.

Se incluyen clases: identificador, fecha, cantidad/importe, nombre personal, contacto y otros. **Limitación clave**: las etiquetas semánticas y tipos provienen de anotaciones del corpus, no de una evaluación manual independiente; la categoría cantidad/importe utiliza *etiquetado débil* por tipo numérico y vocabulario del encabezado. Eso se refleja en las métricas y debe explicarse al exponer.

## Cómo evitamos una evaluación inflada

- Se separan archivos de origen enteros (70 % entrenamiento, 15 % validación, 15 % prueba aproximadamente mediante hash determinista de ruta).
- Si el mismo encabezado normalizado aparece en más de un grupo, se elimina de todos. También se eliminan nombres con anotaciones de categoría contradictorias.
- Se elige entre dos modelos y se fija el umbral de abstención **solo con validación**. El conjunto de prueba no interviene en esa selección.
- Se informan accuracy, macro F1, precisión entre sugerencias aceptadas, cobertura y conteos por clase.
- Si la prueba no supera los límites de seguridad del producto, el endpoint continúa disponible pero las sugerencias quedan deshabilitadas. Las funciones de migración siguen funcionando.

Esto mide generalización a **otros archivos del mismo corpus público**, no generalización garantizada a datos empresariales reales. Sería necesaria una segunda validación con otro proveedor/dominio de datos para afirmar eso.

## Revisión del entrenamiento y versión en AWS

En la instancia EC2, después de actualizar y construir las imágenes:

```bash
cd ~/migracion/DataBridge_AWS_v23
sudo docker compose ps
sudo docker compose exec backend python -c "from app.ml import evaluate; import json; m=evaluate(); print(json.dumps({k:m.get(k) for k in ('model','accuracy','macro_f1','samples','validation_samples','test_samples','accepted_test_samples','accepted_precision','coverage','model_validated')},indent=2))"
```

Para repetir la evaluación desde los archivos de la imagen, consulta `app/models/metrics.json` (visible a través de `/api/ml/metrics` con autenticación). El archivo `classifier.joblib` se carga desde la imagen y **no debe sustituirse por uno recibido de usuarios**, porque joblib serializa objetos Python.

No prometemos cifras antes de ejecutar ese entrenamiento. Si aparece `model_validated: false`, deja las sugerencias deshabilitadas y utiliza el reporte para ampliar etiquetas o corregir la clasificación con más evidencia.

## Compatibilidad

Se conserva la estructura de los ZIP de resultado (`result.db`, reportes JSON/HTML, auditoría, diagrama y verificación), el flujo de cinco pasos, las rutas públicas de API, Docker Compose, Caddy y el subdominio existente. No incluye nombres de producto en la interfaz pública. El proyecto es un piloto privado mientras continúe usando AWS Academy.
