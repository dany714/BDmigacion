"""Create a clean, fully offline HTML migration report from verified data.

No uploaded row data is included. All user-supplied strings are escaped. A
technical appendix retains traceability without overwhelming the summary.
"""
from __future__ import annotations
from html import escape

OPS = {
    'trim': 'Eliminar espacios sobrantes',
    'decimal_comma': 'Normalizar números decimales',
    'date_dmy': 'Normalizar fechas (día/mes/año)',
    'date_mdy': 'Normalizar fechas (mes/día/año)',
    'date_month_name': 'Normalizar fechas con mes escrito',
    'manual_edit': 'Corrección manual autorizada',
    'null_marker': 'Normalizar marcadores de valor vacío',
}
STATUS = {
    'applied': 'Aplicada',
    'applied_with_manual_overrides': 'Aplicada parcialmente (ediciones manuales)',
    'overridden_by_manual_edit': 'Sustituida por edición manual',
    'no_effect': 'Aprobada sin cambios efectivos',
}


def h(value):
    return escape(str(value), quote=True)


def n(value):
    return f'{int(value or 0):,}'


def row(*values):
    return '<tr>' + ''.join(f'<td>{h(value)}</td>' for value in values) + '</tr>'


def table(headers, rows, empty='No aplica para esta migración.'):
    if not rows:
        return f'<p class="empty">{h(empty)}</p>'
    header = ''.join(f'<th scope="col">{h(col)}</th>' for col in headers)
    return '<div class="table-scroll"><table><thead><tr>' + header + '</tr></thead><tbody>' + ''.join(rows) + '</tbody></table></div>'


def build_report_html(report: dict, state: dict) -> str:
    results = report['results']
    schemas = report['schema']
    relations = schemas.get('foreign_keys', [])
    findings = state.get('remaining_quality_findings', state.get('quality_findings', []))
    decisions = state.get('review_decisions', [])
    evolution = report.get('quality_evolution', {})
    quality = report.get('quality_summary', {})
    total = int(results.get('destination_total', 0))
    changed = int(results.get('changes', 0))
    verified = int(results.get('transformation_verification', {}).get('verified_changed_cells', 0))
    pending_count = int(quality.get('requires_review', 0))
    info_count = int(quality.get('informational', 0))
    checked = total == int(results.get('source_total', -1)) and verified == changed
    generated = h(report.get('generated_utc', 'No disponible'))
    fmt = lambda x: n(x)

    count_rows = [row(name, fmt(count)) for name, count in results.get('counts', {}).items()]
    changes = [row(item.get('table',''), item.get('column',''), OPS.get(item.get('operation'), item.get('operation')),
                   fmt(item.get('affected_rows', 0))) for item in results.get('audit', [])]
    rule_rows = [row(f"{item.get('table','')}.{item.get('column','')}", OPS.get(item.get('operation'), item.get('operation')),
                     STATUS.get(item.get('status'), 'Revisar'), fmt(item.get('affected_rows', 0)))
                 for item in results.get('approved_rules', [])]
    relationship_rows = [row(f"{item['table']}.{item['column']}", f"{item['references_table']}.{item['references_column']}",
                              'Restricción aprobada y verificada') for item in relations]
    finding_rows = [row('Revisión' if item.get('severity') == 'warning' else 'Informativo',
                        item.get('table',''), item.get('column') or '—', item.get('message', ''),
                        fmt(item.get('count', 0))) for item in findings[:100]]
    decision_rows = [row(item.get('table',''), item.get('column') or '—', item.get('kind',''),
                         item.get('note') or 'Sin nota') for item in decisions[:200]]
    sources = report.get('source_files', state.get('files', []))
    source_rows = [row(x.get('filename',''), fmt(x.get('bytes', 0)), x.get('sha256','')) for x in sources]
    table_sources = report.get('table_sources', [])
    lineage_rows = []
    spreadsheet_count = 0
    for item in table_sources:
        meta = item.get('source_metadata') or {}
        is_xlsx = bool(meta.get('sheet') or meta.get('range'))
        spreadsheet_count += is_xlsx
        lineage_rows.append(row(item.get('table',''), item.get('source_name',''), meta.get('sheet') or 'Archivo CSV',
                                meta.get('range') or 'Archivo completo'))
    excluded = report.get('excluded_source_cells', [])
    excluded_rows = [row(item.get('filename',''), sheet, fmt(data.get('cells', 0)))
                     for item in excluded for sheet, data in item.get('sheets', {}).items()]
    pending_relations = [row(f"{item['table']}.{item['column']}", f"{item['references_table']}.{item['references_column']}",
                             fmt(item.get('missing_count', 0))) for item in state.get('pending_relationships', [])[:100]]

    status = ('Verificación técnica completada' if checked else 'Revisar el registro de verificación')
    recommendations = ('No se identificaron advertencias deterministas pendientes. '
                       if pending_count == 0 else
                       f'Quedan {fmt(pending_count)} hallazgos que requieren revisión. ')
    recommendations += ('Las observaciones informativas no representan automáticamente errores en los datos.'
                        if info_count else 'No se registraron observaciones informativas en esta revisión.')

    spreadsheet_section = ''
    if spreadsheet_count:
        spreadsheet_section = (
            '<h3>Notas para archivos Excel</h3><p>Cuando se importan libros Excel, las fórmulas no se recalculan: '
            'se leen los resultados almacenados. Las celdas combinadas se tratan según la selección y aprobación de la importación. '
            'Consulta el JSON para la trazabilidad de cada rango.</p>'
        )

    return f'''<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>Informe de migración</title><style>
:root{{--ink:#142b39;--muted:#506879;--line:#dce6e9;--surface:#fff;--accent:#006b75;--pale:#edf8f7}}
*{{box-sizing:border-box}}body{{margin:0;font-family:system-ui,-apple-system,'Segoe UI',Arial,sans-serif;background:#eef2f5;color:var(--ink);font-size:14px;line-height:1.58}}
main{{margin:32px auto;max-width:930px;background:var(--surface);box-shadow:0 12px 50px #142b3914;padding:44px 60px;border-radius:13px}}
.eyebrow{{letter-spacing:1.6px;text-transform:uppercase;font-size:10px;font-weight:800;color:var(--accent)}}
h1{{font-size:32px;line-height:1.18;letter-spacing:-.8px;margin:9px 0}}h2{{font-size:20px;margin:34px 0 8px;padding-top:12px;border-top:1px solid var(--line)}}h3{{font-size:15px;margin:22px 0 5px}}
p{{margin:7px 0 13px}}.muted,small{{color:var(--muted)}}.lead{{font-size:16px;max-width:70ch}}
.status{{padding:16px 20px;border-radius:10px;background:var(--pale);border-left:4px solid var(--accent);margin:24px 0}}.status strong{{display:block;font-size:15px}}
.metrics{{display:grid;grid-template-columns:repeat(4,1fr);gap:11px;margin:25px 0}}.metric{{border:1px solid var(--line);border-radius:10px;padding:16px 13px}}.metric strong{{display:block;font-size:25px;line-height:1.2;font-variant-numeric:tabular-nums}}.metric span{{font-size:12px;color:var(--muted)}}
.section-note{{color:var(--muted);font-size:12px;margin:8px 0 14px}}
.table-scroll{{overflow-x:auto}}table{{width:100%;border-collapse:collapse;margin:10px 0 19px;font-size:12px}}th{{text-align:left;background:#f2f6f7;font-weight:700}}td,th{{padding:10px;border-bottom:1px solid var(--line);vertical-align:top;overflow-wrap:anywhere}}td:last-child{{font-variant-numeric:tabular-nums}}.empty{{color:var(--muted);font-style:italic}}
code{{overflow-wrap:anywhere}}details{{margin:16px 0;border:1px solid var(--line);padding:12px 16px;border-radius:9px}}summary{{cursor:pointer;font-weight:650}}footer{{margin-top:38px;padding-top:15px;border-top:1px solid var(--line);font-size:11px;color:var(--muted)}}
@media(max-width:780px){{main{{margin:0;padding:22px;border-radius:0}}.metrics{{grid-template-columns:repeat(2,1fr)}}}}
@media print{{body{{background:#fff}}main{{margin:0;padding:0;max-width:none;box-shadow:none}}.metrics{{break-inside:avoid}}details{{border:0;padding:0}}details>summary{{display:none}}details:not([open])>*:not(summary){{display:block}}h2{{break-after:avoid}}tr{{break-inside:avoid}}@page{{size:A4;margin:17mm}}}}
</style></head><body><main>
<p class="eyebrow">Documento de resultados · SQLite</p><h1>Informe de migración</h1>
<p class="lead">Resumen de la estructura obtenida, las transformaciones autorizadas y las comprobaciones aplicadas a la base de datos.</p>
<p class="muted">Fecha de generación: {generated} (UTC)</p>
<section class="status"><strong>{h(status)}</strong>
Se comprobaron la integridad interna de SQLite, las restricciones aprobadas y la coherencia del recuento de registros.
Esto <strong>no</strong> equivale a certificar la exactitud empresarial de cada valor.</section>
<div class="metrics"><div class="metric"><strong>{fmt(total)}</strong><span>Registros conservados</span></div>
<div class="metric"><strong>{fmt(changed)}</strong><span>Valores modificados</span></div>
<div class="metric"><strong>{fmt(len(relations))}</strong><span>Relaciones aprobadas</span></div>
<div class="metric"><strong>{fmt(pending_count)}</strong><span>Advertencias pendientes</span></div></div>
<h2>01 · Resultado principal</h2><p>{h(recommendations)}</p>
{table(['Tabla','Registros en SQLite'],count_rows)}
<p class="section-note">Registros de origen: {fmt(results.get('source_total'))} · Registros de destino: {fmt(total)}. No se escriben cambios sobre los archivos originales.</p>
<h2>02 · Cambios autorizados</h2>
<p>Se verificaron <strong>{fmt(verified)}</strong> celdas cuyo valor final difiere del de origen. Una regla aprobada sin efecto no se contabiliza como corrección.</p>
{table(['Tabla','Campo','Qué se hizo','Valores afectados'],changes,'No se modificaron valores.')}
<h2>03 · Estructura y relaciones</h2>
<p>Las relaciones se crean como restricciones únicamente después de una aprobación expresa. Una coincidencia estadística no demuestra por sí sola que dos columnas representen la misma entidad.</p>
{table(['Campo que referencia','Campo de destino','Resultado'],relationship_rows,'No se aprobaron relaciones; las tablas se mantienen independientes.')}
<p class="section-note">SQLite admite el tipo declarado DATE, pero las fechas se almacenan como texto ISO YYYY-MM-DD validado; no existe un tipo fecha nativo independiente.</p>
<h2>04 · Calidad de los datos</h2>
<p>{fmt(pending_count)} advertencia(s) pendientes; {fmt(info_count)} observación(es) informativa(s) y {fmt(len(decisions))} hallazgo(s) conservado(s) tras revisión manual.</p>
{table(['Estado','Tabla','Campo','Observación','Casos'],finding_rows,'No se detectaron hallazgos con las reglas disponibles.')}
<p class="section-note">La comparación de similitudes y la detección de valores inusuales utilizan muestras de hasta 3,000 registros por tabla; son indicios de revisión, no errores confirmados.</p>
<h2>05 · Procedencia</h2>
<p>Cada tabla conserva su referencia al origen. Los originales no se alteran.</p>
{table(['Tabla SQLite','Origen','Hoja o formato','Rango'],lineage_rows)}
<details><summary>Anexo técnico · Auditoría y trazabilidad</summary>
<h3>Reglas aprobadas y estado efectivo</h3>{table(['Campo','Regla','Resultado','Celdas'],rule_rows)}
<h3>Evolución de calidad</h3><p>Grupos de hallazgos resueltos: {fmt(evolution.get('resolved_groups'))}. Avisos revisados sin modificar: {fmt(evolution.get('reviewed_warnings'))}.</p>
<h3>Hallazgos conservados por decisión</h3>{table(['Tabla','Campo','Hallazgo','Nota'],decision_rows)}
<h3>Relaciones problemáticas no aplicadas</h3>{table(['Origen','Destino propuesto','Referencias sin coincidencia'],pending_relations)}
<h3>Archivos de origen y huellas SHA-256</h3>{table(['Archivo','Tamaño (bytes)','SHA-256'],source_rows)}
<h3>Celdas excluidas con autorización</h3>{table(['Archivo','Hoja','Celdas excluidas'],excluded_rows)}
{spreadsheet_section}
<h3>Documentación de verificación</h3><p>Los archivos report.json, audit.json, issues.json, exclusions.json y verification.json permiten revisar el detalle estructurado. verification.json registra las huellas SHA-256 de los artefactos individuales.</p>
</details>
<footer>Informe generado automáticamente por el motor de migración. Solo documenta comprobaciones y decisiones verificables; no constituye una certificación de calidad empresarial.</footer>
</main></body></html>'''
