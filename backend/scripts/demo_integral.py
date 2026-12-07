#!/usr/bin/env python3
"""Non-destructive demonstration against localhost API; uses synthetic rows only."""
from __future__ import annotations
import hashlib
import io
import json
import sqlite3
import sys
import zipfile

import httpx

BASE = 'http://127.0.0.1:8000/api'

def main():
    # This is a test session; always delete it, including on failure.
    with httpx.Client(base_url=BASE, timeout=90) as c:
        res = c.get('/health'); res.raise_for_status()
        assert res.json().get('status') == 'ok'
        print('1/7 API saludable')
        res = c.post('/sessions'); res.raise_for_status()
        token = res.json()['session']
        try:
            sample = (b'persona_id,nombre,fecha\n1,Ana,1995-01-01\n2,Luis,1996-04-12\n')
            res = c.post(f'/sessions/{token}/upload', files={'files': ('demostracion.csv', sample, 'text/csv')})
            res.raise_for_status()
            assert sum(x['rows'] for x in res.json().get('profiles', [])) == 2
            print('2/7 CSV sintético importado')
            res = c.post(f'/sessions/{token}/simulate'); res.raise_for_status()
            assert res.json().get('ready') is True, res.text[:400]
            print('3/7 Simulación correcta')
            res = c.post(f'/sessions/{token}/generate', json={'confirmed': True})
            res.raise_for_status()
            assert res.json().get('status') == 'verified'
            print('4/7 SQLite generado con autorización')
            archive = c.get(f'/sessions/{token}/downloads/result.zip')
            archive.raise_for_status()
            with zipfile.ZipFile(io.BytesIO(archive.content)) as z:
                assert z.testzip() is None
                names = set(z.namelist())
                for name in ('result.db','report.html','report.pdf','report.json','verification.json'):
                    assert name in names, name
                manifest = json.loads(z.read('verification.json'))
                for name, digest in manifest['artifacts_sha256'].items():
                    assert hashlib.sha256(z.read(name)).hexdigest() == digest
                assert z.read('report.pdf').startswith(b'%PDF')
                assert b'<html' in z.read('report.html').lower()
                print('5/7 ZIP, hashes, HTML y PDF verificados')
                # SQLite checks via temporary in-memory connection (avoid writing any DB to disk).
                conn = sqlite3.connect(':memory:')
                try:
                    conn.deserialize(z.read('result.db'))
                    assert conn.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
                    assert conn.execute('SELECT COUNT(*) FROM demostracion').fetchone()[0] == 2
                finally: conn.close()
                print('6/7 SQLite conserva 2 registros e integridad ok')
            print('7/7 Ejemplo integral completado; la sesión se eliminará')
        finally:
            c.delete(f'/sessions/{token}').raise_for_status()

if __name__ == '__main__':
    try: main()
    except Exception as exc:
        print('DEMO FALLIDA:', type(exc).__name__, str(exc)[:500], file=sys.stderr)
        sys.exit(1)
