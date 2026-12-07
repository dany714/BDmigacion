"""Independent, read-only consistency checks for an exported SQLite bundle."""
from __future__ import annotations

import hashlib
import json
import sqlite3
import zipfile
from pathlib import Path

PAYLOAD_FILES=('result.db','erd.svg','report.json','audit.json','report.html','report.pdf','issues.json','exclusions.json')
FILES=PAYLOAD_FILES+('verification.json',)


def sha256(path):
    h=hashlib.sha256()
    with Path(path).open('rb') as source:
        for chunk in iter(lambda:source.read(1_048_576),b''):
            h.update(chunk)
    return h.hexdigest()


def verify_payload(folder):
    """Inspect SQLite, source counts, schema and audit before a ZIP exists."""
    folder=Path(folder)
    if not (folder/'report.pdf').read_bytes().startswith(b'%PDF'):
        raise ValueError('El reporte PDF no tiene un encabezado válido.')
    with (folder/'report.json').open(encoding='utf8') as src: report=json.load(src)
    with (folder/'audit.json').open(encoding='utf8') as src: audit=json.load(src)
    con=sqlite3.connect(f'file:{(folder/"result.db").resolve().as_posix()}?mode=ro',uri=True)
    try:
        if con.execute('PRAGMA integrity_check').fetchone()[0]!='ok':
            raise ValueError('La base SQLite no pasó integrity_check.')
        if con.execute('PRAGMA foreign_key_check').fetchall():
            raise ValueError('Se encontraron violaciones de claves foráneas.')
        specs=report['schema']['tables']
        actual_names={n for (n,) in con.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'")}
        expected_names={t['name'] for t in specs}
        if actual_names!=expected_names:raise ValueError('Las tablas no coinciden con el esquema aprobado.')
        counts={}
        for spec in specs:
            name=spec['name']; sql_name='"'+name.replace('"','""')+'"'
            actual_columns={r[1]:r for r in con.execute(f'PRAGMA table_info({sql_name})')}
            if set(actual_columns)!={c['name'] for c in spec['columns']}|{'__source_row'}:
                raise ValueError(f'Las columnas de {name} no coinciden.')
            pk=spec['primary_key']
            if actual_columns[pk][5]==0:
                raise ValueError(f'La clave principal no coincide en {name}.')
            counts[name]=con.execute(f'SELECT COUNT(*) FROM {sql_name}').fetchone()[0]
        if counts!=report['results']['counts']:
            raise ValueError('El conteo real de SQLite no coincide con el reporte.')
        if sum(counts.values())!=report['results']['source_total'] or sum(counts.values())!=report['results']['destination_total']:
            raise ValueError('El total de registros no coincide.')
        fk_actual=set()
        for name in actual_names:
            for row in con.execute('PRAGMA foreign_key_list("'+name.replace('"','""')+'")'):
                fk_actual.add((name,row[3],row[2],row[4]))
        fk_expected={(r['table'],r['column'],r['references_table'],r['references_column']) for r in report['schema']['foreign_keys']}
        if fk_actual!=fk_expected: raise ValueError('Las claves foráneas difieren del reporte.')
    finally:con.close()
    if audit['changes_verified']['verified_changed_cells']!=report['results']['changes']:
        raise ValueError('La auditoría no justifica los cambios verificados.')
    return {'status':'verified', 'scope':'technical_sqlite_and_payload',
            'tables':len(counts), 'records':sum(counts.values()),
            'relationships':len(fk_actual),
            'artifacts_sha256':{name:sha256(folder/name) for name in PAYLOAD_FILES},
            'note':'Verificación técnica. La integridad SQLite no implica exactitud semántica de los datos.'}


def verify_directory(folder):
    """Verify the ZIP and its embedded manifest against the real SQLite database.

    The embedded verification.json deliberately does not contain the ZIP's own
    checksum: a file inside an archive cannot include the final archive hash
    without circularity. The standalone CLI prints that checksum instead.
    """
    folder=Path(folder)
    expected=verify_payload(folder)
    with (folder/'verification.json').open(encoding='utf8') as stream:
        manifest=json.load(stream)
    if manifest!=expected:
        raise ValueError('El manifiesto de verificación no coincide con los archivos y la base SQLite.')
    with zipfile.ZipFile(folder/'result.zip') as archive:
        if sorted(archive.namelist())!=sorted(FILES):
            raise ValueError('El ZIP tiene un conjunto de archivos distinto al esperado.')
        corrupted=archive.testzip()
        if corrupted:raise ValueError(f'El ZIP contiene una entrada dañada: {corrupted}.')
        for name in FILES:
            if hashlib.sha256(archive.read(name)).hexdigest()!=sha256(folder/name):
                raise ValueError(f'El contenido de {name} difiere del ZIP.')
    return {**expected, 'scope':'technical_sqlite_and_archive',
            'artifacts_sha256':{**expected['artifacts_sha256'],
                                'verification.json':sha256(folder/'verification.json'),
                                'result.zip':sha256(folder/'result.zip')}}
