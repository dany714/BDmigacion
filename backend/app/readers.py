"""Bounded incremental readers: never uncompress XLSX into an unbounded buffer.

Parsed rows are subsequently retained in session memory, under MAX_ROWS/MAX_CELLS;
this is not an unlimited streaming migration engine.
"""
from __future__ import annotations
import csv, io, re, zipfile, itertools
from pathlib import Path
from datetime import datetime, date, time
from xml.etree import ElementTree
from .engine import MigrationError, MAX_ROWS, MAX_COLUMNS, MAX_CELLS

MAX_DECOMPRESSED = 250_000_000

def read_csv(path:Path):
    sample=path.open('rb').read(65536)
    if b'\x00' in sample and not (sample.startswith(b'\xff\xfe') or sample.startswith(b'\xfe\xff')):raise MigrationError('El CSV contiene bytes nulos.')
    enc=None
    for e in (('utf-16',) if sample.startswith((b'\xff\xfe',b'\xfe\xff')) else ('utf-8-sig','utf-8','cp1252','latin1')):
        try:
            sample.decode(e)
            enc=e;break
        except UnicodeDecodeError as exc:
            # The fixed-size sniff buffer may cut a multi-byte character. That
            # alone does not mean the file uses CP1252; let the full reader check.
            if e.startswith('utf-8') and exc.reason=='unexpected end of data' and exc.start>=len(sample)-4:
                enc=e;break
    if not enc:raise MigrationError('No se reconoce la codificación CSV.')
    preview=sample.decode(enc,errors='replace')
    excel_separator = re.match(r'^sep=([,;\t|])(?:\r?\n)', preview, re.IGNORECASE)
    try: delimiter=excel_separator.group(1) if excel_separator else csv.Sniffer().sniff(preview,delimiters=',;\t|').delimiter
    except csv.Error:delimiter=','
    rows=[]
    try:
        with path.open('r',encoding=enc,newline='') as f:
            if excel_separator:
                # Excel's optional 'sep=;' directive is not a CSV record.
                declaration=f.readline().strip('\r\n\ufeff')
                if declaration.lower()!=f'sep={delimiter}':
                    raise MigrationError('La declaración de separador del CSV no es válida.')
            reader=csv.reader(f,delimiter=delimiter,strict=True)
            head=next(reader,None)
            if not head or len(head)>MAX_COLUMNS or any(not h.strip() for h in head):
                raise MigrationError('El CSV no tiene encabezados válidos (o supera el límite de columnas).')
            for r in reader:
                # A line like ',,' is a real record with empty fields; never discard it.
                if not r:continue
                if len(r)!=len(head):raise MigrationError(f'Fila {reader.line_num+(1 if excel_separator else 0)}: se encontraron {len(r)} campos y se esperaban {len(head)}.')
                if any('\x00' in v for v in r):raise MigrationError(f'Fila {reader.line_num+(1 if excel_separator else 0)} contiene bytes nulos.')
                rows.append(r)
                if len(rows)>MAX_ROWS or len(rows)*len(head)>MAX_CELLS:raise MigrationError('El CSV supera el límite de filas o celdas del servidor; no se importó parcialmente.')
    except UnicodeDecodeError as e:raise MigrationError(f'Codificación inconsistente en el CSV, cerca del byte {e.start}.') from e
    except csv.Error as e:raise MigrationError(f'CSV malformado: {e}') from e
    if not rows:raise MigrationError('El CSV no contiene registros de datos.')
    return [(head,rows,{'encoding':enc,'delimiter':delimiter})]

def _value(cell):
    v=cell.value
    if v is None:return ''
    if isinstance(v,(datetime,date,time)):return v.isoformat()
    # Display format 00000 means the workbook presents leading zeroes.
    if isinstance(v,(int,float)) and not isinstance(v,bool):
        fmt=getattr(cell,'number_format','')
        if re.fullmatch(r'0{2,15}',fmt) and float(v).is_integer() and v>=0:
            return str(int(v)).zfill(len(fmt))
    return str(v)

def read_xlsx(path:Path):
    from openpyxl import load_workbook
    # The legacy one-step reader has no per-range approval controls. It must
    # not bypass the reviewed two-phase workflow for advanced Excel features.
    from .sheet_blocks import _sheet_features
    advanced=_sheet_features(path)
    if any(not cached for data in advanced.values() for cached in data['formulas'].values()):
        raise MigrationError('El Excel tiene fórmulas sin resultados guardados. Recalcula y guarda una copia antes de importar.')
    if any(data['formulas'] or data['merges'] for data in advanced.values()):
        raise MigrationError('Este Excel contiene fórmulas o celdas combinadas. Utiliza «Analizar archivos» y revisa los rangos antes de importar.')
    try:
        with zipfile.ZipFile(path) as arc:
            entries=arc.infolist()
            total=sum(x.file_size for x in entries)
            if total>MAX_DECOMPRESSED or any(x.file_size>MAX_DECOMPRESSED for x in entries):
                raise MigrationError('El XLSX expandido excede el límite de seguridad.')
            if any(x.flag_bits & 1 for x in entries):raise MigrationError('Los Excel cifrados no están admitidos.')
            # Detect formula nodes without cached values. openpyxl data_only would silently return None.
            for entry in entries:
                if re.fullmatch(r'xl/worksheets/sheet\d+\.xml',entry.filename):
                    with arc.open(entry) as stream:
                        for _,elem in ElementTree.iterparse(stream,events=('end',)):
                            if elem.tag.endswith('}c'):
                                has_formula=any(child.tag.endswith('}f') for child in elem)
                                cached=next((child for child in elem if child.tag.endswith('}v')),None)
                                if has_formula and (cached is None or cached.text is None):
                                    raise MigrationError('El Excel tiene fórmulas sin resultados guardados. Ábrelo en Excel/LibreOffice, recalcula y guarda una copia antes de migrar.')
                                elem.clear()
        wb=load_workbook(path,read_only=True,data_only=True,keep_links=False)
    except MigrationError:raise
    except (zipfile.BadZipFile,KeyError,ValueError,OSError,ElementTree.ParseError) as e:raise MigrationError('El XLSX no es válido o está dañado.') from e
    parsed=[]; total_rows=0; total_cells=0
    try:
        for sheet in wb:
            iterator=enumerate(sheet.iter_rows(values_only=False), 1)
            header=None;header_row=0;skipped_titles=[];single_candidates=[]
            for physical_row,cells in iterator:
                populated=[c for c in cells if c.value is not None and str(c.value).strip()]
                if not populated:continue
                if len(populated)==1:
                    # A one-column sheet is valid. Buffer a bounded prefix to
                    # distinguish one-column data from cover titles preceding
                    # a wider tabular header.
                    single_candidates.append((physical_row,cells))
                    if len(single_candidates)<20:continue
                    header_row,header=single_candidates[0]
                    iterator=itertools.chain(single_candidates[1:],iterator)
                    single_candidates=[]
                    break
                header=cells;header_row=physical_row
                skipped_titles=[n for n,_ in single_candidates]
                break
            if header is None and single_candidates:
                header_row,header=single_candidates[0]
                iterator=iter(single_candidates[1:])
            if header is None:continue
            heads=['' if c.value is None else str(c.value).strip() for c in header]
            while heads and not heads[-1]:heads.pop()
            if not heads or len(heads)>MAX_COLUMNS or any(not h for h in heads):
                raise MigrationError(f'Hoja «{sheet.title}», fila {header_row}: hay encabezados vacíos o más de {MAX_COLUMNS} columnas.')
            if len(set(h.casefold() for h in heads))!=len(heads):
                raise MigrationError(f'Hoja «{sheet.title}», fila {header_row}: hay encabezados repetidos. Cambia sus nombres en una copia del Excel.')
            records=[]
            for physical_row,cells in iterator:
                if all(c.value is None for c in cells):continue
                if any(c.value is not None for c in cells[len(heads):]):
                    raise MigrationError(f'Hoja «{sheet.title}», fila {physical_row}: hay valores en columnas sin encabezado.')
                row=[_value(c) for c in cells[:len(heads)]]
                row+=['']*max(0,len(heads)-len(row))
                # A second header normally means two different tables on the
                # same sheet; treating it as a business row would be unsafe.
                if [x.strip().casefold() for x in row]==[x.casefold() for x in heads]:
                    raise MigrationError(f'Hoja «{sheet.title}», fila {physical_row}: se encontró otro encabezado. Separa los bloques en hojas diferentes antes de importar.')
                records.append(row)
                total_rows+=1;total_cells+=len(heads)
                if total_rows>MAX_ROWS or total_cells>MAX_CELLS:
                    raise MigrationError('El XLSX supera el límite de filas o celdas; no se importó parcialmente.')
            if records:
                parsed.append((heads,records,{'sheet':sheet.title,'hidden':sheet.sheet_state!='visible',
                    'header_row':header_row,'skipped_title_rows':skipped_titles,
                    'data_start_row':header_row+1}))
    except MigrationError:
        raise
    except (ElementTree.ParseError, ValueError, TypeError, OSError, KeyError) as e:
        raise MigrationError('El XLSX contiene hojas o celdas ilegibles; no se importó parcialmente.') from e
    finally: wb.close()
    if not parsed:raise MigrationError('No se encontraron hojas con encabezados y datos.')
    return parsed

def read_tabular_file(path:Path,ext:str):
    return read_csv(path) if ext=='.csv' else read_xlsx(path)
