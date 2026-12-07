"""Deterministic, review-only evidence for relational recommendations and quality.

No changes to records or constraints are made by this module.
"""
from __future__ import annotations
from collections import Counter, defaultdict
import re
from datetime import datetime
from .engine import is_iso_datetime, date_interpretations, EU_GROUPED, US_GROUPED, REGIONAL_DATE, MISSING_MARKERS, month_date_iso
from .quality_v9 import cross_column_findings, semantic_text_column, annotate_findings

IDENTIFIER_HINTS = ('id', 'codigo', 'code', 'clave', 'folio', 'uuid', 'sku')

def norm(name: str) -> str:
    return re.sub(r'[^a-z0-9]', '', name.lower())

def relation_proposals(tables, max_results=50):
    """Offer only cardinality-plausible, verified evidence; user must approve all FKs."""
    proposals = []
    for parent in tables:
        for pc in parent['columns']:
            pcol = pc['name']
            pvals = [str(r[pcol]).strip() for r in parent['rows'] if r[pcol] is not None and str(r[pcol]).strip()]
            # Referenced fields must be unique, non-null and non-empty.
            if not pvals or len(pvals) != len(parent['rows']) or len(set(pvals)) != len(pvals):
                continue
            pset = set(pvals)
            parent_root=norm(parent.get('source_name',parent['name']).split('_')[-1]).rstrip('s')
            pc_norm=norm(pcol)
            # Only parent identifiers with a semantic link to the table name.
            if not any(k in pc_norm for k in IDENTIFIER_HINTS):continue
            if pc_norm not in ('id','uuid') and parent_root not in pc_norm:continue
            for child in tables:
                if child['name'] == parent['name']:
                    continue
                for cc in child['columns']:
                    ccol = cc['name']
                    if cc['type'] != pc['type'] or cc['type'] not in ('TEXT','INTEGER','REAL'):
                        continue
                    # Don't invent a relationship merely because integer ranges overlap.
                    pn, cn = norm(pcol), norm(ccol)
                    strong_name = pn == cn and parent_root in cn and any(h in pn for h in IDENTIFIER_HINTS)
                    name_related = bool(parent_root and parent_root in cn and any(h in cn for h in IDENTIFIER_HINTS)) and pc_norm in ('id','uuid')
                    if not strong_name and not name_related:
                        continue
                    vals = [(i, str(r[ccol]).strip()) for i, r in enumerate(child['rows'], 1) if r[ccol] is not None and str(r[ccol]).strip()]
                    if not vals:
                        continue
                    orphans = [i for i,v in vals if v not in pset]
                    coverage = round(100*(len(vals)-len(orphans))/len(vals), 2)
                    # Even invalid links can be suggested to inform the user about orphans.
                    proposals.append({
                        'table': child['name'], 'column': ccol,
                        'references_table': parent['name'], 'references_column': pcol,
                        'matched_rows': len(vals)-len(orphans), 'checked_rows': len(vals),
                        'coverage_pct': coverage, 'missing_count': len(orphans),
                        'missing_rows': orphans[:12], 'parent_unique': True,
                        'confidence': 'alta' if coverage == 100 and strong_name else 'revisar',
                        'reason': ('Los nombres de campo coinciden' if strong_name else 'El campo parece identificar registros de la otra tabla')
                    })
    # If multiple distinct parents match the same child field, numeric
    # overlap alone cannot select a destination. Make uncertainty explicit;
    # the user can compare and approve a manual FK deliberately.
    by_child=Counter((p['table'],p['column']) for p in proposals)
    for proposal in proposals:
        ambiguous=by_child[(proposal['table'],proposal['column'])]>1
        proposal['ambiguous']=ambiguous
        if ambiguous:
            proposal['confidence']='ambiguo'
            proposal['reason']='Hay varios destinos posibles para este campo; no se recomienda seleccionar uno automáticamente.'
    proposals.sort(key=lambda p:(p['ambiguous'],-p['coverage_pct'],p['missing_count'],p['table'],p['column']))
    return proposals[:max_results]

def relationship_diagnostics(tables, max_per_kind=15):
    """Evidence about potential links even when a FK cannot be proposed.

    This is *not* schema inference: only strongly named identifiers are examined;
    no relationships are created. If several parents qualify, do not guess.
    """
    findings=[]
    for child in tables:
        for cc in child['columns']:
            ccol=cc['name']; cn=norm(ccol)
            if not any(h in cn for h in IDENTIFIER_HINTS):
                continue
            candidates=[]
            for parent in tables:
                if parent['name']==child['name']:continue
                root=norm(parent.get('source_name',parent['name']).split('_')[-1]).rstrip('s')
                if len(root)<3:continue
                for pc in parent['columns']:
                    pn=norm(pc['name'])
                    if not any(h in pn for h in IDENTIFIER_HINTS):continue
                    # Exact column name plus meaningful table prefix, OR a
                    # generic parent 'id' referenced as <table>_id.
                    exact=pn==cn and root in pn
                    generic=pn in ('id','uuid') and cn==root+pn
                    if exact or generic:
                        candidates.append((parent,pc))
            if not candidates:continue
            if len(candidates)>1:
                findings.append(dict(table=child['name'],column=ccol,kind='relacion_ambigua',severity='info',count=len(candidates),rows=[],
                    message='Varias tablas podrían corresponder a este identificador. Revisa su origen antes de relacionarlas.'))
                continue
            parent, pc=candidates[0];pcol=pc['name']
            vals=[(i,str(r[ccol]).strip()) for i,r in enumerate(child['rows'],1) if r[ccol] is not None and str(r[ccol]).strip()]
            if not vals:continue
            parent_values=[(i,str(r[pcol]).strip()) for i,r in enumerate(parent['rows'],1) if r[pcol] is not None and str(r[pcol]).strip()]
            pset={v for _,v in parent_values}
            duplicated=[];seen=set()
            for i,v in parent_values:
                if v in seen:duplicated.append(i)
                else:seen.add(v)
            missing_parent=len(parent['rows'])-len(parent_values)
            if duplicated or missing_parent:
                findings.append(dict(table=parent['name'],column=pcol,kind='destino_relacion_no_unico',severity='warning',
                    count=len(duplicated)+missing_parent,rows=duplicated[:max_per_kind],
                    message=f'Este identificador no permite una relación segura desde {child["name"]}.{ccol}: tiene valores repetidos o vacíos. Los registros se conservarán.'))
            if cc['type']!=pc['type']:
                findings.append(dict(table=child['name'],column=ccol,kind='tipo_relacion_incompatible',severity='info',
                    count=len(vals),rows=[],message=f'El tipo de este campo no coincide con {parent["name"]}.{pcol}. No se puede crear la relación hasta revisarlos.'))
                continue
            missing=[i for i,v in vals if v not in pset]
            if missing:
                findings.append(dict(table=child['name'],column=ccol,kind='referencia_sin_destino',severity='warning',
                    count=len(missing),rows=missing[:max_per_kind],
                    message=f'Hay referencias que no existen en {parent["name"]}.{pcol}. Se conservarán, pero esa relación no puede validarse todavía.'))
    return findings

def quality_findings(tables, max_per_kind=15):
    """Full-data deterministic checks; not semantic/ML judgments."""
    findings=[]
    for t in tables:
        rows=t['rows']
        for c in t['columns']:
            name=c['name'].lower()
            values=['' if r[c['name']] is None else str(r[c['name']]).strip() for r in rows]
            # Markers are not malformed dates/numbers. They are reported as
            # potential missing values separately, pending explicit approval.
            marked=[(i,v) for i,v in enumerate(values,1) if v in MISSING_MARKERS]
            observed=[(i,v) for i,v in enumerate(values,1) if v and v not in MISSING_MARKERS]
            if marked:
                marker_counts=Counter(v for _,v in marked)
                findings.append(dict(table=t['name'],column=c['name'],kind='marcador_ausencia',severity='warning',
                    count=len(marked),rows=[i for i,_ in marked][:max_per_kind],
                    markers=dict(marker_counts),
                    message='Se encontraron marcadores que podrían representar datos no disponibles. Revisa su significado y autoriza su conversión a NULL si corresponde; por ahora se conservan como texto.'))
            # SQL NULL and genuine blanks are informative, not invalid dates.
            empty_rows=[i for i,v in enumerate(values,1) if not v]
            if empty_rows:
                findings.append(dict(table=t['name'],column=c['name'],kind='valor_vacio',severity='info',
                    count=len(empty_rows),rows=empty_rows[:max_per_kind],
                    message='Hay campos vacíos. Comprueba si son aceptables para esta columna; no se rellenarán automáticamente.'))
            if not observed:
                continue
            # Detect semantic-looking amounts whose values cannot all be
            # interpreted as simple numbers, without inventing their meaning.
            money_names=('precio','price','importe','amount','monto','costo','cost','total','saldo','balance')
            if any(x in name for x in money_names):
                ambiguous=[i for i,v in observed if re.fullmatch(r'[+-]?\d{1,3}[.,]\d{3}',v)]
                if ambiguous:
                    findings.append(dict(table=t['name'],column=c['name'],kind='separador_numerico_ambiguo',
                        severity='warning',count=len(ambiguous),rows=ambiguous[:max_per_kind],
                        message='Valores como 1.234 pueden significar mil doscientos treinta y cuatro o uno punto doscientos treinta y cuatro. Se conservaron como texto para revisión.'))
                eu=[i for i,v in observed if EU_GROUPED.fullmatch(v)]
                us=[i for i,v in observed if US_GROUPED.fullmatch(v)]
                if eu or us:
                    findings.append(dict(table=t['name'],column=c['name'],kind='numero_con_separadores_regionales',
                        severity='warning' if eu and us else 'info',count=len(eu)+len(us),rows=(eu+us)[:max_per_kind],
                        message=('Se detectaron formatos europeo y estadounidense mezclados. No se interpretarán sin revisión individual.'
                                 if eu and us else 'Hay números con separadores regionales. Se conservarán como texto salvo que apruebes una conversión específica.')))
                odd=[i for i,v in observed if not (re.fullmatch(r'[+-]?(?:\d+|\d+\.\d+|\d+,\d+)',v) or EU_GROUPED.fullmatch(v) or US_GROUPED.fullmatch(v))]
                if odd:
                    findings.append(dict(table=t['name'],column=c['name'],kind='importe_no_numerico',severity='warning',
                        count=len(odd),rows=odd[:max_per_kind],
                        message=('Hay valores que no son importes numéricos reconocibles. Se conserva el texto; revisa las filas antes de cambiar su tipo.')))
            # Full-column robust numeric outlier flag; review-only.
            if c['type'] in ('INTEGER','REAL') and not any(x in name for x in ('id','codigo','code','postal','folio','sku','clave')) and len(observed)>=20:
                nums=[]
                for idx,v in observed:
                    try:
                        x=float(v)
                        if abs(x)<1e300:nums.append((idx,x))
                    except (ValueError,OverflowError):pass
                if len(nums)>=20:
                    sorted_nums=sorted(x for _,x in nums);length=len(sorted_nums)
                    q1=sorted_nums[length//4];q3=sorted_nums[(length*3)//4]
                    med=sorted_nums[length//2];iqr=q3-q1
                    if iqr>0: low=q1-5*iqr;high=q3+5*iqr
                    else:
                        margin=30*max(1,abs(med));low=med-margin;high=med+margin
                    unusual=[idx for idx,v in nums if v<low or v>high]
                    if unusual:findings.append(dict(table=t['name'],column=c['name'],kind='valor_atipico',severity='info',count=len(unusual),rows=unusual[:max_per_kind],message='Algunos números se alejan mucho del patrón general. No significa necesariamente que estén mal.'))
            if 'email' in name or 'correo' in name or 'e_mail' in name:
                bad=[i for i,v in observed if not re.fullmatch(r'[^\s@]+@[^\s@]+\.[^\s@]+',v)]
                if bad: findings.append(dict(table=t['name'],column=c['name'],kind='formato_correo',severity='warning',count=len(bad),rows=bad[:max_per_kind],message='Algunos correos no tienen un formato habitual.'))
            if any(x in name for x in ('cantidad','quantity','units','unidades')):
                negatives=[]
                for i,v in observed:
                    try:
                        if float(v.replace(',','.'))<0: negatives.append(i)
                    except ValueError: pass
                if negatives: findings.append(dict(table=t['name'],column=c['name'],kind='valor_negativo',severity='warning',count=len(negatives),rows=negatives[:max_per_kind],message='Hay cantidades negativas; confirma si están permitidas.'))
            date_likely = any(x in name for x in ('fecha','date','nacimiento','vencimiento'))
            if date_likely:
                regional=[(i,v,date_interpretations(v)) for i,v in observed if REGIONAL_DATE.fullmatch(v)]
                if regional:
                    findings.append(dict(table=t['name'],column=c['name'],kind='fecha_regional',severity='info',
                        count=len(regional),rows=[i for i,_,_ in regional][:max_per_kind],
                        message='Hay fechas regionales. Confirma si usan día/mes/año o mes/día/año antes de convertirlas.'))
                    ambiguous=[i for i,_,interpretations in regional if len(interpretations)>1]
                    if ambiguous and not any(len(options)==1 for _,_,options in regional):
                        findings.append(dict(table=t['name'],column=c['name'],kind='fecha_ambigua',severity='warning',
                            count=len(ambiguous),rows=ambiguous[:max_per_kind],
                            message='Estas fechas se pueden interpretar de dos maneras. No se elegirá automáticamente una convención.'))
                    distinct_unambiguous={next(iter(opts)) for _,_,opts in regional if len(opts)==1}
                    if len(distinct_unambiguous)>1:
                        mixed=[i for i,_,opts in regional if len(opts)==1]
                        findings.append(dict(table=t['name'],column=c['name'],kind='fechas_regionales_mezcladas',severity='warning',
                            count=len(mixed),rows=mixed[:max_per_kind],
                            message='La columna contiene fechas inequívocas de distintas convenciones regionales. Revisa las filas individualmente.'))
                unrecognized=[]
                for i,v in observed:
                    try:
                        if is_iso_datetime(v):pass
                        elif month_date_iso(v):unrecognized.append(i)  # Conversión opcional: el formato no es ISO hasta aprobarla.
                        elif re.fullmatch(r'\d{4}-\d{2}-\d{2}',v):datetime.strptime(v,'%Y-%m-%d')
                        elif REGIONAL_DATE.fullmatch(v):
                            if not date_interpretations(v):unrecognized.append(i)
                        else:unrecognized.append(i)
                    except ValueError:unrecognized.append(i)
                if unrecognized:
                    findings.append(dict(table=t['name'],column=c['name'],kind='fecha_no_reconocida',severity='warning',
                        count=len(unrecognized),rows=unrecognized[:max_per_kind],
                        message='Algunas fechas tienen un formato no reconocido o un día inexistente.'))
            if any(x in name for x in ('codigo','code','postal','cp','zip','sku','folio')):
                padded=[i for i,v in observed if re.fullmatch(r'0\d+',v)]
                if padded:findings.append(dict(table=t['name'],column=c['name'],kind='cero_inicial',severity='info',count=len(padded),rows=padded[:max_per_kind],message='Contiene códigos con ceros iniciales; se recomienda conservarlos como texto.'))
            if semantic_text_column(c['name']) and c['type']=='TEXT':
                numeric_codes=[i for i,v in observed if re.fullmatch(r'\d+',v)]
                if numeric_codes and len(numeric_codes)==len(observed):
                    findings.append(dict(table=t['name'],column=c['name'],kind='identificador_conservado_texto',
                        severity='info',count=len(numeric_codes),rows=numeric_codes[:max_per_kind],
                        message='Este campo parece un código o identificador. Se conservó como texto para evitar la pérdida de ceros iniciales o precisión; no se modificó.'))
        # Distinct row duplicates are deterministic and must be reported with source row positions.
        seen={}; duplicate_rows=[]
        keys=[c['name'] for c in t['columns']]
        for i,r in enumerate(rows,1):
            tup=tuple(r[k] for k in keys)
            if tup in seen: duplicate_rows.append(i)
            else: seen[tup]=i
        if duplicate_rows: findings.append(dict(table=t['name'],column=None,kind='duplicado_exacto',severity='warning',count=len(duplicate_rows),rows=duplicate_rows[:max_per_kind],message='Existen filas idénticas. No se eliminará ninguna.'))
        findings.extend(cross_column_findings(t,max_per_kind=max_per_kind))
    findings.extend(relationship_diagnostics(tables,max_per_kind=max_per_kind))
    return annotate_findings(findings)

def migration_preflight(tables, schema, approvals, converted, transform_value=None, edits=None, progress=None):
    """Return actionable row-level problems before SQLite construction."""
    problems=[]
    edits=edits or []
    override={(e['table'],e['column'],e['row']):e['value'] for e in edits}
    by_name={t['name']:t for t in tables}
    prepared={}
    total=sum(len(t['rows']) for t in tables)
    visited=0
    if progress:progress('preflight',0,total)
    for spec in schema['tables']:
        table=by_name[spec['name']]
        all_rows=[]
        for idx,original in enumerate(table['rows'],1):
            if progress and visited % 512==0:progress('preflight',visited,total)
            visited+=1
            row={}
            for col in spec['columns']:
                key=col['name']; raw=original[key]
                # Shared resolver prevents preview/preflight/generation drift.
                from .engine import resolve_cell
                raw,_=resolve_cell(raw,spec['name'],key,approvals,override.get((spec['name'],key,idx)))
                try: value=converted(raw,col['type'])
                except ValueError:
                    problems.append(dict(table=spec['name'],column=key,kind='tipo_invalido',rows=[idx],message=f'La fila {idx} no se puede convertir al tipo {col["type"]}.'))
                    value=None
                if value is None and not col['nullable']:
                    problems.append(dict(table=spec['name'],column=key,kind='obligatorio',rows=[idx],message=f'La fila {idx} tiene vacío un campo obligatorio.'))
                row[key]=value
            all_rows.append(row)
        prepared[spec['name']]=all_rows
        for col in spec['columns']:
            key=col['name']
            if col['unique'] or spec['primary_key']==key:
                seen={}
                for idx,row in enumerate(all_rows,1):
                    value=row[key]
                    if value is None:
                        if spec['primary_key']==key:
                            problems.append(dict(table=spec['name'],column=key,kind='clave_vacia',rows=[idx],message=f'La clave principal está vacía en la fila {idx}.'))
                        continue
                    if value in seen:
                        problems.append(dict(table=spec['name'],column=key,kind='clave_duplicada',rows=[seen[value],idx],message=f'El valor de la clave se repite en las filas {seen[value]} y {idx}.'))
                    else:seen[value]=idx
    if progress:progress('preflight',visited,total)
    for fk in schema['foreign_keys']:
        source=prepared.get(fk['table'],[])
        parent={r[fk['references_column']] for r in prepared.get(fk['references_table'],[]) }
        orphan=[i for i,r in enumerate(source,1) if r[fk['column']] is not None and r[fk['column']] not in parent]
        if orphan:problems.append(dict(table=fk['table'],column=fk['column'],kind='referencia_inexistente',rows=orphan[:20],count=len(orphan),message=f'{len(orphan)} registro(s) hacen referencia a una fila inexistente en {fk["references_table"]}. Ejemplos: {", ".join(map(str,orphan[:8]))}.'))
    return problems[:100]
