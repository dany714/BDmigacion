"""Bounded, review-first CSV/XLSX to SQLite engine. No external DB connections."""
from __future__ import annotations
import csv, io, json, math, re, hashlib, sqlite3, unicodedata, zipfile
from collections import Counter
from functools import lru_cache
from decimal import Decimal, InvalidOperation
from datetime import datetime, timezone
from pathlib import Path
from rapidfuzz.fuzz import ratio

MAX_ROWS = int(__import__("os").getenv("MAX_ROWS", "100000"))
MAX_COLUMNS = 120
MAX_CELLS = int(__import__("os").getenv("MAX_CELLS", "5000000"))

class MigrationError(ValueError): pass

def safe_identifier(raw: str, taken: set[str] | None = None) -> str:
    name = re.sub(r'[^a-zA-Z0-9_]+', '_', unicodedata.normalize('NFKD', str(raw)).encode('ascii','ignore').decode()).strip('_').lower()
    if not name or name[0].isdigit(): name = 'col_' + name
    if name.startswith('sqlite_'): name = 'field_' + name
    name = name[:60]
    if taken is None: return name
    base, n = name, 2
    while name in taken:
        name = f'{base[:52]}_{n}'; n += 1
    taken.add(name)
    return name

def quote(value):
    return '"' + value.replace('"','""') + '"'

def parse_csv(content: bytes):
    if b'\x00' in content: raise MigrationError('El CSV contiene bytes nulos.')
    decoded = None
    for encoding in ('utf-8-sig','utf-8','cp1252','latin1'):
        try: decoded=content.decode(encoding); break
        except UnicodeDecodeError: pass
    if decoded is None: raise MigrationError('Codificación CSV no reconocida.')
    if not decoded.strip(): raise MigrationError('Archivo vacío.')
    sample=decoded[:8192]
    try: dialect=csv.Sniffer().sniff(sample, delimiters=',;\t|'); delimiter=dialect.delimiter
    except csv.Error: delimiter=','
    reader=csv.reader(io.StringIO(decoded,newline=''),delimiter=delimiter,strict=True)
    try: headings=next(reader)
    except StopIteration: raise MigrationError('Sin encabezados.')
    if not headings or len(headings)>MAX_COLUMNS: raise MigrationError('Cantidad de columnas no permitida.')
    if any(not str(h).strip() for h in headings): raise MigrationError('Hay encabezados vacíos: revise el archivo.')
    rows=[]
    try:
        for r in reader:
            if not r: continue
            if len(r)!=len(headings): raise MigrationError(f'Fila {reader.line_num} con {len(r)} campos; se esperaban {len(headings)}.')
            rows.append(r)
            if len(rows)>MAX_ROWS or len(rows)*len(headings)>MAX_CELLS: raise MigrationError('Límite de filas o celdas excedido.')
    except csv.Error as e: raise MigrationError(f'CSV malformado: {e}')
    return [(headings, rows, {'encoding':encoding,'delimiter':delimiter})]

def parse_excel(content: bytes):
    from openpyxl import load_workbook
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            for item in archive.infolist():
                if item.file_size>80_000_000: raise MigrationError('Excel descomprimido demasiado grande.')
            if sum(i.file_size for i in archive.infolist())>100_000_000: raise MigrationError('Excel supera límite de descompresión.')
        workbook=load_workbook(io.BytesIO(content),read_only=True,data_only=True,keep_links=False)
    except (zipfile.BadZipFile, ValueError, KeyError, OSError) as e: raise MigrationError('XLSX inválido o dañado.') from e
    result=[]; total=0
    try:
        for ws in workbook:
            iterator=ws.iter_rows(values_only=True)
            head=next(iterator,None)
            if head is None: continue
            heads=['' if h is None else str(h) for h in head]
            if not heads or len(heads)>MAX_COLUMNS or any(not h.strip() for h in heads): raise MigrationError(f'Encabezados inválidos en hoja {ws.title}.')
            rows=[]
            for values in iterator:
                if all(v is None for v in values): continue
                if len(values)>len(heads) and any(x is not None for x in values[len(heads):]): raise MigrationError('Excel tiene valores fuera de los encabezados.')
                rows.append(['' if v is None else (v.isoformat() if isinstance(v,(datetime,)) else str(v)) for v in values[:len(heads)]] + ['']*max(0,len(heads)-len(values)))
                total+=1
                if total>MAX_ROWS or total*len(heads)>MAX_CELLS: raise MigrationError('Límite de filas o celdas excedido.')
            result.append((heads,rows,{'sheet':ws.title}))
    finally: workbook.close()
    if not result: raise MigrationError('No hay hojas tabulares.')
    return result

# Timestamp validation is shared by inference, quality checks and SQLite
# conversion. SQLite stores date/time values as TEXT; no timezone or precision
# conversions are performed implicitly.
ISO_TIMESTAMP = re.compile(
    r"\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}"
    r"(?::\d{2}(?:\.\d{1,9})?)?"
    r"(?:Z|[+-]\d{2}:\d{2})?"
)

def is_iso_datetime(value: str) -> bool:
    if not ISO_TIMESTAMP.fullmatch(value):
        return False
    try:
        datetime.fromisoformat(value.replace('Z', '+00:00'))
        return True
    except ValueError:
        return False

def infer_type(values):
    observed=[str(x).strip() for x in values if str(x).strip()]
    if not observed: return 'TEXT'
    # Numeric-looking codes may depend on leading zeroes; never coerce them.
    if any(re.fullmatch(r'[+-]?0\d+',v) for v in observed):return 'TEXT'
    def integer(s): return bool(re.fullmatch(r'[+-]?\d+',s)) and not (len(s)>1 and s[0]=='0')
    # SQLite INTEGER is signed 64-bit. A larger integer must stay TEXT;
    # treating it as REAL would silently round long identifiers/amounts.
    if all(integer(v) for v in observed):
        fits=all(len(v.lstrip('+-'))<=19 and -(2**63)<=int(v)<2**63 for v in observed)
        return 'INTEGER' if fits else 'TEXT'
    if all(re.fullmatch(r'[+-]?(?:\d+\.\d+|\d+)',v) for v in observed):
        def safe_real(v):
            significant=len(v.lstrip('+-').replace('.','').lstrip('0').rstrip('0'))
            try:return significant<=15 and math.isfinite(float(v))
            except (ValueError,OverflowError):return False
        return 'REAL' if all(safe_real(v) for v in observed) else 'TEXT'
    if all(is_iso_datetime(v) for v in observed):
        return 'DATETIME'
    if all(re.fullmatch(r'\d{4}-\d{2}-\d{2}',v) for v in observed):
        try:
            for v in observed: datetime.strptime(v,'%Y-%m-%d')
            return 'DATE'
        except ValueError: pass
    return 'TEXT'

def make_tables(parsed, stem, used):
    tables=[]
    for idx,(headings,rows,meta) in enumerate(parsed):
        source_name=stem+'_'+meta['sheet']+(('_bloque'+str(meta['block_index'])) if meta.get('block_index') else '') if 'sheet' in meta else stem
        # Prefer readable sheet names for Excel, disambiguating collisions across files.
        base=(meta['sheet']+'_'+str(meta['block_index'])) if meta.get('block_index') else (meta['sheet'] if 'sheet' in meta else stem)
        if meta.get('table_name'):
            base=meta['table_name']
            proposed=safe_identifier(base)
            if proposed in used: raise MigrationError(f'El nombre de tabla «{base}» ya está asignado. Elige otro nombre.')
        name=safe_identifier(base,used)
        colnames=set(['__source_row'])
        from .quality_v9 import semantic_text_column
        def safe_column_type(header,index):
            values=[str(row[index]).strip() for row in rows if str(row[index]).strip()]
            financial=any(x in header.lower() for x in ('precio','price','importe','amount','monto','cost','costo','saldo','balance','total'))
            # 1.234 / 1,234 could mean a decimal or a thousands group.
            # Keep the original representation; let a user decide.
            if financial and any(re.fullmatch(r'[+-]?\d{1,3}[.,]\d{3}',v) for v in values):
                return 'TEXT'
            if semantic_text_column(header): return 'TEXT'
            inferred=infer_type(values)
            # High-precision financial numbers, including cached Excel formula
            # results, must not silently become IEEE-754 REAL values.  Preserve
            # their exact decimal representation as validated SQLite TEXT.
            if financial and inferred=='TEXT' and values and all(re.fullmatch(r'[+-]?(?:\d+|\d+\.\d+)',v) for v in values):
                if any(len(v.lstrip('+-').replace('.','').lstrip('0').rstrip('0'))>15 for v in values):
                    return 'DECIMAL_TEXT'
            return inferred
        sources=meta.get('original_headers',headings)
        columns=[{'source':sources[i], 'name':safe_identifier(h,colnames),'type':safe_column_type(h,i)}
                 for i,h in enumerate(headings)]
        data=[dict(zip([c['name'] for c in columns],r)) for r in rows]
        tables.append({'name':name,'source_name':source_name,'columns':columns,'rows':data,'source_count':len(rows),'source_metadata':meta})
    return tables

def profile(table):
    cols=table['columns']; rows=table['rows']; result=[]
    for c in cols:
        vals=[r[c['name']] for r in rows]; non=[v for v in vals if str(v).strip()]
        result.append({'name':c['name'],'source':c['source'],'type':c['type'],'nulls':len(vals)-len(non),'distinct':len(set(non)),
                       'possible_key':bool(non) and len(non)==len(vals) and len(set(non))==len(non)})
    tuples=[tuple(row[c['name']] for c in cols) for row in rows]
    duplicates=len(tuples)-len(set(tuples))
    return {'table':table['name'],'rows':len(rows),'columns':result,'exact_duplicates':duplicates,'potential_duplicate_pairs':similar_pairs(table), 'anomalies':anomaly_rows(table)}

def evenly_sample(rows, limit):
    """Spread a bounded sample across the whole table (not the first N rows)."""
    if len(rows)<=limit:return list(enumerate(rows,1))
    positions=sorted(set(int(i*(len(rows)-1)/(limit-1)) for i in range(limit)))
    return [(i+1,rows[i]) for i in positions]

def similar_pairs(table):
    rows=table['rows']
    preferred=[c['name'] for c in table['columns'] if c['type']=='TEXT' and any(x in c['name'].lower() for x in ('nombre','name','razon_social','empresa'))]
    alternative=[c['name'] for c in table['columns'] if c['type']=='TEXT' and any(x in c['name'].lower() for x in ('email','correo','telefono','phone'))]
    cols=preferred or alternative
    if not cols:return []
    sample=evenly_sample(rows,min(3000,len(rows)))
    buckets={};candidates=[]
    for idx,row in sample:
        value=' '.join(str(row[c]).strip().casefold() for c in cols)[:200]
        if len(value)<4:continue
        key=(value[:2],len(value)//8)
        digits=re.findall(r'\d+',value)
        for prev_idx,prev,prev_digits in buckets.get(key,[])[-70:]:
            # Codes embedded in names are strong evidence these are distinct records.
            if digits and prev_digits and digits!=prev_digits:continue
            similarity=ratio(prev,value)
            if similarity>=90:
                candidates.append({'row_a':prev_idx,'row_b':idx,'score':round(similarity,1)})
                if len(candidates)>=40:return candidates
        buckets.setdefault(key,[]).append((idx,value,digits))
    return candidates

def anomaly_rows(table):
    cols=[c for c in table['columns'] if c['type'] in ('INTEGER','REAL') and not any(x in c['name'].lower() for x in ('_id','codigo','code','postal','folio','sku'))]
    if len(table['rows'])<12 or not cols:return []
    import numpy as np
    from sklearn.ensemble import IsolationForest
    sample=evenly_sample(table['rows'], min(3000,len(table['rows'])))
    data=[]
    for _,row in sample:
        try:data.append([float(row[c['name']]) if row[c['name']] else 0.0 for c in cols])
        except (OverflowError,ValueError):return []
    X=np.asarray(data)
    if not np.isfinite(X).all():return []
    labels=IsolationForest(random_state=42,n_estimators=60,contamination=0.03).fit_predict(X)
    return [sample[i][0] for i,tag in enumerate(labels) if tag==-1][:40]

# Strict regional formats are *never* inferred as numeric columns or
# silently converted. A reviewer may approve one narrowly scoped rule.
EU_GROUPED = re.compile(r'[+-]?\d{1,3}(?:\.\d{3})+,\d+')
US_GROUPED = re.compile(r'[+-]?\d{1,3}(?:,\d{3})+\.\d+')
REGIONAL_DATE = re.compile(r'\d{1,2}[/.-]\d{1,2}[/.-]\d{4}')
# DD-Mon-AAAA con meses explícitos en español o inglés, sin depender del
# idioma ni de las opciones regionales del servidor. La validez se comprueba.
MONTH_DATE = re.compile(r'(\d{1,2})[-/.]([A-Za-zÁÉÍÓÚÜÑáéíóúüñ]{3,10})[-/.](\d{4})', re.I)
MONTH_NUMBERS = {name.lower():month for month,name in enumerate(
    ('Jan','Feb','Mar','Apr','May','Jun','Jul','Aug','Sep','Oct','Nov','Dec'),1)}
MONTH_NUMBERS.update({name:month for month, alternatives in enumerate((
    ('ene','enero','january'), ('feb','febrero','february'),
    ('mar','marzo','march'), ('abr','abril','apr'), ('may','mayo'),
    ('jun','junio','june'), ('jul','julio','july'), ('ago','agosto','aug'),
    ('sep','sept','septiembre','set','setiembre','september'),
    ('oct','octubre','october'), ('nov','noviembre','november'),
    ('dic','diciembre','dec','december')),1) for name in alternatives})
MONTH_NUMBERS.update({'april':4,'august':8,'january':1,'july':7,'may':5,'october':10,'november':11,'march':3,'june':6})

def month_date_iso(raw):
    """Normalize a valid, unambiguous DD-Mon-YYYY date; otherwise None."""
    value=str(raw).strip()
    match=MONTH_DATE.fullmatch(value)
    if not match:return None
    day,month,year=match.groups()
    number=MONTH_NUMBERS.get(month.lower())
    if not number:return None
    try:return datetime(int(year),number,int(day)).strftime('%Y-%m-%d')
    except ValueError:return None

NUMERIC_SIMPLE = re.compile(r'[+-]?(?:\d+|\d+\.\d+)')


def date_interpretations(raw):
    """Return plausible DMY and MDY variants, without selecting one."""
    value=str(raw).strip()
    if not REGIONAL_DATE.fullmatch(value):return set()
    first,second,year=map(int,re.split(r'[/.-]',value))
    found=set()
    for label,month,day in (('dmy',second,first),('mdy',first,second)):
        try:datetime(year,month,day);found.add(label)
        except ValueError:pass
    return found


# Explicit, opt-in interpretation of *exact* source markers. These are only
# candidates: no value is coerced unless the user approves the rule.
MISSING_MARKERS = frozenset(('\\N', 'N/A', 'n/a', 'NA', 'NULL', 'null', '(null)', '#N/A', 'NULO', 'SIN DATO', 'NO DISPONIBLE'))

def missing_rule_id(table: str, column: str, marker: str) -> str:
    return f'null_marker:{table}:{column}:{marker.encode("utf-8").hex()}'

def missing_marker_in_rule(identifier: str, table: str, column: str):
    prefix=f'null_marker:{table}:{column}:'
    if not identifier.startswith(prefix): return None
    try: return bytes.fromhex(identifier[len(prefix):]).decode('utf-8')
    except (ValueError,UnicodeDecodeError): return None

@lru_cache(maxsize=4096)
def _missing_markers_for_rules(table, column, rule_ids):
    # The rule list is immutable within each request. Cache by the *complete*
    # rule set so decisions from other sessions cannot influence this one.
    return frozenset(marker for identifier in rule_ids
        if (marker:=missing_marker_in_rule(identifier,table,column)) is not None)


def approved_missing_markers(table, column, approvals):
    return _missing_markers_for_rules(table,column,tuple(approvals))

def transform_value(raw, table, column, approvals):
    if raw is None: return None
    value=str(raw)
    if value.strip() in approved_missing_markers(table,column,approvals):return None
    if f'trim:{table}:{column}' in approvals:value=value.strip()
    if f'decimal_comma:{table}:{column}' in approvals and re.fullmatch(r'[+-]?\d+,\d+',value):value=value.replace(',','.')
    if f'number_eu_grouped:{table}:{column}' in approvals and EU_GROUPED.fullmatch(value):
        value=value.replace('.','').replace(',','.')
    if f'number_us_grouped:{table}:{column}' in approvals and US_GROUPED.fullmatch(value):
        value=value.replace(',','')
    if f'date_month_name:{table}:{column}' in approvals:
        normalized=month_date_iso(value)
        if normalized is not None:value=normalized
    if f'date_dmy:{table}:{column}' in approvals and re.fullmatch(r'\d{1,2}[/.-]\d{1,2}[/.-]\d{4}',value):
        day,month,year=map(int,re.split(r'[/.-]',value))
        try:value=datetime(year,month,day).strftime('%Y-%m-%d')
        except ValueError:raise MigrationError(f'Fecha inválida en {table}.{column}.')
    if f'date_mdy:{table}:{column}' in approvals and REGIONAL_DATE.fullmatch(value):
        month,day,year=map(int,re.split(r'[/.-]',value))
        try:value=datetime(year,month,day).strftime('%Y-%m-%d')
        except ValueError:raise MigrationError(f'Fecha inválida en {table}.{column}.')
    return value

def resolve_cell(raw, table, column, approvals, manual_value=None):
    """Single source of truth used by previews, preflight, SQLite and auditing.

    A saved value identical to the original or to the automatic outcome is a
    no-op, never an override that silently cancels an approved correction.
    A genuinely different manual value has explicit precedence.
    """
    original = str(raw)
    # No need to run the transformation pass twice for every non-edited cell.
    # Still distinguish an unchanged manual value from an actual override.
    if manual_value is not None:
        automatic = transform_value(original, table, column, approvals)
        if str(manual_value) != original and str(manual_value) != automatic:
            return str(manual_value), [('manual_edit', original, str(manual_value))]
    current = original
    operations = []
    for action in ('trim', 'decimal_comma', 'number_eu_grouped', 'number_us_grouped', 'date_dmy', 'date_mdy', 'date_month_name'):
        rule_id = f'{action}:{table}:{column}'
        if rule_id in approvals:
            updated = transform_value(current, table, column, [rule_id])
            if updated != current:
                operations.append((action, current, updated))
            current = updated
    if current is not None:
        # Null markers are applied after text normalization to ensure previews,
        # simulation, SQLite and the audit resolve the same effective cell.
        for marker in sorted(approved_missing_markers(table,column,approvals)):
            if current.strip() == marker:
                operations.append(('null_marker',current,None))
                return None,operations
    return current, operations

def suggestions(tables, semantic_hints=None):
    """Optional, user-approved rules; validated ML labels can expose additional candidates.

    Never use a prediction as a value conversion. Every proposed transform is
    narrowly checked and the user must explicitly authorize it.
    """
    semantic_hints=semantic_hints or {}
    out=[]
    for t in tables:
        for c in t['columns']:
            name=c['name']; values=[str(r[name]) for r in t['rows']]
            semantic=semantic_hints.get((t['name'],name))
            if any(v and v!=v.strip() for v in values):
                example=next(v for v in values if v and v!=v.strip())
                out.append({'id':f'trim:{t["name"]}:{name}','table':t['name'],'column':name,'action':'trim','reason':'Quitar espacios al inicio y al final de los valores (solo con tu aprobación).','example_original':example,'example_proposed':example.strip()})
            obs=[v.strip() for v in values if v.strip()]
            # One explicit approval per (table, column, marker). Preserve the
            # original spelling and the original CSV/XLSX unchanged.
            missing_counts=Counter(v for v in obs if v in MISSING_MARKERS)
            if missing_counts:
                other=[v for v in obs if v not in MISSING_MARKERS]
                inferred=infer_type(other) if other else 'TEXT'
                for marker,count in sorted(missing_counts.items(),key=lambda item:(-item[1],item[0])):
                    out.append({'id':missing_rule_id(t['name'],name,marker),
                        'table':t['name'],'column':name,'action':'null_marker','marker':marker,
                        'affected_rows':count,'suggested_type':inferred,
                        'reason':f'Hay {count} apariciones de «{marker}» que podrían indicar información no disponible. Puedes convertirlas en NULL en esta columna, previa revisión y autorización; no se inventará ningún valor.',
                        'example_original':marker,'example_proposed':'NULL (sin dato)'})
            if not obs:continue
            obs=[v for v in obs if v not in MISSING_MARKERS]
            numeric_comma=[v for v in obs if re.fullmatch(r'[+-]?\d+,\d+',v) and not re.fullmatch(r'[+-]?\d{1,3},\d{3}',v)]
            valid_number=all(re.fullmatch(r'[+-]?(?:\d+|\d+\.\d+|\d+,\d+)',v) for v in obs)
            if numeric_comma and (valid_number or any(h in name.lower() for h in ('precio','price','importe','amount','monto','costo','cost','total','saldo','balance'))):
                ex=numeric_comma[0]
                out.append({'id':f'decimal_comma:{t["name"]}:{name}','table':t['name'],'column':name,'action':'decimal_comma','reason':'Interpretar las comas como separador decimal (por ejemplo, 12,50 → 12.50). Revisa que no representen miles.','example_original':ex,'example_proposed':ex.replace(',','.')})
            is_money=any(h in name.lower() for h in ('precio','price','importe','amount','monto','costo','cost','total','saldo','balance'))
            model_money=(not is_money and semantic=='amount')
            is_money=is_money or model_money
            eu=[v for v in obs if EU_GROUPED.fullmatch(v)]
            us=[v for v in obs if US_GROUPED.fullmatch(v)]
            if is_money and not (eu and us):
                for action,candidates,description,proposal in (
                    ('number_eu_grouped',eu,'Convertir miles con punto y decimales con coma (1.234,56 → 1234.56), solo para valores con agrupación válida. Confirma el formato de origen.',lambda x:x.replace('.','').replace(',','.')),
                    ('number_us_grouped',us,'Convertir miles con coma y decimales con punto (1,234.56 → 1234.56), solo para valores con agrupación válida. Confirma el formato de origen.',lambda x:x.replace(',','')),
                ):
                    if candidates:
                        ex=candidates[0]
                        out.append({'id':f'{action}:{t["name"]}:{name}','table':t['name'],'column':name,
                                    'action':action,'reason':description,'example_original':ex,'example_proposed':proposal(ex),
                                    'model_assisted':model_money})
            # Solo si la columna tiene un patrón de fecha inequívoco por nombre
            # o contiene mayoritariamente valores con mes en letras. La regla
            # actúa únicamente sobre coincidencias válidas y permite inspección
            # y aprobación antes de modificar cualquier salida.
            month_pairs=[(v,month_date_iso(v)) for v in obs if MONTH_DATE.fullmatch(v)]
            month_valid=[(v,iso) for v,iso in month_pairs if iso]
            relevant_name=any(k in name.lower() for k in ('date','fecha','nacimiento','vencimiento'))
            common_pattern=len(month_valid)*10>=len(obs)*9
            model_date=not relevant_name and not common_pattern and semantic=='date'
            if month_valid and (relevant_name or common_pattern or model_date):
                example, proposed=month_valid[0]
                out.append({'id':f'date_month_name:{t["name"]}:{name}',
                    'table':t['name'],'column':name,'action':'date_month_name',
                    'affected_rows':len(month_valid),
                    'reason':('Normalizar fechas inequívocas DÍA-MES(en letras)-AÑO '
                              'a AAAA-MM-DD. Los valores ausentes o no válidos permanecen igual '
                              'y seguirán sujetos a revisión. No se infiere información.'),
                    'example_original':example,'example_proposed':proposed,
                    'model_assisted':model_date})
            regional=[v for v in obs if REGIONAL_DATE.fullmatch(v)]
            all_dates=all(REGIONAL_DATE.fullmatch(v) or re.fullmatch(r'\d{4}-\d{2}-\d{2}',v) for v in obs)
            if regional and all_dates:
                choices=[date_interpretations(v) for v in regional]
                only_dmy=all('dmy' in choice for choice in choices) and any('mdy' not in choice for choice in choices)
                only_mdy=all('mdy' in choice for choice in choices) and any('dmy' not in choice for choice in choices)
                if only_dmy or only_mdy:
                    action='date_dmy' if only_dmy else 'date_mdy'
                    ex=regional[0]
                    first,second,year=map(int,re.split(r'[/.-]',ex))
                    month,day=(second,first) if only_dmy else (first,second)
                    out.append({'id':f'{action}:{t["name"]}:{name}','table':t['name'],'column':name,'action':action,
                                'reason':('Convertir fechas DÍA/MES/AÑO a AAAA-MM-DD.' if only_dmy else 'Convertir fechas MES/DÍA/AÑO a AAAA-MM-DD.')+' Confirma que todas las fechas usan esta convención antes de aprobar.',
                                'example_original':ex,'example_proposed':f'{year:04d}-{month:02d}-{day:02d}'})
    return out

def apply_approved(tables, approvals):
    changed=0; audit=[]
    for t in tables:
        for col in t['columns']:
            sid=f"trim:{t['name']}:{col['name']}"
            if sid not in approvals: continue
            count=0
            for row in t['rows']:
                v=row[col['name']]; nv=v.strip()
                if nv!=v: row[col['name']]=nv; count+=1
            if count: audit.append({'operation':'trim','table':t['name'],'column':col['name'],'affected_rows':count}); changed+=count
    return changed,audit

def default_schema(tables):
    return {'tables':[{'name':t['name'],'columns':[{'name':c['name'],'type':c['type'],'nullable':True,'unique':False} for c in t['columns']], 'primary_key':'__source_row'} for t in tables], 'foreign_keys':[]}

def normalized_schema(schema):
    """Actual SQLite constraints: a chosen PK is always required and unique.

    Keep the remaining declared options exactly as the user selected them.
    """
    import copy
    output=copy.deepcopy(schema)
    for table in output.get('tables',[]):
        for col in table.get('columns',[]):
            if col.get('name')==table.get('primary_key'):
                col['nullable']=False
                col['unique']=True
    return output

def validate_schema(schema,tables):
    if not isinstance(schema,dict) or not isinstance(schema.get('tables'),list) or not isinstance(schema.get('foreign_keys'),list): raise MigrationError('Esquema inválido.')
    originals={t['name']:t for t in tables}; names=set(); fields={}
    if len(schema['tables'])!=len(originals): raise MigrationError('No se pueden eliminar tablas del origen.')
    for t in schema['tables']:
        name=t.get('name')
        if name not in originals or name in names: raise MigrationError('Nombres de tablas no corresponden al origen.')
        names.add(name)
        expected={c['name'] for c in originals[name]['columns']}
        cols=t.get('columns',[])
        found={c.get('name') for c in cols}
        if found!=expected or len(cols)!=len(expected): raise MigrationError('No se permite perder, añadir ni renombrar columnas sin mapeo.')
        for c in cols:
            if c['type'] not in ('TEXT','INTEGER','REAL','DATE','DATETIME','DECIMAL_TEXT'): raise MigrationError('Tipo de columna inválido.')
            if not isinstance(c.get('nullable'),bool) or not isinstance(c.get('unique'),bool): raise MigrationError('Restricción inválida.')
        if t.get('primary_key') not in (['__source_row']+list(expected)): raise MigrationError('PK inválida.')
        fields[name]={c['name']:c for c in cols}
    for fk in schema['foreign_keys']:
        if fk.get('table') not in fields or fk.get('references_table') not in fields: raise MigrationError('Tabla de clave foránea inválida.')
        if fk.get('column') not in fields[fk['table']] or fk.get('references_column') not in fields[fk['references_table']]: raise MigrationError('Columna FK inválida.')
        if fields[fk['table']][fk['column']]['type']!=fields[fk['references_table']][fk['references_column']]['type']:raise MigrationError('Los campos relacionados deben tener el mismo tipo de datos.')
        ref_table=next(t for t in schema['tables'] if t['name']==fk['references_table'])
        ref_col=fields[fk['references_table']][fk['references_column']]
        if fk['references_column']!=ref_table['primary_key'] and not ref_col['unique']: raise MigrationError('Destino FK debe ser PK o UNIQUE.')
    return True

def converted(value, dtype):
    if value is None or str(value).strip()=='': return None
    v=str(value)
    try:
        if dtype=='INTEGER':
            if not re.fullmatch(r'[+-]?\d+',v): raise ValueError()
            if len(v.lstrip('+-'))>1 and v.lstrip('+-').startswith('0'):raise ValueError()
            number=int(v)
            if not -(2**63)<=number<2**63: raise ValueError()
            return number
        if dtype=='REAL':
            if not re.fullmatch(r'[+-]?(?:\d+\.\d+|\d+)',v): raise ValueError()
            f=float(v)
            significant=len(v.lstrip('+-').replace('.','').lstrip('0').rstrip('0'))
            if not math.isfinite(f) or significant>15: raise ValueError()
            return f
        if dtype=='DECIMAL_TEXT':
            if not re.fullmatch(r'[+-]?(?:\d+|\d+\.\d+)',v):raise ValueError()
            if not Decimal(v).is_finite():raise ValueError()
            return v
        if dtype=='DATE':
            datetime.strptime(v,'%Y-%m-%d'); return v
        if dtype=='DATETIME':
            if not is_iso_datetime(v): raise ValueError()
            return v
        return v
    except (ValueError,OverflowError): raise MigrationError(f'Valor incompatible con tipo {dtype}.')

def generate(db_path:Path,tables,schema,approvals,edits=None,progress=None):
    """Create SQLite atomically and verify the changes described in the audit.

    Only effective changes are counted. Source table dictionaries are read-only.
    No raw or corrected cell values are written into the audit/log files.
    """
    from collections import defaultdict
    validate_schema(schema,tables)
    working=tables
    edits=edits or []
    override={(e['table'],e['column'],e['row']):e['value'] for e in edits}
    recorded=defaultdict(lambda: {'affected_rows':0,'sample_rows':[]})
    changed_cells=0
    overridden_counts=defaultdict(int)
    expected_changes=defaultdict(dict)
    marker_counts=defaultdict(int)
    approved_rules=[]
    db_path.unlink(missing_ok=True)
    con=sqlite3.connect(str(db_path)); con.execute('PRAGMA foreign_keys=ON')
    try:
        con.execute('BEGIN')
        con.execute('PRAGMA defer_foreign_keys=ON')
        source_by_name={t['name']:t for t in working}
        for spec in schema['tables']:
            defs=['"__source_row" INTEGER NOT NULL UNIQUE']
            for c in spec['columns']:
                kind='TEXT' if c['type'] in ('DATE','DATETIME','DECIMAL_TEXT') else c['type']
                defs.append(f'{quote(c["name"])} {kind}'+(' NOT NULL' if (not c['nullable'] or c['name']==spec['primary_key']) else '')+(' UNIQUE' if c['unique'] else '')+(f' CHECK ({quote(c["name"])} GLOB "????-??-??")' if c['type']=='DATE' else ''))
            defs.append(f'PRIMARY KEY ({quote(spec["primary_key"])})')
            for fk in schema['foreign_keys']:
                if fk['table']==spec['name']:
                    defs.append(f'FOREIGN KEY ({quote(fk["column"])}) REFERENCES {quote(fk["references_table"])} ({quote(fk["references_column"])})')
            con.execute(f'CREATE TABLE {quote(spec["name"])} ({", ".join(defs)})')
        total_rows=sum(len(t['rows']) for t in working)
        completed_rows=0
        if progress:progress('writing_sqlite',completed_rows,total_rows)
        for spec in schema['tables']:
            cols=spec['columns']; keys=[c['name'] for c in cols]; qcols=['__source_row']+keys
            query=f'INSERT INTO {quote(spec["name"])} ({", ".join(quote(c) for c in qcols)}) VALUES ({", ".join("?" for _ in qcols)})'
            for idx,record in enumerate(source_by_name[spec['name']]['rows'],1):
                if progress and completed_rows % 256 == 0:
                    progress('writing_sqlite',completed_rows,total_rows)
                try:
                    args=[idx]
                    for k,c in zip(keys,cols):
                        original=record[k]
                        manually=override.get((spec['name'],k,idx))
                        raw,operations=resolve_cell(original,spec['name'],k,approvals,manually)
                        if operations and operations[0][0]=='manual_edit':
                            for rule_id in approvals:
                                action=rule_id.split(':',1)[0]
                                if action not in ('trim','decimal_comma','number_eu_grouped','number_us_grouped','date_dmy','date_mdy','null_marker'):
                                    continue
                                if (rule_id.startswith(f'{action}:{spec["name"]}:{k}:') if action=='null_marker' else rule_id==f'{action}:{spec["name"]}:{k}'):
                                    if transform_value(str(original),spec['name'],k,[rule_id])!=str(original):
                                        overridden_counts[(rule_id,spec['name'],k)]+=1
                        typed=converted(raw,c['type'])
                        args.append(typed)
                        if raw!=str(original):
                            changed_cells+=1
                            expected_changes[(spec['name'],k)][idx]=typed
                        for action,before,after in operations:
                            item=recorded[(action,spec['name'],k)]
                            item['affected_rows']+=1
                            if len(item['sample_rows'])<12:item['sample_rows'].append(idx)
                            if action=='null_marker':marker_counts[(spec['name'],k,str(before).strip())]+=1
                    con.execute(query,args)
                    completed_rows+=1
                except (MigrationError,sqlite3.IntegrityError) as e:
                    raise MigrationError(f'Tabla {spec["name"]}, fila {idx}: {str(e)}') from e
        if progress:progress('verifying_sqlite',completed_rows,total_rows)
        fk_errors=con.execute('PRAGMA foreign_key_check').fetchall()
        if fk_errors: raise MigrationError(f'Integridad referencial falló ({len(fk_errors)} errores).')
        # Check *against the database*, not just an in-memory count, before
        # claiming that a transformation was executed successfully.
        verified=0
        for (table,column),wanted in expected_changes.items():
            query=f'SELECT "__source_row", {quote(column)} FROM {quote(table)} ORDER BY "__source_row"'
            for row_number,stored in con.execute(query):
                if row_number in wanted:
                    if stored!=wanted[row_number]:
                        raise MigrationError(f'La verificación del cambio falló en {table}.{column}, fila {row_number}.')
                    verified+=1
        if verified!=changed_cells:raise MigrationError('No se verificaron todos los cambios en SQLite.')
        if progress:progress('verifying_sqlite',completed_rows,total_rows)
        con.commit()
        if con.execute('PRAGMA integrity_check').fetchone()[0]!='ok': raise MigrationError('SQLite integrity_check falló.')
        counts={s['name']:con.execute(f'SELECT COUNT(*) FROM {quote(s["name"])}').fetchone()[0] for s in schema['tables']}
        for t in working:
            if counts[t['name']]!=t['source_count']: raise MigrationError('Conteo de filas no coincide.')
        audit=[{'operation':action,'table':table,'column':column,'affected_rows':info['affected_rows'],'sample_rows':info['sample_rows']}
               for (action,table,column),info in sorted(recorded.items())]
        for approval in approvals:
            # Approved operations with zero effect are also audited.
            action=approval.split(':',1)[0]
            for t in working:
                prefix=f'{action}:{t["name"]}:'
                if not approval.startswith(prefix):continue
                suffix=approval[len(prefix):]
                column=suffix.split(':',1)[0] if action=='null_marker' else suffix
                if column not in {c['name'] for c in t['columns']}:continue
                n=recorded.get((action,t['name'],column),{}).get('affected_rows',0)
                # For distinct marker rules in the same column, the exact
                # operation count must be attributed to each marker separately.
                if action=='null_marker':
                    marker=missing_marker_in_rule(approval,t['name'],column)
                    if marker is None:continue
                    n=marker_counts[(t['name'],column,marker)]
                overridden=overridden_counts[(approval,t['name'],column)]
                status=('applied_with_manual_overrides' if n and overridden else ('applied' if n else ('overridden_by_manual_edit' if overridden else 'no_effect')))
                approved_rules.append({'id':approval,'table':t['name'],'column':column,
                    'operation':action,'status':status,'affected_rows':n,
                    'manually_overridden_rows':overridden,
                    **({'source_marker':marker,'destination':'SQL NULL'} if action=='null_marker' else {})})
                break
        return {'counts':counts,'source_total':sum(t['source_count'] for t in working),
                'destination_total':sum(counts.values()),'changes':changed_cells,
                'executed_operations':sum(x['affected_rows'] for x in audit),
                'approved_rules':approved_rules,'audit':audit,'integrity':'ok',
                'transformation_verification':{'status':'ok','verified_changed_cells':verified},
                'foreign_key_violations':0}
    except Exception:
        con.rollback(); con.close(); db_path.unlink(missing_ok=True); raise
    finally:
        try: con.close()
        except Exception: pass

def erd_svg(schema):
    """ERD export with visible relationship connectors and no business row values."""
    from html import escape
    import math
    tables=schema['tables']; n=len(tables)
    columns_per_row=min(3,max(1,math.ceil(math.sqrt(n))))
    rows=math.ceil(n/columns_per_row) if n else 1
    box_w=290; gap_x=125; gap_y=100
    max_fields=max([len(t['columns']) for t in tables],default=3)
    box_h=max(112,70+max_fields*23)
    width=60+columns_per_row*box_w+(columns_per_row-1)*gap_x+60
    height=85+rows*box_h+(rows-1)*gap_y+60
    position={}
    for i,t in enumerate(tables):position[t['name']]=(60+(i%columns_per_row)*(box_w+gap_x),65+(i//columns_per_row)*(box_h+gap_y))
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="Diagrama de tablas y relaciones">',
         '<defs><marker id="fk-arrow" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="8" markerHeight="8" orient="auto-start-reverse"><path d="M0 0 L10 5 L0 10 Z" fill="#169a83"/></marker></defs>',
         f'<rect width="{width}" height="{height}" fill="#f7f9fc"/>',
         '<text x="60" y="35" font-family="Arial,sans-serif" font-weight="700" font-size="16" fill="#20324b">Estructura de la base de datos</text>']
    for i,fk in enumerate(schema.get('foreign_keys',[])):
        if fk['table'] not in position or fk['references_table'] not in position:continue
        x1,y1=position[fk['table']]; x2,y2=position[fk['references_table']]
        if y1==y2:
            right=x2>x1
            sx=x1+box_w if right else x1; tx=x2 if right else x2+box_w
            sy=y1+box_h/2+((i%4)-1.5)*9; ty=y2+box_h/2+((i%4)-1.5)*9
            cx=(sx+tx)/2
            path=f'M{sx:.1f},{sy:.1f} C{cx:.1f},{sy:.1f} {cx:.1f},{ty:.1f} {tx:.1f},{ty:.1f}'
        else:
            down=y2>y1; sx=x1+box_w/2; tx=x2+box_w/2
            sy=y1+box_h if down else y1; ty=y2 if down else y2+box_h
            mid=(sy+ty)/2
            path=f'M{sx:.1f},{sy:.1f} C{sx:.1f},{mid:.1f} {tx:.1f},{mid:.1f} {tx:.1f},{ty:.1f}'
        out.append(f'<path d="{path}" stroke="#169a83" stroke-width="2.2" fill="none" marker-end="url(#fk-arrow)"/>')
        out.append(f'<title>{escape(fk["table"]+"."+fk["column"]+" → "+fk["references_table"]+"."+fk["references_column"])}</title>')
    for t in tables:
        x,y=position[t['name']]
        out.extend([f'<rect x="{x}" y="{y}" width="{box_w}" height="{box_h}" rx="12" fill="white" stroke="#cbd5e1" stroke-width="1.5"/>',
                    f'<path d="M{x+12} {y} H{x+box_w-12} Q{x+box_w} {y} {x+box_w} {y+12} V{y+38} H{x} V{y+12} Q{x} {y} {x+12} {y}" fill="#1c3c62"/>',
                    f'<text x="{x+13}" y="{y+26}" fill="white" font-family="Arial,sans-serif" font-size="14" font-weight="bold">{escape(t["name"][:35])}</text>'])
        for j,c in enumerate(t['columns']):
            pk=c['name']==t['primary_key']; fk=any(f['table']==t['name'] and f['column']==c['name'] for f in schema.get('foreign_keys',[]))
            label=('PK ' if pk else '')+('FK ' if fk else '')+c['name']
            out.append(f'<text x="{x+13}" y="{y+65+j*23}" font-family="Arial,sans-serif" font-size="12" fill="#263952">{escape(label[:29])}</text>')
            out.append(f'<text x="{x+box_w-12}" y="{y+65+j*23}" font-family="Arial,sans-serif" text-anchor="end" font-size="11" fill="#63748a">{escape(c["type"])}</text>')
        if t['primary_key']=='__source_row':out.append(f'<text x="{x+13}" y="{y+65+len(t["columns"])*23}" font-size="10" font-family="Arial,sans-serif" fill="#6c7d90">PK __source_row (origen)</text>')
    out.append('</svg>')
    return ''.join(out)
