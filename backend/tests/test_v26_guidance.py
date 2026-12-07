"""End-to-end local checks. Never touches production or an external database."""
import io
import json
import sqlite3
import tempfile
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app import main
from app.engine import month_date_iso, resolve_cell
from app.guidance import build_guide

@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setattr(main,'ROOT',tmp_path)
    with TestClient(main.app) as c:
        yield c


def session(client):
    reply=client.post('/api/sessions');assert reply.status_code==200,reply.text
    return reply.json()['session']


def put_csv(client,token,content,filename='movies.csv'):
    r=client.post(f'/api/sessions/{token}/upload',files={'files':(filename,content,'text/csv')})
    assert r.status_code==200,r.text
    return r.json()


def guide(client,token):
    r=client.get(f'/api/sessions/{token}/review/guide');assert r.status_code==200,r.text
    return r.json()


def _finding(g,kind):
    return next(x for x in g['items'] if x['finding']['kind']==kind)


def test_dates_english_spanish_strict_and_no_approval():
    for raw,expected in [('01-Jan-1995','1995-01-01'),('14-Ago-1995','1995-08-14'),
                          ('31-diciembre-2024','2024-12-31'),('15-Sept-2026','2026-09-15'),
                          ('06/marzo/2021','2021-03-06')]:
        assert month_date_iso(raw)==expected
        rule='date_month_name:movies:release_date'
        assert resolve_cell(raw,'movies','release_date',[])[0]==raw
        assert resolve_cell(raw,'movies','release_date',[rule])[0]==expected
    for raw in ('31-febrero-2020','29-Feb-2021','01-foo-1995','02/03/1995','not a date'):
        assert month_date_iso(raw) is None


def test_guided_fixes_are_authorized_and_verified(client):
    token=session(client)
    content=b'movie_id,release_date,title\n1,01-Jan-1995,One\n2,14-Ago-1995,Two\n3,31-diciembre-2024,Three\n4,,Unknown\n'
    original=put_csv(client,token,content)
    rule='date_month_name:movies:release_date'
    assert rule in {s['id'] for s in original['suggestions']}
    before=guide(client,token)
    warning=_finding(before,'fecha_no_reconocida')
    assert warning['status']=='pendiente'
    assert warning['current_count']==3
    assert rule in [x['id'] for x in warning['actions']]
    assert not before['ml_evidence']['enabled'] or before['ml_evidence']['accepted']>=0
    preview=client.get(f'/api/sessions/{token}/review/suggestion-impact',params={'identifier':rule}).json()
    assert preview['affected_rows']==3
    assert preview['records'][0]['after']=='1995-01-01'
    assert client.put(f'/api/sessions/{token}/approvals',json={'approved':[rule]}).status_code==200
    after=guide(client,token)
    assert _finding(after,'fecha_no_reconocida')['status']=='corregido'
    assert after['summary']['corrected_groups']>=1
    sim=client.post(f'/api/sessions/{token}/simulate');assert sim.status_code==200,sim.text
    assert sim.json()['ready'] is True
    generated=client.post(f'/api/sessions/{token}/generate',json={'confirmed':True});assert generated.status_code==200,generated.text
    download=client.get(f'/api/sessions/{token}/downloads/result.db');assert download.status_code==200
    with tempfile.NamedTemporaryFile(suffix='.db') as target:
        target.write(download.content);target.flush()
        with sqlite3.connect(target.name) as db:
            assert db.execute('PRAGMA integrity_check').fetchone()[0]=='ok'
            assert db.execute('select count(*) from movies').fetchone()[0]==4
            assert db.execute('select release_date from movies order by movie_id').fetchall()==[
                ('1995-01-01',),('1995-08-14',),('2024-12-31',),(None,)]
    package=client.get(f'/api/sessions/{token}/downloads/result.zip');assert package.status_code==200
    with zipfile.ZipFile(io.BytesIO(package.content)) as archive:
        assert {'result.db','audit.json','verification.json','issues.json'} <= set(archive.namelist())
        assert json.loads(archive.read('verification.json'))
    assert client.delete(f'/api/sessions/{token}').json()['deleted'] is True


def test_partial_correction_preserved_vs_corrected(client):
    token=session(client)
    state=put_csv(client,token,b'id,release_date\n1,01-Jan-1995\n2,BAD_DATE\n')
    rule='date_month_name:movies:release_date'
    assert client.put(f'/api/sessions/{token}/approvals',json={'approved':[rule]}).status_code==200
    after=guide(client,token)
    warning=_finding(after,'fecha_no_reconocida')
    assert warning['status']=='pendiente' and warning['current_count']==1
    assert 'todav' in warning['detail'].lower()
    d={'decisions':[{'table':'movies','column':'release_date','kind':'fecha_no_reconocida','note':'Se conservará para análisis posterior'}]}
    assert client.put(f'/api/sessions/{token}/review-decisions',json=d).status_code==200
    preserved=_finding(guide(client,token),'fecha_no_reconocida')
    assert preserved['status']=='revisado_sin_cambiar'
    assert preserved['current_count']==1
    assert guide(client,token)['summary']['pending_warnings']==0
    assert guide(client,token)['summary']['reviewed_warnings']>=1
    # A manual fix supersedes the reviewed decision visually: now really fixed.
    edits={'edits':[{'table':'movies','column':'release_date','row':2,'value':'1995-02-02'}]}
    assert client.put(f'/api/sessions/{token}/edits',json=edits).status_code==200
    corrected=_finding(guide(client,token),'fecha_no_reconocida')
    assert corrected['status']=='corregido'


def test_ambiguous_dates_are_not_offered_as_deterministic_repairs(client):
    token=session(client)
    put_csv(client,token,b'id,fecha\n1,01/02/2024\n2,04/05/2024\n',filename='dates.csv')
    g=guide(client,token)
    ambiguous=_finding(g,'fecha_ambigua')
    assert ambiguous['status']=='pendiente'
    assert ambiguous['actions']==[]
    assert g['summary']['pending_warnings']>=1


def test_model_prioritizes_only_matching_verified_rule_without_modifying_approvals():
    f={'table':'movies','column':'release_date','kind':'fecha_no_reconocida','severity':'warning','count':1,'rows':[1],'message':'Fecha no ISO'}
    state={'quality_findings':[f],'suggestions':[{'id':'date_month_name:movies:release_date','table':'movies','column':'release_date','action':'date_month_name','reason':'Fecha inequívoca','example_original':'01-Jan-1995','example_proposed':'1995-01-01'}],'approved':[],'edits':[],'review_decisions':[]}
    preds={'movies':[{'column':'release_date','status':'suggested','suggested_category':'date','category_label':'Fecha','confidence':.97}]}
    g=build_guide(state,[f],preds)
    assert g['items'][0]['model_hint']['category']=='date'
    assert g['ml_evidence']['linked_actions']==1
    assert not state['approved']
    # If the classifier disagrees, it cannot invent or apply a change.
    preds['movies'][0]['suggested_category']='contact'
    g=build_guide(state,[f],preds)
    assert g['ml_evidence']['linked_actions']==0
    assert g['items'][0]['actions'][0]['model_linked'] is False


def test_unknown_rules_and_unapproved_conversion_stay_safe(client):
    token=session(client)
    put_csv(client,token,b'id,release_date\n1,01-Jan-1995\n')
    r=client.put(f'/api/sessions/{token}/approvals',json={'approved':['date_month_name:movies:other']})
    assert r.status_code==422
    s=client.post(f'/api/sessions/{token}/simulate')
    assert s.status_code==200
    assert s.json()['ready'] is True
    assert client.post(f'/api/sessions/{token}/generate',json={'confirmed':False}).status_code==422
    assert client.get('/api/sessions/not-a-uuid/review/guide').status_code==400


def test_supervised_label_can_reveal_extra_strict_date_rule(client,monkeypatch):
    # An unfamiliar header with 50% date-shaped data is not proposed by the
    # name-based baseline. A trusted label may *show* a rule, never apply it.
    from app.engine import suggestions,make_tables
    parsed=[(['field_x'],[['01-Jan-1995'],['BAD']],{})]
    tables=make_tables(parsed,'events',set())
    assert not [s for s in suggestions(tables) if s['action']=='date_month_name']
    verified=suggestions(tables,{('events','field_x'):'date'})
    assert verified[0]['action']=='date_month_name'
    assert verified[0]['model_assisted'] is True
    # In the full endpoint, use a validated model hint provided by the
    # classifier without needing to download a training corpus in tests.
    monkeypatch.setattr(main,'verified_semantic_hints',lambda tables:{(t['name'],'field_x'):'date' for t in tables})
    token=session(client)
    state=put_csv(client,token,b'field_x\n01-Jan-1995\nBAD\n',filename='events.csv')
    discovered=[s for s in state['suggestions'] if s['action']=='date_month_name']
    assert len(discovered)==1 and discovered[0]['model_assisted'] is True
    g=guide(client,token)
    assert any(s['id']==discovered[0]['id'] and s['model_assisted'] for s in g['optional'])
    assert g['summary']['ml_discovered_rules']>=1
    assert state['approved']==[]
    approval=client.put(f'/api/sessions/{token}/approvals',json={'approved':[discovered[0]['id']]})
    assert approval.status_code==200
    preview=client.get(f'/api/sessions/{token}/preview')
    assert preview.status_code==200
    assert preview.json()[0]['sample_rows'][0]['field_x']=='1995-01-01'  # live preview shows approved outcome
    assert main.read(token,with_tables=True)[1]['tables'][0]['rows'][0]['field_x']=='01-Jan-1995'  # source snapshot untouched


def test_local_xlsx_can_import_without_changing_original(client):
    from openpyxl import Workbook
    book=Workbook();sheet=book.active;sheet.title='Customers'
    sheet.append(['customer_id','fecha_alta','nombre'])
    sheet.append(['01','15-Jun-2026','Ana'])
    sheet.append(['02','29-Feb-2023','Luis'])
    stream=io.BytesIO();book.save(stream);stream.seek(0)
    token=session(client)
    response=client.post(f'/api/sessions/{token}/upload',files={'files':('customers.xlsx',stream.getvalue(),'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet')})
    assert response.status_code==200,response.text
    assert response.json()['profiles'][0]['rows']==2
    assert any(s['action']=='date_month_name' for s in response.json()['suggestions'])
    assert guide(client,token)['summary']['pending_warnings']>=1


def test_refresh_old_session_rebuilds_rules_without_changing_originals_or_decisions(client):
    token=session(client)
    state=put_csv(client,token,b'movie_id,release_date,title\n1,01-Jan-1995,Film \n2,14-Ago-1995,Other\n')
    old_rule='trim:movies:title'
    date_rule='date_month_name:movies:release_date'
    assert old_rule in {s['id'] for s in state['suggestions']}
    assert date_rule in {s['id'] for s in state['suggestions']}
    assert client.put(f'/api/sessions/{token}/approvals',json={'approved':[old_rule]}).status_code==200
    folder,source=main.read(token,with_tables=True)
    original_rows=source['tables']
    # Simular metadatos v25, almacenados antes de añadir el motor de fechas.
    source['suggestions']=[s for s in source['suggestions'] if s['action']=='trim']
    source.pop('suggestions_engine_version',None)
    main.save(folder,source)
    previous=client.get(f'/api/sessions/{token}').json()
    assert previous.get('suggestions_engine_version') is None
    r=client.post(f'/api/sessions/{token}/review/refresh-suggestions')
    assert r.status_code==200,r.text
    updated=r.json()
    assert updated['suggestions_engine_version']=='27.0'
    assert old_rule in updated['approved']
    assert date_rule in {s['id'] for s in updated['suggestions']}
    _,persisted=main.read(token,with_tables=True)
    assert persisted['tables']==original_rows
    assert persisted['edits']==[]
    assert client.get(f'/api/sessions/{token}/review/suggestion-impact',params={'identifier':date_rule}).json()['affected_rows']==2
    assert client.put(f'/api/sessions/{token}/approvals',json={'approved':[old_rule,date_rule]}).status_code==200
    post=guide(client,token)
    assert _finding(post,'fecha_no_reconocida')['status']=='corregido'
    assert client.get(f'/api/sessions/{token}').json()['suggestions_engine_version']=='27.0'


def test_version_endpoint_and_old_session_refresh_not_changes(client):
    meta=client.get('/api/').json()
    assert meta['version']=='27.2'
    token=session(client)
    imported=put_csv(client,token,b'id,release_date,title\n1,01-Jan-1995,One\n2,14-Aug-1995,Two\n')
    rule='date_month_name:movies:release_date'
    assert client.put(f'/api/sessions/{token}/approvals',json={'approved':[rule]}).status_code==200
    folder,old=main.read(token,with_tables=True)
    old['suggestions_engine_version']='25.2'
    main.save(folder,old)
    response=client.post(f'/api/sessions/{token}/review/refresh-suggestions')
    assert response.status_code==200, response.text
    updated=response.json()
    assert updated['suggestions_engine_version']=='27.0'
    assert rule in updated['approved']
    assert updated['edits']==[]
    assert len(updated['files'])==len(imported['files'])
    assert _finding(guide(client,token),'fecha_no_reconocida')['status']=='corregido'


def test_bulk_date_rule_1681_rows_no_silent_changes(client):
    """Reproduce the count reported by the user, using synthetic data."""
    import hashlib
    values=''.join(f'{i},01-Jan-1995,Movie {i}\n' for i in range(1,1682))
    content=('movie_id,release_date,title\n'+values+'1682,,No date\n').encode()
    source_hash=hashlib.sha256(content).hexdigest()
    token=session(client)
    imported=put_csv(client,token,content)
    rule='date_month_name:movies:release_date'
    assert imported['files'][0]['sha256']==source_hash
    assert rule in [s['id'] for s in imported['suggestions']]
    before=guide(client,token)
    assert _finding(before,'fecha_no_reconocida')['current_count']==1681
    assert client.get(f'/api/sessions/{token}/review/suggestion-impact',params={'identifier':rule}).json()['affected_rows']==1681
    assert imported['approved']==[]
    assert client.put(f'/api/sessions/{token}/approvals',json={'approved':[rule]}).status_code==200
    after=guide(client,token)
    assert _finding(after,'fecha_no_reconocida')['status']=='corregido'
    sim=client.post(f'/api/sessions/{token}/simulate')
    assert sim.status_code==200 and sim.json()['ready'] is True
    generated=client.post(f'/api/sessions/{token}/generate',json={'confirmed':True})
    assert generated.status_code==200,generated.text
    db=client.get(f'/api/sessions/{token}/downloads/result.db')
    assert db.status_code==200
    with tempfile.NamedTemporaryFile(suffix='.db') as target:
        target.write(db.content);target.flush()
        with sqlite3.connect(target.name) as conn:
            assert conn.execute('select count(*) from movies').fetchone()[0]==1682
            assert conn.execute("select count(*) from movies where release_date='1995-01-01'").fetchone()[0]==1681
            assert conn.execute("select count(*) from movies where release_date is null").fetchone()[0]==1
            assert conn.execute('pragma integrity_check').fetchone()[0]=='ok'
    folder,state=main.read(token)
    assert state['files'][0]['sha256']==source_hash
