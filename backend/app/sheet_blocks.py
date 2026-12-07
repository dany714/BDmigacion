"""Excel block inspection and *explicitly approved* rectangular extraction.

The source workbook is never modified. Any non-empty cell excluded from the
selected rectangles requires acknowledgement and is recorded by coordinates.
No 'AI guess' is used to decide that a value is safe to discard.
"""
from __future__ import annotations

import re
import posixpath
import zipfile
from pathlib import Path
from xml.etree import ElementTree
from openpyxl import load_workbook
from openpyxl.utils.cell import get_column_letter, coordinate_from_string, column_index_from_string, range_boundaries
from .readers import _value, MAX_DECOMPRESSED
from .engine import MAX_CELLS, MAX_COLUMNS, MAX_ROWS, MigrationError, safe_identifier

MAX_PHYSICAL_COLUMN = 2048
MAX_PHYSICAL_ROW = MAX_ROWS + 5000
MAX_BLOCKS = 150
MAX_PREVIEW_CELLS = 30
MAX_PREVIEW_CHARS = 160
MAX_EXCLUDED_LOCATIONS = 10000


def _workbook(path: Path):
    try:
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            if sum(i.file_size for i in entries) > MAX_DECOMPRESSED or any(i.file_size > MAX_DECOMPRESSED for i in entries):
                raise MigrationError('El XLSX expandido supera el límite de seguridad.')
            if any(i.flag_bits & 1 for i in entries):
                raise MigrationError('No se permiten Excel cifrados.')
        return load_workbook(path, read_only=True, data_only=True, keep_links=False)
    except MigrationError:
        raise
    except (OSError, KeyError, ValueError, zipfile.BadZipFile, ElementTree.ParseError) as exc:
        raise MigrationError('El archivo Excel es inválido o está dañado.') from exc


def _sheet_features(path: Path):
    """Read OOXML merge and formula metadata without evaluating formulas.

    Resolving workbook relationships matters: sheetN.xml is not guaranteed to
    follow the visible workbook tab order. Nothing here executes Excel code.
    """
    ns = {'m': 'http://schemas.openxmlformats.org/spreadsheetml/2006/main',
          'r': 'http://schemas.openxmlformats.org/officeDocument/2006/relationships'}
    rel_attr = '{' + ns['r'] + '}id'
    result = {}
    try:
        with zipfile.ZipFile(path) as archive:
            entries=archive.infolist()
            if sum(i.file_size for i in entries)>MAX_DECOMPRESSED or any(i.file_size>MAX_DECOMPRESSED for i in entries):
                raise MigrationError('El XLSX expandido supera el límite de seguridad.')
            if any(i.flag_bits & 1 for i in entries):
                raise MigrationError('No se permiten Excel cifrados.')
            workbook = ElementTree.fromstring(archive.read('xl/workbook.xml'))
            relationships = ElementTree.fromstring(archive.read('xl/_rels/workbook.xml.rels'))
            mapping = {}
            for rel in relationships:
                target = rel.attrib.get('Target','')
                if target.startswith('/'):
                    dest = target.lstrip('/')
                else:
                    dest = posixpath.normpath(posixpath.join('xl',target))
                if not dest.startswith('xl/worksheets/') or not dest.endswith('.xml'):
                    continue
                mapping[rel.attrib.get('Id')] = dest
            for sheet in workbook.findall('m:sheets/m:sheet',ns):
                name = sheet.attrib['name']
                xml_path = mapping.get(sheet.attrib.get(rel_attr))
                if not xml_path or xml_path not in archive.namelist():
                    raise MigrationError(f'Hoja «{name}»: no se pudo localizar su contenido.')
                formulas = {}; merges = []
                with archive.open(xml_path) as stream:
                    for _,node in ElementTree.iterparse(stream,events=('end',)):
                        tag = node.tag.rsplit('}',1)[-1]
                        if tag == 'c':
                            formula = next((ch for ch in node if ch.tag.rsplit('}',1)[-1]=='f'),None)
                            if formula is not None:
                                address = node.get('r','')
                                try:
                                    col,row=coordinate_from_string(address)
                                    key=(row,column_index_from_string(col))
                                except (ValueError,TypeError) as exc:
                                    raise MigrationError(f'Hoja «{name}»: fórmula sin coordenada válida.') from exc
                                cache=next((ch for ch in node if ch.tag.rsplit('}',1)[-1]=='v'),None)
                                formulas[key]=bool(cache is not None and cache.text is not None and node.attrib.get('t') != 'e')
                                if len(formulas)>MAX_CELLS:
                                    raise MigrationError(f'Hoja «{name}»: demasiadas celdas con fórmulas.')
                            node.clear()
                        elif tag == 'mergeCell':
                            label=node.get('ref','')
                            try:
                                minc,minr,maxc,maxr=range_boundaries(label)
                            except (ValueError,TypeError) as exc:
                                raise MigrationError(f'Hoja «{name}»: rango combinado inválido.') from exc
                            if None in (minc,minr,maxc,maxr):
                                raise MigrationError(f'Hoja «{name}»: rango combinado inválido.')
                            merges.append((minr,maxr,minc,maxc,label))
                            if len(merges)>MAX_CELLS:
                                raise MigrationError(f'Hoja «{name}»: demasiados rangos combinados.')
                            node.clear()
                result[name]={'formulas':formulas,'merges':merges}
    except MigrationError:
        raise
    except (OSError,KeyError,ValueError,zipfile.BadZipFile,ElementTree.ParseError) as exc:
        raise MigrationError('El archivo Excel está dañado o contiene una estructura interna incompatible.') from exc
    return result


def _range_features(info, hr, er, sc, ec):
    """Summarise features crossing a reviewer rectangle; no cell values leak."""
    formulas=[(r,c,cached) for (r,c),cached in info.get('formulas',{}).items()
              if hr<=r<=er and sc<=c<=ec]
    merges=[(a,b,x,y,label) for a,b,x,y,label in info.get('merges',[])
            if not (b<hr or a>er or y<sc or x>ec)]
    partial=[label for a,b,x,y,label in merges if not (hr<=a and b<=er and sc<=x and y<=ec)]
    return {
        'formula_count': len(formulas),
        'missing_formula_results':sum(not cached for _,_,cached in formulas),
        'formula_examples':[f'{get_column_letter(c)}{r}' for r,c,_ in formulas[:8]],
        'merged_count':len(merges),
        'merged_examples':[label for *_,label in merges[:8]],
        'partial_merges':partial[:8],
    }


def _scan(path: Path):
    """Store only nonempty source cells and enforce bounded workbook dimensions."""
    features = _sheet_features(path)
    book = _workbook(path)
    result = {}
    count = 0
    try:
        for sheet in book:
            if sheet.title in result:
                raise MigrationError('El Excel contiene nombres de hojas repetidos.')
            cells = {}
            for r, line in enumerate(sheet.iter_rows(), 1):
                if r > MAX_PHYSICAL_ROW:
                    raise MigrationError(f'Hoja «{sheet.title}»: demasiadas filas físicas.')
                values = {}
                for c, cell in enumerate(line, 1):
                    if cell.value is None or str(cell.value).strip() == '':
                        continue
                    if c > MAX_PHYSICAL_COLUMN:
                        raise MigrationError(f'Hoja «{sheet.title}»: hay datos más allá de la columna {MAX_PHYSICAL_COLUMN}.')
                    values[c] = _value(cell)
                    count += 1
                    if count > MAX_CELLS:
                        raise MigrationError('El Excel supera el límite de celdas y no se importó.')
                if values:
                    cells[r] = values
            # An uncached formula is still source content and cannot be silently
            # discarded as a blank cell or vanish from exclusion accounting.
            f=features.get(sheet.title, {'formulas':{},'merges':[]})
            for row,col in f['formulas']:
                if row>MAX_PHYSICAL_ROW or col>MAX_PHYSICAL_COLUMN:
                    raise MigrationError(f'Hoja «{sheet.title}»: fórmula fuera de los límites de procesamiento.')
                if col not in cells.get(row,{}):
                    cells.setdefault(row,{})[col]=''
                    count+=1
                    if count>MAX_CELLS:raise MigrationError('El Excel supera el límite de celdas y no se importó.')
            result[sheet.title] = {'cells': cells, 'hidden': sheet.sheet_state != 'visible',**f}
    finally:
        book.close()
    if not any(sheet['cells'] for sheet in result.values()):
        raise MigrationError('El archivo Excel no contiene celdas con información.')
    return result


def _groups(nums):
    """Consecutive nonempty rows/columns separated by wholly blank gaps."""
    groups = []
    for number in sorted(nums):
        if not groups or number > groups[-1][-1] + 1:
            groups.append([number])
        else:
            groups[-1].append(number)
    return groups


def _heading_key(values):
    return tuple(str(x).strip().casefold() for x in values)


def _looks_like_summary(value):
    return bool(re.match(r'(?i)^(total|subtotal|nota|note|fuente|source)(?:\b|:)',str(value).strip()))


def _range_label(start_row, end_row, start_col, end_col):
    return f'{get_column_letter(start_col)}{start_row}:{get_column_letter(end_col)}{end_row}'




def _preview_cells(cells, coordinates, max_items=MAX_PREVIEW_CELLS, offset=0, formulas=None):
    """Bounded display preview; values never enter audit or result ZIP."""
    return [{'cell': f'{get_column_letter(c)}{r}',
             'value': ('Fórmula sin resultado guardado' if (formulas or {}).get((r,c)) is False else str(cells[r][c])[:MAX_PREVIEW_CHARS]),
             'formula':(r,c) in (formulas or {}),
             'truncated': len(str(cells[r][c])) > MAX_PREVIEW_CHARS}
            for r,c in coordinates[offset:offset+max_items]]

def _duplicate_header_diagnostics(cells):
    """Return actionable candidate-header diagnostics without silently renaming.

    A header can collide even when its spelling differs, because SQLite column
    identifiers are normalised by safe_identifier (e.g. ID and id, or A B and a_b).
    This is an *inspection hint*, never an automatic import decision.
    """
    found=[]
    first=min(cells,default=0)
    for r, row in cells.items():
        if len(row)<2: continue
        # Avoid mistaking repeated ordinary values in consecutive data rows
        # for a header. A heading at the start of a block is more plausible.
        if r!=first and len(cells.get(r-1,{}))>=2: continue
        start_col=min(row); end_col=max(row)
        originals=[str(row.get(c,'')) for c in range(start_col,end_col+1)]
        names={}
        for c in range(start_col,end_col+1):
            raw=originals[c-start_col].strip()
            if raw: names.setdefault(safe_identifier(raw),[]).append(c)
        duplicates=[group for group in names.values() if len(group)>1]
        if not duplicates: continue
        columns=sorted({c for group in duplicates for c in group})
        suggested=[]; taken=set()
        for c,raw in zip(range(start_col,end_col+1),originals):
            # A proposal is not approval. Preserve the first spelling,
            # distinguish additional columns only in the reviewer.
            key=safe_identifier(raw) if raw.strip() else 'col'
            if key in taken:
                suffix=2
                while safe_identifier(f'{raw or "col"}_{suffix}') in taken:
                    suffix+=1
                proposed=f'{raw or "col"}_{suffix}'
            else:
                proposed=raw or f'col_{get_column_letter(c).lower()}'
            taken.add(safe_identifier(proposed))
            suggested.append(proposed)
        found.append({'row':r, 'columns':[get_column_letter(c) for c in columns],
            'start_col':start_col,'end_col':end_col,
            'original_headers':originals,'suggested_column_names':suggested,
            'header':str(row[columns[0]])[:80],
            'message':f'Encabezados repetidos o incompatibles en la fila {r}: columnas {", ".join(get_column_letter(c) for c in columns)}.'})
        if len(found)>=12: break
    return found

def suggest_table_name(headers):
    """Non-binding suggestion derived only from a plausible identifier header."""
    for item in headers:
        h=safe_identifier(item)
        if h.endswith('_id') and h not in ('id', 'source_id'):
            stem=h[:-3]
            if len(stem)>=3:
                return (stem if stem.endswith('s') else stem+'s')[:60]
    return ''

def preview_review_xlsx(path: Path, selected: list[dict], offsets:dict[str,int]|None=None):
    """Recompute precisely the currently uncovered cells before authorization."""
    workbook=_scan(path)
    bounds={name:[] for name in workbook}
    for number,part in enumerate(selected,1):
        sheet=part.get('sheet')
        if sheet not in workbook: raise MigrationError(f'Hoja inexistente: {sheet}.')
        try:
            hr,er,sc,ec=(int(part[k]) for k in ('header_row','end_row','start_col','end_col'))
        except (ValueError,KeyError,TypeError) as exc:
            raise MigrationError(f'Rango {number}: coordenadas incompletas.') from exc
        if not (1<=hr<er<=MAX_PHYSICAL_ROW and 1<=sc<=ec<=MAX_PHYSICAL_COLUMN):
            raise MigrationError(f'Rango {number}: coordenadas fuera de los límites.')
        for a,b,c,d in bounds[sheet]:
            if not (er<a or hr>b or ec<c or sc>d):
                raise MigrationError(f'Hoja «{sheet}»: los rangos se superponen.')
        bounds[sheet].append((hr,er,sc,ec))
    output=[]
    for sheet, info in workbook.items():
        cells=info['cells']
        omitted=[(r,c) for r,row in cells.items() for c in row
            if not any(a<=r<=b and x<=c<=y for a,b,x,y in bounds[sheet])]
        selected_headers=[]
        for a,b,x,y in bounds[sheet]:
            selected_headers.append({'range':_range_label(a,b,x,y),
                'original_headers':[cells.get(a,{}).get(c,'') for c in range(x,y+1)],
                'suggested_table_name':suggest_table_name([cells.get(a,{}).get(c,'') for c in range(x,y+1)]),
                'features':_range_features(info,a,b,x,y)})
        offset=max(0, min((offsets or {}).get(sheet,0),max(0,len(omitted)-1)))
        output.append({'sheet':sheet, 'unassigned_count':len(omitted),
            'unassigned_preview':_preview_cells(cells,omitted,offset=offset,formulas=info.get('formulas')),
            'preview_offset':offset, 'preview_has_next':offset+MAX_PREVIEW_CELLS<len(omitted),
            'preview_truncated':len(omitted)>MAX_PREVIEW_CELLS, 'selected_headers':selected_headers})
    return output


def _candidate(sheet_name, cells, row_numbers, col_numbers, counter, hidden):
    """Identify a header for a contiguous group; do not conceal uncertainty."""
    lower = min(row_numbers)
    upper = max(row_numbers)
    cols = sorted(col_numbers)
    if len(cols) == 1:
        first = lower
    else:
        # Ignore a one-cell title only when a wider row provides an explicit header.
        first = next((r for r in row_numbers if sum(c in cells[r] for c in cols) >= 2), None)
        if first is None:
            return None
    used = sorted(c for c in cols if c in cells[first])
    if not used:
        return None
    minc, maxc = used[0], used[-1]
    headings = [cells[first].get(c, '').strip() for c in range(minc, maxc + 1)]
    # A merged/single title above business rows must not turn the first record
    # (e.g. 1 / Norte) into column headings and silently lose that record.
    # Numeric-looking candidates need an explicit manual header decision.
    if first>lower and any(re.fullmatch(r'[+-]?\d+(?:[.,]\d+)?',h) for h in headings):
        return None
    if any(not h for h in headings) or len(headings) > MAX_COLUMNS or len(set(x.casefold() for x in headings)) != len(headings) or len({safe_identifier(x) for x in headings})!=len(headings):
        return None
    # A candidate needs at least one nonempty data row. A lone title or note
    # must be disclosed as unassigned, not silently converted or discarded.
    if not any(r > first and any(minc <= c <= maxc for c in cells[r]) for r in row_numbers):
        return None
    # Duplicate header rows are a strong signal of vertically stacked tables.
    repeated = [r for r in row_numbers if r > first and _heading_key([cells[r].get(c, '') for c in range(minc, maxc + 1)]) == _heading_key(headings)]
    end = min(repeated) - 1 if repeated else upper
    # An apparent total/footnote is not silently consumed as a business row.
    # The reviewer can explicitly include it if it is genuine business data.
    summaries = [r for r in row_numbers if first < r <= end and _looks_like_summary(cells[r].get(minc,''))]
    warnings = []
    if summaries:
        end = min(summaries)-1
        warnings.append(f'Posible nota o subtotal en fila {min(summaries)}; se dejó fuera del rango sugerido.')
    if end <= first:
        return None
    if hidden:
        warnings.append('Esta hoja está oculta en el Excel de origen.')
    return {
        'id': f'{sheet_name}:{counter}', 'sheet': sheet_name, 'header_row': first,
        'start_row': first, 'end_row': end, 'start_col': minc, 'end_col': maxc,
        'range': _range_label(first, end, minc, maxc), 'headers': headings,
        'rows': sum(1 for r in row_numbers if first < r <= end and any(minc <= c <= maxc for c in cells[r])),
        'sample': [[cells[r].get(c, '') for c in range(minc, maxc + 1)] for r in row_numbers if first < r <= end][:3],
        'warnings': warnings, 'include': True, 'allow_summary_rows': False,
        'suggested_table_name': suggest_table_name(headings),
    }, repeated


def inspect_xlsx(path: Path):
    sheets = _scan(path)
    output = []
    for title, data in sheets.items():
        cells = data['cells']
        blocks = []
        if cells:
            columns = {c for row in cells.values() for c in row}
            for column_group in _groups(columns):
                matching = [r for r, row in cells.items() if any(c in row for c in column_group)]
                for row_group in _groups(matching):
                    remaining = list(row_group)
                    while remaining:
                        if len(blocks) >= MAX_BLOCKS:
                            raise MigrationError(f'Hoja «{title}»: supera el máximo de {MAX_BLOCKS} bloques detectables.')
                        result = _candidate(title, cells, remaining, column_group, len(blocks)+1, data['hidden'])
                        if result is None:
                            break
                        block, repeated = result
                        blocks.append(block)
                        if not repeated:
                            break
                        next_row = repeated[0]
                        remaining = [r for r in remaining if r >= next_row]
        assigned = {(r, c) for block in blocks for r, row in cells.items()
                    if block['header_row'] <= r <= block['end_row']
                    for c in row if block['start_col'] <= c <= block['end_col']}
        leftovers = [(r, c) for r, row in cells.items() for c in row if (r, c) not in assigned]
        for block in blocks:
            f=_range_features(data,block['header_row'],block['end_row'],block['start_col'],block['end_col'])
            block['features']=f
            if f['formula_count']:
                block['warnings'].append(f'Contiene {f["formula_count"]} celdas con fórmulas. La importación solo utiliza resultados guardados, previa autorización.')
            if f['merged_count']:
                block['warnings'].append(f'Contiene {f["merged_count"]} rangos combinados. Revisa las celdas antes de importar.')
        output.append({
            'sheet': title, 'hidden': data['hidden'], 'blocks': blocks,
            'formula_count':len(data.get('formulas',{})),
            'missing_formula_results':sum(not ok for ok in data.get('formulas',{}).values()),
            'formula_examples':[f'{get_column_letter(c)}{r}' for r,c in list(data.get('formulas',{}))[:10]],
            'merged_ranges':[label for *_,label in data.get('merges',[])[:40]],
            'merged_count':len(data.get('merges',[])),
            'unassigned_count': len(leftovers),
            'unassigned_examples': [f'{get_column_letter(c)}{r}' for r, c in leftovers[:20]],
            'unassigned_preview': _preview_cells(cells,leftovers,formulas=data.get('formulas')),
            'unassigned_preview_truncated': len(leftovers)>MAX_PREVIEW_CELLS,
            'header_diagnostics': _duplicate_header_diagnostics(cells),
            'nonempty_count': sum(len(row) for row in cells.values()),
            'physical_rows': max(cells, default=0),
            'physical_columns': max((c for row in cells.values() for c in row), default=0),
        })
    return output


def extract_selected_xlsx(path: Path, selected: list[dict], allow_exclusions: bool):
    """Validate reviewer rectangles, never coerce rows, and account for every nonempty cell."""
    workbook = _scan(path)
    if not selected:
        raise MigrationError('Selecciona al menos una tabla para importar este Excel.')
    if len(selected) > MAX_BLOCKS:
        raise MigrationError('Se seleccionaron demasiados rangos.')
    chosen = []
    chosen_bounds = {sheet: [] for sheet in workbook}
    all_covered = {sheet: set() for sheet in workbook}
    for number, item in enumerate(selected, 1):
        sheet = item.get('sheet')
        if sheet not in workbook:
            raise MigrationError(f'El Excel no tiene la hoja «{sheet}».')
        try:
            hr = int(item['header_row']); er = int(item['end_row'])
            sc = int(item['start_col']); ec = int(item['end_col'])
        except (KeyError, ValueError, TypeError):
            raise MigrationError('Un rango tiene coordenadas incompletas.')
        if not (1 <= hr < er <= MAX_PHYSICAL_ROW and 1 <= sc <= ec <= MAX_PHYSICAL_COLUMN and ec - sc + 1 <= MAX_COLUMNS):
            raise MigrationError(f'Rango {number}: encabezado, filas o columnas fuera de los límites permitidos.')
        if any(not (er < old_hr or hr > old_er or ec < old_sc or sc > old_ec)
               for old_hr, old_er, old_sc, old_ec in chosen_bounds[sheet]):
            raise MigrationError(f'Hoja «{sheet}»: los rangos seleccionados se superponen.')
        chosen_bounds[sheet].append((hr,er,sc,ec))
        source=workbook[sheet]
        f=_range_features(source,hr,er,sc,ec)
        if f['partial_merges']:
            raise MigrationError(f'Hoja «{sheet}»: el rango corta una celda combinada ({f["partial_merges"][0]}). Incluye el rango completo o selecciónalo fuera de la tabla.')
        if f['missing_formula_results']:
            raise MigrationError(f'Hoja «{sheet}»: {f["missing_formula_results"]} fórmula(s) sin resultados guardados (ej. {f["formula_examples"][0]}). Recalcula y guarda una copia del Excel antes de importar.')
        if f['formula_count'] and not item.get('approve_formula_values'):
            raise MigrationError(f'Hoja «{sheet}»: confirma que deseas importar {f["formula_count"]} resultados guardados de fórmulas. No se recalcularán.')
        if f['merged_count'] and not item.get('approve_merged_cells'):
            raise MigrationError(f'Hoja «{sheet}»: confirma que revisaste {f["merged_count"]} rango(s) con celdas combinadas. Solo se conserva el valor de la celda principal.')
        cells = source['cells']
        original_headers = [cells.get(hr, {}).get(c, '').strip() for c in range(sc, ec+1)]
        supplied=item.get('column_names')
        if supplied is not None:
            if not isinstance(supplied,list) or len(supplied)!=len(original_headers):
                raise MigrationError(f'Hoja «{sheet}»: el número de nuevos encabezados no coincide con las columnas.')
            if not item.get('approve_column_renames'):
                raise MigrationError(f'Hoja «{sheet}»: confirma expresamente los cambios de encabezados.')
            headings = [str(h).strip() for h in supplied]
            if any(len(h)>120 or not h for h in headings):
                raise MigrationError(f'Hoja «{sheet}»: los nuevos encabezados deben tener de 1 a 120 caracteres.')
        else:
            headings=original_headers
        if any(not head for head in headings) or len(set(h.casefold() for h in headings)) != len(headings) or len({safe_identifier(h) for h in headings}) != len(headings):
            raise MigrationError(f'Hoja «{sheet}», fila {hr}: encabezados vacíos o duplicados en el rango.')
        table_name=str(item.get('table_name') or '').strip()
        if table_name:
            if not re.fullmatch(r'[A-Za-z_][A-Za-z0-9_]{0,59}',table_name) or table_name.lower().startswith('sqlite_'):
                raise MigrationError(f'Hoja «{sheet}»: el nombre de tabla debe tener letras, números o guiones bajos, y comenzar por una letra.')
            if not item.get('approve_table_name'):
                raise MigrationError(f'Hoja «{sheet}»: confirma expresamente el nombre de tabla elegido.')
        allow_summary_rows = item.get('allow_summary_rows') is True
        rows = []; physical = []
        for row_index in range(hr+1, er+1):
            cell_row = cells.get(row_index, {})
            if not any(sc <= c <= ec for c in cell_row):
                continue
            line = [cell_row.get(c, '') for c in range(sc, ec+1)]
            if _heading_key(line) == _heading_key(headings):
                raise MigrationError(f'Hoja «{sheet}», fila {row_index}: encabezado repetido dentro de una tabla. Divide el rango.')
            if _looks_like_summary(cell_row.get(sc,'')) and not allow_summary_rows:
                raise MigrationError(f'Hoja «{sheet}», fila {row_index}: posible nota o subtotal. Exclúyelo del rango o confirma expresamente que debe importarse como registro.')
            rows.append(line);physical.append(row_index)
        if not rows:
            raise MigrationError(f'Hoja «{sheet}»: el rango seleccionado no tiene registros debajo de su encabezado.')
        rect = {(r,c) for r,row in cells.items() if hr <= r <= er for c in row if sc <= c <= ec}
        if rect & all_covered[sheet]:
            raise MigrationError(f'Hoja «{sheet}»: los rangos seleccionados se superponen.')
        all_covered[sheet].update(rect)
        meta = {'sheet': sheet, 'block_index': number,
                'header_row': hr, 'data_start_row': min(physical), 'data_end_row': max(physical),
                'source_row_numbers': physical if len(physical) <= 150 else {'count': len(physical), 'first': physical[0], 'last': physical[-1]},
                'column_start': sc, 'column_end': ec,
                'range': _range_label(hr,er,sc,ec),
                'hidden': workbook[sheet]['hidden'],
                'reviewed_ranges': True, 'summary_rows_explicitly_approved': allow_summary_rows,
                'original_headers':original_headers,
                'approved_header_changes':[{'column':get_column_letter(sc+i), 'original':a, 'approved':b}
                  for i,(a,b) in enumerate(zip(original_headers,headings)) if a!=b],
                'header_renames_explicitly_approved': bool(supplied is not None and item.get('approve_column_renames')),
                'table_name':table_name or None, 'table_name_explicitly_approved':bool(table_name and item.get('approve_table_name')),
                'formula_results':f['formula_count'], 'formula_result_locations':f['formula_examples'],
                'formula_results_explicitly_approved':bool(f['formula_count'] and item.get('approve_formula_values')),
                'merged_ranges':f['merged_count'], 'merged_range_examples':f['merged_examples'],
                'merged_cells_explicitly_approved':bool(f['merged_count'] and item.get('approve_merged_cells'))}
        chosen.append((headings, rows, meta))
    omitted = {}
    for sheet, info in workbook.items():
        missing = [(r,c) for r,row in info['cells'].items() for c in row if (r,c) not in all_covered[sheet]]
        if missing:
            omitted[sheet] = {'cells': len(missing), 'examples': [f'{get_column_letter(c)}{r}' for r,c in missing[:20]],
               'locations': [f'{get_column_letter(c)}{r}' for r,c in missing[:MAX_EXCLUDED_LOCATIONS+1]]}
    if sum(item['cells'] for item in omitted.values()) > MAX_EXCLUDED_LOCATIONS:
        raise MigrationError(f'La selección excluiría más de {MAX_EXCLUDED_LOCATIONS} celdas. Ajusta los rangos para reducir la exclusión.')
    if omitted and not allow_exclusions:
        sheet, detail = next(iter(omitted.items()))
        raise MigrationError(f'Quedan {detail["cells"]} celdas sin importar en «{sheet}» (por ejemplo {detail["examples"][0]}). Revisa o autoriza expresamente su exclusión.')
    if sum(len(rows) for _,rows,_ in chosen)>MAX_ROWS or sum(len(rows)*len(heads) for heads,rows,_ in chosen)>MAX_CELLS:
        raise MigrationError('Los rangos seleccionados superan el límite de filas o celdas.')
    sheet_counts = {}
    for _, _, meta in chosen:
        sheet_counts[meta['sheet']] = sheet_counts.get(meta['sheet'],0)+1
    sheet_seen = {}
    for _, _, meta in chosen:
        sheet_seen[meta['sheet']] = sheet_seen.get(meta['sheet'],0)+1
        meta['block_index'] = sheet_seen[meta['sheet']] if sheet_counts[meta['sheet']] > 1 else None
        meta['excluded_nonempty_cells'] = omitted.get(meta['sheet'], {'cells': 0})['cells']
        meta['excluded_cell_examples'] = omitted.get(meta['sheet'], {}).get('examples', [])
        meta['exclusions_explicitly_approved'] = bool(omitted and allow_exclusions)
    return chosen, omitted
