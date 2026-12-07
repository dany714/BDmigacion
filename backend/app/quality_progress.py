"""Quality progress and candidate identifier evidence; never mutates user data.

The report distinguishes *source observations* from quality checks on the
currently approved transformations. Neither an ML outlier nor a reviewed
finding is automatically considered an error or silently removed.
"""
from __future__ import annotations

import re
from .engine import resolve_cell, infer_type, converted, MigrationError, MISSING_MARKERS
from .quality_v9 import semantic_text_column


def identity(finding):
    return (finding['table'], finding.get('column'), finding['kind'])


def quality_evolution(original, current, decisions=()):
    """Compare counts for the same kind, table and column; no invented 'fixes'."""
    before = {identity(f): f for f in original}
    after = {identity(f): f for f in current}
    reviewed = {(d['table'], d.get('column'), d['kind']) for d in decisions}
    items=[]
    for key in sorted(before.keys() | after.keys(), key=lambda x:(x[0], x[1] or '', x[2])):
        source=before.get(key)
        active=after.get(key)
        previous=source['count'] if source else 0
        now=active['count'] if active else 0
        if not source: status='nuevo'
        elif not active: status='resuelto'
        elif now<previous: status='disminuido'
        elif now>previous: status='aumentado'
        else: status='sin_cambios'
        f=active or source
        items.append({**f, 'original_count':previous, 'current_count':now,
                      'status':status,'reviewed_preserved':key in reviewed and now>0,
                      'current_severity':active['severity'] if active else None,
                      'original_severity':source['severity'] if source else None,
                      'rows':active['rows'] if active else []})
    warning_items=[x for x in items if x['current_severity']=='warning']
    return {
        'summary':{
            'original_groups':len(original),
            'original_warnings':sum(f['severity']=='warning' for f in original),
            'current_groups':len(current),
            'current_warnings':len(warning_items),
            'pending_warnings':sum(not f['reviewed_preserved'] for f in warning_items),
            'reviewed_warnings':sum(f['reviewed_preserved'] for f in warning_items),
            'resolved_groups':sum(f['status']=='resuelto' for f in items),
            'decreased_groups':sum(f['status']=='disminuido' for f in items),
            'new_groups':sum(f['status']=='nuevo' for f in items),
            'increased_groups':sum(f['status']=='aumentado' for f in items),
        },
        'findings':items,
        'note':'Comparación del origen con los valores efectivos tras las decisiones autorizadas. '
               'Un aviso que desaparece no garantiza exactitud empresarial. '
               'Los hallazgos revisados sin cambios siguen presentes.',
    }


def _candidate_name_score(name):
    compact=re.sub(r'[^a-z0-9]', '',name.lower())
    if compact in ('id','uuid','guid'): return 100
    # 'grid' and ordinary adjectives also end in 'id': do not call them keys.
    if compact in ('grid','valid','fluid','rapid','solid','hybrid','period'): return 0
    if compact.endswith('id') and len(compact)>2: return 95
    if compact.endswith(('codigo','code','clave','folio','sku')): return 80
    return 0


def key_candidates(tables, approvals, edits, max_per_table=4):
    """Suggest, never select, semantic-looking identifiers with current-value evidence.

    Conservative: numeric non-ID columns with coincidentally unique values are
    excluded. Missing/duplicate values after approved rules disqualify the key.
    """
    overrides={(e['table'],e['column'],e['row']):e['value'] for e in edits}
    result=[]
    for table in tables:
        name=table['name']; rows=table['rows']; candidates=[]
        for column in table['columns']:
            field=column['name']
            score=_candidate_name_score(field)
            if not score:continue
            seen=set();missing=0;duplicates=0
            for index,record in enumerate(rows,1):
                value,_=resolve_cell(record[field],name,field,approvals,overrides.get((name,field,index)))
                if value is None or str(value).strip()=='' or str(value).strip() in MISSING_MARKERS:
                    missing+=1
                elif str(value) in seen:
                    duplicates+=1
                else:seen.add(str(value))
            eligible=bool(rows) and not missing and not duplicates
            candidates.append({'column':field,'type':column['type'],'total_rows':len(rows),
                               'distinct_nonempty':len(seen),'missing':missing,
                               'duplicates':duplicates,'eligible':eligible,
                               'score':score,
                               'reason':('Todos los valores son únicos y están presentes tras las correcciones aprobadas.'
                                          if eligible else 'Hay valores repetidos o ausentes; no se recomienda como clave principal.')})
        candidates.sort(key=lambda c:(not c['eligible'],-c['score'],c['column']))
        result.append({'table':name,'candidates':candidates[:max_per_table],
                       'note':'Solo se consideran campos cuyo nombre sugiere un identificador. '
                              'La unicidad técnica no demuestra identidad empresarial; tú decides.'})
    return {'tables':result,'automatically_applied':False}


# v21: evidence from every effective cell, not just a source sample or
# the text in a null-marker suggestion. Read-only; the schema stays unchanged.
def type_candidates(tables, approvals, edits, schema):
    """Propose a type only if *every* non-null effective value is convertible.

    Leading-zero identifiers and semantic codes remain TEXT. DECIMAL_TEXT is
    available for decimal strings requiring exact precision, but intentionally
    retains SQLite TEXT storage. Neither inference nor evidence updates schema.
    """
    overrides={(e['table'],e['column'],e['row']):e['value'] for e in edits}
    specs={t['name']:t for t in schema.get('tables',[])}
    linked={(fk['table'],fk['column']) for fk in schema.get('foreign_keys',[])} | {
        (fk['references_table'],fk['references_column']) for fk in schema.get('foreign_keys',[])}
    result=[]
    for table in tables:
        name=table['name']
        spec=specs.get(name,{})
        current_types={c['name']:c for c in spec.get('columns',[])}
        candidates=[]
        for column in table['columns']:
            field=column['name']
            current=current_types.get(field,{}).get('type',column['type'])
            values=[]; missing=0
            for rowno,record in enumerate(table['rows'],1):
                value,_=resolve_cell(record[field],name,field,approvals,overrides.get((name,field,rowno)))
                if value is None or str(value).strip()=='': missing+=1
                else:values.append(str(value))
            suggested=None; reason=''
            if not values:
                reason='Todos los valores están ausentes. No hay evidencia para recomendar otro tipo.'
            elif semantic_text_column(field) or (_candidate_name_score(field)>0 and column['type']=='TEXT'):
                reason='El origen presenta un código o identificador como texto; se evita cambiar su representación sin evidencia semántica.'
            else:
                suggestion=infer_type(values)
                if suggestion=='TEXT':
                    import re
                    # Numeric strings beyond floating point precision may be
                    # stored precisely as *validated text*, not SQLite REAL.
                    decimal_pattern=r'[+-]?(?:\d+|\d+\.\d+)'
                    if (any('.' in v for v in values) and
                        all(re.fullmatch(decimal_pattern,v) for v in values) and
                        not any(re.fullmatch(r'[+-]?0\d+',v) for v in values) and
                        not _candidate_name_score(field)):
                        suggestion='DECIMAL_TEXT'
                if suggestion not in ('TEXT',current):
                    # Do not rely solely on the heuristic. Reuse the exact
                    # conversion rules used by SQLite generation.
                    try:
                        for value in values:converted(value,suggestion)
                    except (MigrationError, ValueError):
                        reason='Al menos un valor no supera la conversión completa.'
                    else:
                        suggested=suggestion
                        reason=('Las fechas disponibles tienen formato ISO válido.' if suggestion=='DATE' else
                                'Las fechas y horas disponibles son válidas.' if suggestion=='DATETIME' else
                                'Todos los números admiten enteros de 64 bits.' if suggestion=='INTEGER' else
                                'Los decimales se conservarían con precisión exacta como texto validado.' if suggestion=='DECIMAL_TEXT' else
                                'Todos los valores admiten conversión numérica; REAL puede introducir redondeo binario.')
                if not suggested and not reason:
                    reason='No hay un tipo más específico demostrado por los valores actuales.'
            relational=(name,field) in linked
            required=not current_types.get(field,{}).get('nullable',True)
            blocked=relational or (required and missing>0)
            if relational:reason+=' La columna participa en una relación aprobada; revisa ambos extremos antes de cambiar tipos.'
            if required and missing:reason+=' La columna es obligatoria y contiene valores ausentes.'
            candidates.append({'column':field,'current_type':current,'suggested_type':suggested,
                               'total_rows':len(table['rows']),'evaluated_values':len(values),
                               'missing':missing,'eligible':bool(suggested) and not blocked,
                               'blocked_by_relation':relational,'reason':reason.strip()})
        result.append({'table':name,'candidates':candidates})
    return {'tables':result, 'automatically_applied':False,
            'note':'Comprobación de todos los valores efectivos; recomendaciones opcionales, nunca cambios automáticos.'}
