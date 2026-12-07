"""Read-only, prioritized and auditable assistance for the five-step wizard.

Warnings are never silently marked resolved. 'reviewed_preserved' is visibly
separate from 'corrected'; ML may only reorder verified *suggestions*, never
modify data, approve rules, or invent schema constraints.
"""
from __future__ import annotations
from collections import Counter
from .quality_progress import quality_evolution

DATE_ACTIONS = frozenset({'date_month_name','date_dmy','date_mdy'})
PRIORITY_ACTIONS = DATE_ACTIONS | {'null_marker','decimal_comma','number_eu_grouped','number_us_grouped','trim'}
COMPATIBLE_ACTIONS = {
    'fecha_no_reconocida': DATE_ACTIONS,
    'marcador_ausencia': frozenset({'null_marker'}),
    'importe_no_numerico': frozenset({'decimal_comma','number_eu_grouped','number_us_grouped'}),
    'numero_con_separadores_regionales': frozenset({'decimal_comma','number_eu_grouped','number_us_grouped'}),
    # Ambiguous dates, duplicate rows, negative values etc. must never be
    # presented as automatically repairable from an unrelated column rule.
}


def build_guide(state, current, ml_predictions=None):
    evolution=quality_evolution(state.get('quality_findings',[]),current,state.get('review_decisions',[]))
    approved=set(state.get('approved',[]))
    decisions={(d['table'],d.get('column'),d['kind']) for d in state.get('review_decisions',[])}
    suggestions=state.get('suggestions',[])
    by_field={}
    for s in suggestions:
        by_field.setdefault((s['table'],s['column']),[]).append(s)
    predictions=ml_predictions or {}
    model_stats=Counter()
    prediction_lookup={}
    for table, cols in predictions.items():
        for p in cols:
            model_stats['evaluated']+=1
            if p.get('status')=='suggested':
                model_stats['accepted']+=1
                prediction_lookup[(table,p['column'])]=p
            else:
                model_stats['abstained']+=1
    items=[]
    covered=set()
    for f in evolution['findings']:
        if f.get('current_severity')!='warning' and f.get('original_severity')!='warning':
            continue
        field=(f['table'],f.get('column'))
        active=f['current_count']>0 and f.get('current_severity')=='warning'
        status=('revisado_sin_cambiar' if f['reviewed_preserved'] else 'pendiente') if active else 'corregido'
        matches=by_field.get(field,[])
        # Approved options remain visible as evidence, not offered again.
        choices=[s for s in matches if s['id'] not in approved
                 and s['action'] in COMPATIBLE_ACTIONS.get(f['kind'],frozenset())] if active else []
        model=prediction_lookup.get(field)
        usable=[]
        for s in choices:
            category=model.get('suggested_category') if model else None
            model_linked=(s['action'] in DATE_ACTIONS and category=='date') or (s['action'] in {'number_us_grouped','number_eu_grouped','decimal_comma'} and category=='amount')
            usable.append({'id':s['id'],'action':s['action'],'reason':s['reason'],
                           'example_original':s.get('example_original',''),
                           'example_proposed':s.get('example_proposed',''),
                           'affected_rows':s.get('affected_rows'),
                           'model_linked':model_linked})
        usable.sort(key=lambda s:(not s['model_linked'],s['action'] not in DATE_ACTIONS,-(s['affected_rows'] or 0),s['id']))
        linked=next((choice for choice in usable if choice['model_linked']),None)
        if linked:model_stats['linked_actions']+=1
        # Not a false 'resolved' when a rule was approved but *other* bad rows remain.
        if active and matches and any(s['id'] in approved for s in matches):
            detail='Hay cambios autorizados, pero esta advertencia todavía aparece en el resultado.'
        elif status=='revisado_sin_cambiar':
            detail='Se documentó conservar los valores. La advertencia sigue presente en el reporte.'
        elif status=='corregido':
            detail='El aviso ya no se detecta en los valores efectivos. Esto no certifica el significado empresarial.'
        else:
            detail='Necesita una decisión. Revisa ejemplos y autoriza un cambio o conserva los originales.'
        priority=(0 if status=='pendiente' else 1 if status=='revisado_sin_cambiar' else 2,
                  0 if linked else 1 if usable else 2,
                  0 if f['kind']=='fecha_no_reconocida' else 1,
                  -f['current_count'],f['table'],f.get('column') or '')
        items.append({'id':f'{f["table"]}/{f.get("column") or "_"}/{f["kind"]}',
                      'finding':{k:f[k] for k in ('table','column','kind','severity','count','rows','message') if k in f},
                      'status':status,'original_count':f['original_count'],
                      'current_count':f['current_count'],'detail':detail,
                      'actions':usable,'approved_rules':[s['id'] for s in matches if s['id'] in approved],
                      'model_hint':({'category':model['suggested_category'],'label':model.get('category_label'),
                                     'confidence':model.get('confidence')} if linked and model else None),
                      '_sort':priority})
        covered.add(field)
    # Optional transformations that have no direct warning are still discoverable,
    # but never inflate the number of pending quality warnings.
    optional=[]
    for s in suggestions:
        if s['id'] not in approved and (s['table'],s['column']) not in covered and s['action'] in PRIORITY_ACTIONS:
            optional.append({'id':s['id'],'table':s['table'],'column':s['column'],
                             'action':s['action'],'reason':s['reason'],
                             'affected_rows':s.get('affected_rows'),
                             'example_original':s.get('example_original',''),
                             'example_proposed':s.get('example_proposed',''),
                             'model_assisted':bool(s.get('model_assisted',False))})
    items.sort(key=lambda x:x.pop('_sort'))
    summary=evolution['summary']
    summary_plus={**summary,
                  'remaining_warning_cases':sum(x['current_count'] for x in items if x['status']!='corregido'),
                  'corrected_groups':sum(x['status']=='corregido' for x in items),
                  'preserved_groups':sum(x['status']=='revisado_sin_cambiar' for x in items),
                  'optional_rules':len(optional),
                  'ml_discovered_rules':sum(s.get('model_assisted',False) for s in suggestions),
                  'approved_rules':len(approved),
                  'manual_edits':len(state.get('edits',[]))}
    return {'quality':evolution,'summary':summary_plus,'items':items,'optional':optional,
            'next_id':next((x['id'] for x in items if x['status']=='pendiente'),None),
            'ml_evidence':{**{k:model_stats[k] for k in ('evaluated','accepted','abstained','linked_actions')},'enabled':bool(predictions),
                           'influence':'El ML puede priorizar una regla de fecha/importe respaldada por comprobaciones deterministas; no autoriza ni aplica cambios.'},
            'explanation':'Pendiente = falta decidir; corregido = la advertencia ya no se detecta; conservado = el dato original sigue sin corregirse.'}
