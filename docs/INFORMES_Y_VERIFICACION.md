# Informe profesional, contenido de cada archivo y cómo comprobarlo

## 1. Entregables generados por la migración

| Archivo | Qué contiene | ¿Para quién? |
|---|---|---|
| `result.db` | Base SQLite con tablas, claves, relaciones y valores autorizados. | Usuario final / aplicaciones SQL. |
| `report.pdf` | Informe sintético profesional: registros, correcciones, relaciones, hallazgos, límites y procedencia. **Nuevo desde v27.2.** | Usuarios, evaluación, documentación. |
| `report.html` | Versión navegable del reporte con anexos técnicos plegables. **Reorganizado en v27.2.** | Usuarios que necesitan más detalle. |
| `report.json` | Estado, métricas, esquema normalizado, calidad, decisiones y procedencia. | Auditorías automáticas. |
| `audit.json` | Reglas aprobadas, cambios efectivos, ediciones y comparación. | Trazabilidad. |
| `issues.json` | Hallazgos iniciales/finales, recomendaciones, límites del análisis. | Revisión de calidad. |
| `exclusions.json` | Celdas fuera de rangos aprobados y sus coordenadas. | Auditoría Excel. |
| `erd.svg` | Diagrama de entidades, atributos y relaciones. | Comprender estructura. |
| `verification.json` | Pruebas de integridad y huellas SHA-256 de cada artefacto. | Comprobación de coherencia. |
| `result.zip` | Todos los archivos anteriores, excepto el propio ZIP. | Entrega integral. |

**Puntos técnicos importantes:** `backend/app/reporting.py` genera el HTML escapando contenido del origen; `backend/app/report_pdf.py` genera el PDF mediante ReportLab; `backend/app/artifact_verify.py` ahora incluye `report.pdf` en el manifiesto. Si se cambia manualmente un archivo de salida, su SHA-256 dejará de coincidir.

## 2. Cómo leer el reporte

Primero interpretar el resumen: **filas preservadas**, **valores efectivamente cambiados**, **relaciones aprobadas** y **advertencias pendientes**. Después revisar cambios: transformación, tabla, campo y número de celdas afectadas. Confirmar cuáles relaciones se crearon y qué observaciones informativas quedan. El anexo ofrece procedencia, reglas, decisiones conservadas y referencias a JSON.

El informe no es un listado de todas las filas del dataset; por privacidad evita repetir registros completos. Los datos están en `result.db`. La diferencia entre HTML y PDF es de presentación: ambos se construyen a partir de las mismas métricas verificables.

## 3. Qué verifican realmente los controles

- **Recuento:** `source_total` igual a `destination_total`; cada tabla tiene la cantidad reportada.
- **Esquema:** nombres de tablas, columnas, tipos y claves principales coinciden con el diseño aprobado.
- **SQLite:** `PRAGMA integrity_check = ok` comprueba consistencia interna.
- **Claves foráneas:** `PRAGMA foreign_key_check = []` comprueba solamente las relaciones declaradas.
- **Auditoría:** `verified_changed_cells` coincide con `changes` de `report.json`; cada corrección aplicada se comprueba en SQLite.
- **Integridad del paquete:** SHA-256 por archivo en `verification.json`, `ZipFile.testzip()` y lista exacta de entradas.

**No verificado automáticamente:** veracidad empresarial de todos los valores, relaciones semánticas que no se aprobaron, corrección de un dato externo que ya llegó mal, cambios futuros de las fuentes o una tasa de acierto empresarial del ML.

## 4. Ejemplo real incluido en la conversación

En el ZIP `result (1)(7).zip`, el informe estructurado registra:

- `movies` = 1,682 registros, `ratings` = 100,000, `users` = 943; total 102,625.
- 1,681 fechas normalizadas y tres textos ajustados = 1,684 celdas cambiadas.
- Dos relaciones entre `ratings` con `movies` y `users`.
- Cero referencias inválidas de relaciones declaradas y cuatro observaciones informativas, sin advertencias pendientes.
- Los archivos CSV originales no se modificaron.

Para una exposición, el PDF tiene prioridad; al final, `verification.json` demuestra que el informe y la SQLite son parte del mismo conjunto comprobado.

## 5. Comprobación manual externa

Se puede abrir `result.db` con DB Browser for SQLite u otra herramienta, o con Python:

```python
import sqlite3
con = sqlite3.connect('result.db')
print(con.execute('PRAGMA integrity_check').fetchone())
print(con.execute('PRAGMA foreign_key_check').fetchall())
print(con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall())
con.close()
```

El listado completo de comandos y la verificación SHA-256 figuran en `DEMOSTRACIONES_Y_PREGUNTAS.md`. **Evitar modificar** el archivo de resultado antes de verificarlo.

## 6. Cambios de v27.2 y compatibilidad

La v27.2 agrega `report.pdf` y renueva `report.html`; no cambia por sí misma registros, tipos, relaciones ni algoritmos ML. La generación incluye el PDF en el conjunto verificado y en el ZIP. Los **ZIP de migraciones antiguas** seguirán teniendo su estructura anterior; no se modifican retroactivamente. Es necesario generar una migración nueva para obtener el PDF nuevo.
