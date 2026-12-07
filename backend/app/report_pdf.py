"""Generate a compact, printable PDF from the same verified migration summary.

Uses ReportLab, no external web resources or private row samples. This PDF is
part of the verified artifact manifest rather than an unverified browser export.
"""
from __future__ import annotations
from html import escape
from pathlib import Path
from reportlab.lib import colors
from reportlab.lib.enums import TA_LEFT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import mm
from reportlab.platypus import SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, KeepTogether
from .reporting import OPS, STATUS

NAVY = colors.HexColor('#142B39')
TEAL = colors.HexColor('#006B75')
GREY = colors.HexColor('#516979')
LINE = colors.HexColor('#DBE5EA')


def build_report_pdf(report: dict, state: dict, output: Path) -> None:
    """Write the PDF; does not include raw values or private source rows."""
    output = Path(output)
    result = report['results']
    quality = report.get('quality_summary', {})
    findings = state.get('remaining_quality_findings', state.get('quality_findings', []))
    base = getSampleStyleSheet()
    styles = {
        'title': ParagraphStyle('titleCustom', parent=base['Title'], fontName='Helvetica-Bold',
                                fontSize=23, leading=28, alignment=TA_LEFT, textColor=NAVY, spaceAfter=14),
        'head': ParagraphStyle('headCustom', parent=base['Heading2'], fontName='Helvetica-Bold',
                               fontSize=12, leading=15, textColor=TEAL, spaceBefore=15, spaceAfter=7),
        'body': ParagraphStyle('bodyCustom', parent=base['BodyText'], fontName='Helvetica',
                               fontSize=9.3, leading=14, textColor=NAVY, spaceAfter=7),
        'small': ParagraphStyle('smallCustom', parent=base['BodyText'], fontSize=7.5, leading=10,
                                textColor=GREY, spaceAfter=6),
        'cell': ParagraphStyle('cellCustom', parent=base['BodyText'], fontSize=7.8, leading=10, textColor=NAVY),
    }
    story = []
    E = lambda s: escape(str(s))
    def p(text, style='body'):
        story.append(Paragraph(E(text), styles[style]))
    def heading(text):
        p(text, 'head')
    def printable_table(headers, rows, empty='No aplica en esta migración.'):
        if not rows:
            p(empty, 'small')
            return
        cells = [[Paragraph(E(h), styles['cell']) for h in headers]]
        # Do not include source rows; cap diagnostic annexes to avoid unbounded reports.
        for row in rows[:150]:
            cells.append([Paragraph(E(str(value)[:400]), styles['cell']) for value in row])
        table = Table(cells, repeatRows=1, hAlign='LEFT', colWidths=[(170*mm)/len(headers)]*len(headers))
        table.setStyle(TableStyle([
            ('BACKGROUND',(0,0),(-1,0), colors.HexColor('#EDF4F5')),
            ('LINEBELOW',(0,0),(-1,-1), 0.4, LINE),
            ('VALIGN',(0,0),(-1,-1),'TOP'),
            ('TOPPADDING',(0,0),(-1,-1),6),('BOTTOMPADDING',(0,0),(-1,-1),6),
        ]))
        story.append(table)
        story.append(Spacer(1,5*mm))

    p('INFORME DE RESULTADOS', 'small')
    p('Informe de migración', 'title')
    p('Fecha de generación (UTC): ' + str(report.get('generated_utc','no disponible')), 'small')
    p('La base superó las comprobaciones técnicas de SQLite. Estas pruebas no certifican la veracidad empresarial de todos los datos.')
    heading('01. Resultado principal')
    p('Registros conservados: {:,} de {:,}. Celdas corregidas: {:,}. Relaciones aprobadas: {}. Advertencias pendientes: {}.'.format(
        result.get('destination_total', 0), result.get('source_total', 0), result.get('changes', 0),
        len(report['schema'].get('foreign_keys', [])), quality.get('requires_review', 0)))
    printable_table(['Tabla', 'Registros'],[(name,f'{number:,}') for name,number in result.get('counts',{}).items()])
    heading('02. Cambios autorizados y verificados')
    p('Celdas verificadas con valor distinto al original: {:,}. Los originales no se modificaron.'.format(
        result.get('transformation_verification',{}).get('verified_changed_cells',0)))
    printable_table(['Tabla','Campo','Transformación','Celdas'],[
        (x.get('table',''),x.get('column',''),OPS.get(x.get('operation'),x.get('operation')),
         x.get('affected_rows',0)) for x in result.get('audit',[])], 'No se modificaron valores.')
    heading('03. Relaciones aprobadas')
    printable_table(['Origen','Destino'],[(f"{r['table']}.{r['column']}", f"{r['references_table']}.{r['references_column']}")
                                          for r in report['schema'].get('foreign_keys',[])],
                    'No se aprobaron relaciones. Las tablas permanecen independientes.')
    p('En SQLite, DATE es un tipo declarado; las fechas normalizadas se almacenan como texto ISO validado.', 'small')
    heading('04. Hallazgos y límites')
    p(f"Advertencias pendientes: {quality.get('requires_review',0)}. Observaciones informativas: {quality.get('informational',0)}.")
    printable_table(['Tipo','Tabla','Campo','Casos'],[(x.get('category_label',x.get('severity','')),x.get('table',''),
                                                      x.get('column') or '-',x.get('count',0)) for x in findings],
                    'No hay hallazgos detectados con las reglas disponibles.')
    p('Los análisis de anomalías o registros parecidos utilizan muestras de hasta 3,000 filas. No prueban por sí solos que los datos sean incorrectos.', 'small')
    heading('05. Procedencia y auditoría')
    printable_table(['Tabla','Origen','Formato/hoja'],[(x.get('table',''), x.get('source_name',''),
        (x.get('source_metadata') or {}).get('sheet') or 'CSV') for x in report.get('table_sources',[])])
    p('Los archivos JSON adjuntos registran las decisiones, hallazgos y huellas SHA-256. verification.json comprueba los artefactos y result.db conserva la estructura resultante.', 'small')
    p('Alcance: verificación técnica de integridad, conteos, transformaciones y restricciones autorizadas. La calidad semántica sigue dependiendo del origen y de las decisiones del usuario.', 'small')
    doc = SimpleDocTemplate(str(output), pagesize=A4, rightMargin=20*mm, leftMargin=20*mm,
                            topMargin=20*mm, bottomMargin=19*mm, title='Informe de migración')
    def footer(canvas, document):
        canvas.saveState()
        canvas.setStrokeColor(LINE)
        canvas.line(20*mm, 17*mm, 190*mm, 17*mm)
        canvas.setFont('Helvetica',8)
        canvas.setFillColor(GREY)
        canvas.drawString(20*mm, 12*mm, 'Informe de migración · Comprobación técnica')
        canvas.drawRightString(190*mm,12*mm,str(document.page))
        canvas.restoreState()
    doc.build(story,onFirstPage=footer,onLaterPages=footer)
