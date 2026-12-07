import io
import json
import pytest
from fastapi import HTTPException
from app import ai_assistant as ai

EXAMPLE = {
    'profiles': [{'table':'clientes_privados', 'rows':100, 'columns':[]}],
    'schema': {'foreign_keys':[]},
    'quality_findings': [{'kind':'fecha_no_reconocida','message':'Correo secreto'}],
    'approved':['rule_1'],
    'edits':[{'table':'secreta','column':'nombre','value':'DATO PRIVADO'}]
}


def test_disabled_without_configuration(monkeypatch):
    monkeypatch.setenv('AI_PROVIDER', 'openai')
    monkeypatch.delenv('OPENAI_API_KEY', raising=False)
    monkeypatch.setenv('AI_ENABLED','false')
    assert ai.availability()['available'] is False
    with pytest.raises(HTTPException) as e:
        ai.explain(EXAMPLE,'session-a','review',True)
    assert e.value.status_code == 503


def test_no_consent_no_network(monkeypatch):
    monkeypatch.setenv('AI_PROVIDER', 'openai')
    monkeypatch.setenv('OPENAI_API_KEY','dummy-test-only')
    monkeypatch.setenv('AI_ENABLED','true')
    with pytest.raises(HTTPException) as e:
        ai.explain(EXAMPLE,'session-b','schema',False)
    assert e.value.status_code == 422


def test_request_sends_minimized_metadata_and_no_actions(monkeypatch):
    monkeypatch.setenv('AI_PROVIDER', 'openai')
    monkeypatch.setenv('OPENAI_API_KEY','dummy-test-only')
    monkeypatch.setenv('AI_ENABLED','true')
    captured={}
    class Response:
        def __enter__(self): return self
        def __exit__(self,*_): pass
        def read(self,_): return json.dumps({'output':[{'type':'message','content':[{'type':'output_text','text':'Puedes revisar la estructura sin modificar archivos.'}]}]}).encode()
    def fake_urlopen(req, timeout):
        captured['payload']=json.loads(req.data)
        captured['timeout']=timeout
        captured['url']=req.full_url
        return Response()
    monkeypatch.setattr(ai.urllib.request,'urlopen',fake_urlopen)
    answer=ai.explain(EXAMPLE,'session-c','schema',True)
    assert answer['generated'] is True
    assert captured['url']=='https://api.openai.com/v1/responses'
    assert captured['payload']['store'] is False
    assert captured['payload']['max_output_tokens'] <= 350
    serialized=json.dumps(captured['payload'], ensure_ascii=False)
    assert 'DATO PRIVADO' not in serialized
    assert 'clientes_privados' not in serialized
    assert 'Correo secreto' not in serialized
    assert 'secreta' not in serialized
    assert 'fecha_no_reconocida' in serialized


def test_unexpected_topic_rejected(monkeypatch):
    monkeypatch.setenv('AI_PROVIDER', 'openai')
    monkeypatch.setenv('OPENAI_API_KEY','dummy-test-only')
    monkeypatch.setenv('AI_ENABLED','true')
    with pytest.raises(HTTPException) as e:
        ai.explain(EXAMPLE,'session-d','sql_executable',True)
    assert e.value.status_code==422


def test_provider_errors_are_private(monkeypatch):
    monkeypatch.setenv('AI_PROVIDER', 'openai')
    monkeypatch.setenv('OPENAI_API_KEY','dummy-test-only')
    monkeypatch.setenv('AI_ENABLED','true')
    def broken(*a, **k): raise ai.urllib.error.URLError('SECRET internal provider error')
    monkeypatch.setattr(ai.urllib.request,'urlopen',broken)
    with pytest.raises(HTTPException) as e:
        ai.explain(EXAMPLE,'session-e','ml',True)
    assert e.value.status_code==503
    assert 'SECRET' not in e.value.detail


def test_http_endpoints_keep_migration_independent_of_ai(tmp_path, monkeypatch):
    monkeypatch.setenv('AI_PROVIDER', 'openai')
    from fastapi.testclient import TestClient
    from app import main
    monkeypatch.setattr(main,'ROOT',tmp_path)
    monkeypatch.setenv('AI_ENABLED','false')
    monkeypatch.delenv('OPENAI_API_KEY',raising=False)
    with TestClient(main.app) as client:
        status=client.get('/api/assistant/status')
        assert status.status_code==200
        assert status.json()['available'] is False
        token=client.post('/api/sessions').json()['session']
        uploaded=client.post(f'/api/sessions/{token}/upload',files={'files':('sample.csv',b'id,release_date\n1,01-Jan-1995\n','text/csv')})
        assert uploaded.status_code==200
        explain=client.post(f'/api/sessions/{token}/assistant/explain',json={'topic':'review','consent':True})
        assert explain.status_code==503
        assert client.post(f'/api/sessions/{token}/simulate').status_code==200
        assert client.get(f'/api/sessions/{token}/review/guide').status_code==200
