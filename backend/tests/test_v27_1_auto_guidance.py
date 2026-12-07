"""La orientación automática no envía información de sesiones ni pide consentimiento."""
import json
from unittest.mock import patch
from fastapi import HTTPException

from app import ai_assistant


class FakeResponse:
    def __enter__(self):
        return self
    def __exit__(self, *args):
        return None
    def read(self, limit):
        return json.dumps({'candidates':[{'content':{'parts':[{'text':'Puedes organizar las tablas con sus identificadores. Revisa y confirma solo las relaciones que tengan sentido para tus archivos.'}]}}]}).encode()


def test_inactive_falls_back_without_provider(monkeypatch):
    monkeypatch.setenv('AI_ENABLED','false')
    monkeypatch.delenv('GEMINI_API_KEY',raising=False)
    ai_assistant.GUIDE_CACHE.clear()
    with patch.object(ai_assistant.urllib.request,'urlopen') as request:
        result=ai_assistant.stage_guide('schema')
        assert result['generated'] is False
        assert 'tablas' in result['text'].lower()
        request.assert_not_called()


def test_only_public_stage_prompt_sent(monkeypatch):
    monkeypatch.setenv('AI_ENABLED','true')
    monkeypatch.setenv('AI_PROVIDER','gemini')
    monkeypatch.setenv('GEMINI_API_KEY','dummy-key')
    ai_assistant.GUIDE_CACHE.clear()
    captured=[]
    def fake_urlopen(request,timeout):
        captured.append((request.data.decode(),timeout))
        return FakeResponse()
    with patch.object(ai_assistant.urllib.request,'urlopen',fake_urlopen):
        one=ai_assistant.stage_guide('schema')
        two=ai_assistant.stage_guide('schema')
    assert one['generated'] is True and one==two
    assert len(captured)==1  # shared cache; no repeated provider usage
    prompt=json.loads(captured[0][0])
    serialized=json.dumps(prompt,ensure_ascii=False)
    assert 'Orientación general para la etapa de organización' in serialized
    for forbidden in ('session','profiles','movie_id','records','column','files','ratings','user_id'):
        assert forbidden not in serialized.lower()
    assert captured[0][1] <= 8


def test_failure_uses_silent_fallback_and_cooldown(monkeypatch):
    monkeypatch.setenv('AI_ENABLED','true')
    monkeypatch.setenv('AI_PROVIDER','gemini')
    monkeypatch.setenv('GEMINI_API_KEY','dummy-key')
    ai_assistant.GUIDE_CACHE.clear()
    with patch.object(ai_assistant.urllib.request,'urlopen',side_effect=OSError('offline')) as request:
        first=ai_assistant.stage_guide('review')
        second=ai_assistant.stage_guide('review')
    assert first['generated'] is False and first==second
    assert request.call_count==1


def test_reject_unknown_topics_without_provider(monkeypatch):
    monkeypatch.setenv('AI_ENABLED','true')
    monkeypatch.setenv('GEMINI_API_KEY','dummy')
    with patch.object(ai_assistant.urllib.request,'urlopen') as request:
        try:
            ai_assistant.stage_guide('movies')
        except HTTPException as exc:
            assert exc.status_code==404
        else:
            raise AssertionError('Expected HTTPException')
        request.assert_not_called()



def test_public_generic_guidance_endpoint(monkeypatch):
    from fastapi.testclient import TestClient
    from app.main import app
    monkeypatch.setenv('AI_ENABLED', 'false')
    with TestClient(app) as client:
        response=client.get('/api/assistant/guide/schema')
    assert response.status_code==200
    result=response.json()
    assert result['generated'] is False
    assert 'tablas' in result['text'].lower()
